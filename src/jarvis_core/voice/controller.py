"""Unified Voice Session Controller for JARVIS.

The single authority responsible for voice-session lifecycle management:
- Create voice sessions with unique IDs
- Manage session states via validated state machine
- Coordinate audio-input, STT, TTS, and conversation providers
- Handle cancellation, timeouts, and provider failures
- Publish lifecycle events to EventBus
- Release resources and integrate with runtime shutdown
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set
from enum import Enum

from jarvis_core.events import EventBus, Event
from jarvis_core.voice.state_machine import (
    VoiceSessionState,
    VoiceSessionStateMachine,
    VoiceStateMachineError,
    generate_session_id,
    StateTransition,
)
from jarvis_core.voice.providers import (
    AudioInputProvider,
    SpeechRecognitionProvider,
    SpeechSynthesisProvider,
    ConversationProvider,
    AudioInputConfig,
    SpeechRecognitionConfig,
    SpeechSynthesisConfig,
    ConversationConfig,
    AudioCaptureResult,
    TranscriptionResult,
    SynthesisResult,
    ConversationResponse,
    ProviderStatus,
    ProviderError,
    ProviderNotInitializedError,
    ProviderBusyError,
    WASAPIAudioInputProvider,
    WASAPI_AVAILABLE,
    VoskSTTProvider,
    VOSK_AVAILABLE,
    PiperTTSProvider,
    PIPER_AVAILABLE,
)
from jarvis_core.voice.mock_providers import (
    MockAudioInputProvider,
    MockSpeechRecognitionProvider,
    MockSpeechSynthesisProvider,
    MockConversationProvider,
    create_all_mock_providers,
)


class VoiceControllerError(Exception):
    """Base exception for voice controller errors."""
    pass


class SessionNotFoundError(VoiceControllerError):
    """Raised when a session ID is not found."""
    pass


class SessionAlreadyActiveError(VoiceControllerError):
    """Raised when attempting to create a session while another is active."""
    pass


class ProviderNotAvailableError(VoiceControllerError):
    """Raised when a required provider is not available."""
    pass


@dataclass
class VoiceSessionConfig:
    """Configuration for a voice session."""
    audio_config: AudioInputConfig = field(default_factory=AudioInputConfig)
    stt_config: SpeechRecognitionConfig = field(default_factory=SpeechRecognitionConfig)
    tts_config: SpeechSynthesisConfig = field(default_factory=SpeechSynthesisConfig)
    conversation_config: ConversationConfig = field(default_factory=ConversationConfig)
    session_timeout_ms: int = 60000
    auto_speak_response: bool = True


@dataclass
class VoiceSession:
    """Represents an active voice session."""
    session_id: str
    config: VoiceSessionConfig
    state_machine: VoiceSessionStateMachine
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    error: Optional[str] = None
    transcription: Optional[TranscriptionResult] = None
    partial_transcription: str = ""
    response: Optional[ConversationResponse] = None
    synthesis: Optional[SynthesisResult] = None


class VoiceSessionController:
    """Unified controller for voice session lifecycle management.
    
    Integrates with EventBus for lifecycle events and coordinates
    all provider interactions.
    """
    
    # Event topics
    EVENT_SESSION_STARTED = "voice:session_started"
    EVENT_STATE_CHANGED = "voice:state_changed"
    EVENT_LISTENING = "voice:listening"
    EVENT_AUDIO_CAPTURED = "voice:audio_captured"
    EVENT_TRANSCRIPTION_COMPLETED = "voice:transcription_completed"
    EVENT_SPEECH_STARTED = "voice:speech_started"
    EVENT_SPEECH_COMPLETED = "voice:speech_completed"
    EVENT_SESSION_CANCELLED = "voice:session_cancelled"
    EVENT_ERROR = "voice:error"
    EVENT_SESSION_COMPLETED = "voice:session_completed"
    
    def __init__(
        self,
        bus: Optional[EventBus] = None,
        audio_provider: Optional[AudioInputProvider] = None,
        stt_provider: Optional[SpeechRecognitionProvider] = None,
        tts_provider: Optional[SpeechSynthesisProvider] = None,
        conversation_provider: Optional[ConversationProvider] = None,
        wasapi_audio_provider: Optional[WASAPIAudioInputProvider] = None,
        vosk_stt_provider: Optional[VoskSTTProvider] = None,
        piper_tts_provider: Optional[PiperTTSProvider] = None,
        default_config: Optional[VoiceSessionConfig] = None,
        use_mock_providers: bool = False,
    ) -> None:
        self._bus = bus
        self._lock = threading.RLock()
        self._sessions: Dict[str, VoiceSession] = {}
        self._active_session_id: Optional[str] = None
        self._default_config = default_config or VoiceSessionConfig()
        self._use_mock_providers = use_mock_providers
        
        # Providers (lazy initialization)
        self._audio_provider = audio_provider
        self._wasapi_audio_provider = wasapi_audio_provider
        self._stt_provider = stt_provider
        self._vosk_stt_provider = vosk_stt_provider
        self._tts_provider = tts_provider
        self._piper_tts_provider = piper_tts_provider
        self._conversation_provider = conversation_provider
        
        # Mock providers (created on demand)
        self._mock_providers: Optional[Dict[str, Any]] = None
        
        # Shutdown hook registration
        self._shutdown_registered = False
        
        # Timeout tracking
        self._session_timers: Dict[str, threading.Timer] = {}
        self._stream_stop_events: Dict[str, threading.Event] = {}
        self._stream_threads: Dict[str, threading.Thread] = {}
        self._streaming_sessions: Set[str] = set()
    
    # -------------------------------------------------------------------------
    # Provider Management (Lazy Initialization)
    # -------------------------------------------------------------------------
    
    def _get_mock_providers(self) -> Dict[str, Any]:
        """Get or create mock providers."""
        if self._mock_providers is None:
            self._mock_providers = create_all_mock_providers()
        return self._mock_providers
    
    @property
    def audio_provider(self) -> AudioInputProvider:
        if self._audio_provider is not None:
            return self._audio_provider
        if self._wasapi_audio_provider is not None:
            return self._wasapi_audio_provider
        if self._use_mock_providers:
            return self._get_mock_providers()["audio"]
        raise ProviderNotAvailableError("Audio input provider not configured")
    
    def get_available_audio_devices(self) -> List[Dict[str, Any]]:
        """Return devices from the actual injected input provider when supported."""
        provider = self._audio_provider or self._wasapi_audio_provider
        if provider is not None and callable(getattr(provider, "get_available_devices", None)):
            return provider.get_available_devices()
        if self._use_mock_providers:
            return self._get_mock_providers()["audio"].get_available_devices()
        return []
    
    def set_wasapi_audio_device(self, device_id: Optional[str]) -> None:
        """Set the injected WASAPI provider's device for the next session."""
        with self._lock:
            provider = self._audio_provider or self._wasapi_audio_provider
            if provider is None or not hasattr(provider, "_device_id"):
                raise ProviderNotAvailableError("The configured audio provider does not support device selection")
            provider._device_id = device_id
            if getattr(provider, "is_initialized", False):
                provider.shutdown()

    @property
    def stt_provider(self) -> SpeechRecognitionProvider:
        if self._stt_provider is not None:
            return self._stt_provider
        if self._vosk_stt_provider is not None:
            return self._vosk_stt_provider
        if self._use_mock_providers:
            return self._get_mock_providers()["stt"]
        raise ProviderNotAvailableError("Speech recognition provider not configured")
    
    @property
    def tts_provider(self) -> SpeechSynthesisProvider:
        if self._tts_provider is not None:
            return self._tts_provider
        if self._piper_tts_provider is not None:
            return self._piper_tts_provider
        if self._use_mock_providers:
            return self._get_mock_providers()["tts"]
        raise ProviderNotAvailableError("Speech synthesis provider not configured")
    
    @property
    def conversation_provider(self) -> ConversationProvider:
        if self._conversation_provider is not None:
            return self._conversation_provider
        if self._use_mock_providers:
            return self._get_mock_providers()["conversation"]
        raise ProviderNotAvailableError("Conversation provider not configured")
    
    def set_providers(
        self,
        audio: Optional[AudioInputProvider] = None,
        stt: Optional[SpeechRecognitionProvider] = None,
        tts: Optional[SpeechSynthesisProvider] = None,
        conversation: Optional[ConversationProvider] = None,
    ) -> None:
        """Set real providers (replaces mock providers)."""
        with self._lock:
            if audio is not None:
                self._audio_provider = audio
            if stt is not None:
                self._stt_provider = stt
            if tts is not None:
                self._tts_provider = tts
            if conversation is not None:
                self._conversation_provider = conversation
            self._use_mock_providers = False
    
    def enable_mock_providers(self) -> None:
        """Enable mock providers for testing."""
        with self._lock:
            self._use_mock_providers = True
            self._mock_providers = None
    
    # -------------------------------------------------------------------------
    # Session Management
    # -------------------------------------------------------------------------
    
    @property
    def active_session_id(self) -> Optional[str]:
        with self._lock:
            return self._active_session_id
    
    @property
    def active_session(self) -> Optional[VoiceSession]:
        with self._lock:
            if self._active_session_id:
                return self._sessions.get(self._active_session_id)
            return None
    
    def get_session(self, session_id: str) -> VoiceSession:
        """Get a session by ID."""
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise SessionNotFoundError(f"Session {session_id} not found")
            return session
    
    def list_sessions(self) -> List[VoiceSession]:
        """List all sessions."""
        with self._lock:
            return list(self._sessions.values())
    
    def has_active_session(self) -> bool:
        """Check if there's an active (non-terminal) session."""
        with self._lock:
            if self._active_session_id is None:
                return False
            session = self._sessions.get(self._active_session_id)
            return session is not None and session.state_machine.is_active
    
    # -------------------------------------------------------------------------
    # Event Publishing
    # -------------------------------------------------------------------------
    
    def _publish(self, topic: str, payload: Dict[str, Any], session_id: Optional[str] = None) -> None:
        """Publish an event to the EventBus."""
        if self._bus is None:
            return
        event = Event(
            topic=topic,
            payload=payload,
            session_id=session_id or self._active_session_id,
            source="voice_controller",
        )
        self._bus.publish(event)
    
    def _on_state_transition(self, transition: StateTransition) -> None:
        """Handle state machine transitions."""
        self._publish(self.EVENT_STATE_CHANGED, {
            "from_state": transition.from_state.value,
            "to_state": transition.to_state.value,
            "reason": transition.reason,
            "timestamp": transition.timestamp,
        }, transition.session_id)
    
    # -------------------------------------------------------------------------
    # Session Lifecycle
    # -------------------------------------------------------------------------
    
    def create_session(
        self,
        config: Optional[VoiceSessionConfig] = None,
        session_id: Optional[str] = None,
    ) -> VoiceSession:
        """Create a new voice session.
        
        Args:
            config: Optional session configuration (uses default if not provided)
            session_id: Optional custom session ID (generated if not provided)
            
        Returns:
            The created VoiceSession
            
        Raises:
            SessionAlreadyActiveError: If another session is already active
        """
        with self._lock:
            # Check for existing active session
            if self.has_active_session():
                active = self._sessions[self._active_session_id]
                raise SessionAlreadyActiveError(
                    f"Session {active.session_id} is already active in state {active.state_machine.state.value}"
                )
            
            sid = session_id or generate_session_id()
            session_config = config or self._default_config
            
            # Create state machine with transition callback
            state_machine = VoiceSessionStateMachine(
                session_id=sid,
                on_transition=self._on_state_transition,
            )
            
            session = VoiceSession(
                session_id=sid,
                config=session_config,
                state_machine=state_machine,
            )
            
            self._sessions[sid] = session
            self._active_session_id = sid
        
        # Publish session started event
        self._publish(self.EVENT_SESSION_STARTED, {
            "session_id": sid,
            "config": {
                "session_timeout_ms": session_config.session_timeout_ms,
                "auto_speak_response": session_config.auto_speak_response,
            },
        }, sid)
        
        return session
    
    def start_session(self, session_id: Optional[str] = None) -> VoiceSession:
        """Start a voice session (transition from IDLE to ARMING).
        
        Args:
            session_id: Session to start (uses active session if not provided)
            
        Returns:
            The started VoiceSession
        """
        with self._lock:
            if session_id:
                session = self._sessions.get(session_id)
                if session is None:
                    raise SessionNotFoundError(f"Session {session_id} not found")
            else:
                session = self.active_session
                if session is None:
                    raise SessionNotFoundError("No active session to start")
            
            if not session.state_machine.can_transition(VoiceSessionState.ARMING):
                raise VoiceControllerError(
                    f"Cannot start session {session.session_id} from state {session.state_machine.state.value}"
                )
        
        session.started_at = datetime.now(timezone.utc).isoformat()
        session.state_machine.transition(VoiceSessionState.ARMING, "session_started")
        
        # Start timeout timer
        self._start_session_timer(session.session_id, session.config.session_timeout_ms)
        
        return session
    
    def cancel_session(self, session_id: Optional[str] = None, reason: str = "user_cancelled") -> VoiceSession:
        """Cancel an active voice session.
        
        Args:
            session_id: Session to cancel (uses active session if not provided)
            reason: Cancellation reason
            
        Returns:
            The cancelled VoiceSession
        """
        with self._lock:
            if session_id:
                session = self._sessions.get(session_id)
                if session is None:
                    raise SessionNotFoundError(f"Session {session_id} not found")
            else:
                session = self.active_session
                if session is None:
                    raise SessionNotFoundError("No active session to cancel")
            
            # Only cancel provider operations if session is in a cancellable state
            # (where providers might actually be working)
            is_cancellable = session.state_machine.is_cancellable
        
        if is_cancellable:
            # Cancel any in-progress provider operations
            self._cancel_provider_operations(session)
        
        # Cancel timeout timer
        self._cancel_session_timer(session.session_id)
        
        # Transition to CANCELLING then COMPLETED
        try:
            session.state_machine.cancel(reason)
            session.state_machine.transition(VoiceSessionState.COMPLETED, f"cancelled: {reason}")
            session.state_machine.transition(VoiceSessionState.IDLE, "reset_after_cancellation")
        except VoiceStateMachineError:
            # If not in cancellable state, force to ERROR then IDLE
            session.state_machine.fail(f"cancel_failed: {reason}")
            session.state_machine.transition(VoiceSessionState.IDLE, "reset_after_error")
        
        session.completed_at = datetime.now(timezone.utc).isoformat()
        
        self._publish(self.EVENT_SESSION_CANCELLED, {
            "session_id": session.session_id,
            "reason": reason,
            "previous_state": session.state_machine.history[-2].from_state.value if len(session.state_machine.history) >= 2 else "unknown",
        }, session.session_id)
        
        self._cleanup_stream_tracking(session.session_id)
        self._cleanup_session(session.session_id)
        
        return session
    
    def _cleanup_session(self, session_id: str) -> None:
        """Clean up session resources."""
        with self._lock:
            if self._active_session_id == session_id:
                self._active_session_id = None
    
    def _cancel_provider_operations(self, session: VoiceSession) -> None:
        """Cancel all in-progress provider operations for a session."""
        stop_event = self._stream_stop_events.get(session.session_id)
        if stop_event:
            stop_event.set()
        try:
            self.audio_provider.cancel_capture()
        except Exception:
            pass
        try:
            worker = self._stream_threads.get(session.session_id)
            if worker and worker.is_alive():
                worker.join(timeout=1.0)
        except Exception:
            pass
        try:
            self.stt_provider.cancel()
        except Exception:
            pass
        try:
            self.tts_provider.cancel()
        except Exception:
            pass
        try:
            self.conversation_provider.cancel()
        except Exception:
            pass
    
    # -------------------------------------------------------------------------
    # Session Flow Execution
    # -------------------------------------------------------------------------
    
    def execute_session_flow(self, session_id: Optional[str] = None) -> VoiceSession:
        """Execute the complete voice session flow synchronously.
        
        This is a blocking call that runs the full lifecycle:
        If session is in IDLE: IDLE -> ARMING -> LISTENING -> TRANSCRIBING -> PROCESSING -> READY -> SPEAKING -> COMPLETED -> IDLE
        If session is in ARMING: ARMING -> LISTENING -> TRANSCRIBING -> PROCESSING -> READY -> SPEAKING -> COMPLETED -> IDLE
        
        Args:
            session_id: Session to execute (uses active session if not provided)
            
        Returns:
            The completed VoiceSession
        """
        with self._lock:
            if session_id:
                session = self._sessions.get(session_id)
                if session is None:
                    raise SessionNotFoundError(f"Session {session_id} not found")
            else:
                session = self.active_session
                if session is None:
                    raise SessionNotFoundError("No active session to execute")
        
        try:
            # Handle transition from current state to LISTENING
            current_state = session.state_machine.state
            if current_state == VoiceSessionState.IDLE:
                session.state_machine.transition(VoiceSessionState.ARMING, "session_started")
                session.state_machine.transition(VoiceSessionState.LISTENING, "arming_complete")
            elif current_state == VoiceSessionState.ARMING:
                session.state_machine.transition(VoiceSessionState.LISTENING, "arming_complete")
            else:
                raise VoiceControllerError(
                    f"Cannot execute session flow from state {current_state.value}. "
                    f"Session must be in IDLE or ARMING state."
                )
            
            self._publish(self.EVENT_LISTENING, {"session_id": session.session_id}, session.session_id)
            
            # Capture audio
            self.audio_provider.initialize(session.config.audio_config)
            self.audio_provider.start_capture()
            capture_result = self.audio_provider.stop_capture()
            
            if capture_result.status != ProviderStatus.SUCCESS:
                raise VoiceControllerError(f"Audio capture failed: {capture_result.error}")
            
            session.state_machine.transition(VoiceSessionState.TRANSCRIBING, "audio_captured")
            self._publish(self.EVENT_AUDIO_CAPTURED, {
                "session_id": session.session_id,
                "duration_ms": capture_result.duration_ms,
                "sample_rate": capture_result.sample_rate,
            }, session.session_id)
            
            # Transcribe
            self.stt_provider.initialize(session.config.stt_config)
            transcription = self.stt_provider.recognize(capture_result.audio_data, session.config.stt_config)
            
            if transcription.status != ProviderStatus.SUCCESS:
                raise VoiceControllerError(f"Transcription failed: {transcription.error}")
            
            session.transcription = transcription
            session.state_machine.transition(VoiceSessionState.PROCESSING, "transcription_complete")
            self._publish(self.EVENT_TRANSCRIPTION_COMPLETED, {
                "session_id": session.session_id,
                "text": transcription.text,
                "language": transcription.language,
                "confidence": transcription.confidence,
            }, session.session_id)
            
            # Process with conversation provider
            self.conversation_provider.initialize(session.config.conversation_config)
            response = self.conversation_provider.process(
                transcription.text,
                transcription.language,
                {"session_id": session.session_id},
            )
            
            if response.status != ProviderStatus.SUCCESS:
                raise VoiceControllerError(f"Conversation failed: {response.error}")
            
            session.response = response
            session.state_machine.transition(VoiceSessionState.READY, "response_ready")
            
            # Speak response if configured
            if session.config.auto_speak_response and response.text:
                session.state_machine.transition(VoiceSessionState.SPEAKING, "speaking_started")
                self._publish(self.EVENT_SPEECH_STARTED, {
                    "session_id": session.session_id,
                    "text": response.text,
                }, session.session_id)
                
                self.tts_provider.initialize(session.config.tts_config)
                synthesis = self.tts_provider.synthesize(response.text, session.config.tts_config)
                
                if synthesis.status != ProviderStatus.SUCCESS:
                    raise VoiceControllerError(f"Synthesis failed: {synthesis.error}")
                
                session.synthesis = synthesis
                self._publish(self.EVENT_SPEECH_COMPLETED, {
                    "session_id": session.session_id,
                    "segments": len(synthesis.segments),
                    "voice_id": synthesis.voice_id,
                }, session.session_id)
            
            # Complete session
            session.state_machine.transition(VoiceSessionState.COMPLETED, "flow_complete")
            session.state_machine.transition(VoiceSessionState.IDLE, "reset_after_completion")
            session.completed_at = datetime.now(timezone.utc).isoformat()
            
            self._publish(self.EVENT_SESSION_COMPLETED, {
                "session_id": session.session_id,
                "transcription": transcription.text,
                "response": response.text,
                "duration_ms": (datetime.fromisoformat(session.completed_at.replace('Z', '+00:00')) - 
                                datetime.fromisoformat(session.started_at.replace('Z', '+00:00'))).total_seconds() * 1000
                                if session.started_at and session.completed_at else 0,
            }, session.session_id)
            
        except Exception as e:
            error_msg = str(e)
            session.error = error_msg
            session.state_machine.fail(error_msg)
            session.state_machine.transition(VoiceSessionState.IDLE, "reset_after_error")
            session.completed_at = datetime.now(timezone.utc).isoformat()
            
            self._publish(self.EVENT_ERROR, {
                "session_id": session.session_id,
                "error": error_msg,
                "state": session.state_machine.state.value,
            }, session.session_id)
        
        finally:
            self._cancel_session_timer(session.session_id)
            self._cleanup_session(session.session_id)
        
        return session
    
    # -------------------------------------------------------------------------
    # Session Flow Execution (Async - for real providers)
    # -------------------------------------------------------------------------
    
    def start_session_capture(self, session_id: Optional[str] = None) -> VoiceSession:
        """Start a continuous capture session and stream chunks into Vosk."""
        with self._lock:
            session = self._sessions.get(session_id) if session_id else self.active_session
            if session is None:
                raise SessionNotFoundError(f"Session {session_id or ''} not found")
            if not session.state_machine.can_transition(VoiceSessionState.ARMING):
                raise VoiceControllerError(
                    f"Cannot start capture for session {session.session_id} from state {session.state_machine.state.value}"
                )

        session.state_machine.transition(VoiceSessionState.ARMING, "session_started")
        try:
            audio = self.audio_provider
            stt = self.stt_provider
            audio.initialize(session.config.audio_config)
            stt.initialize(session.config.stt_config)

            # Real providers expose read_audio_chunk/start_stream. Tests and
            # explicit mock mode retain the existing bounded push-to-talk path.
            if callable(getattr(audio, "read_audio_chunk", None)) and callable(getattr(stt, "start_stream", None)):
                stt.start_stream()
            audio.start_capture()
            session.state_machine.transition(VoiceSessionState.LISTENING, "capture_started")
            session.started_at = datetime.now(timezone.utc).isoformat()
            self._publish(self.EVENT_LISTENING, {"session_id": session.session_id, "streaming": True}, session.session_id)

            if callable(getattr(audio, "read_audio_chunk", None)) and callable(getattr(stt, "accept_stream_chunk", None)):
                stop_event = threading.Event()
                worker = threading.Thread(
                    target=self._stream_recognition_loop,
                    args=(session.session_id, audio, stt, stop_event),
                    name=f"jarvis-vosk-{session.session_id[:8]}",
                    daemon=True,
                )
                with self._lock:
                    self._stream_stop_events[session.session_id] = stop_event
                    self._stream_threads[session.session_id] = worker
                    self._streaming_sessions.add(session.session_id)
                worker.start()

            if session.config.session_timeout_ms > 0:
                self._start_session_timer(session.session_id, session.config.session_timeout_ms)
            return session
        except Exception as exc:
            session.error = str(exc)
            try:
                session.state_machine.fail(str(exc))
                session.state_machine.transition(VoiceSessionState.IDLE, "capture_start_failed")
            except Exception:
                pass
            self._cleanup_session(session.session_id)
            try:
                audio.cancel_capture()
            except Exception:
                pass
            raise VoiceControllerError(f"Voice capture could not start: {exc}") from exc

    def _stream_recognition_loop(self, session_id: str, audio: Any, stt: Any, stop_event: threading.Event) -> None:
        """Consume bounded audio chunks and publish partial/final transcripts."""
        session = self._sessions.get(session_id)
        if session is None:
            return
        while True:
            pending = bool(getattr(audio, "has_pending_chunks", False))
            if not getattr(audio, "is_capturing", False) and not pending:
                break
            if stop_event.is_set() and not getattr(audio, "is_capturing", False) and not pending:
                break
            try:
                chunk = audio.read_audio_chunk(timeout=0.2)
            except TypeError:
                chunk = audio.read_audio_chunk(0.2)
            except Exception as exc:
                self._publish(self.EVENT_ERROR, {"session_id": session_id, "error": f"Audio chunk read failed: {exc}"}, session_id)
                break
            if chunk is None:
                if stop_event.is_set() and not getattr(audio, "has_pending_chunks", False):
                    break
                continue
            try:
                result = stt.accept_stream_chunk(chunk)
            except Exception as exc:
                self._publish(self.EVENT_ERROR, {"session_id": session_id, "error": f"Streaming transcription failed: {exc}"}, session_id)
                break
            if result is None or result.status != ProviderStatus.SUCCESS:
                continue
            if result.is_final:
                session.partial_transcription = ""
                session.transcription = result
                transcript_id = uuid.uuid4().hex
                payload = {
                    "session_id": session_id,
                    "transcript_id": transcript_id,
                    "text": result.text,
                    "language": result.language,
                    "confidence": result.confidence,
                    "is_final": True,
                    "source": "voice",
                }
                self._publish(self.EVENT_TRANSCRIPTION_COMPLETED, payload, session_id)
                self._publish("voice:transcript", payload, session_id)
            else:
                session.partial_transcription = result.text
                self._publish("voice:partial_transcript", {
                    "session_id": session_id,
                    "text": result.text,
                    "language": result.language,
                    "is_final": False,
                }, session_id)
        capture_error = getattr(audio, "capture_error", None)
        if capture_error:
            self._publish(self.EVENT_ERROR, {
                "session_id": session_id,
                "error": f"Microphone capture stopped unexpectedly: {capture_error}",
            }, session_id)

    def stop_session_capture(self, session_id: Optional[str] = None) -> VoiceSession:
        """Stop the shared microphone stream and flush any final Vosk utterance."""
        with self._lock:
            session = self._sessions.get(session_id) if session_id else self.active_session
            if session is None:
                raise SessionNotFoundError(f"Session {session_id or ''} not found")
            if session.state_machine.state != VoiceSessionState.LISTENING:
                raise VoiceControllerError(
                    f"Cannot stop capture for session {session.session_id} from state {session.state_machine.state.value}"
                )
            streaming = session.session_id in self._streaming_sessions

        try:
            capture_result = self.audio_provider.stop_capture()
            if streaming:
                stop_event = self._stream_stop_events.get(session.session_id)
                if stop_event:
                    stop_event.set()
                worker = self._stream_threads.get(session.session_id)
                if worker and worker.is_alive():
                    worker.join(timeout=5.0)
                if worker and worker.is_alive():
                    raise VoiceControllerError("Streaming recognizer did not stop cleanly; Vosk finalization was not attempted.")
                final_result = self.stt_provider.finish_stream()
                if final_result and final_result.status == ProviderStatus.SUCCESS and final_result.text:
                    session.transcription = final_result
                    session.partial_transcription = ""
                    payload = {
                        "session_id": session.session_id,
                        "transcript_id": uuid.uuid4().hex,
                        "text": final_result.text,
                        "language": final_result.language,
                        "confidence": final_result.confidence,
                        "is_final": True,
                        "source": "voice",
                    }
                    self._publish(self.EVENT_TRANSCRIPTION_COMPLETED, payload, session.session_id)
                    self._publish("voice:transcript", payload, session.session_id)
                if capture_result.status != ProviderStatus.SUCCESS and not session.transcription:
                    raise VoiceControllerError(f"Audio capture failed: {capture_result.error}")
                if not session.transcription:
                    session.transcription = TranscriptionResult(
                        status=ProviderStatus.SUCCESS, text="", language=session.config.stt_config.language,
                        is_final=True, metadata={"provider": getattr(self.stt_provider, "provider_id", "unknown")},
                    )
                session.state_machine.transition(VoiceSessionState.TRANSCRIBING, "capture_stopped")
                session.state_machine.transition(VoiceSessionState.PROCESSING, "stream_flushed")
                session.state_machine.transition(VoiceSessionState.READY, "transcript_ready")
                session.state_machine.transition(VoiceSessionState.COMPLETED, "stream_session_stopped")
                session.state_machine.transition(VoiceSessionState.IDLE, "reset_after_completion")
                session.completed_at = datetime.now(timezone.utc).isoformat()
                self._publish(self.EVENT_SESSION_COMPLETED, {
                    "session_id": session.session_id,
                    "transcription": session.transcription.text,
                    "response": "",
                    "streaming": True,
                }, session.session_id)
                return session

            # Compatibility path for explicit mock providers and older tests.
            if capture_result.status != ProviderStatus.SUCCESS:
                raise VoiceControllerError(f"Audio capture failed: {capture_result.error}")
            session.state_machine.transition(VoiceSessionState.TRANSCRIBING, "audio_captured")
            transcription = self.stt_provider.recognize(capture_result.audio_data, session.config.stt_config)
            if transcription.status != ProviderStatus.SUCCESS:
                raise VoiceControllerError(f"Transcription failed: {transcription.error}")
            session.transcription = transcription
            session.state_machine.transition(VoiceSessionState.PROCESSING, "transcription_complete")
            if transcription.text:
                payload = {
                    "session_id": session.session_id,
                    "transcript_id": uuid.uuid4().hex,
                    "text": transcription.text,
                    "source": "voice",
                    "language": transcription.language,
                    "is_final": True,
                }
                self._publish(self.EVENT_TRANSCRIPTION_COMPLETED, payload, session.session_id)
                self._publish("voice:transcript", payload, session.session_id)
            session.state_machine.transition(VoiceSessionState.READY, "transcript_ready")
            session.state_machine.transition(VoiceSessionState.COMPLETED, "capture_complete")
            session.state_machine.transition(VoiceSessionState.IDLE, "reset_after_completion")
            session.completed_at = datetime.now(timezone.utc).isoformat()
            return session
        except Exception as exc:
            session.error = str(exc)
            try:
                session.state_machine.fail(str(exc))
                session.state_machine.transition(VoiceSessionState.IDLE, "capture_stop_failed")
            except Exception:
                pass
            raise
        finally:
            self._cancel_session_timer(session.session_id)
            self._cleanup_stream_tracking(session.session_id)
            self._cleanup_session(session.session_id)

    def _cleanup_stream_tracking(self, session_id: str) -> None:
        with self._lock:
            stop_event = self._stream_stop_events.pop(session_id, None)
            if stop_event:
                stop_event.set()
            self._stream_threads.pop(session_id, None)
            self._streaming_sessions.discard(session_id)

    # -------------------------------------------------------------------------
    # Session Timeout Management
    # -------------------------------------------------------------------------
    
    def _start_session_timer(self, session_id: str, timeout_ms: int) -> None:
        """Start a timeout timer for a session; zero disables timed expiry."""
        if timeout_ms <= 0:
            return
        def on_timeout():
            with self._lock:
                session = self._sessions.get(session_id)
                if session and session.state_machine.is_active:
                    session.state_machine.fail("session_timeout")
                    session.error = "Session timed out"
                    self._publish(self.EVENT_ERROR, {
                        "session_id": session_id,
                        "error": "Session timed out",
                        "state": session.state_machine.state.value,
                    }, session_id)
                    session.state_machine.transition(VoiceSessionState.IDLE, "reset_after_timeout")
                    session.completed_at = datetime.now(timezone.utc).isoformat()
                    self._cleanup_session(session_id)
        
        timer = threading.Timer(timeout_ms / 1000.0, on_timeout)
        timer.daemon = True
        with self._lock:
            self._session_timers[session_id] = timer
        timer.start()
    
    def _cancel_session_timer(self, session_id: str) -> None:
        """Cancel a session timeout timer."""
        with self._lock:
            timer = self._session_timers.pop(session_id, None)
        if timer:
            timer.cancel()
    
    # -------------------------------------------------------------------------
    # Shutdown Integration
    # -------------------------------------------------------------------------
    
    def register_shutdown_hook(self, lifecycle) -> None:
        """Register shutdown hook with JarvisLifecycle."""
        if self._shutdown_registered:
            return
        lifecycle.on_shutdown(self.shutdown)
        self._shutdown_registered = True
    
    def shutdown(self) -> None:
        """Shutdown the voice controller and all providers."""
        # Cancel all active sessions
        with self._lock:
            active_sessions = [
                s for s in self._sessions.values() 
                if s.state_machine.is_active
            ]
            session_ids = [s.session_id for s in active_sessions]
        
        for session_id in session_ids:
            try:
                self.cancel_session(session_id, "runtime_shutdown")
            except Exception:
                pass
        
        # Cancel all timers
        with self._lock:
            for timer in self._session_timers.values():
                timer.cancel()
            self._session_timers.clear()
        
        # Shutdown providers
        for provider_attr in ["_audio_provider", "_wasapi_audio_provider", "_stt_provider", "_vosk_stt_provider", "_tts_provider", "_piper_tts_provider", "_conversation_provider"]:
            provider = getattr(self, provider_attr)
            if provider:
                try:
                    provider.shutdown()
                except Exception:
                    pass
        
        # Shutdown mock providers
        if self._mock_providers:
            for provider in self._mock_providers.values():
                try:
                    provider.shutdown()
                except Exception:
                    pass
            self._mock_providers = None
        
        with self._lock:
            self._sessions.clear()
            self._active_session_id = None
    
    def get_status(self) -> Dict[str, Any]:
        """Get controller status."""
        with self._lock:
            active = self.active_session
            return {
                "active_session_id": self._active_session_id,
                "active_session_state": active.state_machine.state.value if active else None,
                "total_sessions": len(self._sessions),
                "use_mock_providers": self._use_mock_providers,
                "providers": {
                    "audio": self._audio_provider.provider_id if self._audio_provider else (self._wasapi_audio_provider.provider_id if self._wasapi_audio_provider else (self._mock_providers["audio"].provider_id if self._mock_providers else "mock")),
                    "stt": self._stt_provider.provider_id if self._stt_provider else (self._vosk_stt_provider.provider_id if self._vosk_stt_provider else (self._mock_providers["stt"].provider_id if self._mock_providers else "mock")),
                    "tts": self._tts_provider.provider_id if self._tts_provider else (self._piper_tts_provider.provider_id if self._piper_tts_provider else (self._mock_providers["tts"].provider_id if self._mock_providers else "mock")),
                    "conversation": self._conversation_provider.provider_id if self._conversation_provider else (self._mock_providers["conversation"].provider_id if self._mock_providers else "mock"),
                },
            }
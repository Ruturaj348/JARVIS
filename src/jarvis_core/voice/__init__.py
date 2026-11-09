"""JARVIS Voice Subsystem - Unified Voice Session Controller.

This module provides the foundational voice session architecture for JARVIS.
It includes:

- VoiceSessionStateMachine: Validated state machine with 10 states
- Provider interfaces: AudioInput, SpeechRecognition, SpeechSynthesis, Conversation
- Mock providers: Lightweight test implementations
- VoiceSessionController: Unified lifecycle management with EventBus integration

Stage 2.1 implements real WASAPI audio capture.
Stage 2.2 implements real Vosk STT and Piper TTS.
"""

from jarvis_core.voice.state_machine import (
    VoiceSessionState,
    VoiceSessionStateMachine,
    VoiceStateMachineError,
    StateTransition,
    generate_session_id,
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
    SpeechSegment,
    SynthesisResult,
    ConversationResponse,
    ProviderStatus,
    ProviderError,
    ProviderInitializationError,
    ProviderNotInitializedError,
    ProviderBusyError,
    ProviderTimeoutError,
    ProviderCancelledError,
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
    create_mock_audio_provider,
    create_mock_stt_provider,
    create_mock_tts_provider,
    create_mock_conversation_provider,
    create_all_mock_providers,
)

from jarvis_core.voice.controller import (
    VoiceSessionController,
    VoiceSession,
    VoiceSessionConfig,
    VoiceControllerError,
    SessionNotFoundError,
    SessionAlreadyActiveError,
    ProviderNotAvailableError,
)

__all__ = [
    # State machine
    "VoiceSessionState",
    "VoiceSessionStateMachine",
    "VoiceStateMachineError",
    "StateTransition",
    "generate_session_id",
    # Provider interfaces
    "AudioInputProvider",
    "SpeechRecognitionProvider",
    "SpeechSynthesisProvider",
    "ConversationProvider",
    "AudioInputConfig",
    "SpeechRecognitionConfig",
    "SpeechSynthesisConfig",
    "ConversationConfig",
    "AudioCaptureResult",
    "TranscriptionResult",
    "SpeechSegment",
    "SynthesisResult",
    "ConversationResponse",
    "ProviderStatus",
    "ProviderError",
    "ProviderInitializationError",
    "ProviderNotInitializedError",
    "ProviderBusyError",
    "ProviderTimeoutError",
    "ProviderCancelledError",
    # Real providers
    "WASAPIAudioInputProvider",
    "WASAPI_AVAILABLE",
    "VoskSTTProvider",
    "VOSK_AVAILABLE",
    "PiperTTSProvider",
    "PIPER_AVAILABLE",
    # Mock providers
    "MockAudioInputProvider",
    "MockSpeechRecognitionProvider",
    "MockSpeechSynthesisProvider",
    "MockConversationProvider",
    "create_mock_audio_provider",
    "create_mock_stt_provider",
    "create_mock_tts_provider",
    "create_mock_conversation_provider",
    "create_all_mock_providers",
    # Controller
    "VoiceSessionController",
    "VoiceSession",
    "VoiceSessionConfig",
    "VoiceControllerError",
    "SessionNotFoundError",
    "SessionAlreadyActiveError",
    "ProviderNotAvailableError",
]

__version__ = "2.2.0"
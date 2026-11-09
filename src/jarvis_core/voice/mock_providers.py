"""Mock providers for JARVIS Voice subsystem testing.

These lightweight mock implementations allow testing the complete
voice session lifecycle without requiring:
- Physical microphone
- Actual speech recognition models
- Actual TTS models
- Internet connectivity
- Paid APIs

All mock providers are clearly identifiable as test implementations.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from typing import Any, AsyncIterator, Dict, List, Optional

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
    ProviderInitializationError,
    ProviderNotInitializedError,
    ProviderBusyError,
    ProviderCancelledError,
)


# ============================================================================
# Mock Audio Input Provider
# ============================================================================

@dataclass
class MockAudioInputConfig:
    """Configuration for mock audio input behavior."""
    simulate_device_count: int = 2
    capture_delay_ms: int = 100
    capture_duration_ms: int = 2000
    fail_on_init: bool = False
    fail_on_capture: bool = False
    simulated_audio_data: Optional[bytes] = None


class MockAudioInputProvider(AudioInputProvider):
    """Mock audio input provider for testing.
    
    Simulates microphone capture without requiring a physical device.
    Clearly identifiable as a mock implementation.
    """
    
    PROVIDER_ID = "mock_audio_input"
    
    def __init__(self, config: Optional[MockAudioInputConfig] = None) -> None:
        self._config = config or MockAudioInputConfig()
        self._initialized = False
        self._capturing = False
        self._audio_config: Optional[AudioInputConfig] = None
        self._capture_task: Optional[asyncio.Task] = None
        self._captured_data: bytes = b""
    
    @property
    def provider_id(self) -> str:
        return self.PROVIDER_ID
    
    @property
    def is_initialized(self) -> bool:
        return self._initialized
    
    @property
    def is_capturing(self) -> bool:
        return self._capturing
    
    def initialize(self, config: AudioInputConfig) -> None:
        if self._config.fail_on_init:
            raise ProviderInitializationError("Mock audio input: simulated initialization failure")
        self._audio_config = config
        self._initialized = True
    
    def start_capture(self) -> None:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock audio input: not initialized")
        if self._capturing:
            raise ProviderBusyError("Mock audio input: already capturing")
        
        self._capturing = True
        self._captured_data = b""
    
    def stop_capture(self) -> AudioCaptureResult:
        if not self._capturing:
            return AudioCaptureResult(
                status=ProviderStatus.FAILURE,
                error="Not capturing",
            )
        
        self._capturing = False
        
        if self._config.fail_on_capture:
            return AudioCaptureResult(
                status=ProviderStatus.FAILURE,
                error="Mock audio input: simulated capture failure",
            )
        
        # Generate simulated audio data
        audio_data = self._config.simulated_audio_data or b"\x00" * 32000  # 1 second of silence at 16kHz
        
        return AudioCaptureResult(
            status=ProviderStatus.SUCCESS,
            audio_data=audio_data,
            duration_ms=self._config.capture_duration_ms,
            sample_rate=self._audio_config.sample_rate if self._audio_config else 16000,
            channels=self._audio_config.channels if self._audio_config else 1,
            metadata={"mock": True, "provider": self.PROVIDER_ID},
        )
    
    def cancel_capture(self) -> AudioCaptureResult:
        was_capturing = self._capturing
        self._capturing = False
        self._capture_task = None
        
        if not was_capturing:
            return AudioCaptureResult(
                status=ProviderStatus.FAILURE,
                error="Not capturing",
            )
        
        return AudioCaptureResult(
            status=ProviderStatus.CANCELLED,
            metadata={"mock": True, "provider": self.PROVIDER_ID},
        )
    
    def get_available_devices(self) -> List[Dict[str, Any]]:
        devices = []
        for i in range(self._config.simulate_device_count):
            devices.append({
                "id": f"mock_device_{i}",
                "name": f"Mock Microphone {i + 1}",
                "is_default": i == 0,
                "mock": True,
            })
        return devices
    
    def shutdown(self) -> None:
        if self._capturing:
            self.cancel_capture()
        self._initialized = False
        self._audio_config = None


# ============================================================================
# Mock Speech Recognition Provider
# ============================================================================

@dataclass
class MockSpeechRecognitionConfig:
    """Configuration for mock speech recognition behavior."""
    default_transcription: str = "This is a mock transcription from the test provider."
    default_language: str = "en-US"
    default_confidence: float = 0.95
    recognition_delay_ms: int = 50
    fail_on_init: bool = False
    fail_on_recognize: bool = False
    simulate_streaming: bool = False


class MockSpeechRecognitionProvider(SpeechRecognitionProvider):
    """Mock speech recognition provider for testing.
    
    Returns simulated transcriptions without requiring an actual STT model.
    Clearly identifiable as a mock implementation.
    """
    
    PROVIDER_ID = "mock_speech_recognition"
    
    def __init__(self, config: Optional[MockSpeechRecognitionConfig] = None) -> None:
        self._config = config or MockSpeechRecognitionConfig()
        self._initialized = False
        self._processing = False
        self._recognition_config: Optional[SpeechRecognitionConfig] = None
        self._cancelled = False
    
    @property
    def provider_id(self) -> str:
        return self.PROVIDER_ID
    
    @property
    def is_initialized(self) -> bool:
        return self._initialized
    
    @property
    def is_processing(self) -> bool:
        return self._processing
    
    def initialize(self, config: SpeechRecognitionConfig) -> None:
        if self._config.fail_on_init:
            raise ProviderInitializationError("Mock speech recognition: simulated initialization failure")
        self._recognition_config = config
        self._initialized = True
    
    def recognize(self, audio_data: bytes, config: Optional[SpeechRecognitionConfig] = None) -> TranscriptionResult:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock speech recognition: not initialized")
        if self._processing:
            raise ProviderBusyError("Mock speech recognition: already processing")
        
        self._processing = True
        # Don't reset _cancelled here - let it persist until explicitly cleared
        was_cancelled = self._cancelled
        self._cancelled = False
        
        try:
            # Simulate processing delay
            time.sleep(self._config.recognition_delay_ms / 1000.0)
            
            if was_cancelled:
                return TranscriptionResult(
                    status=ProviderStatus.CANCELLED,
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            if self._config.fail_on_recognize:
                return TranscriptionResult(
                    status=ProviderStatus.FAILURE,
                    error="Mock speech recognition: simulated recognition failure",
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            # Use provided config or default
            lang = (config or self._recognition_config).language if config or self._recognition_config else self._config.default_language
            
            return TranscriptionResult(
                status=ProviderStatus.SUCCESS,
                text=self._config.default_transcription,
                language=lang,
                confidence=self._config.default_confidence,
                is_final=True,
                metadata={"mock": True, "provider": self.PROVIDER_ID},
            )
        finally:
            self._processing = False
    
    async def recognize_streaming(self, audio_stream: AsyncIterator[bytes]) -> AsyncIterator[TranscriptionResult]:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock speech recognition: not initialized")
        if self._processing:
            raise ProviderBusyError("Mock speech recognition: already processing")
        
        self._processing = True
        self._cancelled = False
        
        try:
            # Simulate interim results
            if self._config.simulate_streaming:
                for i in range(3):
                    if self._cancelled:
                        yield TranscriptionResult(
                            status=ProviderStatus.CANCELLED,
                            metadata={"mock": True, "provider": self.PROVIDER_ID},
                        )
                        return
                    await asyncio.sleep(0.02)
                    yield TranscriptionResult(
                        status=ProviderStatus.SUCCESS,
                        text=f"Interim result {i + 1}...",
                        language=self._config.default_language,
                        confidence=0.5,
                        is_final=False,
                        metadata={"mock": True, "provider": self.PROVIDER_ID},
                    )
            
            # Final result
            if self._cancelled:
                yield TranscriptionResult(
                    status=ProviderStatus.CANCELLED,
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
                return
            
            if self._config.fail_on_recognize:
                yield TranscriptionResult(
                    status=ProviderStatus.FAILURE,
                    error="Mock speech recognition: simulated recognition failure",
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
                return
            
            yield TranscriptionResult(
                status=ProviderStatus.SUCCESS,
                text=self._config.default_transcription,
                language=self._config.default_language,
                confidence=self._config.default_confidence,
                is_final=True,
                metadata={"mock": True, "provider": self.PROVIDER_ID},
            )
        finally:
            self._processing = False
    
    def cancel(self) -> None:
        self._cancelled = True
    
    def shutdown(self) -> None:
        self._initialized = False
        self._recognition_config = None


# ============================================================================
# Mock Speech Synthesis Provider
# ============================================================================

@dataclass
class MockSpeechSynthesisConfig:
    """Configuration for mock speech synthesis behavior."""
    default_audio_duration_ms: int = 1000
    sample_rate: int = 22050
    synthesis_delay_ms: int = 30
    fail_on_init: bool = False
    fail_on_synthesize: bool = False
    available_voices: Optional[List[Dict[str, Any]]] = None


class MockSpeechSynthesisProvider(SpeechSynthesisProvider):
    """Mock speech synthesis provider for testing.
    
    Returns simulated audio without requiring an actual TTS model.
    Clearly identifiable as a mock implementation.
    """
    
    PROVIDER_ID = "mock_speech_synthesis"
    
    def __init__(self, config: Optional[MockSpeechSynthesisConfig] = None) -> None:
        self._config = config or MockSpeechSynthesisConfig()
        self._initialized = False
        self._speaking = False
        self._synthesis_config: Optional[SpeechSynthesisConfig] = None
        self._cancelled = False
    
    @property
    def provider_id(self) -> str:
        return self.PROVIDER_ID
    
    @property
    def is_initialized(self) -> bool:
        return self._initialized
    
    @property
    def is_speaking(self) -> bool:
        return self._speaking
    
    def initialize(self, config: SpeechSynthesisConfig) -> None:
        if self._config.fail_on_init:
            raise ProviderInitializationError("Mock speech synthesis: simulated initialization failure")
        self._synthesis_config = config
        self._initialized = True
    
    def synthesize(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> SynthesisResult:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock speech synthesis: not initialized")
        if self._speaking:
            raise ProviderBusyError("Mock speech synthesis: already speaking")
        
        self._speaking = True
        was_cancelled = self._cancelled
        self._cancelled = False
        
        try:
            # Simulate synthesis delay
            time.sleep(self._config.synthesis_delay_ms / 1000.0)
            
            if was_cancelled:
                return SynthesisResult(
                    status=ProviderStatus.CANCELLED,
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            if self._config.fail_on_synthesize:
                return SynthesisResult(
                    status=ProviderStatus.FAILURE,
                    error="Mock speech synthesis: simulated synthesis failure",
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            # Generate simulated audio data (silence)
            voice_id = (config or self._synthesis_config).voice_id if config or self._synthesis_config else None
            sample_rate = (config or self._synthesis_config).sample_rate if config or self._synthesis_config else self._config.sample_rate
            
            audio_data = b"\x00" * (sample_rate * 2 * self._config.default_audio_duration_ms // 1000)
            
            segment = SpeechSegment(
                audio_data=audio_data,
                sample_rate=sample_rate,
                channels=1,
                is_final=True,
            )
            
            return SynthesisResult(
                status=ProviderStatus.SUCCESS,
                segments=[segment],
                voice_id=voice_id,
                metadata={"mock": True, "provider": self.PROVIDER_ID, "text_length": len(text)},
            )
        finally:
            self._speaking = False
    
    async def synthesize_streaming(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> AsyncIterator[SpeechSegment]:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock speech synthesis: not initialized")
        if self._speaking:
            raise ProviderBusyError("Mock speech synthesis: already speaking")
        
        self._speaking = True
        self._cancelled = False
        
        try:
            sample_rate = (config or self._synthesis_config).sample_rate if config or self._synthesis_config else self._config.sample_rate
            
            # Simulate streaming chunks
            chunk_count = 5
            for i in range(chunk_count):
                if self._cancelled:
                    yield SpeechSegment(
                        audio_data=b"",
                        sample_rate=sample_rate,
                        is_final=True,
                    )
                    return
                
                await asyncio.sleep(0.01)
                
                chunk_size = sample_rate * 2 * self._config.default_audio_duration_ms // 1000 // chunk_count
                yield SpeechSegment(
                    audio_data=b"\x00" * chunk_size,
                    sample_rate=sample_rate,
                    channels=1,
                    is_final=(i == chunk_count - 1),
                )
        finally:
            self._speaking = False
    
    def cancel(self) -> None:
        self._cancelled = True
    
    def get_available_voices(self) -> List[Dict[str, Any]]:
        if self._config.available_voices:
            return self._config.available_voices
        
        return [
            {
                "id": "mock_voice_en",
                "name": "Mock English Voice",
                "language": "en-US",
                "gender": "neutral",
                "mock": True,
            },
            {
                "id": "mock_voice_hi",
                "name": "Mock Hindi Voice",
                "language": "hi-IN",
                "gender": "female",
                "mock": True,
            },
            {
                "id": "mock_voice_mr",
                "name": "Mock Marathi Voice",
                "language": "mr-IN",
                "gender": "male",
                "mock": True,
            },
        ]
    
    def shutdown(self) -> None:
        self._initialized = False
        self._synthesis_config = None


# ============================================================================
# Mock Conversation Provider
# ============================================================================

@dataclass
class MockConversationConfig:
    """Configuration for mock conversation behavior."""
    default_response: str = "This is a mock response from the test conversation provider."
    default_language: str = "en-US"
    processing_delay_ms: int = 100
    fail_on_init: bool = False
    fail_on_process: bool = False


class MockConversationProvider(ConversationProvider):
    """Mock conversation provider for testing.
    
    Returns simulated AI responses without requiring an actual LLM.
    Clearly identifiable as a mock implementation.
    """
    
    PROVIDER_ID = "mock_conversation"
    
    def __init__(self, config: Optional[MockConversationConfig] = None) -> None:
        self._config = config or MockConversationConfig()
        self._initialized = False
        self._processing = False
        self._conversation_config: Optional[ConversationConfig] = None
        self._cancelled = False
    
    @property
    def provider_id(self) -> str:
        return self.PROVIDER_ID
    
    @property
    def is_initialized(self) -> bool:
        return self._initialized
    
    def initialize(self, config: ConversationConfig) -> None:
        if self._config.fail_on_init:
            raise ProviderInitializationError("Mock conversation: simulated initialization failure")
        self._conversation_config = config
        self._initialized = True
    
    def process(self, text: str, language: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> ConversationResponse:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock conversation: not initialized")
        if self._processing:
            raise ProviderBusyError("Mock conversation: already processing")
        
        self._processing = True
        was_cancelled = self._cancelled
        self._cancelled = False
        
        try:
            # Simulate processing delay
            time.sleep(self._config.processing_delay_ms / 1000.0)
            
            if was_cancelled:
                return ConversationResponse(
                    status=ProviderStatus.CANCELLED,
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            if self._config.fail_on_process:
                return ConversationResponse(
                    status=ProviderStatus.FAILURE,
                    error="Mock conversation: simulated processing failure",
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            return ConversationResponse(
                status=ProviderStatus.SUCCESS,
                text=self._config.default_response,
                language=language or self._config.default_language,
                metadata={
                    "mock": True,
                    "provider": self.PROVIDER_ID,
                    "input_text": text,
                    "input_language": language,
                    "has_context": context is not None,
                },
            )
        finally:
            self._processing = False
    
    async def process_streaming(self, text: str, language: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> AsyncIterator[str]:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock conversation: not initialized")
        if self._processing:
            raise ProviderBusyError("Mock conversation: already processing")
        
        self._processing = True
        self._cancelled = False
        
        try:
            if self._cancelled:
                return
            
            if self._config.fail_on_process:
                return
            
            # Stream response in chunks
            response = self._config.default_response
            words = response.split()
            for i, word in enumerate(words):
                if self._cancelled:
                    return
                await asyncio.sleep(0.02)
                yield word + (" " if i < len(words) - 1 else "")
        finally:
            self._processing = False
    
    def cancel(self) -> None:
        self._cancelled = True
    
    def shutdown(self) -> None:
        self._initialized = False
        self._conversation_config = None


# ============================================================================
# Factory Functions
# ============================================================================

def create_mock_audio_provider(config: Optional[MockAudioInputConfig] = None) -> MockAudioInputProvider:
    """Create a mock audio input provider."""
    return MockAudioInputProvider(config)


def create_mock_stt_provider(config: Optional[MockSpeechRecognitionConfig] = None) -> MockSpeechRecognitionProvider:
    """Create a mock speech recognition provider."""
    return MockSpeechRecognitionProvider(config)


def create_mock_tts_provider(config: Optional[MockSpeechSynthesisConfig] = None) -> MockSpeechSynthesisProvider:
    """Create a mock speech synthesis provider."""
    return MockSpeechSynthesisProvider(config)


def create_mock_conversation_provider(config: Optional[MockConversationConfig] = None) -> MockConversationProvider:
    """Create a mock conversation provider."""
    return MockConversationProvider(config)


def create_all_mock_providers() -> Dict[str, Any]:
    """Create a complete set of mock providers for testing."""
    return {
        "audio": create_mock_audio_provider(),
        "stt": create_mock_stt_provider(),
        "tts": create_mock_tts_provider(),
        "conversation": create_mock_conversation_provider(),
    }
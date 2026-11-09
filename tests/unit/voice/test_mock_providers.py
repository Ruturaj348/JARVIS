"""Unit tests for JARVIS Voice Mock Providers (Stage 2.0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

from jarvis_core.voice.mock_providers import (
    MockAudioInputProvider,
    MockSpeechRecognitionProvider,
    MockSpeechSynthesisProvider,
    MockConversationProvider,
    create_all_mock_providers,
    MockAudioInputConfig,
    MockSpeechRecognitionConfig,
    MockSpeechSynthesisConfig,
    MockConversationConfig,
)
from jarvis_core.voice.providers import (
    AudioInputConfig,
    SpeechRecognitionConfig,
    SpeechSynthesisConfig,
    ConversationConfig,
    ProviderStatus,
    ProviderInitializationError,
    ProviderNotInitializedError,
    ProviderBusyError,
)


# ============================================================================
# Mock Audio Input Provider Tests
# ============================================================================

def test_mock_audio_provider_initialization():
    """Test mock audio provider initialization."""
    provider = MockAudioInputProvider()
    assert provider.provider_id == "mock_audio_input"
    assert not provider.is_initialized
    
    config = AudioInputConfig(sample_rate=16000, channels=1)
    provider.initialize(config)
    assert provider.is_initialized
    assert not provider.is_capturing


def test_mock_audio_provider_initialization_failure():
    """Test mock audio provider initialization failure."""
    provider = MockAudioInputProvider(MockAudioInputConfig(fail_on_init=True))
    config = AudioInputConfig()
    try:
        provider.initialize(config)
        assert False, "Should have raised ProviderInitializationError"
    except ProviderInitializationError:
        pass


def test_mock_audio_provider_start_stop_capture():
    """Test mock audio capture start/stop."""
    provider = MockAudioInputProvider()
    config = AudioInputConfig(sample_rate=16000, channels=1)
    provider.initialize(config)
    
    provider.start_capture()
    assert provider.is_capturing
    
    result = provider.stop_capture()
    assert not provider.is_capturing
    assert result.status == ProviderStatus.SUCCESS
    assert result.audio_data is not None
    assert result.duration_ms > 0
    assert result.sample_rate == 16000


def test_mock_audio_provider_capture_failure():
    """Test mock audio capture failure."""
    provider = MockAudioInputProvider(MockAudioInputConfig(fail_on_capture=True))
    config = AudioInputConfig()
    provider.initialize(config)
    provider.start_capture()
    
    result = provider.stop_capture()
    assert result.status == ProviderStatus.FAILURE
    assert result.error is not None


def test_mock_audio_provider_cancel_capture():
    """Test mock audio capture cancellation."""
    provider = MockAudioInputProvider()
    config = AudioInputConfig()
    provider.initialize(config)
    provider.start_capture()
    
    result = provider.cancel_capture()
    assert not provider.is_capturing
    assert result.status == ProviderStatus.CANCELLED


def test_mock_audio_provider_cancel_not_capturing():
    """Test cancelling when not capturing."""
    provider = MockAudioInputProvider()
    config = AudioInputConfig()
    provider.initialize(config)
    
    result = provider.cancel_capture()
    assert result.status == ProviderStatus.FAILURE


def test_mock_audio_provider_get_devices():
    """Test mock audio device enumeration."""
    provider = MockAudioInputProvider(MockAudioInputConfig(simulate_device_count=3))
    devices = provider.get_available_devices()
    assert len(devices) == 3
    assert all("mock" in str(d).lower() for d in devices)


def test_mock_audio_provider_shutdown():
    """Test mock audio provider shutdown."""
    provider = MockAudioInputProvider()
    config = AudioInputConfig()
    provider.initialize(config)
    provider.start_capture()
    provider.shutdown()
    assert not provider.is_initialized
    assert not provider.is_capturing


# ============================================================================
# Mock Speech Recognition Provider Tests
# ============================================================================

def test_mock_stt_provider_initialization():
    """Test mock STT provider initialization."""
    provider = MockSpeechRecognitionProvider()
    assert provider.provider_id == "mock_speech_recognition"
    assert not provider.is_initialized
    
    config = SpeechRecognitionConfig(language="en-US")
    provider.initialize(config)
    assert provider.is_initialized
    assert not provider.is_processing


def test_mock_stt_provider_recognize():
    """Test mock speech recognition."""
    provider = MockSpeechRecognitionProvider()
    config = SpeechRecognitionConfig(language="en-US")
    provider.initialize(config)
    
    result = provider.recognize(b"fake audio data")
    assert result.status == ProviderStatus.SUCCESS
    assert isinstance(result.text, str)
    assert len(result.text) > 0
    assert result.language == "en-US"
    assert result.confidence > 0.0


def test_mock_stt_provider_recognize_failure():
    """Test mock STT recognition failure."""
    provider = MockSpeechRecognitionProvider(MockSpeechRecognitionConfig(fail_on_recognize=True))
    config = SpeechRecognitionConfig()
    provider.initialize(config)
    
    result = provider.recognize(b"fake audio data")
    assert result.status == ProviderStatus.FAILURE
    assert result.error is not None


def test_mock_stt_provider_cancel():
    """Test mock STT cancellation."""
    provider = MockSpeechRecognitionProvider()
    config = SpeechRecognitionConfig()
    provider.initialize(config)
    
    provider.cancel()
    # Note: recognize() checks _cancelled flag
    result = provider.recognize(b"fake audio data")
    assert result.status == ProviderStatus.CANCELLED


def test_mock_stt_provider_shutdown():
    """Test mock STT provider shutdown."""
    provider = MockSpeechRecognitionProvider()
    config = SpeechRecognitionConfig()
    provider.initialize(config)
    provider.shutdown()
    assert not provider.is_initialized


# ============================================================================
# Mock Speech Synthesis Provider Tests
# ============================================================================

def test_mock_tts_provider_initialization():
    """Test mock TTS provider initialization."""
    provider = MockSpeechSynthesisProvider()
    assert provider.provider_id == "mock_speech_synthesis"
    assert not provider.is_initialized
    
    config = SpeechSynthesisConfig(voice_id="test_voice")
    provider.initialize(config)
    assert provider.is_initialized
    assert not provider.is_speaking


def test_mock_tts_provider_synthesize():
    """Test mock speech synthesis."""
    provider = MockSpeechSynthesisProvider()
    config = SpeechSynthesisConfig(voice_id="test_voice")
    provider.initialize(config)
    
    result = provider.synthesize("Hello world")
    assert result.status == ProviderStatus.SUCCESS
    assert len(result.segments) > 0
    assert result.voice_id == "test_voice"
    assert all(seg.audio_data is not None for seg in result.segments)


def test_mock_tts_provider_synthesize_failure():
    """Test mock TTS synthesis failure."""
    provider = MockSpeechSynthesisProvider(MockSpeechSynthesisConfig(fail_on_synthesize=True))
    config = SpeechSynthesisConfig()
    provider.initialize(config)
    
    result = provider.synthesize("Hello world")
    assert result.status == ProviderStatus.FAILURE
    assert result.error is not None


def test_mock_tts_provider_cancel():
    """Test mock TTS cancellation."""
    provider = MockSpeechSynthesisProvider()
    config = SpeechSynthesisConfig()
    provider.initialize(config)
    
    provider.cancel()
    result = provider.synthesize("Hello world")
    assert result.status == ProviderStatus.CANCELLED


def test_mock_tts_provider_get_voices():
    """Test mock TTS voice enumeration."""
    provider = MockSpeechSynthesisProvider()
    voices = provider.get_available_voices()
    assert len(voices) >= 3
    voice_ids = {v["id"] for v in voices}
    assert "mock_voice_en" in voice_ids
    assert "mock_voice_hi" in voice_ids
    assert "mock_voice_mr" in voice_ids


def test_mock_tts_provider_shutdown():
    """Test mock TTS provider shutdown."""
    provider = MockSpeechSynthesisProvider()
    config = SpeechSynthesisConfig()
    provider.initialize(config)
    provider.shutdown()
    assert not provider.is_initialized


# ============================================================================
# Mock Conversation Provider Tests
# ============================================================================

def test_mock_conversation_provider_initialization():
    """Test mock conversation provider initialization."""
    provider = MockConversationProvider()
    assert provider.provider_id == "mock_conversation"
    assert not provider.is_initialized
    
    config = ConversationConfig(model="test_model")
    provider.initialize(config)
    assert provider.is_initialized


def test_mock_conversation_provider_process():
    """Test mock conversation processing."""
    provider = MockConversationProvider()
    config = ConversationConfig()
    provider.initialize(config)
    
    result = provider.process("Hello", "en-US", {"session_id": "123"})
    assert result.status == ProviderStatus.SUCCESS
    assert isinstance(result.text, str)
    assert len(result.text) > 0
    assert result.language == "en-US"
    assert "mock" in result.metadata.get("provider", "")


def test_mock_conversation_provider_process_failure():
    """Test mock conversation processing failure."""
    provider = MockConversationProvider(MockConversationConfig(fail_on_process=True))
    config = ConversationConfig()
    provider.initialize(config)
    
    result = provider.process("Hello", "en-US", {})
    assert result.status == ProviderStatus.FAILURE
    assert result.error is not None


def test_mock_conversation_provider_cancel():
    """Test mock conversation cancellation."""
    provider = MockConversationProvider()
    config = ConversationConfig()
    provider.initialize(config)
    
    provider.cancel()
    result = provider.process("Hello", "en-US", {})
    assert result.status == ProviderStatus.CANCELLED


def test_mock_conversation_provider_shutdown():
    """Test mock conversation provider shutdown."""
    provider = MockConversationProvider()
    config = ConversationConfig()
    provider.initialize(config)
    provider.shutdown()
    assert not provider.is_initialized


# ============================================================================
# Factory Function Tests
# ============================================================================

def test_create_all_mock_providers():
    """Test creating all mock providers at once."""
    providers = create_all_mock_providers()
    assert "audio" in providers
    assert "stt" in providers
    assert "tts" in providers
    assert "conversation" in providers
    assert isinstance(providers["audio"], MockAudioInputProvider)
    assert isinstance(providers["stt"], MockSpeechRecognitionProvider)
    assert isinstance(providers["tts"], MockSpeechSynthesisProvider)
    assert isinstance(providers["conversation"], MockConversationProvider)


def test_mock_provider_identifiable():
    """Test that mock providers are clearly identifiable."""
    providers = create_all_mock_providers()
    for name, provider in providers.items():
        assert "mock" in provider.provider_id.lower()
        # Test that results contain mock metadata
        if name == "audio":
            config = AudioInputConfig()
            provider.initialize(config)
            provider.start_capture()
            result = provider.stop_capture()
            assert result.metadata.get("mock") is True
        elif name == "stt":
            config = SpeechRecognitionConfig()
            provider.initialize(config)
            result = provider.recognize(b"test")
            assert result.metadata.get("mock") is True
        elif name == "tts":
            config = SpeechSynthesisConfig()
            provider.initialize(config)
            result = provider.synthesize("test")
            assert result.metadata.get("mock") is True
        elif name == "conversation":
            config = ConversationConfig()
            provider.initialize(config)
            result = provider.process("test")
            assert result.metadata.get("mock") is True
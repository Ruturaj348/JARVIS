"""Integration tests for JARVIS Stage 2.2 Vosk STT and Piper TTS Providers."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

import unittest
from unittest.mock import patch, MagicMock

from jarvis_core.voice.providers import (
    SpeechRecognitionProvider,
    SpeechSynthesisProvider,
    SpeechRecognitionConfig,
    SpeechSynthesisConfig,
    TranscriptionResult,
    SynthesisResult,
    SpeechSegment,
    ProviderStatus,
    ProviderNotInitializedError,
    ProviderBusyError,
    VoskSTTProvider,
    VOSK_AVAILABLE,
    PiperTTSProvider,
    PIPER_AVAILABLE,
)


@unittest.skipIf(not VOSK_AVAILABLE, "vosk not available")
class TestVoskSTTProvider(unittest.TestCase):
    """Test Vosk STT provider."""
    
    def setUp(self):
        """Set up test fixtures."""
        # Use a mock model path - the provider will fail to load but we can test the interface
        self.provider = VoskSTTProvider(model_path="/nonexistent/model")
    
    def test_provider_id(self):
        """Test provider ID."""
        self.assertEqual(self.provider.provider_id, "vosk_stt")
    
    def test_initial_state(self):
        """Test initial state."""
        self.assertFalse(self.provider.is_initialized)
        self.assertFalse(self.provider.is_processing)
    
    def test_initialize_no_model(self):
        """Test initialization fails without model."""
        config = SpeechRecognitionConfig()
        with self.assertRaises(Exception) as cm:
            self.provider.initialize(config)
        self.assertIn("Vosk initialization failed", str(cm.exception))
    
    def test_recognize_not_initialized(self):
        """Test recognize without initialization."""
        with self.assertRaises(ProviderNotInitializedError):
            self.provider.recognize(b"audio data")
    
    def test_cancel(self):
        """Test cancel method."""
        self.provider.cancel()
        # Should not raise


@unittest.skipIf(not PIPER_AVAILABLE, "piper-tts not available")
class TestPiperTTSProvider(unittest.TestCase):
    """Test Piper TTS provider."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.provider = PiperTTSProvider(model_path="/nonexistent/model")
    
    def test_provider_id(self):
        """Test provider ID."""
        self.assertEqual(self.provider.provider_id, "piper_tts")
    
    def test_initial_state(self):
        """Test initial state."""
        self.assertFalse(self.provider.is_initialized)
        self.assertFalse(self.provider.is_speaking)
    
    def test_initialize_no_model(self):
        """Test initialization fails without model."""
        config = SpeechSynthesisConfig()
        with self.assertRaises(Exception) as cm:
            self.provider.initialize(config)
        self.assertIn("Piper initialization failed", str(cm.exception))
    
    def test_synthesize_not_initialized(self):
        """Test synthesize without initialization."""
        with self.assertRaises(ProviderNotInitializedError):
            self.provider.synthesize("Hello world")
    
    def test_cancel(self):
        """Test cancel method."""
        self.provider.cancel()
        # Should not raise
    
    def test_get_available_voices(self):
        """Test getting available voices."""
        voices = self.provider.get_available_voices()
        self.assertIsInstance(voices, list)
        self.assertGreater(len(voices), 0)
        for voice in voices:
            self.assertIn("id", voice)
            self.assertIn("name", voice)
            self.assertIn("language", voice)


@unittest.skipIf(not (VOSK_AVAILABLE and PIPER_AVAILABLE), "vosk or piper-tts not available")
class TestSTTTTSIntegration(unittest.TestCase):
    """Integration tests for STT and TTS providers with controller."""
    
    def test_controller_with_real_providers(self):
        """Test controller can use real STT/TTS providers."""
        from jarvis_core.voice import VoiceSessionController
        from jarvis_core.events import EventBus
        from jarvis_core.voice.providers import VoskSTTProvider, PiperTTSProvider, WASAPIAudioInputProvider
        
        bus = EventBus()
        
        # Create real providers (will fail to initialize without models, but we can test the interface)
        try:
            audio_provider = WASAPIAudioInputProvider()
        except Exception:
            audio_provider = None
        
        try:
            stt_provider = VoskSTTProvider()
        except Exception:
            stt_provider = None
        
        try:
            tts_provider = PiperTTSProvider()
        except Exception:
            tts_provider = None
        
        controller = VoiceSessionController(
            bus=bus,
            audio_provider=audio_provider,
            stt_provider=stt_provider,
            tts_provider=tts_provider,
            use_mock_providers=False,
        )
        
        # The providers should be available if they were created successfully
        if audio_provider:
            audio = controller.audio_provider
            self.assertEqual(audio.provider_id, "wasapi_audio_input")
        
        if stt_provider:
            stt = controller.stt_provider
            self.assertEqual(stt.provider_id, "vosk_stt")
        
        if tts_provider:
            tts = controller.tts_provider
            self.assertEqual(tts.provider_id, "piper_tts")


if __name__ == '__main__':
    unittest.main()
"""Integration tests for JARVIS Stage 0.2.1 WASAPI Audio Provider."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

import unittest
from unittest.mock import patch, MagicMock, call

from jarvis_core.voice.providers import (
    AudioInputProvider,
    AudioInputConfig,
    AudioCaptureResult,
    ProviderStatus,
    ProviderNotInitializedError,
    ProviderBusyError,
    WASAPIAudioInputProvider,
    WASAPI_AVAILABLE,
)


@unittest.skipIf(not WASAPI_AVAILABLE, "sounddevice not available")
class TestWASAPIAudioProvider(unittest.TestCase):
    """Test WASAPI audio input provider (sounddevice-based)."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.provider = WASAPIAudioInputProvider(device_id="default")
    
    def test_provider_id(self):
        """Test provider ID."""
        self.assertEqual(self.provider.provider_id, "wasapi_audio_input")
    
    def test_initial_state(self):
        """Test initial state."""
        self.assertFalse(self.provider.is_initialized)
        self.assertFalse(self.provider.is_capturing)
    
    @patch('jarvis_core.voice.providers._sounddevice.query_devices')
    @patch('jarvis_core.voice.providers._sounddevice.query_hostapis')
    def test_get_available_devices(self, mock_query_hostapis, mock_query_devices):
        """Test device enumeration."""
        # Mock the sounddevice responses
        mock_query_hostapis.return_value = [
            {"name": "MME", "default_input_device": -1},
            {"name": "Windows WASAPI", "default_input_device": 0},
        ]
        mock_query_devices.return_value = [
            {
                "name": "Microphone 1",
                "hostapi": 1,
                "max_input_channels": 2,
                "default_samplerate": 48000.0,
            },
            {
                "name": "Microphone 2",
                "hostapi": 1,
                "max_input_channels": 1,
                "default_samplerate": 44100.0,
            },
            {
                "name": "Speakers",
                "hostapi": 1,
                "max_input_channels": 0,
                "default_samplerate": 48000.0,
            },
        ]
        
        devices = self.provider.get_available_devices()
        self.assertIsInstance(devices, list)
        self.assertEqual(len(devices), 2)
        for device in devices:
            self.assertIn("id", device)
            self.assertIn("name", device)
            self.assertIn("is_default", device)
    
    @patch('jarvis_core.voice.providers._sounddevice.RawInputStream')
    @patch('jarvis_core.voice.providers._sounddevice.query_hostapis')
    @patch('jarvis_core.voice.providers._sounddevice.query_devices')
    def test_initialize_success(self, mock_query_devices, mock_query_hostapis, mock_raw_input_stream):
        """Test successful initialization."""
        # Mock the sounddevice responses
        mock_query_hostapis.return_value = [
            {"name": "MME", "default_input_device": -1},
            {"name": "Windows WASAPI", "default_input_device": 0},
        ]
        mock_query_devices.return_value = [
            {
                "name": "Microphone 1",
                "hostapi": 1,
                "max_input_channels": 2,
                "default_samplerate": 48000.0,
            },
        ]
        
        # Mock the RawInputStream to avoid actual audio device access
        mock_stream = MagicMock()
        mock_stream.__enter__ = MagicMock(return_value=MagicMock())
        mock_stream.__exit__ = MagicMock(return_value=False)
        mock_stream.close = MagicMock()
        mock_raw_input_stream.return_value = mock_stream
        
        config = AudioInputConfig(sample_rate=16000, channels=1)
        self.provider.initialize(config)
        
        self.assertTrue(self.provider.is_initialized)
    
    @patch('jarvis_core.voice.providers._sounddevice.query_devices')
    @patch('jarvis_core.voice.providers._sounddevice.query_hostapis')
    def test_initialize_failure_no_wasapi_host(self, mock_query_hostapis, mock_query_devices):
        """Test initialization failure when no WASAPI host is available."""
        mock_query_hostapis.return_value = [
            {"name": "MME", "default_input_device": -1},
        ]
        mock_query_devices.return_value = []
        
        config = AudioInputConfig()
        with self.assertRaises(Exception) as cm:
            self.provider.initialize(config)
        
        # The error message from sounddevice when no WASAPI host is available
        self.assertIn("WASAPI host API is not available", str(cm.exception))
        self.assertFalse(self.provider.is_initialized)
    
    def test_start_capture_not_initialized(self):
        """Test starting capture without initialization."""
        with self.assertRaises(ProviderNotInitializedError):
            self.provider.start_capture()
    
    @patch('jarvis_core.voice.providers._sounddevice.RawInputStream')
    @patch('jarvis_core.voice.providers._sounddevice.query_hostapis')
    @patch('jarvis_core.voice.providers._sounddevice.query_devices')
    def test_start_capture_already_capturing(self, mock_query_devices, mock_query_hostapis, mock_raw_input_stream):
        """Test starting capture when already capturing."""
        mock_query_hostapis.return_value = [
            {"name": "MME", "default_input_device": -1},
            {"name": "Windows WASAPI", "default_input_device": 0},
        ]
        mock_query_devices.return_value = [
            {
                "name": "Microphone 1",
                "hostapi": 1,
                "max_input_channels": 2,
                "default_samplerate": 48000.0,
            },
        ]
        
        # Mock the RawInputStream to avoid actual audio device access
        mock_stream = MagicMock()
        mock_stream.__enter__ = MagicMock(return_value=MagicMock())
        mock_stream.__exit__ = MagicMock(return_value=False)
        mock_stream.close = MagicMock()
        mock_stream.start = MagicMock()
        mock_stream.read = MagicMock(return_value=(b"\x00\x00" * 512, False))
        mock_raw_input_stream.return_value = mock_stream
        
        config = AudioInputConfig(sample_rate=16000, channels=1)
        self.provider.initialize(config)
        self.provider.start_capture()
        
        # Try to start again
        with self.assertRaises(ProviderBusyError):
            self.provider.start_capture()
        
        self.provider.cancel_capture()


@unittest.skipIf(not os.environ.get('JARVIS_HAS_AUDIO'), "JARVIS_HAS_AUDIO env var not set")
class TestWASAPIProviderIntegration(unittest.TestCase):
    """Integration tests for WASAPI provider with controller."""
    
    def test_controller_with_wasapi_provider(self):
        """Test controller can use WASAPI provider."""
        from jarvis_core.voice import VoiceSessionController
        from jarvis_core.events import EventBus
        from jarvis_core.voice.providers import WASAPIAudioInputProvider
        
        bus = EventBus()
        wasapi_provider = WASAPIAudioInputProvider()
        
        controller = VoiceSessionController(
            bus=bus,
            wasapi_audio_provider=wasapi_provider,
            use_mock_providers=False,
        )
        
        # The audio provider should be the WASAPI provider
        audio_provider = controller.audio_provider
        self.assertEqual(audio_provider.provider_id, "wasapi_audio_input")
        
        # Test device enumeration
        devices = controller.get_available_audio_devices()
        self.assertIsInstance(devices, list)


if __name__ == '__main__':
    unittest.main()
import sys
sys.path.insert(0, 'src')

def main():
    from unittest.mock import patch, MagicMock
    from jarvis_core.voice.providers import (
        WASAPIAudioInputProvider, AudioInputConfig, 
        ProviderError, ProviderNotInitializedError, ProviderBusyError
    )
    import threading

    def debug_start_capture(self):
        print('DEBUG: start_capture called')
        try:
            if not self._initialized:
                print('DEBUG: Not initialized, raising ProviderNotInitializedError')
                raise ProviderNotInitializedError('WASAPI audio input: not initialized')
            print('DEBUG: Initialized check passed')
            
            if self._capturing:
                print('DEBUG: Already capturing, raising ProviderBusyError')
                raise ProviderBusyError('WASAPI audio input: already capturing')
            print('DEBUG: Not already capturing')
            
            self._stop_event.clear()
            self._capture_error = None
            self._overflow_count = 0
            with self._lock:
                self._capture_buffer.clear()
            print('DEBUG: Cleared buffer')
            
            try:
                print('DEBUG: Calling _make_stream...')
                self._stream = self._make_stream()
                print('DEBUG: _make_stream returned')
                self._stream.start()
                print('DEBUG: stream.start() called')
                self._capturing = True
                print('DEBUG: _capturing set to True')
                
                self._capture_thread = threading.Thread(
                    target=self._capture_loop, name='jarvis-wasapi-capture', daemon=True
                )
                self._capture_thread.start()
                print('DEBUG: Capture thread started')
            except Exception as exc:
                print('DEBUG: Exception in start_capture:', type(exc).__name__, exc)
                self._cleanup_stream()
                self._capturing = False
                raise

    from jarvis_core.voice.providers import (
        WASAPIAudioInputProvider, AudioInputConfig, 
        ProviderError, ProviderNotInitializedError, ProviderBusyError
    )
    import threading

    WASAPIAudioInputProvider.start_capture = debug_start_capture

    with patch('jarvis_core.voice.providers._sounddevice.RawInputStream') as mock_raw_input_stream:
        mock_stream = MagicMock()
        mock_stream.__enter__ = MagicMock(return_value=MagicMock())
        mock_stream.__exit__ = MagicMock(return_value=False)
        mock_stream.close = MagicMock()
        mock_stream.start = MagicMock()
        mock_raw_input_stream.return_value = mock_stream
        
        from jarvis_core.voice.providers import WASAPIAudioInputProvider, AudioInputConfig
        
        provider = WASAPIAudioInputProvider(device_id='default')
        config = AudioInputConfig(sample_rate=16000, channels=1)
        
        try:
            provider.initialize(config)
            print('Initialized:', provider.is_initialized)
            print('Calling start_capture...')
            provider.start_capture()
            print('After start_capture:')
            print('  _capturing:', provider._capturing)
        except Exception as e:
            print('Error:', e)
            import traceback
            traceback.print_exc()
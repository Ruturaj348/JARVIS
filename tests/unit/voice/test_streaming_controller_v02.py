"""Stage 0.2 regression: streaming audio must reach Vosk before Stop is pressed."""
from __future__ import annotations

import queue
import threading
import time

from jarvis_core.events import EventBus
from jarvis_core.voice.controller import VoiceSessionController
from jarvis_core.voice.providers import (
    AudioCaptureResult,
    ProviderStatus,
    TranscriptionResult,
)


class StreamingAudioStub:
    provider_id = "test_wasapi_audio"
    is_initialized = True

    def __init__(self):
        self._queue = queue.Queue()
        self.is_capturing = False
        self.capture_error = None
        self._device_id = None

    @property
    def has_pending_chunks(self):
        return not self._queue.empty()

    def initialize(self, config):
        self.is_initialized = True

    def get_available_devices(self):
        return [{"id": "0", "name": "Test microphone"}]

    def shutdown(self):
        self.is_initialized = False

    def start_capture(self):
        self.is_capturing = True

    def read_audio_chunk(self, timeout=0.2):
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def stop_capture(self):
        self.is_capturing = False
        return AudioCaptureResult(
            status=ProviderStatus.SUCCESS,
            audio_data=b"\x01\x00" * 1600,
            duration_ms=100,
            sample_rate=16000,
            channels=1,
        )

    def cancel_capture(self):
        self.is_capturing = False
        return AudioCaptureResult(status=ProviderStatus.CANCELLED)


class StreamingSttStub:
    provider_id = "test_vosk_stt"
    is_initialized = True

    def initialize(self, config):
        self.is_initialized = True

    def start_stream(self):
        return None

    def accept_stream_chunk(self, chunk):
        assert chunk == b"recognized-audio-chunk"
        return TranscriptionResult(
            status=ProviderStatus.SUCCESS,
            text="Hey Jarvis",
            language="en-US",
            confidence=1.0,
            is_final=True,
        )

    def finish_stream(self):
        return None

    def cancel(self):
        return None


def test_streaming_transcript_is_published_before_stop():
    bus = EventBus()
    audio = StreamingAudioStub()
    stt = StreamingSttStub()
    seen = []
    received = threading.Event()

    def on_transcript(event):
        seen.append(event.payload)
        received.set()

    bus.subscribe("voice:transcript", on_transcript)
    controller = VoiceSessionController(
        bus=bus,
        audio_provider=audio,
        stt_provider=stt,
        use_mock_providers=False,
    )
    session = controller.create_session()
    controller.start_session_capture(session.session_id)
    audio._queue.put(b"recognized-audio-chunk")

    assert received.wait(2.0), "Streaming Vosk transcript was not published while listening"
    assert seen[0]["text"] == "Hey Jarvis"
    assert seen[0]["is_final"] is True

    completed = controller.stop_session_capture(session.session_id)
    assert completed.session_id == session.session_id
    assert completed.transcription.text == "Hey Jarvis"
    assert not controller.has_active_session()

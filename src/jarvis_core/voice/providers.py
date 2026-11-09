"""Provider interfaces for JARVIS Voice subsystem.

Defines abstract base classes for:
- AudioInputProvider: Microphone/audio capture
- SpeechRecognitionProvider: Speech-to-text
- SpeechSynthesisProvider: Text-to-speech
- ConversationProvider: AI reasoning / conversation management
"""

from __future__ import annotations

import asyncio
import os
import sys
import queue
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, AsyncIterator, Dict, List, Optional
import uuid


# ============================================================================
# Result Types
# ============================================================================

class ProviderStatus(Enum):
    """Status of a provider operation."""
    SUCCESS = "success"
    FAILURE = "failure"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"


@dataclass
class AudioCaptureResult:
    """Result of an audio capture operation."""
    status: ProviderStatus
    audio_data: Optional[bytes] = None
    duration_ms: int = 0
    sample_rate: int = 16000
    channels: int = 1
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TranscriptionResult:
    """Result of speech recognition."""
    status: ProviderStatus
    text: str = ""
    language: Optional[str] = None
    confidence: float = 0.0
    is_final: bool = True
    alternatives: List[str] = field(default_factory=list)
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SpeechSegment:
    """A segment of synthesized speech."""
    audio_data: bytes
    sample_rate: int = 22050
    channels: int = 1
    is_final: bool = True


@dataclass
class SynthesisResult:
    """Result of speech synthesis."""
    status: ProviderStatus
    segments: List[SpeechSegment] = field(default_factory=list)
    voice_id: Optional[str] = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ConversationResponse:
    """Response from the conversation provider."""
    status: ProviderStatus
    text: str = ""
    language: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None


# ============================================================================
# Configuration Types
# ============================================================================

@dataclass
class AudioInputConfig:
    """Configuration for audio input."""
    device_id: Optional[str] = None
    sample_rate: int = 16000
    channels: int = 1
    chunk_size: int = 1024
    format: str = "int16"
    silence_threshold: float = 0.01
    silence_duration_ms: int = 1500
    max_duration_ms: int = 30000
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SpeechRecognitionConfig:
    """Configuration for speech recognition."""
    language: str = "en-US"
    alternative_languages: List[str] = field(default_factory=list)
    model: Optional[str] = None
    enable_punctuation: bool = True
    enable_profanity_filter: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SpeechSynthesisConfig:
    """Configuration for speech synthesis."""
    voice_id: Optional[str] = None
    language: str = "en-US"
    speed: float = 1.0
    pitch: float = 1.0
    volume: float = 1.0
    sample_rate: int = 22050
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ConversationConfig:
    """Configuration for conversation provider."""
    model: Optional[str] = None
    temperature: float = 0.7
    max_tokens: int = 2048
    system_prompt: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


# ============================================================================
# Provider Interfaces
# ============================================================================

class AudioInputProvider(ABC):
    """Interface for audio input capture."""
    
    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Unique identifier for this provider implementation."""
        pass
    
    @property
    @abstractmethod
    def is_initialized(self) -> bool:
        """Whether the provider has been initialized."""
        pass
    
    @property
    @abstractmethod
    def is_capturing(self) -> bool:
        """Whether audio capture is currently active."""
        pass
    
    @abstractmethod
    def initialize(self, config: AudioInputConfig) -> None:
        """Initialize the audio input provider.
        
        Args:
            config: Audio input configuration
            
        Raises:
            ProviderInitializationError: If initialization fails
        """
        pass
    
    @abstractmethod
    def start_capture(self) -> None:
        """Start capturing audio.
        
        Raises:
            ProviderNotInitializedError: If not initialized
            ProviderBusyError: If already capturing
        """
        pass
    
    @abstractmethod
    def stop_capture(self) -> AudioCaptureResult:
        """Stop capturing and return the captured audio.
        
        Returns:
            AudioCaptureResult with captured data or error info
        """
        pass
    
    @abstractmethod
    def cancel_capture(self) -> AudioCaptureResult:
        """Cancel an in-progress capture.
        
        Returns:
            AudioCaptureResult with status=CANCELLED
        """
        pass
    
    @abstractmethod
    def get_available_devices(self) -> List[Dict[str, Any]]:
        """Get list of available input devices.
        
        Returns:
            List of device info dicts with at least 'id' and 'name' keys
        """
        pass
    
    @abstractmethod
    def shutdown(self) -> None:
        """Release all resources."""
        pass


class SpeechRecognitionProvider(ABC):
    """Interface for speech recognition (STT)."""
    
    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Unique identifier for this provider implementation."""
        pass
    
    @property
    @abstractmethod
    def is_initialized(self) -> bool:
        """Whether the provider has been initialized."""
        pass
    
    @property
    @abstractmethod
    def is_processing(self) -> bool:
        """Whether recognition is currently active."""
        pass
    
    @abstractmethod
    def initialize(self, config: SpeechRecognitionConfig) -> None:
        """Initialize the speech recognition provider.
        
        Args:
            config: Speech recognition configuration
            
        Raises:
            ProviderInitializationError: If initialization fails
        """
        pass
    
    @abstractmethod
    def recognize(self, audio_data: bytes, config: Optional[SpeechRecognitionConfig] = None) -> TranscriptionResult:
        """Perform speech recognition on audio data.
        
        Args:
            audio_data: Raw audio bytes
            config: Optional override configuration
            
        Returns:
            TranscriptionResult with transcription or error info
        """
        pass
    
    @abstractmethod
    def recognize_streaming(self, audio_stream: AsyncIterator[bytes]) -> AsyncIterator[TranscriptionResult]:
        """Perform streaming speech recognition.
        
        Args:
            audio_stream: Async iterator of audio chunks
            
        Yields:
            TranscriptionResult for each chunk (interim) and final result
        """
        pass
    
    @abstractmethod
    def cancel(self) -> None:
        """Cancel any in-progress recognition."""
        pass
    
    @abstractmethod
    def shutdown(self) -> None:
        """Release all resources."""
        pass


class SpeechSynthesisProvider(ABC):
    """Interface for speech synthesis (TTS)."""
    
    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Unique identifier for this provider implementation."""
        pass
    
    @property
    @abstractmethod
    def is_initialized(self) -> bool:
        """Whether the provider has been initialized."""
        pass
    
    @property
    @abstractmethod
    def is_speaking(self) -> bool:
        """Whether synthesis is currently active."""
        pass
    
    @abstractmethod
    def initialize(self, config: SpeechSynthesisConfig) -> None:
        """Initialize the speech synthesis provider.
        
        Args:
            config: Speech synthesis configuration
            
        Raises:
            ProviderInitializationError: If initialization fails
        """
        pass
    
    @abstractmethod
    def synthesize(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> SynthesisResult:
        """Synthesize speech from text.
        
        Args:
            text: Text to synthesize
            config: Optional override configuration
            
        Returns:
            SynthesisResult with audio segments or error info
        """
        pass
    
    @abstractmethod
    def synthesize_streaming(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> AsyncIterator[SpeechSegment]:
        """Synthesize speech with streaming output.
        
        Args:
            text: Text to synthesize
            config: Optional override configuration
            
        Yields:
            SpeechSegment chunks as they are generated
        """
        pass
    
    @abstractmethod
    def cancel(self) -> None:
        """Cancel any in-progress synthesis."""
        pass
    
    @abstractmethod
    def get_available_voices(self) -> List[Dict[str, Any]]:
        """Get list of available voices.
        
        Returns:
            List of voice info dicts with at least 'id', 'name', 'language' keys
        """
        pass
    
    @abstractmethod
    def shutdown(self) -> None:
        """Release all resources."""
        pass


class ConversationProvider(ABC):
    """Interface for conversation/AI reasoning provider."""
    
    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Unique identifier for this provider implementation."""
        pass
    
    @property
    @abstractmethod
    def is_initialized(self) -> bool:
        """Whether the provider has been initialized."""
        pass
    
    @abstractmethod
    def initialize(self, config: ConversationConfig) -> None:
        """Initialize the conversation provider.
        
        Args:
            config: Conversation configuration
            
        Raises:
            ProviderInitializationError: If initialization fails
        """
        pass
    
    @abstractmethod
    def process(self, text: str, language: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> ConversationResponse:
        """Process user input and generate a response.
        
        Args:
            text: Recognized user text
            language: Language of the input
            context: Optional session context
            
        Returns:
            ConversationResponse with generated response or error info
        """
        pass
    
    @abstractmethod
    def process_streaming(self, text: str, language: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> AsyncIterator[str]:
        """Process user input with streaming response.
        
        Args:
            text: Recognized user text
            language: Language of the input
            context: Optional session context
            
        Yields:
            Response text chunks as they are generated
        """
        pass
    
    @abstractmethod
    def cancel(self) -> None:
        """Cancel any in-progress processing."""
        pass
    
    @abstractmethod
    def shutdown(self) -> None:
        """Release all resources."""
        pass


# ============================================================================
# Provider Exceptions
# ============================================================================

class ProviderError(Exception):
    """Base exception for provider errors."""
    pass


class ProviderInitializationError(ProviderError):
    """Raised when provider initialization fails."""
    pass


class ProviderNotInitializedError(ProviderError):
    """Raised when operation requires initialization but provider is not initialized."""
    pass


class ProviderBusyError(ProviderError):
    """Raised when provider is already busy with an operation."""
    pass


class ProviderTimeoutError(ProviderError):
    """Raised when provider operation times out."""
    pass


class ProviderCancelledError(ProviderError):
    """Raised when provider operation is cancelled."""
    pass


# ============================================================================
# Windows WASAPI Audio Input Provider
# ============================================================================

# `sounddevice` bundles a maintained PortAudio build. On Windows we explicitly
# select the Windows WASAPI host API, avoiding fragile late-bound COM calls.
try:
    import sounddevice as _sounddevice
except Exception:  # pragma: no cover - depends on platform installation
    _sounddevice = None

WASAPI_AVAILABLE = bool(_sounddevice is not None and sys.platform == "win32")


class WASAPIAudioInputProvider(AudioInputProvider):
    """WASAPI input through PortAudio's Windows WASAPI host API.

    Input is normalized to mono signed 16-bit PCM at 16 kHz for Vosk. Captured
    chunks are available to a streaming recognizer while a bounded rolling
    recording buffer remains available for diagnostics and stop results.
    """

    PROVIDER_ID = "wasapi_audio_input"
    TARGET_RATE = 16000
    MAX_BUFFER_SECONDS = 120

    def __init__(self, device_id: Optional[str] = None) -> None:
        if not WASAPI_AVAILABLE:
            raise ProviderInitializationError(
                "Windows WASAPI input requires Windows and sounddevice. "
                "Install dependencies with: pip install sounddevice"
            )
        self._device_id = device_id
        self._initialized = False
        self._capturing = False
        self._audio_config: Optional[AudioInputConfig] = None
        self._device_index: Optional[int] = None
        self._device_name = "Unknown device"
        self._input_rate = self.TARGET_RATE
        self._input_channels = 1
        self._stream = None
        self._capture_thread: Optional[threading.Thread] = None
        self._capture_buffer = bytearray()
        self._chunk_queue: queue.Queue[Optional[bytes]] = queue.Queue(maxsize=64)
        self._stop_event = threading.Event()
        self._lock = threading.RLock()
        self._capture_error: Optional[str] = None
        self._overflow_count = 0

    @property
    def provider_id(self) -> str:
        return self.PROVIDER_ID

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def is_capturing(self) -> bool:
        return self._capturing

    @property
    def capture_error(self) -> Optional[str]:
        return self._capture_error

    def _wasapi_host_index(self) -> int:
        hostapis = _sounddevice.query_hostapis()
        for index, api in enumerate(hostapis):
            if "wasapi" in str(api.get("name", "")).lower():
                return index
        raise ProviderInitializationError(
            "Windows WASAPI host API is not available in the installed PortAudio build. "
            "Reinstall the official sounddevice Windows wheel."
        )

    def get_available_devices(self) -> List[Dict[str, Any]]:
        if not WASAPI_AVAILABLE:
            return []
        host_index = self._wasapi_host_index()
        devices = _sounddevice.query_devices()
        hostapis = _sounddevice.query_hostapis()
        default_index = hostapis[host_index].get("default_input_device", -1)
        result: List[Dict[str, Any]] = []
        for index, device in enumerate(devices):
            if int(device.get("hostapi", -1)) != host_index:
                continue
            if int(device.get("max_input_channels", 0)) < 1:
                continue
            result.append({
                "id": str(index),
                "name": str(device.get("name") or f"Microphone {index}"),
                "is_default": index == default_index,
                "host_api": "Windows WASAPI",
                "default_sample_rate": float(device.get("default_samplerate", 48000)),
                "max_input_channels": int(device.get("max_input_channels", 1)),
            })
        return result

    def _resolve_device(self) -> tuple[int, dict]:
        host_index = self._wasapi_host_index()
        devices = _sounddevice.query_devices()
        hostapis = _sounddevice.query_hostapis()
        if self._device_id and self._device_id != "default":
            try:
                index = int(self._device_id)
            except (TypeError, ValueError) as exc:
                raise ProviderInitializationError(f"Invalid WASAPI device ID: {self._device_id}") from exc
            if index < 0 or index >= len(devices):
                raise ProviderInitializationError(f"WASAPI device index is out of range: {index}")
            device = devices[index]
            if int(device.get("hostapi", -1)) != host_index or int(device.get("max_input_channels", 0)) < 1:
                raise ProviderInitializationError("Selected device is not an active WASAPI input endpoint")
            return index, dict(device)

        default_index = int(hostapis[host_index].get("default_input_device", -1))
        if default_index >= 0 and default_index < len(devices):
            candidate = devices[default_index]
            if int(candidate.get("hostapi", -1)) == host_index and int(candidate.get("max_input_channels", 0)) > 0:
                return default_index, dict(candidate)
        for index, device in enumerate(devices):
            if int(device.get("hostapi", -1)) == host_index and int(device.get("max_input_channels", 0)) > 0:
                return index, dict(device)
        raise ProviderInitializationError("No active Windows WASAPI microphone input endpoint was found")

    def initialize(self, config: AudioInputConfig) -> None:
        if self._initialized:
            return
        try:
            self._audio_config = config
            self._device_index, info = self._resolve_device()
            self._device_name = str(info.get("name") or "Unknown device")
            self._input_rate = int(config.sample_rate or info.get("default_samplerate") or 48000)
            self._input_channels = max(1, min(2, int(info.get("max_input_channels", 1))))
            # Verify the chosen device/format can really be opened before
            # advertising the provider as initialized.
            stream = self._make_stream()
            stream.close()
            self._initialized = True
        except Exception as exc:
            self._cleanup_stream()
            if isinstance(exc, ProviderInitializationError):
                raise
            raise ProviderInitializationError(f"WASAPI initialization failed: {exc}") from exc

    def _make_stream(self):
        if self._device_index is None:
            raise ProviderNotInitializedError("WASAPI input device has not been resolved")
        blocksize = max(256, int(self._audio_config.chunk_size if self._audio_config else 1024))
        try:
            return _sounddevice.RawInputStream(
                device=self._device_index,
                samplerate=self._input_rate,
                channels=self._input_channels,
                dtype="int16",
                blocksize=blocksize,
                latency="low",
            )
        except Exception as first_error:
            # Some shared-mode endpoints reject 16 kHz. Retry at the endpoint's
            # native rate and resample the PCM before it reaches Vosk.
            info = _sounddevice.query_devices(self._device_index)
            native_rate = int(float(info.get("default_samplerate", 48000)))
            if native_rate == self._input_rate:
                raise ProviderInitializationError(f"Could not open WASAPI microphone: {first_error}") from first_error
            self._input_rate = native_rate
            try:
                return _sounddevice.RawInputStream(
                    device=self._device_index,
                    samplerate=self._input_rate,
                    channels=self._input_channels,
                    dtype="int16",
                    blocksize=blocksize,
                    latency="low",
                )
            except Exception as second_error:
                raise ProviderInitializationError(
                    f"Could not open WASAPI microphone at requested or native sample rate: {second_error}"
                ) from second_error

    @staticmethod
    def _to_mono_16k(raw: bytes, channels: int, input_rate: int) -> bytes:
        from array import array
        if not raw:
            return b""
        samples = array("h")
        samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
        if sys.byteorder != "little":
            samples.byteswap()
        if channels > 1:
            mono = array("h")
            frames = len(samples) // channels
            for frame in range(frames):
                base = frame * channels
                mono.append(int(sum(samples[base:base + channels]) / channels))
        else:
            mono = samples
        if input_rate == WASAPIAudioInputProvider.TARGET_RATE or not mono:
            return mono.tobytes()
        filtered = WASAPIAudioInputProvider._resample_antialias(mono, input_rate)
        if filtered is not None:
            return filtered
        # Fallback (numpy missing): linear interpolation. Aliases high
        # frequencies when decimating 48 kHz, but keeps audio flowing.
        target_count = max(1, int(round(len(mono) * WASAPIAudioInputProvider.TARGET_RATE / input_rate)))
        converted = array("h")
        ratio = input_rate / WASAPIAudioInputProvider.TARGET_RATE
        last = len(mono) - 1
        for out_index in range(target_count):
            source_pos = min(last, out_index * ratio)
            left = int(source_pos)
            right = min(last, left + 1)
            fraction = source_pos - left
            value = int(mono[left] * (1.0 - fraction) + mono[right] * fraction)
            converted.append(max(-32768, min(32767, value)))
        return converted.tobytes()

    @staticmethod
    def _resample_antialias(mono, input_rate: int) -> Optional[bytes]:
        """Low-pass then resample to 16 kHz.

        WASAPI shared-mode endpoints often force 48 kHz. Decimating that to
        16 kHz without a low-pass filter folds sibilants into the speech band
        (Vosk hears "shh"/"the" instead of words), so filter first.
        """
        try:
            import numpy as np
        except Exception:
            return None
        target = WASAPIAudioInputProvider.TARGET_RATE
        data = np.frombuffer(mono.tobytes(), dtype="<i2").astype(np.float32)
        if data.size == 0:
            return b""
        cutoff = 0.45 * min(input_rate, target) / input_rate
        taps = 63
        t = np.arange(taps) - (taps - 1) / 2.0
        kernel = np.sinc(2.0 * cutoff * t) * np.hamming(taps)
        total = float(kernel.sum())
        if total:
            kernel /= total
        filtered = np.convolve(data, kernel, mode="same")
        out_len = max(1, int(round(data.size * target / input_rate)))
        x_old = np.arange(data.size) / float(input_rate)
        x_new = np.arange(out_len) / float(target)
        resampled = np.interp(x_new, x_old, filtered)
        # Quiet far-field mics (laptop arrays) leave speech near the noise
        # floor, so lift low-level chunks towards a usable volume.
        rms = float(np.sqrt(np.mean(resampled ** 2))) if resampled.size else 0.0
        peak = float(np.max(np.abs(resampled))) if resampled.size else 0.0
        if 80.0 <= rms < 1800.0 and peak > 400.0:
            resampled = resampled * min(6.0, 1800.0 / rms)
        pcm = np.clip(np.rint(resampled), -32768, 32767).astype("<i2")
        return pcm.tobytes()

    def start_capture(self) -> None:
        if not self._initialized:
            raise ProviderNotInitializedError("WASAPI audio input: not initialized")
        if self._capturing:
            raise ProviderBusyError("WASAPI audio input: already capturing")
        self._stop_event.clear()
        self._capture_error = None
        self._overflow_count = 0
        with self._lock:
            self._capture_buffer.clear()
        while True:
            try:
                self._chunk_queue.get_nowait()
            except queue.Empty:
                break
        try:
            self._stream = self._make_stream()
            self._stream.start()
            self._capturing = True
            self._capture_thread = threading.Thread(
                target=self._capture_loop, name="jarvis-wasapi-capture", daemon=True
            )
            self._capture_thread.start()
        except Exception as exc:
            self._cleanup_stream()
            self._capturing = False
            raise ProviderError(f"Could not start WASAPI capture: {exc}") from exc

    def _capture_loop(self) -> None:
        stream = self._stream
        blocksize = max(256, int(self._audio_config.chunk_size if self._audio_config else 1024))
        max_bytes = self.TARGET_RATE * 2 * self.MAX_BUFFER_SECONDS
        try:
            while not self._stop_event.is_set() and stream is not None:
                data, overflowed = stream.read(blocksize)
                if overflowed:
                    self._overflow_count += 1
                pcm = self._to_mono_16k(bytes(data), self._input_channels, self._input_rate)
                if not pcm:
                    continue
                with self._lock:
                    self._capture_buffer.extend(pcm)
                    if len(self._capture_buffer) > max_bytes:
                        del self._capture_buffer[:-max_bytes]
                try:
                    self._chunk_queue.put_nowait(pcm)
                except queue.Full:
                    # Drop the oldest stale packet rather than block the OS
                    # capture loop. Streaming STT always receives recent audio.
                    try:
                        self._chunk_queue.get_nowait()
                    except queue.Empty:
                        pass
                    try:
                        self._chunk_queue.put_nowait(pcm)
                    except queue.Full:
                        pass
        except Exception as exc:
            if not self._stop_event.is_set():
                self._capture_error = str(exc)
        finally:
            self._capturing = False
            try:
                self._chunk_queue.put_nowait(None)
            except queue.Full:
                try:
                    self._chunk_queue.get_nowait()
                    self._chunk_queue.put_nowait(None)
                except queue.Empty:
                    pass

    @property
    def has_pending_chunks(self) -> bool:
        return not self._chunk_queue.empty()

    def read_audio_chunk(self, timeout: float = 0.25) -> Optional[bytes]:
        try:
            return self._chunk_queue.get(timeout=max(0.0, timeout))
        except queue.Empty:
            return None

    def stop_capture(self) -> AudioCaptureResult:
        if not self._capturing and not self._capture_error:
            return AudioCaptureResult(status=ProviderStatus.FAILURE, error="Not capturing")
        self._stop_event.set()
        thread = self._capture_thread
        if thread and thread.is_alive():
            thread.join(timeout=3.0)
        if thread and thread.is_alive():
            self._cleanup_stream()
            thread.join(timeout=1.0)
        else:
            self._cleanup_stream()
        self._capturing = False
        with self._lock:
            audio_data = bytes(self._capture_buffer)
        if self._capture_error:
            return AudioCaptureResult(status=ProviderStatus.FAILURE, error=self._capture_error)
        if not audio_data:
            return AudioCaptureResult(status=ProviderStatus.FAILURE, error="No audio data captured")
        duration_ms = len(audio_data) * 1000 // (self.TARGET_RATE * 2)
        return AudioCaptureResult(
            status=ProviderStatus.SUCCESS,
            audio_data=audio_data,
            duration_ms=duration_ms,
            sample_rate=self.TARGET_RATE,
            channels=1,
            metadata={
                "provider": self.PROVIDER_ID,
                "device": str(self._device_index),
                "device_name": self._device_name,
                "overflow_count": self._overflow_count,
                "input_sample_rate": self._input_rate,
                "input_channels": self._input_channels,
                "format": "pcm_s16le_mono_16000",
            },
        )

    def cancel_capture(self) -> AudioCaptureResult:
        if not self._capturing:
            return AudioCaptureResult(status=ProviderStatus.FAILURE, error="Not capturing")
        self._stop_event.set()
        thread = self._capture_thread
        if thread and thread.is_alive():
            thread.join(timeout=3.0)
        self._cleanup_stream()
        self._capturing = False
        with self._lock:
            self._capture_buffer.clear()
        return AudioCaptureResult(status=ProviderStatus.CANCELLED, metadata={"provider": self.PROVIDER_ID})

    def _cleanup_stream(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                if getattr(stream, "active", False):
                    stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

    def shutdown(self) -> None:
        if self._capturing:
            self.cancel_capture()
        self._cleanup_stream()
        self._initialized = False
        self._device_index = None


# Windows output helper used for audible Piper responses. It uses the same
# WASAPI host API and writes Piper's signed 16-bit PCM without a browser layer.
def _resample_pcm_bytes(raw: bytes, in_rate: int, out_rate: int) -> bytes:
    """Resample mono 16-bit PCM, low-passing first when decimating."""
    if not raw or in_rate == out_rate or in_rate <= 0 or out_rate <= 0:
        return raw
    try:
        import numpy as np
    except Exception:
        return raw
    data = np.frombuffer(raw[: len(raw) - (len(raw) % 2)], dtype="<i2").astype(np.float32)
    if data.size == 0:
        return b""
    if out_rate < in_rate:
        cutoff = 0.45 * out_rate / in_rate
        taps = 63
        t = np.arange(taps) - (taps - 1) / 2.0
        kernel = np.sinc(2.0 * cutoff * t) * np.hamming(taps)
        total = float(kernel.sum())
        if total:
            kernel /= total
        data = np.convolve(data, kernel, mode="same")
    out_len = max(1, int(round(data.size * out_rate / in_rate)))
    x_old = np.arange(data.size) / float(in_rate)
    x_new = np.arange(out_len) / float(out_rate)
    out = np.interp(x_new, x_old, data)
    return np.clip(np.rint(out), -32768, 32767).astype("<i2").tobytes()


def _map_channels(raw: bytes, in_channels: int, out_channels: int) -> bytes:
    """Duplicate or mix 16-bit PCM so it matches the output endpoint."""
    in_channels = max(1, int(in_channels))
    out_channels = max(1, int(out_channels))
    if in_channels == out_channels or not raw:
        return raw
    try:
        import numpy as np
    except Exception:
        return raw
    usable = len(raw) - (len(raw) % (2 * in_channels))
    if usable <= 0:
        return raw
    data = np.frombuffer(raw[:usable], dtype="<i2").reshape(-1, in_channels)
    if out_channels == 1:
        data = data.mean(axis=1).astype("<i2").reshape(-1, 1)
    elif in_channels == 1:
        data = np.repeat(data, out_channels, axis=1)
    else:
        data = np.tile(data, (1, (out_channels + in_channels - 1) // in_channels))[:, :out_channels]
    return data.astype("<i2").tobytes()


def play_audio_segment(segment: SpeechSegment) -> None:
    if not WASAPI_AVAILABLE:
        raise ProviderNotAvailableError("Windows WASAPI audio output requires sounddevice on Windows")
    host_index = None
    for index, api in enumerate(_sounddevice.query_hostapis()):
        if "wasapi" in str(api.get("name", "")).lower():
            host_index = index
            break
    if host_index is None:
        raise ProviderNotAvailableError("Windows WASAPI output endpoint is unavailable")
    host = _sounddevice.query_hostapis()[host_index]
    device_index = int(host.get("default_output_device", -1))
    if device_index < 0:
        raise ProviderNotAvailableError("No default WASAPI audio output device is available")
    # WASAPI shared mode only accepts the endpoint's mix format (usually
    # 48 kHz stereo), so convert Piper's 22.05 kHz mono audio instead of
    # asking PortAudio to open a rate the endpoint rejects.
    info = _sounddevice.query_devices(device_index)
    out_rate = int(float(info.get("default_samplerate") or 48000))
    out_channels = max(1, min(2, int(info.get("max_output_channels") or 1)))
    pcm = _resample_pcm_bytes(segment.audio_data, int(segment.sample_rate or out_rate), out_rate)
    pcm = _map_channels(pcm, int(segment.channels or 1), out_channels)
    stream = _sounddevice.RawOutputStream(
        device=device_index,
        samplerate=out_rate,
        channels=out_channels,
        dtype="int16",
        latency="low",
    )
    try:
        stream.start()
        stream.write(pcm)
        stream.stop()
    finally:
        stream.close()


# ============================================================================
# Vosk Speech Recognition Provider (Offline STT)
# ============================================================================

try:
    from vosk import Model, KaldiRecognizer
    VOSK_AVAILABLE = True
except ImportError:
    VOSK_AVAILABLE = False


class VoskSTTProvider(SpeechRecognitionProvider):
    """Offline speech recognition using Vosk.
    
    Requires vosk package and model files.
    Install: pip install vosk
    Download model: https://alphacephei.com/vosk/models
    """
    
    PROVIDER_ID = "vosk_stt"
    
    def __init__(self, model_path: Optional[str] = None) -> None:
        if not VOSK_AVAILABLE:
            raise ProviderInitializationError(
                "Vosk STT provider requires vosk. Install with: pip install vosk"
            )
        self._model_path = model_path
        self._model = None
        self._recognizer = None
        self._initialized = False
        self._processing = False
        self._stt_config: Optional[SpeechRecognitionConfig] = None
        self._cancelled = False
        self._stream_recognizer = None
        self._stream_lock = threading.RLock()
    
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
        """Initialize Vosk speech recognition with given config."""
        if self._initialized:
            return
        
        try:
            # Determine model path
            if self._model_path:
                model_path = self._model_path
            elif config.model:
                model_path = config.model
            else:
                # Default to common model locations
                import os
                default_paths = [
                    os.path.expanduser("~/vosk-model-small-en-in-0.4"),
                    os.path.expanduser("~/vosk-model-small-en-us-0.15"),
                    os.path.expanduser("~/vosk-model-small-en-us-0.15/vosk-model-small-en-us-0.15"),
                    os.path.expanduser("~/vosk-model-en-us-0.22-lgraph"),
                    "/usr/share/vosk/vosk-model-small-en-us-0.15",
                    "vosk-model-small-en-in-0.4",
                    "vosk-model-small-en-us-0.15",
                    "vosk-model-en-us-0.22-lgraph",
                ]
                model_path = None
                for path in default_paths:
                    if os.path.exists(path):
                        model_path = path
                        break
                if not model_path:
                    raise ProviderInitializationError(
                        "Vosk model not found. Please download a model from "
                        "https://alphacephei.com/vosk/models and specify the path "
                        "in config.model or set VOSK_MODEL_PATH environment variable."
                    )
            
            self._model = Model(model_path)
            self._stt_config = config
            self._initialized = True
            
        except Exception as e:
            raise ProviderInitializationError(f"Vosk initialization failed: {e}")
    
    def recognize(self, audio_data: bytes, config: Optional[SpeechRecognitionConfig] = None) -> TranscriptionResult:
        """Recognize a complete PCM recording and always request its final result."""
        if not self._initialized:
            raise ProviderNotInitializedError("Vosk STT: not initialized")
        if self._processing:
            raise ProviderBusyError("Vosk STT: already processing")
        self._processing = True
        self._cancelled = False
        try:
            recognizer = KaldiRecognizer(self._model, self.TARGET_SAMPLE_RATE)
            recognizer.SetWords(True)
            if audio_data:
                recognizer.AcceptWaveform(audio_data)
            if self._cancelled:
                return TranscriptionResult(status=ProviderStatus.CANCELLED, metadata={"mock": False, "provider": self.PROVIDER_ID})
            import json
            result_json = json.loads(recognizer.FinalResult() or "{}")
            return TranscriptionResult(
                status=ProviderStatus.SUCCESS,
                text=str(result_json.get("text", "")).strip(),
                language=self._stt_config.language if self._stt_config else "en-US",
                confidence=1.0 if result_json.get("text") else 0.0,
                is_final=True,
                metadata={"mock": False, "provider": self.PROVIDER_ID},
            )
        except Exception as exc:
            return TranscriptionResult(status=ProviderStatus.FAILURE, error=f"Vosk recognition failed: {exc}", metadata={"mock": False, "provider": self.PROVIDER_ID})
        finally:
            self._processing = False

    TARGET_SAMPLE_RATE = 16000

    def start_stream(self) -> None:
        """Start one persistent Vosk recognizer for a microphone session."""
        if not self._initialized:
            raise ProviderNotInitializedError("Vosk STT: not initialized")
        with self._stream_lock:
            if self._stream_recognizer is not None:
                raise ProviderBusyError("Vosk streaming recognizer is already active")
            self._stream_recognizer = KaldiRecognizer(self._model, self.TARGET_SAMPLE_RATE)
            self._stream_recognizer.SetWords(True)
            self._cancelled = False

    @staticmethod
    def _utterance_confidence(parsed: dict) -> float:
        """Average Vosk word confidence (0..1); 0.0 when unavailable."""
        words = parsed.get("result")
        if not isinstance(words, list) or not words:
            return 0.0
        scores = [float(word.get("conf", 0.0)) for word in words if isinstance(word, dict)]
        if not scores:
            return 0.0
        return max(0.0, min(1.0, sum(scores) / len(scores)))

    def accept_stream_chunk(self, audio_data: bytes) -> Optional[TranscriptionResult]:
        """Feed one real PCM chunk and return a partial or completed utterance."""
        if not audio_data:
            return None
        with self._stream_lock:
            recognizer = self._stream_recognizer
            if recognizer is None:
                raise ProviderNotInitializedError("Vosk streaming recognizer is not active")
            if self._cancelled:
                return TranscriptionResult(status=ProviderStatus.CANCELLED, metadata={"provider": self.PROVIDER_ID, "mock": False})
            accepted = recognizer.AcceptWaveform(audio_data)
            import json
            if accepted:
                parsed = json.loads(recognizer.Result() or "{}")
                text = str(parsed.get("text", "")).strip()
                if not text:
                    return None
                return TranscriptionResult(
                    status=ProviderStatus.SUCCESS, text=text,
                    language=self._stt_config.language if self._stt_config else "en-US",
                    confidence=self._utterance_confidence(parsed), is_final=True,
                    metadata={"provider": self.PROVIDER_ID, "mock": False},
                )
            parsed = json.loads(recognizer.PartialResult() or "{}")
            partial = str(parsed.get("partial", "")).strip()
            if not partial:
                return None
            return TranscriptionResult(
                status=ProviderStatus.SUCCESS, text=partial,
                language=self._stt_config.language if self._stt_config else "en-US",
                confidence=0.0, is_final=False,
                metadata={"provider": self.PROVIDER_ID, "mock": False},
            )

    def finish_stream(self) -> Optional[TranscriptionResult]:
        """Flush Vosk's final buffered utterance and close the streaming recognizer."""
        with self._stream_lock:
            recognizer, self._stream_recognizer = self._stream_recognizer, None
            if recognizer is None or self._cancelled:
                return None
            import json
            parsed = json.loads(recognizer.FinalResult() or "{}")
            text = str(parsed.get("text", "")).strip()
            if not text:
                return None
            return TranscriptionResult(
                status=ProviderStatus.SUCCESS, text=text,
                language=self._stt_config.language if self._stt_config else "en-US",
                confidence=self._utterance_confidence(parsed), is_final=True,
                metadata={"provider": self.PROVIDER_ID, "mock": False},
            )

    async def recognize_streaming(self, audio_stream) -> AsyncIterator[TranscriptionResult]:
        """Perform streaming speech recognition."""
        if not self._initialized:
            raise ProviderNotInitializedError("Vosk STT: not initialized")
        if self._processing:
            raise ProviderBusyError("Vosk STT: already processing")
        
        self._processing = True
        self._cancelled = False
        
        try:
            recognizer = KaldiRecognizer(self._model, 16000)
            recognizer.SetWords(True)
            
            async for chunk in audio_stream:
                if self._cancelled:
                    yield TranscriptionResult(
                        status=ProviderStatus.CANCELLED,
                        metadata={"mock": False, "provider": self.PROVIDER_ID},
                    )
                    return
                
                if recognizer.AcceptWaveform(chunk):
                    result = recognizer.Result()
                    import json
                    result_json = json.loads(result)
                    text = result_json.get("text", "")
                    yield TranscriptionResult(
                        status=ProviderStatus.SUCCESS,
                        text=text,
                        language=self._stt_config.language if self._stt_config else "en-US",
                        confidence=1.0,
                        is_final=True,
                        metadata={"mock": False, "provider": self.PROVIDER_ID},
                    )
                else:
                    result = recognizer.PartialResult()
                    import json
                    result_json = json.loads(result)
                    text = result_json.get("partial", "")
                    yield TranscriptionResult(
                        status=ProviderStatus.SUCCESS,
                        text=text,
                        language=self._stt_config.language if self._stt_config else "en-US",
                        confidence=0.5,
                        is_final=False,
                        metadata={"mock": False, "provider": self.PROVIDER_ID},
                    )
            
            # Final result
            result = recognizer.FinalResult()
            import json
            result_json = json.loads(result)
            text = result_json.get("text", "")
            yield TranscriptionResult(
                status=ProviderStatus.SUCCESS,
                text=text,
                language=self._stt_config.language if self._stt_config else "en-US",
                confidence=1.0,
                is_final=True,
                metadata={"mock": False, "provider": self.PROVIDER_ID},
            )
        finally:
            self._processing = False
    
    def cancel(self) -> None:
        """Cancel any in-progress recognition."""
        self._cancelled = True
    
    def shutdown(self) -> None:
        """Release all resources."""
        self._initialized = False
        self._model = None
        self._recognizer = None
        with self._stream_lock:
            self._stream_recognizer = None
        self._stt_config = None


# ============================================================================
# Piper Text-to-Speech Provider (Offline TTS)
# ============================================================================

try:
    import piper
    from piper import PiperVoice
    PIPER_AVAILABLE = True
except ImportError:
    PIPER_AVAILABLE = False


class PiperTTSProvider(SpeechSynthesisProvider):
    """Offline text-to-speech using Piper.
    
    Requires piper-tts package and voice models.
    Install: pip install piper-tts
    Download voices: https://huggingface.co/rhasspy/piper-voices
    """
    
    PROVIDER_ID = "piper_tts"
    
    def __init__(self, model_path: Optional[str] = None) -> None:
        if not PIPER_AVAILABLE:
            raise ProviderInitializationError(
                "Piper TTS provider requires piper-tts. Install with: pip install piper-tts"
            )
        self._model_path = model_path
        self._voice = None
        self._initialized = False
        self._speaking = False
        self._tts_config: Optional[SpeechSynthesisConfig] = None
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
        """Initialize Piper TTS with given config."""
        if self._initialized:
            return
        if not hasattr(self, "_init_lock"):
            self._init_lock = threading.Lock()
        with self._init_lock:
            if self._initialized:
                return
            self._initialize_locked(config)

    def _initialize_locked(self, config: SpeechSynthesisConfig) -> None:
        try:
            # Determine model path
            if self._model_path:
                model_path = self._model_path
            elif config.voice_id:
                model_path = config.voice_id
            else:
                # Default to common model locations
                import os
                default_paths = [
                    os.path.expanduser("~/en_US-lessac-medium.onnx"),
                    os.path.expanduser("~/.local/share/piper-tts/en_US-lessac-medium.onnx"),
                    "/usr/share/piper-tts/en_US-lessac-medium.onnx",
                    "en_US-lessac-medium.onnx",
                ]
                model_path = None
                for path in default_paths:
                    if os.path.exists(path):
                        model_path = path
                        break
                if not model_path:
                    raise ProviderInitializationError(
                        "Piper voice model not found. Please download a voice from "
                        "https://huggingface.co/rhasspy/piper-voices and specify the path "
                        "in config.voice_id or set PIPER_MODEL_PATH environment variable."
                    )
            
            self._voice = PiperVoice.load(model_path)
            self._tts_config = config
            self._initialized = True
            
        except Exception as e:
            raise ProviderInitializationError(f"Piper initialization failed: {e}")
    
    def synthesize(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> SynthesisResult:
        """Synthesize speech from text."""
        if not self._initialized:
            raise ProviderNotInitializedError("Piper TTS: not initialized")
        if self._speaking:
            raise ProviderBusyError("Piper TTS: already speaking")
        
        self._speaking = True
        self._cancelled = False
        
        try:
            if self._cancelled:
                return SynthesisResult(
                    status=ProviderStatus.CANCELLED,
                    metadata={"mock": False, "provider": self.PROVIDER_ID},
                )
            
            # Use provided config or default
            use_config = config or self._tts_config
            sample_rate = use_config.sample_rate if use_config else 22050
            
            # Synthesize audio - piper-tts 1.8+ uses synthesize() which returns AudioChunk objects
            audio_bytes = bytearray()
            actual_sample_rate = None
            for chunk in self._voice.synthesize(text):
                # AudioChunk has audio_int16_bytes and its own sample_rate.
                # Use the model's real rate rather than relabelling its bytes.
                audio_bytes.extend(chunk.audio_int16_bytes)
                actual_sample_rate = getattr(chunk, "sample_rate", None) or actual_sample_rate
            actual_sample_rate = int(actual_sample_rate or getattr(getattr(self._voice, "config", None), "sample_rate", 0) or sample_rate)
            if not audio_bytes:
                raise ProviderError("Piper produced an empty audio segment")
            segment = SpeechSegment(
                audio_data=bytes(audio_bytes),
                sample_rate=actual_sample_rate,
                channels=1,
                is_final=True,
            )
            
            return SynthesisResult(
                status=ProviderStatus.SUCCESS,
                segments=[segment],
                voice_id=use_config.voice_id if use_config else None,
                metadata={"mock": False, "provider": self.PROVIDER_ID, "text_length": len(text)},
            )
            
        except Exception as e:
            return SynthesisResult(
                status=ProviderStatus.FAILURE,
                error=f"Piper synthesis failed: {e}",
                metadata={"mock": False, "provider": self.PROVIDER_ID},
            )
        finally:
            self._speaking = False
    
    async def synthesize_streaming(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> AsyncIterator[SpeechSegment]:
        """Synthesize speech with streaming output."""
        if not self._initialized:
            raise ProviderNotInitializedError("Piper TTS: not initialized")
        if self._speaking:
            raise ProviderBusyError("Piper TTS: already speaking")
        
        self._speaking = True
        self._cancelled = False
        
        try:
            use_config = config or self._tts_config
            sample_rate = use_config.sample_rate if use_config else 22050
            
            for chunk in self._voice.synthesize(text):
                if self._cancelled:
                    yield SpeechSegment(
                        audio_data=b"",
                        sample_rate=sample_rate,
                        is_final=True,
                    )
                    return
                
                yield SpeechSegment(
                    audio_data=chunk.audio_int16_bytes,
                    sample_rate=sample_rate,
                    channels=1,
                    is_final=False,
                )
            
            # Final segment
            yield SpeechSegment(
                audio_data=b"",
                sample_rate=sample_rate,
                is_final=True,
            )
        finally:
            self._speaking = False
    
    def cancel(self) -> None:
        """Cancel any in-progress synthesis."""
        self._cancelled = True
    
    def get_available_voices(self) -> List[Dict[str, Any]]:
        """Get list of available voices."""
        return [
            {
                "id": "en_US-lessac-medium",
                "name": "Lessac (US English)",
                "language": "en-US",
                "quality": "medium",
            },
            {
                "id": "en_US-ryan-high",
                "name": "Ryan (US English)",
                "language": "en-US",
                "quality": "high",
            },
            {
                "id": "en_GB-northern_english_male-medium",
                "name": "Northern English Male (UK English)",
                "language": "en-GB",
                "quality": "medium",
            },
        ]
    
    def shutdown(self) -> None:
        """Release all resources."""
        self._initialized = False
        self._voice = None
        self._tts_config = None


# ============================================================================
# Mock Providers (for testing)
# ============================================================================

class MockAudioInputProvider(AudioInputProvider):
    """Mock audio input provider for testing."""
    
    PROVIDER_ID = "mock_audio_input"
    
    def __init__(self) -> None:
        self._initialized = False
        self._capturing = False
        self._audio_config = None
    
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
        self._audio_config = config
        self._initialized = True
    
    def start_capture(self) -> None:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock audio input: not initialized")
        if self._capturing:
            raise ProviderBusyError("Mock audio input: already capturing")
        self._capturing = True
    
    def stop_capture(self) -> AudioCaptureResult:
        if not self._capturing:
            return AudioCaptureResult(
                status=ProviderStatus.FAILURE,
                error="Not capturing",
            )
        self._capturing = False
        # Generate mock audio data (1 second of silence at 16kHz)
        audio_data = b"\x00" * 32000
        return AudioCaptureResult(
            status=ProviderStatus.SUCCESS,
            audio_data=audio_data,
            duration_ms=1000,
            sample_rate=16000,
            channels=1,
            metadata={"mock": True, "provider": self.PROVIDER_ID},
        )
    
    def cancel_capture(self) -> AudioCaptureResult:
        if not self._capturing:
            return AudioCaptureResult(
                status=ProviderStatus.FAILURE,
                error="Not capturing",
            )
        self._capturing = False
        return AudioCaptureResult(
            status=ProviderStatus.CANCELLED,
            metadata={"mock": True, "provider": self.PROVIDER_ID},
        )
    
    def get_available_devices(self) -> List[Dict[str, Any]]:
        return [
            {"id": "mock_device_1", "name": "Mock Microphone 1", "is_default": True},
            {"id": "mock_device_2", "name": "Mock Microphone 2", "is_default": False},
        ]
    
    def shutdown(self) -> None:
        self._initialized = False
        self._capturing = False


class MockSTTProvider(SpeechRecognitionProvider):
    """Mock speech recognition provider for testing."""
    
    PROVIDER_ID = "mock_speech_recognition"
    
    def __init__(self) -> None:
        self._initialized = False
        self._processing = False
        self._stt_config = None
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
        self._stt_config = config
        self._initialized = True
    
    def recognize(self, audio_data: bytes, config: Optional[SpeechRecognitionConfig] = None) -> TranscriptionResult:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock STT: not initialized")
        if self._processing:
            raise ProviderBusyError("Mock STT: already processing")
        
        self._processing = True
        self._cancelled = False
        
        try:
            if self._cancelled:
                return TranscriptionResult(
                    status=ProviderStatus.CANCELLED,
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            return TranscriptionResult(
                status=ProviderStatus.SUCCESS,
                text="This is a mock transcription for testing.",
                language=self._stt_config.language if self._stt_config else "en-US",
                confidence=0.95,
                is_final=True,
                metadata={"mock": True, "provider": self.PROVIDER_ID},
            )
        finally:
            self._processing = False
    
    async def recognize_streaming(self, audio_stream) -> AsyncIterator[TranscriptionResult]:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock STT: not initialized")
        if self._processing:
            raise ProviderBusyError("Mock STT: already processing")
        
        self._processing = True
        self._cancelled = False
        
        try:
            yield TranscriptionResult(
                status=ProviderStatus.SUCCESS,
                text="This is a mock streaming transcription.",
                language=self._stt_config.language if self._stt_config else "en-US",
                confidence=0.5,
                is_final=False,
                metadata={"mock": True, "provider": self.PROVIDER_ID},
            )
            yield TranscriptionResult(
                status=ProviderStatus.SUCCESS,
                text="This is a mock streaming transcription.",
                language=self._stt_config.language if self._stt_config else "en-US",
                confidence=1.0,
                is_final=True,
                metadata={"mock": True, "provider": self.PROVIDER_ID},
            )
        finally:
            self._processing = False
    
    def cancel(self) -> None:
        self._cancelled = True
    
    def shutdown(self) -> None:
        self._initialized = False
        self._processing = False


class MockTTSProvider(SpeechSynthesisProvider):
    """Mock text-to-speech provider for testing."""
    
    PROVIDER_ID = "mock_speech_synthesis"
    
    def __init__(self) -> None:
        self._initialized = False
        self._speaking = False
        self._tts_config = None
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
        self._tts_config = config
        self._initialized = True
    
    def synthesize(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> SynthesisResult:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock TTS: not initialized")
        if self._speaking:
            raise ProviderBusyError("Mock TTS: already speaking")
        
        self._speaking = True
        self._cancelled = False
        
        try:
            if self._cancelled:
                return SynthesisResult(
                    status=ProviderStatus.CANCELLED,
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            # Use provided config or default
            use_config = config or self._tts_config
            sample_rate = use_config.sample_rate if use_config else 22050
            
            segment = SpeechSegment(
                audio_data=b"\x00" * 44100,  # 1 second of silence
                sample_rate=sample_rate,
                channels=1,
                is_final=True,
            )
            
            return SynthesisResult(
                status=ProviderStatus.SUCCESS,
                segments=[segment],
                voice_id=use_config.voice_id if use_config else None,
                metadata={"mock": True, "provider": self.PROVIDER_ID, "text_length": len(text)},
            )
        finally:
            self._speaking = False
    
    async def synthesize_streaming(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> AsyncIterator[SpeechSegment]:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock TTS: not initialized")
        if self._speaking:
            raise ProviderBusyError("Mock TTS: already speaking")
        
        self._speaking = True
        self._cancelled = False
        
        try:
            use_config = config or self._tts_config
            sample_rate = use_config.sample_rate if use_config else 22050
            
            yield SpeechSegment(
                audio_data=b"\x00" * 11025,  # 0.25s of silence
                sample_rate=sample_rate,
                channels=1,
                is_final=False,
            )
            yield SpeechSegment(
                audio_data=b"",
                sample_rate=sample_rate,
                is_final=True,
            )
        finally:
            self._speaking = False
    
    def cancel(self) -> None:
        self._cancelled = True
    
    def get_available_voices(self) -> List[Dict[str, Any]]:
        return [
            {"id": "mock_voice_1", "name": "Mock Voice 1", "language": "en-US", "quality": "medium"},
            {"id": "mock_voice_2", "name": "Mock Voice 2", "language": "en-US", "quality": "high"},
        ]
    
    def shutdown(self) -> None:
        self._initialized = False
        self._speaking = False


class MockConversationProvider(ConversationProvider):
    """Mock conversation provider for testing."""
    
    PROVIDER_ID = "mock_conversation"
    
    def __init__(self) -> None:
        self._initialized = False
        self._processing = False
        self._conv_config = None
        self._cancelled = False
    
    @property
    def provider_id(self) -> str:
        return self.PROVIDER_ID
    
    @property
    def is_initialized(self) -> bool:
        return self._initialized
    
    def initialize(self, config: ConversationConfig) -> None:
        self._conv_config = config
        self._initialized = True
    
    def process(self, text: str, language: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> ConversationResponse:
        if not self._initialized:
            raise ProviderNotInitializedError("Mock conversation: not initialized")
        if self._processing:
            raise ProviderBusyError("Mock conversation: already processing")
        
        self._processing = True
        self._cancelled = False
        
        try:
            if self._cancelled:
                return ConversationResponse(
                    status=ProviderStatus.CANCELLED,
                    metadata={"mock": True, "provider": self.PROVIDER_ID},
                )
            
            return ConversationResponse(
                status=ProviderStatus.SUCCESS,
                text=f"Mock response to: {text}",
                language=language or "en-US",
                metadata={"mock": True, "provider": self.PROVIDER_ID},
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
            
            words = f"Mock streaming response to: {text}".split()
            for word in words:
                if self._cancelled:
                    return
                yield word + " "
                await asyncio.sleep(0.05)
        finally:
            self._processing = False
    
    def cancel(self) -> None:
        self._cancelled = True
    
    def shutdown(self) -> None:
        self._initialized = False
        self._processing = False


def create_all_mock_providers() -> Dict[str, Any]:
    """Create a complete set of mock providers for testing."""
    return {
        "audio": MockAudioInputProvider(),
        "stt": MockSTTProvider(),
        "tts": MockTTSProvider(),
        "conversation": MockConversationProvider(),
    }
# JARVIS Stage 2.0: Unified Voice Session Controller

## Overview

Stage 2.0 implements the foundational voice-session architecture for JARVIS. This stage provides:

- A validated session state machine with 10 states
- Provider abstractions for audio input, speech recognition, speech synthesis, and conversation
- Mock providers for testing without hardware dependencies
- Unified Voice Session Controller with EventBus integration
- Runtime lifecycle integration
- REST API endpoints for voice session control
- Frontend UI integration with voice session status display

**Note**: Stage 2.0 uses mock providers only. Real STT/TTS engines will be integrated in future stages.

## Stage 2.0.1 Corrections

The following critical defects were identified and corrected in Stage 2.0.1:

### 1. Duplicate Lifecycle Transition (Fixed)
**Problem**: `_voice_start()` called `start_session()` (IDLE → ARMING) then `execute_session_flow()` also attempted IDLE → ARMING.
**Solution**: `execute_session_flow()` now checks current state and transitions appropriately. Removed redundant `start_session()` call.

### 2. Runtime Error Reporting (Fixed)
**Problem**: Runtime returned `ok: true` even when session failed.
**Solution**: `_voice_start()` now checks `result_session.error` and returns `ok: false` on failure.

### 3. Cancellation Implementation (Fixed)
**Problem**: `cancel_session()` called `_cancel_provider_operations()` unconditionally, polluting provider state for subsequent sessions.
**Solution**: Only cancel provider operations when session is actually in a cancellable state.

### 4. Frontend State Synchronization (Fixed)
**Problem**: `startVoiceSession()` didn't update UI state, `pollVoiceStatus()` never called, failed sessions displayed as successful.
**Solution**: Immediate state updates, polling integration, proper error handling, polling stops at terminal states.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                      VoiceSessionController                     │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐ ┌───────────┐ │
│  │ AudioInput  │ │ SpeechRecog │ │SpeechSynth  │ │Conversation│ │
│  │  Provider   │ │  Provider   │ │  Provider   │ │ Provider   │ │
│  │   (Mock)    │ │   (Mock)    │ │   (Mock)    │ │   (Mock)   │ │
│  └─────────────┘ └─────────────┘ └─────────────┘ └───────────┘ │
│         │              │              │              │          │
│         └──────────────┼──────────────┼──────────────┘          │
│                        ▼                                         │
│              ┌─────────────────┐                                 │
│              │ State Machine   │                                 │
│              │ (10 States)     │                                 │
│              └─────────────────┘                                 │
│                        │                                         │
│                        ▼                                         │
│              ┌─────────────────┐                                 │
│              │ EventBus        │                                 │
│              │ Integration     │                                 │
│              └─────────────────┘                                 │
└─────────────────────────────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│                      JarvisRuntime                              │
│  • Lifecycle integration                                        │
│  • Shutdown hook registration                                   │
│  • Feature availability reporting                               │
└─────────────────────────────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Frontend API                               │
│  • POST /api/voice/start    - Start voice session               │
│  • POST /api/voice/cancel   - Cancel active session             │
│  • POST /api/voice/status   - Get controller status             │
│  • POST /api/action         - Voice actions (voice_start,       │
│                                voice_cancel, voice_status)      │
└─────────────────────────────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Frontend UI                                │
│  • Voice session status panel (right column)                    │
│  • Voice session badge in topbar                                │
│  • Start/Cancel controls                                        │
│  • Mock mode identification                                     │
└─────────────────────────────────────────────────────────────────┘
```

## Session State Machine

### States (10)

| State | Description | Active? | Cancellable? |
|-------|-------------|---------|--------------|
| IDLE | Session not started or completed | No | No |
| ARMING | Initializing providers | Yes | Yes |
| LISTENING | Capturing audio from microphone | Yes | Yes |
| TRANSCRIBING | Converting audio to text | Yes | Yes |
| PROCESSING | Sending text to conversation provider | Yes | Yes |
| READY | Response received, ready to speak | Yes | Yes |
| SPEAKING | Synthesizing and playing response | Yes | Yes |
| CANCELLING | User requested cancellation | Yes | N/A |
| COMPLETED | Session finished successfully | No | No |
| ERROR | Session failed | No | No |

### Valid Transitions

```
IDLE → ARMING → LISTENING → TRANSCRIBING → PROCESSING → READY → SPEAKING → COMPLETED → IDLE
                    ↓            ↓            ↓           ↓          ↓
                   CANCELLING ← CANCELLING ← CANCELLING ← CANCELLING ← CANCELLING
                    ↓
                 COMPLETED → IDLE
                    ↓
                  ERROR → IDLE
```

### Transition Validation

- All transitions are validated at runtime
- Invalid transitions raise `VoiceStateMachineError`
- Cancellation allowed from ARMING, LISTENING, TRANSCRIBING, PROCESSING, READY, SPEAKING
- ERROR state reachable from any active state
- Forced reset to IDLE available via `reset()` method

## Provider Interfaces

### AudioInputProvider
```python
class AudioInputProvider(ABC):
    def initialize(self, config: AudioInputConfig) -> None
    def start_capture(self) -> None
    def stop_capture(self) -> AudioCaptureResult
    def cancel_capture(self) -> AudioCaptureResult
    def get_available_devices(self) -> List[Dict[str, Any]]
    def shutdown(self) -> None
```

### SpeechRecognitionProvider
```python
class SpeechRecognitionProvider(ABC):
    def initialize(self, config: SpeechRecognitionConfig) -> None
    def recognize(self, audio_data: bytes, config: Optional[SpeechRecognitionConfig] = None) -> TranscriptionResult
    async def recognize_streaming(self, audio_stream: AsyncIterator[bytes]) -> AsyncIterator[TranscriptionResult]
    def cancel(self) -> None
    def shutdown(self) -> None
```

### SpeechSynthesisProvider
```python
class SpeechSynthesisProvider(ABC):
    def initialize(self, config: SpeechSynthesisConfig) -> None
    def synthesize(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> SynthesisResult
    async def synthesize_streaming(self, text: str, config: Optional[SpeechSynthesisConfig] = None) -> AsyncIterator[SpeechSegment]
    def cancel(self) -> None
    def get_available_voices(self) -> List[Dict[str, Any]]
    def shutdown(self) -> None
```

### ConversationProvider
```python
class ConversationProvider(ABC):
    def initialize(self, config: ConversationConfig) -> None
    def process(self, text: str, language: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> ConversationResponse
    async def process_streaming(self, text: str, language: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> AsyncIterator[str]
    def cancel(self) -> None
    def shutdown(self) -> None
```

## Mock Providers

Stage 2.0 includes lightweight mock implementations:

- **MockAudioInputProvider**: Simulates microphone capture with configurable delay and audio data
- **MockSpeechRecognitionProvider**: Returns simulated transcriptions with configurable text, language, confidence
- **MockSpeechSynthesisProvider**: Generates silent audio segments with configurable voice selection
- **MockConversationProvider**: Returns simulated AI responses with configurable text

All mock providers:
- Are clearly identifiable (`provider_id` contains "mock")
- Include `mock: True` in result metadata
- Support configurable failure modes for testing error handling
- Support cancellation

### Factory Functions

```python
from jarvis_core.voice.mock_providers import create_all_mock_providers

providers = create_all_mock_providers()
# Returns: {"audio", "stt", "tts", "conversation"}
```

## Voice Session Controller

### Creation

```python
from jarvis_core.voice import VoiceSessionController, VoiceSessionConfig
from jarvis_core.events import EventBus

bus = EventBus()
controller = VoiceSessionController(
    bus=bus,
    use_mock_providers=True,  # Use mock providers for testing
)
controller.register_shutdown_hook(lifecycle)  # Integrate with runtime shutdown
```

### Session Management

```python
# Create session
session = controller.create_session()

# Start session (transitions IDLE → ARMING)
controller.start_session(session.session_id)

# Execute complete flow (blocking)
result = controller.execute_session_flow(session.session_id)
# result.transcription.text, result.response.text, result.synthesis

# Cancel session
controller.cancel_session(session.session_id, "user_cancelled")

# Get status
status = controller.get_status()
```

### Events Published

| Event | Payload |
|-------|---------|
| `voice:session_started` | session_id, config |
| `voice:state_changed` | from_state, to_state, reason, timestamp |
| `voice:listening` | session_id |
| `voice:audio_captured` | session_id, duration_ms, sample_rate |
| `voice:transcription_completed` | session_id, text, language, confidence |
| `voice:speech_started` | session_id, text |
| `voice:speech_completed` | session_id, segments, voice_id |
| `voice:session_cancelled` | session_id, reason, previous_state |
| `voice:error` | session_id, error, state |
| `voice:session_completed` | session_id, transcription, response, duration_ms |

## Configuration

### VoiceConfig (Pydantic)

```python
class VoiceConfig(BaseModel):
    enabled: bool = True
    use_mock_providers: bool = True
    input_device: Optional[str] = None
    stt_provider: str = "mock"
    tts_provider: str = "mock"
    conversation_provider: str = "mock"
    voice_id: Optional[str] = None
    language: str = "en-US"
    alternative_languages: List[str] = ["hi-IN", "mr-IN"]
    session_timeout_ms: int = 60000
    silence_threshold: float = 0.01
    silence_duration_ms: int = 1500
    max_duration_ms: int = 30000
    sample_rate: int = 16000
    tts_sample_rate: int = 22050
    tts_speed: float = 1.0
    tts_pitch: float = 1.0
    tts_volume: float = 1.0
    auto_speak_response: bool = True
```

Loaded via `ConfigLoader` from YAML:

```yaml
voice:
  enabled: true
  use_mock_providers: true
  language: "en-US"
  alternative_languages: ["hi-IN", "mr-IN"]
  session_timeout_ms: 60000
```

## API Endpoints

### POST /api/voice/start
Start a new voice session.

**Request:**
```json
{}
```

**Response:**
```json
{
  "ok": true,
  "session_id": "abc123",
  "state": "IDLE",
  "transcription": "Hello JARVIS",
  "response": "Hello! How can I help?",
  "error": null,
  "mock": true
}
```

### POST /api/voice/cancel
Cancel the active voice session.

**Request:**
```json
{"session_id": "abc123"}
```

**Response:**
```json
{
  "ok": true,
  "session_id": "abc123",
  "state": "IDLE",
  "mock": true
}
```

### POST /api/voice/status
Get voice controller status.

**Request:**
```json
{}
```

**Response:**
```json
{
  "ok": true,
  "controller": {
    "active_session_id": "abc123",
    "active_session_state": "LISTENING",
    "total_sessions": 1,
    "use_mock_providers": true,
    "providers": {...}
  },
  "active_session": {...},
  "mock": true
}
```

### POST /api/action (Voice Actions)

```json
{"action": "voice_start"}
{"action": "voice_cancel", "session_id": "abc123"}
{"action": "voice_status"}
```

## Frontend Integration

### Voice Session Panel (Right Column)

The sidebar includes a "Voice Session" panel showing:
- Current state (IDLE, LISTENING, PROCESSING, etc.)
- Session ID
- Transcription text
- Response text
- Error messages
- Start/Cancel buttons
- Mock mode badge

### Topbar Badge

A small badge next to the microphone button shows the active voice session state (ARMING, LISTENING, etc.) with color coding.

### Voice.js Updates

The browser voice module now supports:
- Stage 2.0 session controller API integration
- Polling for session status during execution
- Mock mode identification in UI

## Testing

### Unit Tests (87 tests)

```bash
python -m pytest tests/unit/voice/ -v
```

Tests cover:
- State machine transitions (valid/invalid)
- Cancellation from all cancellable states (ARMING, LISTENING, TRANSCRIBING, PROCESSING, READY, SPEAKING)
- Provider initialization, execution, cancellation
- Controller session lifecycle
- EventBus integration (normal flow + cancellation)
- Mock provider behavior
- Provider failure handling
- Session timeout handling
- Duplicate execution prevention
- Controller shutdown with active session

### Integration Tests (9 tests)

```bash
python -m pytest tests/integration/voice/ -v
```

Tests cover:
- Voice API endpoints
- Session start/cancel/status
- Snapshot inclusion
- Error handling
- Multiple session handling

### Full Regression Suite

```bash
python -m pytest tests/ -x -q
# 386 tests passed (290 original + 96 voice)
```

## Known Limitations

1. **Mock Providers Only**: No real microphone access, STT, or TTS. All results are simulated.
2. **No Wake Word**: Push-to-talk only via API/UI buttons.
3. **Single Session**: Only one active session at a time (enforced by controller).
4. **Synchronous Flow**: `execute_session_flow()` blocks until completion.
5. **No Streaming**: Streaming APIs exist but mock providers return single results.
6. **No Persistence**: Sessions not persisted across restarts.

## Next Stage Dependencies

Stage 2.1 should implement:
1. Real audio input provider (Windows WASAPI/Core Audio)
2. Offline STT engine integration (Vosk/Whisper.cpp)
3. Offline TTS engine integration (Piper/eSpeak-NG)
4. Voice configuration UI in Settings panel
5. Streaming audio pipeline for lower latency
6. Multi-language support (English, Hindi, Marathi)

## Files Created/Modified

### Created
- `src/jarvis_core/voice/__init__.py` - Module exports
- `src/jarvis_core/voice/state_machine.py` - Session state machine
- `src/jarvis_core/voice/providers.py` - Provider interfaces
- `src/jarvis_core/voice/mock_providers.py` - Mock implementations
- `src/jarvis_core/voice/controller.py` - Session controller
- `tests/unit/voice/test_state_machine.py` - State machine tests (24 tests)
- `tests/unit/voice/test_mock_providers.py` - Mock provider tests (32 tests)
- `tests/unit/voice/test_controller.py` - Controller tests (35 tests, includes 15 new corrective tests)
- `tests/integration/voice/test_voice_api.py` - API integration tests (9 tests)

### Modified
- `src/jarvis_core/config.py` - Added VoiceConfig
- `src/jarvis_frontend/runtime.py` - Voice controller integration (fixed `_voice_start()`)
- `src/jarvis_frontend/server.py` - Voice API endpoints
- `src/jarvis_frontend/ui/index.html` - Voice session UI panel
- `src/jarvis_frontend/ui/js/voice.js` - Voice session controller integration (fixed state sync)
- `src/jarvis_frontend/ui/css/components.css` - Voice session styles
"""Unit tests for JARVIS Voice Session Controller (Stage 2.0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

from jarvis_core.events import EventBus
from jarvis_core.voice import (
    VoiceSessionController,
    VoiceSessionConfig,
    AudioInputConfig,
    SpeechRecognitionConfig,
    SpeechSynthesisConfig,
    ConversationConfig,
    SessionNotFoundError,
    SessionAlreadyActiveError,
    ProviderNotAvailableError,
)
from jarvis_core.voice.state_machine import VoiceSessionState


def test_controller_creation():
    """Test controller creation with mock providers."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    assert controller.active_session_id is None
    assert not controller.has_active_session()


def test_controller_create_session():
    """Test creating a voice session."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    
    assert session.session_id is not None
    assert len(session.session_id) > 0
    assert session.state_machine.state == VoiceSessionState.IDLE
    assert controller.active_session_id == session.session_id
    # Newly created session is in IDLE (not active)
    assert not controller.has_active_session()


def test_controller_create_session_with_custom_id():
    """Test creating a session with custom ID."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session(session_id="custom-123")
    
    assert session.session_id == "custom-123"


def test_controller_create_session_with_config():
    """Test creating a session with custom config."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    config = VoiceSessionConfig(
        audio_config=AudioInputConfig(sample_rate=48000),
        session_timeout_ms=120000,
    )
    session = controller.create_session(config=config)
    
    assert session.config.audio_config.sample_rate == 48000
    assert session.config.session_timeout_ms == 120000


def test_controller_duplicate_session_rejected():
    """Test that creating a second session while one is ACTIVE is rejected.
    
    A session in IDLE is not considered active for duplicate prevention.
    """
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    # Create and START a session (moves to ARMING, which is active)
    session1 = controller.create_session()
    controller.start_session(session1.session_id)
    
    try:
        controller.create_session()
        assert False, "Should have raised SessionAlreadyActiveError"
    except SessionAlreadyActiveError:
        pass
    
    # But creating after first completes should work
    controller.cancel_session(session1.session_id)
    session2 = controller.create_session()
    assert session2.session_id != session1.session_id


def test_controller_get_session():
    """Test getting a session by ID."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    retrieved = controller.get_session(session.session_id)
    
    assert retrieved.session_id == session.session_id


def test_controller_get_nonexistent_session():
    """Test getting a non-existent session raises error."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    try:
        controller.get_session("nonexistent")
        assert False, "Should have raised SessionNotFoundError"
    except SessionNotFoundError:
        pass


def test_controller_list_sessions():
    """Test listing all sessions."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session1 = controller.create_session()
    sessions = controller.list_sessions()
    
    assert len(sessions) == 1
    assert sessions[0].session_id == session1.session_id


def test_controller_start_session():
    """Test starting a session."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    
    assert session.state_machine.state == VoiceSessionState.ARMING
    assert session.started_at is not None


def test_controller_cancel_session():
    """Test cancelling a session."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    controller.cancel_session(session.session_id)
    
    assert session.state_machine.state == VoiceSessionState.IDLE
    assert session.completed_at is not None
    assert not controller.has_active_session()


def test_controller_cancel_nonexistent_session():
    """Test cancelling non-existent session raises error."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    try:
        controller.cancel_session("nonexistent")
        assert False, "Should have raised SessionNotFoundError"
    except SessionNotFoundError:
        pass


def test_controller_execute_session_flow():
    """Test executing complete session flow with mock providers."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    result = controller.execute_session_flow(session.session_id)
    
    assert result.session_id == session.session_id
    assert result.state_machine.state == VoiceSessionState.IDLE
    assert result.transcription is not None
    assert result.response is not None
    assert result.synthesis is not None
    assert result.completed_at is not None


def test_controller_status():
    """Test getting controller status."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    status = controller.get_status()
    
    assert status["active_session_id"] is None
    assert status["total_sessions"] == 0
    assert status["use_mock_providers"] is True
    assert "providers" in status


def test_controller_status_with_active_session():
    """Test controller status with active session."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    
    status = controller.get_status()
    
    assert status["active_session_id"] == session.session_id
    assert status["active_session_state"] == VoiceSessionState.ARMING.value
    assert status["total_sessions"] == 1


def test_controller_shutdown():
    """Test controller shutdown cleans up resources."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    controller.shutdown()
    
    assert not controller.has_active_session()
    assert len(controller.list_sessions()) == 0


def test_event_bus_integration():
    """Test that events are published to EventBus."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    events_received = []
    def handler(event):
        events_received.append(event)
    
    bus.subscribe("voice:session_started", handler)
    bus.subscribe("voice:state_changed", handler)
    bus.subscribe("voice:session_completed", handler)
    
    session = controller.create_session()
    controller.execute_session_flow(session.session_id)
    
    # Check that events were published
    event_topics = {e.topic for e in events_received}
    assert "voice:session_started" in event_topics
    assert "voice:state_changed" in event_topics
    assert "voice:session_completed" in event_topics


def test_session_config_persistence():
    """Test that session config is properly stored."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    config = VoiceSessionConfig(
        audio_config=AudioInputConfig(sample_rate=48000, channels=2),
        stt_config=SpeechRecognitionConfig(language="hi-IN"),
        tts_config=SpeechSynthesisConfig(voice_id="test_voice"),
        conversation_config=ConversationConfig(temperature=0.5),
        session_timeout_ms=30000,
        auto_speak_response=False,
    )
    session = controller.create_session(config=config)
    
    assert session.config.audio_config.sample_rate == 48000
    assert session.config.audio_config.channels == 2
    assert session.config.stt_config.language == "hi-IN"
    assert session.config.tts_config.voice_id == "test_voice"
    assert session.config.conversation_config.temperature == 0.5
    assert session.config.session_timeout_ms == 30000
    assert session.config.auto_speak_response is False


def test_controller_providers_accessible():
    """Test that providers are accessible through properties."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    # Should not raise ProviderNotAvailableError
    audio = controller.audio_provider
    stt = controller.stt_provider
    tts = controller.tts_provider
    conv = controller.conversation_provider
    
    assert audio.provider_id == "mock_audio_input"
    assert stt.provider_id == "mock_speech_recognition"
    assert tts.provider_id == "mock_speech_synthesis"
    assert conv.provider_id == "mock_conversation"


def test_controller_set_real_providers():
    """Test setting real providers replaces mocks."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    # Initially uses mock
    assert controller._use_mock_providers
    
    # Setting providers should disable mocks
    from jarvis_core.voice.mock_providers import (
        MockAudioInputProvider,
        MockSpeechRecognitionProvider,
        MockSpeechSynthesisProvider,
        MockConversationProvider,
    )
    
    controller.set_providers(
        audio=MockAudioInputProvider(),
        stt=MockSpeechRecognitionProvider(),
        tts=MockSpeechSynthesisProvider(),
        conversation=MockConversationProvider(),
    )
    
    assert not controller._use_mock_providers


def test_controller_enable_mock_providers():
    """Test enabling mock providers."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=False)
    
    controller.enable_mock_providers()
    
    assert controller._use_mock_providers
    assert controller._mock_providers is None  # Will be created on demand


# =============================================================================
# Comprehensive lifecycle and cancellation tests
# =============================================================================

def test_complete_session_lifecycle():
    """Test complete session lifecycle with all state transitions."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    assert session.state_machine.state == VoiceSessionState.IDLE
    
    # Execute full flow
    result = controller.execute_session_flow(session.session_id)
    
    # Verify final state
    assert result.state_machine.state == VoiceSessionState.IDLE
    assert result.transcription is not None
    assert result.response is not None
    assert result.synthesis is not None
    assert result.error is None
    assert result.completed_at is not None
    
    # Verify history has expected transitions
    history = result.state_machine.history
    states = [h.from_state.value + "->" + h.to_state.value for h in history]
    
    # Should have gone through: IDLE->ARMING, ARMING->LISTENING, LISTENING->TRANSCRIBING,
    # TRANSCRIBING->PROCESSING, PROCESSING->READY, READY->SPEAKING, SPEAKING->COMPLETED, COMPLETED->IDLE
    assert "IDLE->ARMING" in states
    assert "ARMING->LISTENING" in states
    assert "LISTENING->TRANSCRIBING" in states
    assert "TRANSCRIBING->PROCESSING" in states
    assert "PROCESSING->READY" in states
    assert "READY->SPEAKING" in states
    assert "SPEAKING->COMPLETED" in states
    assert "COMPLETED->IDLE" in states


def test_cancellation_from_arming_state():
    """Test cancellation from ARMING state."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)  # Transitions to ARMING
    assert session.state_machine.state == VoiceSessionState.ARMING
    
    controller.cancel_session(session.session_id)
    assert session.state_machine.state == VoiceSessionState.IDLE
    assert session.completed_at is not None


def test_cancellation_from_listening_state():
    """Test cancellation from LISTENING state."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    # Manually transition to LISTENING
    session.state_machine.transition(VoiceSessionState.LISTENING, "test")
    assert session.state_machine.state == VoiceSessionState.LISTENING
    
    controller.cancel_session(session.session_id)
    assert session.state_machine.state == VoiceSessionState.IDLE


def test_cancellation_from_transcribing_state():
    """Test cancellation from TRANSCRIBING state."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    session.state_machine.transition(VoiceSessionState.LISTENING, "test")
    session.state_machine.transition(VoiceSessionState.TRANSCRIBING, "test")
    assert session.state_machine.state == VoiceSessionState.TRANSCRIBING
    
    controller.cancel_session(session.session_id)
    assert session.state_machine.state == VoiceSessionState.IDLE


def test_cancellation_from_processing_state():
    """Test cancellation from PROCESSING state."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    session.state_machine.transition(VoiceSessionState.LISTENING, "test")
    session.state_machine.transition(VoiceSessionState.TRANSCRIBING, "test")
    session.state_machine.transition(VoiceSessionState.PROCESSING, "test")
    assert session.state_machine.state == VoiceSessionState.PROCESSING
    
    controller.cancel_session(session.session_id)
    assert session.state_machine.state == VoiceSessionState.IDLE


def test_cancellation_from_ready_state():
    """Test cancellation from READY state."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    session.state_machine.transition(VoiceSessionState.LISTENING, "test")
    session.state_machine.transition(VoiceSessionState.TRANSCRIBING, "test")
    session.state_machine.transition(VoiceSessionState.PROCESSING, "test")
    session.state_machine.transition(VoiceSessionState.READY, "test")
    assert session.state_machine.state == VoiceSessionState.READY
    
    controller.cancel_session(session.session_id)
    assert session.state_machine.state == VoiceSessionState.IDLE


def test_cancellation_from_speaking_state():
    """Test cancellation from SPEAKING state."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    session.state_machine.transition(VoiceSessionState.LISTENING, "test")
    session.state_machine.transition(VoiceSessionState.TRANSCRIBING, "test")
    session.state_machine.transition(VoiceSessionState.PROCESSING, "test")
    session.state_machine.transition(VoiceSessionState.READY, "test")
    session.state_machine.transition(VoiceSessionState.SPEAKING, "test")
    assert session.state_machine.state == VoiceSessionState.SPEAKING
    
    controller.cancel_session(session.session_id)
    assert session.state_machine.state == VoiceSessionState.IDLE


def test_cancellation_after_completion():
    """Test that cancelling a completed session is handled gracefully."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.execute_session_flow(session.session_id)
    assert session.state_machine.state == VoiceSessionState.IDLE
    
    # Cancelling a completed session should raise SessionNotFoundError or handle gracefully
    # The session is no longer active, so cancel_session should fail
    try:
        controller.cancel_session(session.session_id)
        # If it doesn't raise, the session should be in IDLE
        assert session.state_machine.state == VoiceSessionState.IDLE
    except SessionNotFoundError:
        # Also acceptable - session not found because it's cleaned up
        pass


def test_repeated_cancellation():
    """Test that repeated cancellation is safe."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    
    controller.cancel_session(session.session_id)
    assert session.state_machine.state == VoiceSessionState.IDLE
    
    # Second cancellation should not crash
    try:
        controller.cancel_session(session.session_id)
    except SessionNotFoundError:
        pass  # Expected - session cleaned up


def test_cancellation_invalid_session():
    """Test cancelling invalid session ID."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    try:
        controller.cancel_session("invalid-session-id")
        assert False, "Should have raised SessionNotFoundError"
    except SessionNotFoundError:
        pass


def test_provider_failure_handling():
    """Test that provider failures are handled correctly."""
    from jarvis_core.voice.mock_providers import (
        MockAudioInputProvider,
        MockSpeechRecognitionProvider,
        MockSpeechRecognitionConfig,
        MockSpeechSynthesisProvider,
        MockConversationProvider,
    )
    
    bus = EventBus()
    # Create controller with failing STT provider but working others
    failing_stt = MockSpeechRecognitionProvider(
        MockSpeechRecognitionConfig(fail_on_recognize=True)
    )
    controller = VoiceSessionController(bus=bus, use_mock_providers=False)
    # Set all providers - mock for audio, tts, conversation; failing for stt
    controller.set_providers(
        audio=MockAudioInputProvider(),
        stt=failing_stt,
        tts=MockSpeechSynthesisProvider(),
        conversation=MockConversationProvider(),
    )
    
    session = controller.create_session()
    result = controller.execute_session_flow(session.session_id)
    
    # Should have failed at transcription stage
    assert result.error is not None
    assert "Transcription failed" in result.error or "recognition failure" in result.error
    assert result.state_machine.state == VoiceSessionState.IDLE  # Reset after error


def test_session_timeout():
    """Test session timeout handling."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    config = VoiceSessionConfig(session_timeout_ms=50)  # Very short timeout
    session = controller.create_session(config=config)
    controller.start_session(session.session_id)
    
    # Wait for timeout
    import time
    time.sleep(0.2)
    
    # Session should have timed out and reset to IDLE
    # Note: The timeout callback runs in a separate thread, so we check the state
    # The session should be in IDLE after timeout
    assert session.state_machine.state in [VoiceSessionState.IDLE, VoiceSessionState.ERROR]


def test_controller_shutdown_with_active_session():
    """Test that controller shutdown handles active sessions."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.start_session(session.session_id)
    assert controller.has_active_session()
    
    controller.shutdown()
    
    assert not controller.has_active_session()
    assert len(controller.list_sessions()) == 0


def test_duplicate_execution_prevented():
    """Test that executing a session twice is prevented."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    session = controller.create_session()
    controller.execute_session_flow(session.session_id)
    
    # Session is now in IDLE (completed)
    # Trying to execute again should fail because session is not in ARMING state
    try:
        controller.execute_session_flow(session.session_id)
        # If it doesn't raise, the session should still be in IDLE
        assert session.state_machine.state == VoiceSessionState.IDLE
    except VoiceControllerError:
        # Expected - cannot execute from IDLE
        pass


def test_event_bus_all_events():
    """Test that all expected events are published during normal flow."""
    bus = EventBus()
    controller = VoiceSessionController(bus=bus, use_mock_providers=True)
    
    events_received = []
    def handler(event):
        events_received.append(event)
    
    # Subscribe to all voice events that should fire during normal flow
    voice_events = [
        "voice:session_started",
        "voice:state_changed",
        "voice:listening",
        "voice:audio_captured",
        "voice:transcription_completed",
        "voice:speech_started",
        "voice:speech_completed",
        "voice:session_completed",
    ]
    for event_name in voice_events:
        bus.subscribe(event_name, handler)
    
    session = controller.create_session()
    controller.execute_session_flow(session.session_id)
    
    event_topics = {e.topic for e in events_received}
    
    # Check all expected events were published during normal flow
    for event_name in voice_events:
        assert event_name in event_topics, f"Missing event: {event_name}"
    
    # Check event payloads have required fields
    for event in events_received:
        assert event.session_id == session.session_id
        assert event.source == "voice_controller"
        if event.topic == "voice:state_changed":
            assert "from_state" in event.payload
            assert "to_state" in event.payload
        if event.topic == "voice:transcription_completed":
            assert "text" in event.payload
            assert "language" in event.payload
            assert "confidence" in event.payload
    
    # Now test cancellation events separately
    events_received.clear()
    bus.subscribe("voice:session_cancelled", handler)
    bus.subscribe("voice:error", handler)
    
    session2 = controller.create_session()
    controller.start_session(session2.session_id)
    controller.cancel_session(session2.session_id)
    
    cancel_topics = {e.topic for e in events_received}
    assert "voice:session_cancelled" in cancel_topics
    # error event may or may not fire depending on cancellation path

def test_controller_uses_injected_audio_provider_for_devices_and_selection():
    """The runtime injects its WASAPI provider through audio_provider."""
    class DeviceProvider:
        provider_id = "wasapi_audio_input"
        _device_id = None
        is_initialized = True

        def get_available_devices(self):
            return [{"id": "7", "name": "Test WASAPI microphone"}]

        def shutdown(self):
            self.is_initialized = False

    provider = DeviceProvider()
    controller = VoiceSessionController(audio_provider=provider, use_mock_providers=False)
    assert controller.get_available_audio_devices() == [
        {"id": "7", "name": "Test WASAPI microphone"}
    ]
    controller.set_wasapi_audio_device("7")
    assert provider._device_id == "7"
    assert provider.is_initialized is False

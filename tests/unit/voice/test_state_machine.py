"""Unit tests for JARVIS Voice State Machine (Stage 2.0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'src'))

from jarvis_core.voice.state_machine import (
    VoiceSessionState,
    VoiceSessionStateMachine,
    VoiceStateMachineError,
    generate_session_id,
    StateTransition,
)


def test_state_machine_initial_state():
    """Test that state machine starts in IDLE."""
    sm = VoiceSessionStateMachine("test-session")
    assert sm.state == VoiceSessionState.IDLE
    assert not sm.is_active
    assert not sm.is_cancellable
    assert sm.is_terminal


def test_valid_transition_idle_to_arming():
    """Test IDLE -> ARMING transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    assert sm.state == VoiceSessionState.ARMING
    assert sm.is_active
    assert sm.is_cancellable


def test_valid_transition_arming_to_listening():
    """Test ARMING -> LISTENING transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    assert sm.state == VoiceSessionState.LISTENING


def test_valid_transition_listening_to_transcribing():
    """Test LISTENING -> TRANSCRIBING transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    assert sm.state == VoiceSessionState.TRANSCRIBING


def test_valid_transition_transcribing_to_processing():
    """Test TRANSCRIBING -> PROCESSING transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    assert sm.state == VoiceSessionState.PROCESSING


def test_valid_transition_processing_to_ready():
    """Test PROCESSING -> READY transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.transition(VoiceSessionState.READY, "test")
    assert sm.state == VoiceSessionState.READY


def test_valid_transition_ready_to_speaking():
    """Test READY -> SPEAKING transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.transition(VoiceSessionState.READY, "test")
    sm.transition(VoiceSessionState.SPEAKING, "test")
    assert sm.state == VoiceSessionState.SPEAKING


def test_valid_transition_speaking_to_completed():
    """Test SPEAKING -> COMPLETED transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.transition(VoiceSessionState.READY, "test")
    sm.transition(VoiceSessionState.SPEAKING, "test")
    sm.transition(VoiceSessionState.COMPLETED, "test")
    assert sm.state == VoiceSessionState.COMPLETED


def test_valid_transition_completed_to_idle():
    """Test COMPLETED -> IDLE transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.transition(VoiceSessionState.READY, "test")
    sm.transition(VoiceSessionState.SPEAKING, "test")
    sm.transition(VoiceSessionState.COMPLETED, "test")
    sm.transition(VoiceSessionState.IDLE, "test")
    assert sm.state == VoiceSessionState.IDLE


def test_invalid_transition_idle_to_listening():
    """Test that IDLE -> LISTENING is rejected."""
    sm = VoiceSessionStateMachine("test-session")
    try:
        sm.transition(VoiceSessionState.LISTENING, "test")
        assert False, "Should have raised VoiceStateMachineError"
    except VoiceStateMachineError as e:
        assert "IDLE -> LISTENING" in str(e)


def test_invalid_transition_ready_to_listening():
    """Test that READY -> LISTENING is rejected."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.transition(VoiceSessionState.READY, "test")
    try:
        sm.transition(VoiceSessionState.LISTENING, "test")
        assert False, "Should have raised VoiceStateMachineError"
    except VoiceStateMachineError as e:
        assert "READY -> LISTENING" in str(e)


def test_cancellation_from_arming():
    """Test cancellation from ARMING state."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.cancel("user_cancelled")
    assert sm.state == VoiceSessionState.CANCELLING


def test_cancellation_from_listening():
    """Test cancellation from LISTENING state."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.cancel("user_cancelled")
    assert sm.state == VoiceSessionState.CANCELLING


def test_cancellation_from_processing():
    """Test cancellation from PROCESSING state."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.cancel("user_cancelled")
    assert sm.state == VoiceSessionState.CANCELLING


def test_cancellation_from_speaking():
    """Test cancellation from SPEAKING state."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.transition(VoiceSessionState.READY, "test")
    sm.transition(VoiceSessionState.SPEAKING, "test")
    sm.cancel("user_cancelled")
    assert sm.state == VoiceSessionState.CANCELLING


def test_cancellation_from_idle_rejected():
    """Test that cancellation from IDLE is rejected."""
    sm = VoiceSessionStateMachine("test-session")
    try:
        sm.cancel("user_cancelled")
        assert False, "Should have raised VoiceStateMachineError"
    except VoiceStateMachineError as e:
        assert "IDLE" in str(e)


def test_cancellation_from_completed_rejected():
    """Test that cancellation from COMPLETED is rejected."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.transition(VoiceSessionState.READY, "test")
    sm.transition(VoiceSessionState.SPEAKING, "test")
    sm.transition(VoiceSessionState.COMPLETED, "test")
    try:
        sm.cancel("user_cancelled")
        assert False, "Should have raised VoiceStateMachineError"
    except VoiceStateMachineError as e:
        assert "COMPLETED" in str(e)


def test_fail_transition():
    """Test transition to ERROR state."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.fail("provider_error")
    assert sm.state == VoiceSessionState.ERROR
    assert sm.error_reason == "provider_error"


def test_error_to_idle():
    """Test ERROR -> IDLE transition."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.fail("provider_error")
    sm.transition(VoiceSessionState.IDLE, "reset")
    assert sm.state == VoiceSessionState.IDLE
    assert sm.error_reason is None


def test_complete_flow():
    """Test complete flow: READY -> SPEAKING -> COMPLETED -> IDLE."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.transition(VoiceSessionState.TRANSCRIBING, "test")
    sm.transition(VoiceSessionState.PROCESSING, "test")
    sm.transition(VoiceSessionState.READY, "test")
    sm.transition(VoiceSessionState.SPEAKING, "test")
    sm.complete()
    assert sm.state == VoiceSessionState.IDLE


def test_reset_from_active_state():
    """Test forced reset from active state."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test")
    sm.transition(VoiceSessionState.LISTENING, "test")
    sm.reset()
    assert sm.state == VoiceSessionState.IDLE


def test_unique_session_ids():
    """Test that generated session IDs are unique."""
    ids = {generate_session_id() for _ in range(100)}
    assert len(ids) == 100


def test_session_id_in_transition():
    """Test that session ID is recorded in transitions."""
    session_id = "test-123"
    sm = VoiceSessionStateMachine(session_id)
    sm.transition(VoiceSessionState.ARMING, "test")
    history = sm.history
    assert len(history) == 1
    assert history[0].session_id == session_id
    assert history[0].from_state == VoiceSessionState.IDLE
    assert history[0].to_state == VoiceSessionState.ARMING


def test_can_transition():
    """Test can_transition method."""
    sm = VoiceSessionStateMachine("test-session")
    assert sm.can_transition(VoiceSessionState.ARMING)
    assert not sm.can_transition(VoiceSessionState.LISTENING)
    sm.transition(VoiceSessionState.ARMING, "test")
    assert sm.can_transition(VoiceSessionState.LISTENING)
    assert sm.can_transition(VoiceSessionState.CANCELLING)


def test_history_records_all_transitions():
    """Test that history records all transitions."""
    sm = VoiceSessionStateMachine("test-session")
    sm.transition(VoiceSessionState.ARMING, "test1")
    sm.transition(VoiceSessionState.LISTENING, "test2")
    sm.transition(VoiceSessionState.CANCELLING, "test3")
    sm.transition(VoiceSessionState.COMPLETED, "test4")
    sm.transition(VoiceSessionState.IDLE, "test5")
    history = sm.history
    assert len(history) == 5
    assert history[0].from_state == VoiceSessionState.IDLE
    assert history[0].to_state == VoiceSessionState.ARMING
    assert history[4].to_state == VoiceSessionState.IDLE


def test_transition_callback():
    """Test that transition callback is invoked."""
    callback_called = []
    def on_transition(t: StateTransition):
        callback_called.append(t)
    
    sm = VoiceSessionStateMachine("test-session", on_transition=on_transition)
    sm.transition(VoiceSessionState.ARMING, "test")
    assert len(callback_called) == 1
    assert callback_called[0].from_state == VoiceSessionState.IDLE
    assert callback_called[0].to_state == VoiceSessionState.ARMING
"""Voice Session State Machine for JARVIS.

Implements a validated state machine for voice session lifecycle management.
Required states:
1. IDLE
2. ARMING
3. LISTENING
4. PROCESSING
5. TRANSCRIBING
6. READY
7. SPEAKING
8. CANCELLING
9. COMPLETED
10. ERROR
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Dict, List, Optional, Set
import uuid


class VoiceSessionState(Enum):
    IDLE = "IDLE"
    ARMING = "ARMING"
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    TRANSCRIBING = "TRANSCRIBING"
    READY = "READY"
    SPEAKING = "SPEAKING"
    CANCELLING = "CANCELLING"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"


# Valid forward transitions for the voice session state machine
# Each state defines which states it can legally transition to
_VALID_TRANSITIONS: Dict[VoiceSessionState, Set[VoiceSessionState]] = {
    VoiceSessionState.IDLE: {
        VoiceSessionState.ARMING,
        VoiceSessionState.ERROR,
    },
    VoiceSessionState.ARMING: {
        VoiceSessionState.LISTENING,
        VoiceSessionState.CANCELLING,
        VoiceSessionState.ERROR,
        VoiceSessionState.IDLE,
    },
    VoiceSessionState.LISTENING: {
        VoiceSessionState.TRANSCRIBING,
        VoiceSessionState.CANCELLING,
        VoiceSessionState.ERROR,
        VoiceSessionState.IDLE,
    },
    VoiceSessionState.TRANSCRIBING: {
        VoiceSessionState.PROCESSING,
        VoiceSessionState.CANCELLING,
        VoiceSessionState.ERROR,
        VoiceSessionState.IDLE,
    },
    VoiceSessionState.PROCESSING: {
        VoiceSessionState.READY,
        VoiceSessionState.CANCELLING,
        VoiceSessionState.ERROR,
        VoiceSessionState.IDLE,
    },
    VoiceSessionState.READY: {
        VoiceSessionState.SPEAKING,
        VoiceSessionState.CANCELLING,
        VoiceSessionState.COMPLETED,
        VoiceSessionState.ERROR,
        VoiceSessionState.IDLE,
    },
    VoiceSessionState.SPEAKING: {
        VoiceSessionState.COMPLETED,
        VoiceSessionState.CANCELLING,
        VoiceSessionState.ERROR,
        VoiceSessionState.IDLE,
    },
    VoiceSessionState.CANCELLING: {
        VoiceSessionState.COMPLETED,
        VoiceSessionState.ERROR,
        VoiceSessionState.IDLE,
    },
    VoiceSessionState.COMPLETED: {
        VoiceSessionState.IDLE,
    },
    VoiceSessionState.ERROR: {
        VoiceSessionState.IDLE,
    },
}

# States that are considered "active" (not terminal)
_ACTIVE_STATES: Set[VoiceSessionState] = {
    VoiceSessionState.ARMING,
    VoiceSessionState.LISTENING,
    VoiceSessionState.TRANSCRIBING,
    VoiceSessionState.PROCESSING,
    VoiceSessionState.READY,
    VoiceSessionState.SPEAKING,
    VoiceSessionState.CANCELLING,
}

# States from which cancellation is allowed
_CANCELLABLE_STATES: Set[VoiceSessionState] = {
    VoiceSessionState.ARMING,
    VoiceSessionState.LISTENING,
    VoiceSessionState.TRANSCRIBING,
    VoiceSessionState.PROCESSING,
    VoiceSessionState.READY,
    VoiceSessionState.SPEAKING,
}


class VoiceStateMachineError(Exception):
    """Raised when an invalid state transition is attempted."""
    pass


@dataclass
class StateTransition:
    """Record of a state transition."""
    from_state: VoiceSessionState
    to_state: VoiceSessionState
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    session_id: str = ""
    reason: str = ""


class VoiceSessionStateMachine:
    """Validated state machine for voice session lifecycle.
    
    Thread-safe implementation with transition validation and event callbacks.
    """
    
    def __init__(self, session_id: str, on_transition: Optional[Callable[[StateTransition], None]] = None) -> None:
        self._session_id = session_id
        self._state = VoiceSessionState.IDLE
        self._lock = threading.RLock()
        self._on_transition = on_transition
        self._history: List[StateTransition] = []
        self._error_reason: Optional[str] = None
    
    @property
    def session_id(self) -> str:
        return self._session_id
    
    @property
    def state(self) -> VoiceSessionState:
        with self._lock:
            return self._state
    
    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._state in _ACTIVE_STATES
    
    @property
    def is_cancellable(self) -> bool:
        with self._lock:
            return self._state in _CANCELLABLE_STATES
    
    @property
    def is_terminal(self) -> bool:
        with self._lock:
            return self._state in {VoiceSessionState.COMPLETED, VoiceSessionState.ERROR, VoiceSessionState.IDLE}
    
    @property
    def error_reason(self) -> Optional[str]:
        with self._lock:
            return self._error_reason
    
    @property
    def history(self) -> List[StateTransition]:
        with self._lock:
            return list(self._history)
    
    def transition(self, new_state: VoiceSessionState, reason: str = "") -> None:
        """Attempt to transition to a new state.
        
        Args:
            new_state: The target state
            reason: Optional reason for the transition
            
        Raises:
            VoiceStateMachineError: If the transition is invalid
        """
        with self._lock:
            current = self._state
            
            # Check if transition is valid
            valid_targets = _VALID_TRANSITIONS.get(current, set())
            if new_state not in valid_targets:
                raise VoiceStateMachineError(
                    f"Invalid voice session transition for session {self._session_id}: "
                    f"{current.value} -> {new_state.value}"
                )
            
            # Record transition
            transition = StateTransition(
                from_state=current,
                to_state=new_state,
                session_id=self._session_id,
                reason=reason,
            )
            self._state = new_state
            self._history.append(transition)
            
            # Clear error reason on successful transitions out of ERROR
            if current == VoiceSessionState.ERROR and new_state != VoiceSessionState.ERROR:
                self._error_reason = None
            
            # Set error reason when entering ERROR state
            if new_state == VoiceSessionState.ERROR and reason:
                self._error_reason = reason
        
        # Call callback outside lock
        if self._on_transition:
            try:
                self._on_transition(transition)
            except Exception:
                # Callback errors must not corrupt state machine
                pass
    
    def cancel(self, reason: str = "user_cancelled") -> None:
        """Request cancellation from any cancellable state.
        
        Args:
            reason: Reason for cancellation
            
        Raises:
            VoiceStateMachineError: If current state is not cancellable
        """
        with self._lock:
            if not self.is_cancellable:
                raise VoiceStateMachineError(
                    f"Cannot cancel session {self._session_id} from state {self._state.value}"
                )
        self.transition(VoiceSessionState.CANCELLING, reason)
    
    def fail(self, reason: str) -> None:
        """Transition to ERROR state with a reason.
        
        Can be called from any state.
        """
        with self._lock:
            current = self._state
            if current == VoiceSessionState.ERROR:
                self._error_reason = reason
                return
        
        # ERROR is reachable from all states per _VALID_TRANSITIONS
        self.transition(VoiceSessionState.ERROR, reason)
    
    def complete(self) -> None:
        """Transition to COMPLETED then IDLE."""
        with self._lock:
            current = self._state
            if current == VoiceSessionState.COMPLETED:
                return
            if current not in {VoiceSessionState.SPEAKING, VoiceSessionState.READY, VoiceSessionState.CANCELLING}:
                raise VoiceStateMachineError(
                    f"Cannot complete session {self._session_id} from state {current.value}"
                )
        
        self.transition(VoiceSessionState.COMPLETED, "completed")
        self.transition(VoiceSessionState.IDLE, "reset_after_completion")
    
    def reset(self) -> None:
        """Force reset to IDLE (for error recovery)."""
        with self._lock:
            if self._state == VoiceSessionState.IDLE:
                return
            current = self._state
        self.transition(VoiceSessionState.IDLE, f"forced_reset_from_{current.value}")
    
    def can_transition(self, new_state: VoiceSessionState) -> bool:
        """Check if a transition is valid without performing it."""
        with self._lock:
            return new_state in _VALID_TRANSITIONS.get(self._state, set())


def generate_session_id() -> str:
    """Generate a unique session ID."""
    return uuid.uuid4().hex[:16]
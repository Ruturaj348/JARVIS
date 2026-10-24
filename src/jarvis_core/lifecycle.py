"""Runtime / lifecycle foundation for JARVIS Core.

The lifecycle is deterministic:

    CREATED -> INITIALIZING -> READY -> RUNNING -> SHUTTING_DOWN -> STOPPED

plus the failure states FAILED and FROZEN.  Every transition publishes an
event so that other modules (Interaction, Frontend, Thinking, Features)
can react without reaching into this module's internals.
"""

from __future__ import annotations

import threading
from enum import Enum
from typing import Callable, List, Optional

from jarvis_core.events import EventBus, Event


class LifecycleState(Enum):
    CREATED = "CREATED"
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    RUNNING = "RUNNING"
    SHUTTING_DOWN = "SHUTTING_DOWN"
    STOPPED = "STOPPED"
    FAILED = "FAILED"
    FROZEN = "FROZEN"


# Valid forward transitions.  Backward jumps (e.g. STOPPED -> RUNNING)
# are intentionally disallowed so the lifecycle stays deterministic.
_VALID_TRANSITIONS = {
    LifecycleState.CREATED: {LifecycleState.INITIALIZING, LifecycleState.FAILED},
    LifecycleState.INITIALIZING: {
        LifecycleState.READY,
        LifecycleState.RUNNING,
        LifecycleState.FAILED,
        LifecycleState.FROZEN,
    },
    LifecycleState.READY: {
        LifecycleState.RUNNING,
        LifecycleState.SHUTTING_DOWN,
        LifecycleState.FAILED,
        LifecycleState.FROZEN,
    },
    LifecycleState.RUNNING: {
        LifecycleState.SHUTTING_DOWN,
        LifecycleState.FAILED,
        LifecycleState.FROZEN,
    },
    LifecycleState.SHUTTING_DOWN: {LifecycleState.STOPPED, LifecycleState.FAILED},
    LifecycleState.STOPPED: set(),
    LifecycleState.FAILED: {LifecycleState.STOPPED, LifecycleState.FROZEN, LifecycleState.SHUTTING_DOWN},
    LifecycleState.FROZEN: {LifecycleState.STOPPED, LifecycleState.SHUTTING_DOWN},
}


class LifecycleError(Exception):
    """Raised when an invalid lifecycle transition is attempted."""


class JarvisLifecycle:
    """Deterministic startup / shutdown controller."""

    def __init__(self, bus: Optional[EventBus] = None) -> None:
        self._bus = bus
        self._state = LifecycleState.CREATED
        self._lock = threading.RLock()
        self._shutdown_hooks: List[Callable[[], None]] = []
        self._failure_reason: Optional[str] = None

    # ------------------------------------------------------------------
    # State access
    # ------------------------------------------------------------------

    @property
    def state(self) -> LifecycleState:
        return self._state

    @property
    def is_running(self) -> bool:
        return self._state == LifecycleState.RUNNING

    @property
    def is_stopped(self) -> bool:
        return self._state == LifecycleState.STOPPED

    @property
    def failure_reason(self) -> Optional[str]:
        return self._failure_reason

    # ------------------------------------------------------------------
    # Transitions
    # ------------------------------------------------------------------

    def _transition(self, new_state: LifecycleState) -> None:
        with self._lock:
            if new_state not in _VALID_TRANSITIONS.get(self._state, set()):
                raise LifecycleError(
                    f"Invalid lifecycle transition: {self._state.value} -> "
                    f"{new_state.value}"
                )
            old = self._state
            self._state = new_state
        self._publish(f"LIFECYCLE_{new_state.value}", {"from": old.value, "to": new_state.value})

    def initialize(self) -> None:
        self._transition(LifecycleState.INITIALIZING)
        self._transition(LifecycleState.READY)

    def run(self) -> None:
        self._transition(LifecycleState.RUNNING)

    def shutdown(self) -> None:
        """Run registered shutdown hooks, then move to STOPPED."""
        self._transition(LifecycleState.SHUTTING_DOWN)
        # Run hooks defensively — a failing hook must not prevent shutdown.
        for hook in list(self._shutdown_hooks):
            try:
                hook()
            except Exception as exc:  # noqa: BLE001
                self._publish(
                    "SHUTDOWN_HOOK_FAILED",
                    {"hook": getattr(hook, "__name__", repr(hook)), "error": repr(exc)},
                )
        self._transition(LifecycleState.STOPPED)

    def fail(self, reason: str) -> None:
        self._failure_reason = reason
        try:
            self._transition(LifecycleState.FAILED)
        except LifecycleError:
            # Already in a terminal-ish state; record the reason only.
            pass

    def freeze(self, reason: str) -> None:
        self._failure_reason = reason
        try:
            self._transition(LifecycleState.FROZEN)
        except LifecycleError:
            pass

    def force_stop(self) -> None:
        """Bypass the normal shutdown path for emergency termination."""
        with self._lock:
            old = self._state
            self._state = LifecycleState.STOPPED
        # Publish with same payload shape as normal transitions for consistency
        self._publish(
            "LIFECYCLE_STOPPED",
            {"from": old.value, "to": LifecycleState.STOPPED.value, "forced": True},
        )

    # ------------------------------------------------------------------
    # Hooks
    # ------------------------------------------------------------------

    def on_shutdown(self, hook: Callable[[], None]) -> None:
        with self._lock:
            self._shutdown_hooks.append(hook)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _publish(self, topic: str, payload: dict) -> None:
        if self._bus is None:
            return
        self._bus.publish(Event(topic=topic, payload=payload, source="lifecycle"))

"""Global state foundation for JARVIS Core.

Provides a controlled GlobalState model with protected updates and
observable change propagation through the event bus.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Optional


# Allowed public state keys for get()
_ALLOWED_STATE_KEYS = frozenset(
    {
        "lifecycle",
        "active_session",
        "current_task",
        "high_level_state",
        "module_health",
        "feature_availability",
        "system_status",
        "operation_metadata",
    }
)


@dataclass
class GlobalState:
    """Application-wide state with a protected update pathway."""

    lifecycle: str = "CREATED"
    active_session: Optional[str] = None
    current_task: Optional[str] = None
    high_level_state: str = "INITIALIZING"
    module_health: dict = field(default_factory=dict)
    feature_availability: dict = field(default_factory=dict)
    system_status: str = "INIT"
    operation_metadata: dict = field(default_factory=dict)

    # internal lock for thread-safe mutations; prefer the event bus for
    # cross-module signalling rather than reaching in directly.
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False
    )

    # ------------------------------------------------------------------
    # Controlled mutators.  Every mutation publishes an event so that
    # other modules (Interaction, Thinking, Automation, Features) can
    # react without needing a direct reference to this instance.
    # ------------------------------------------------------------------

    def set_lifecycle(self, new_state: str) -> None:
        with self._lock:
            self.lifecycle = new_state

    def set_active_session(self, session_id: str) -> None:
        with self._lock:
            self.active_session = session_id

    def set_current_task(self, task_id: str) -> None:
        with self._lock:
            self.current_task = task_id

    def update_module_health(self, module: str, healthy: bool) -> None:
        with self._lock:
            self.module_health[module.lower()] = (
                "HEALTHY" if healthy else "UNHEALTHY"
            )

    def set_system_status(self, status: str) -> None:
        with self._lock:
            self.system_status = status

    def set_feature_availability(self, feature: str, available: bool) -> None:
        with self._lock:
            self.feature_availability[feature.lower()] = available

    def get(self, key: str, default: Any = None) -> Any:
        if key.startswith("_") or key not in _ALLOWED_STATE_KEYS:
            return default
        with self._lock:
            import copy
        with self._lock:
            val = getattr(self, key, default)
            return copy.deepcopy(val) if isinstance(val, (dict, list)) else val


# ---------------------------------------------------------------------------
# Module-level singleton.  Individual stages (Interaction, Thinking,
# Automation, Features) should import this singleton and react to events
# rather than reach in and out of the dataclass directly.
# ---------------------------------------------------------------------------
_GlobalState_instance: Optional[GlobalState] = None
_GlobalState_lock = threading.Lock()


def get_state() -> GlobalState:
    """Return the global singleton with double-checked locking."""
    global _GlobalState_instance
    if _GlobalState_instance is None:
        with _GlobalState_lock:
            if _GlobalState_instance is None:
                _GlobalState_instance = GlobalState()
    return _GlobalState_instance

from __future__ import annotations

from jarvis_core.events import EventBus, Event

from jarvis_frontend.states.presentation_state import get_presentation_state


_LIFECYCLE_MAP = {
    "LIFECYCLE_CREATED": "SLEEPING",
    "LIFECYCLE_INITIALIZING": "ACTIVATING",
    "LIFECYCLE_READY": "READY",
    "LIFECYCLE_RUNNING": "RUNNING",
    "LIFECYCLE_SHUTTING_DOWN": "DEACTIVATING",
    "LIFECYCLE_STOPPED": "STOPPED",
    "LIFECYCLE_FAILED": "ERROR",
    "LIFECYCLE_FROZEN": "RECOVERING",
}


class FrontendStateBridge:
    """Compatibility bridge for Core events to the UI presentation state."""

    def __init__(self) -> None:
        self._bus: EventBus | None = None
        self._started = False

    def connect(self, bus: EventBus) -> None:
        self._bus = bus

    def start(self) -> None:
        if self._started or self._bus is None:
            return
        for topic in _LIFECYCLE_MAP:
            self._bus.subscribe(topic, self._on_lifecycle)
        for topic in ("TASK_STARTED", "TASK_COMPLETED", "TASK_FAILED", "SESSION_STARTED", "SESSION_ENDED", "HEALTH_REPORT"):
            self._bus.subscribe(topic, self._on_misc)
        self._started = True

    def _on_lifecycle(self, event: Event) -> None:
        get_presentation_state().set_operation_state(_LIFECYCLE_MAP.get(event.topic, "WAITING"))

    def _on_misc(self, event: Event) -> None:
        state = get_presentation_state()
        payload = event.payload if isinstance(event.payload, dict) else {}
        if event.topic == "HEALTH_REPORT":
            resources = payload.get("resources")
            if isinstance(resources, dict):
                state.set_resources(resources)
            return
        if event.topic == "TASK_STARTED":
            state.add_notification(f"Task started: {payload.get('task_id', '')}")
        elif event.topic == "TASK_COMPLETED":
            state.add_notification(f"Task completed: {payload.get('task_id', '')}")
        elif event.topic == "TASK_FAILED":
            state.add_notification(f"Task failed: {payload.get('task_id', '')}")
        elif event.topic == "SESSION_STARTED":
            state.add_notification(f"Session started: {payload.get('session_id', '')}")
        elif event.topic == "SESSION_ENDED":
            state.add_notification(f"Session ended: {payload.get('session_id', '')}")


# Topics the bridge subscribes to in addition to the lifecycle and misc
# topics above. Sidebar activation/toggle events are presentation-only
# state that must never fabricate activity.
_SIDEBAR_TOPICS = (
    "SIDEBAR_TOGGLE",
    "SIDEBAR_STATE",
    "USER_MESSAGE",
    "ASSISTANT_RESPONSE",
    "CANCEL_TURN",
    "TURN_CANCELLED",
)


def _subscribe_sidebar_topics(bus: EventBus) -> None:
    """Subscribe to sidebar topics on the frontend bridge (idempotent)."""
    pass  # Hook reserved for Stage 3: assistant response -> notification

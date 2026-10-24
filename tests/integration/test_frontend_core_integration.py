"""Integration tests: Core → Frontend state flow.

Hermetic — no desktop interaction, no real automation, no voice.
"""

from __future__ import annotations

import sys
from pathlib import Path

_src = Path(__file__).resolve().parent.parent.parent / "src"
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

from jarvis_core import EventBus, Event
from jarvis_core.lifecycle import LifecycleState, JarvisLifecycle
from jarvis_frontend.integration.state_integration import FrontendStateBridge
from jarvis_frontend.states.presentation_state import (
    get_presentation_state,
    OperationState,
)


def test_lifecycle_events_update_presentation_state():
    """LIFECYCLE events should map to frontend operation states."""
    bridge = FrontendStateBridge()
    bus = EventBus()
    bridge.connect(bus)
    bridge.start()

    bus.publish(Event(topic="LIFECYCLE_INITIALIZING", payload={"from": "CREATED", "to": "INITIALIZING"}))
    assert get_presentation_state().operation_state == "ACTIVATING"

    bus.publish(Event(topic="LIFECYCLE_READY", payload={"from": "INITIALIZING", "to": "READY"}))
    assert get_presentation_state().operation_state == "READY"

    bus.publish(Event(topic="LIFECYCLE_RUNNING", payload={"from": "READY", "to": "RUNNING"}))
    assert get_presentation_state().operation_state == "RUNNING"

    bus.publish(Event(topic="LIFECYCLE_FAILED", payload={"from": "RUNNING", "to": "FAILED"}))
    assert get_presentation_state().operation_state == "ERROR"

    bus.publish(Event(topic="LIFECYCLE_FROZEN", payload={"from": "RUNNING", "to": "FROZEN"}))
    assert get_presentation_state().operation_state == "RECOVERING"

    bus.publish(Event(topic="LIFECYCLE_SHUTTING_DOWN", payload={"from": "RUNNING", "to": "SHUTTING_DOWN"}))
    assert get_presentation_state().operation_state == "DEACTIVATING"

    bus.publish(Event(topic="LIFECYCLE_STOPPED", payload={"from": "SHUTTING_DOWN", "to": "STOPPED"}))
    assert get_presentation_state().operation_state == "STOPPED"


def test_task_events_emit_notifications():
    """TASK events should trigger notification display."""
    bridge = FrontendStateBridge()
    bus = EventBus()
    bridge.connect(bus)
    bridge.start()

    state = get_presentation_state()
    state.clear_notifications()

    bus.publish(Event(topic="TASK_STARTED", payload={"task_id": "task-1"}))
    assert any("task-1" in n for n in state.notifications)

    state.clear_notifications()
    bus.publish(Event(topic="TASK_COMPLETED", payload={"task_id": "task-2"}))
    assert any("task-2" in n for n in state.notifications)

    state.clear_notifications()
    bus.publish(Event(topic="TASK_FAILED", payload={"task_id": "task-3"}))
    assert any("task-3" in n for n in state.notifications)


def test_health_report_updates_resources():
    """HEALTH_REPORT events with resources payload should update resource display."""
    bridge = FrontendStateBridge()
    bus = EventBus()
    bridge.connect(bus)
    bridge.start()

    state = get_presentation_state()
    bus.publish(Event(topic="HEALTH_REPORT", payload={"resources": {"cpu": 45.0, "ram": 60.0, "gpu": 10.0, "battery": 80.0}}))
    assert state.resources.cpu == 45.0
    assert state.resources.ram == 60.0
    assert state.resources.gpu == 10.0
    assert state.resources.battery == 80.0


def test_session_events_emit_notifications():
    """SESSION events should trigger notification display."""
    bridge = FrontendStateBridge()
    bus = EventBus()
    bridge.connect(bus)
    bridge.start()

    state = get_presentation_state()
    state.clear_notifications()

    bus.publish(Event(topic="SESSION_STARTED", payload={"session_id": "sess-1"}))
    assert any("Session started" in n for n in state.notifications)

    state.clear_notifications()
    bus.publish(Event(topic="SESSION_ENDED", payload={"session_id": "sess-1"}))
    assert any("Session ended" in n for n in state.notifications)


def test_bridge_isolates_handler_errors():
    """A failing handler must not corrupt the bus or break other handlers."""
    bridge = FrontendStateBridge()
    bus = EventBus()
    bridge.connect(bus)
    bridge.start()

    def bad_handler(event):
        raise RuntimeError("boom")

    bus.subscribe("LIFECYCLE_RUNNING", bad_handler)
    bus.publish(Event(topic="LIFECYCLE_RUNNING", payload={"from": "READY", "to": "RUNNING"}))

    # The bridge's own handler should still have run
    assert get_presentation_state().operation_state == "RUNNING"

    # The error should be recorded
    assert len(bus.handler_errors) >= 1
    assert "boom" in bus.handler_errors[0]["error"]
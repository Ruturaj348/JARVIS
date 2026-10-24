"""Unit tests for JARVIS Core GlobalState (Stage 0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core.state import GlobalState, get_state


def test_defaults():
    s = GlobalState()
    assert s.lifecycle == "CREATED"
    assert s.active_session is None
    assert s.current_task is None
    assert s.high_level_state == "INITIALIZING"
    assert s.system_status == "INIT"


def test_set_lifecycle():
    s = GlobalState()
    s.set_lifecycle("RUNNING")
    assert s.lifecycle == "RUNNING"


def test_set_active_session():
    s = GlobalState()
    s.set_active_session("sess-1")
    assert s.active_session == "sess-1"


def test_set_current_task():
    s = GlobalState()
    s.set_current_task("task-1")
    assert s.current_task == "task-1"


def test_module_health():
    s = GlobalState()
    s.update_module_health("Interaction", True)
    assert s.module_health["interaction"] == "HEALTHY"
    s.update_module_health("Interaction", False)
    assert s.module_health["interaction"] == "UNHEALTHY"


def test_feature_availability():
    s = GlobalState()
    s.set_feature_availability("browser", True)
    assert s.feature_availability["browser"] is True


def test_get():
    s = GlobalState()
    assert s.get("lifecycle") == "CREATED"
    assert s.get("nonexistent", "default") == "default"


def test_singleton():
    s1 = get_state()
    s2 = get_state()
    assert s1 is s2

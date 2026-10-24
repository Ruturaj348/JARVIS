"""Regression tests for the Stage 0 audit fixes."""

import sys, os, pytest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core.state import GlobalState
from jarvis_core.health import HealthRegistry, HealthReport
from jarvis_core.logging import mask_sensitive
from jarvis_core.lifecycle import JarvisLifecycle, LifecycleState


def test_state_get_does_not_leak_mutable():
    s = GlobalState()
    s.update_module_health("x", True)
    snap = s.get("module_health")
    snap["y"] = "CORRUPTED"
    assert s.get("module_health") == {"x": "HEALTHY"}


def test_state_get_rejects_private_keys():
    s = GlobalState()
    assert s.get("_lock", "default") == "default"
    assert s.get("nonexistent", "default") == "default"


def test_health_report_has_timestamp():
    reg = HealthRegistry()
    reg.register("ok", lambda: HealthReport(status="HEALTHY"))
    rep = reg.report()
    assert rep.timestamp != ""
    assert "T" in rep.timestamp


def test_logging_nested_mask():
    """mask_sensitive redacts sensitive keys and secret-like values, preserving others.

    Per bug #2: only the sensitive key's value is replaced; sibling keys are kept.
    """
    data = {
        "items": [
            {"api_key": "secret123"},
            "sk-abc123",
            "normal_value"
        ]
    }
    masked = mask_sensitive(data)
    # items[0] is a dict with api_key key -> only that key's value redacted
    assert masked["items"][0] == {"api_key": "[REDACTED]"}
    # items[1] has sk- pattern -> redacted
    assert masked["items"][1] == "[REDACTED]"
    # items[2] is normal -> preserved
    assert masked["items"][2] == "normal_value"


def test_lifecycle_is_running_semantics():
    lc = JarvisLifecycle()
    assert lc.is_running is False
    lc.initialize()
    assert lc.state == LifecycleState.READY
    assert lc.is_running is False  # READY is not RUNNING
    lc.run()
    assert lc.state == LifecycleState.RUNNING
    assert lc.is_running is True

"""Unit tests specifically covering the bug fixes (Stage 0)."""

import sys, os
import pytest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core.config import ConfigLoader
from jarvis_core.state import GlobalState
from jarvis_core.health import HealthRegistry, HealthReport
from jarvis_core.registry import FeatureRegistry, Feature
from jarvis_core.logging import mask_sensitive
from jarvis_core.lifecycle import JarvisLifecycle, LifecycleState
import jarvis_core


def test_bug1_config_loader_respects_path(tmp_path):
    """Bug 1: ConfigLoader.load(path) reads from file or raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        ConfigLoader.load(str(tmp_path / "nonexistent.yaml"))

    cfg_file = tmp_path / "test_config.yaml"
    cfg_file.write_text("runtime:\n  env: test\n", encoding="utf-8")
    cfg = ConfigLoader.load(str(cfg_file))
    assert cfg.runtime == {"env": "test"}


def test_bug2_global_state_get_restricted():
    """Bug 2: GlobalState.get() prevents arbitrary attribute / private field access."""
    s = GlobalState()
    assert s.get("_lock", "default") == "default"
    assert s.get("non_existent_attr", "default") == "default"
    assert s.get("lifecycle") == "CREATED"


def test_bug3_health_report_consistency():
    """Bug 3: Empty HealthRegistry reports UNKNOWN with checks_count=0."""
    reg = HealthRegistry()
    rep = reg.report()
    assert rep.status == "UNKNOWN"
    assert rep.checks_count == 0


def test_bug4_check_health_normalization():
    """Bug 4: check_health() returns normalized uppercase health status."""
    reg = FeatureRegistry()
    f = Feature(name="f1", health="healthy")
    reg.register(f)
    assert reg.check_health("f1") == "HEALTHY"


def test_bug6_mask_sensitive_values():
    """Bug 6: mask_sensitive() redacts the sensitive key's value, preserving sibling keys.

    - Keys in _SENSITIVE_KEYS have their values redacted.
    - String values matching secret patterns are redacted regardless of key name.
    - Non-sensitive keys with non-secret values are preserved.
    """
    # A dict with a sensitive key: only that key's value is redacted
    data = {
        "custom_field": "sk-1234567890secretkey",
        "normal_field": "hello_world",
        "api_key": "some_value"
    }
    masked = mask_sensitive(data)
    # custom_field has sk- pattern -> redacted
    # api_key is a sensitive key -> redacted
    # normal_field is preserved
    assert masked["custom_field"] == "[REDACTED]"  # value matches sk- pattern
    assert masked["normal_field"] == "hello_world"  # preserved
    assert masked["api_key"] == "[REDACTED]"  # sensitive key

    # A dict without sensitive keys, but with secret-like values
    data2 = {
        "custom_field": "sk-1234567890secretkey",
        "normal_field": "hello_world"
    }
    masked2 = mask_sensitive(data2)
    assert masked2["custom_field"] == "[REDACTED]"  # value matches sk- pattern
    assert masked2["normal_field"] == "hello_world"  # preserved


def test_bug9_force_stop_event_payload():
    """Bug 9: force_stop() includes consistent payload keys (from, to, forced)."""
    from jarvis_core.events import EventBus
    bus = EventBus()
    payloads = []
    bus.subscribe("LIFECYCLE_STOPPED", lambda e: payloads.append(e.payload))

    lc = JarvisLifecycle(bus=bus)
    lc.initialize()
    lc.force_stop()

    assert len(payloads) == 1
    assert payloads[0]["from"] == "READY"
    assert payloads[0]["to"] == "STOPPED"
    assert payloads[0]["forced"] is True


def test_bug10_boundaries_not_in_all():
    """Bug 10: 'boundaries' is not exported in jarvis_core.__all__."""
    assert "boundaries" not in jarvis_core.__all__

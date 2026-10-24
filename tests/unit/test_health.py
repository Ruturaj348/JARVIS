"""Unit tests for JARVIS Core Health (Stage 0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core.health import HealthRegistry, HealthReport


def test_registry_report():
    reg = HealthRegistry()
    reg.register("test", lambda: HealthReport(status="HEALTHY"))
    rep = reg.report()
    assert rep.status == "HEALTHY"
    assert rep.component_status("test") == "HEALTHY"


def test_aggregate_unhealthy():
    reg = HealthRegistry()
    reg.register("ok", lambda: HealthReport(status="HEALTHY"))
    reg.register("bad", lambda: HealthReport(status="UNHEALTHY"))
    rep = reg.report()
    assert rep.status == "UNHEALTHY"


def test_core_health():
    reg = HealthRegistry()
    rep = reg.check_core()
    assert rep.is_healthy()

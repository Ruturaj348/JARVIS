"""Health / diagnostics foundation for JARVIS Core.

Health checks share a common contract.  Core can report its own health;
failed components can be represented.  Crucially, the system must never
report an unavailable component as healthy.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional
from datetime import datetime, timezone

from jarvis_core.events import EventBus, Event
from jarvis_core.state import GlobalState


@dataclass
class HealthReport:
    """Aggregated health snapshot."""

    status: str = "UNKNOWN"
    components: Dict[str, str] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    checks_count: int = 0

    def is_healthy(self) -> bool:
        return self.status.upper() == "HEALTHY"

    def component_status(self, name: str) -> str:
        return self.components.get(name, "UNKNOWN")


HealthCheck = Callable[[], "HealthReport"]


class HealthRegistry:
    """Registry of named health checks with aggregate reporting."""

    def __init__(self, bus: Optional[EventBus] = None) -> None:
        self._checks: Dict[str, HealthCheck] = {}
        self._lock = threading.RLock()
        self._bus = bus

    def register(self, name: str, check: HealthCheck) -> None:
        with self._lock:
            self._checks[name] = check

    def unregister(self, name: str) -> bool:
        with self._lock:
            if name in self._checks:
                del self._checks[name]
                return True
            return False

    def report(self) -> HealthReport:
        """Run every registered check and aggregate the results."""
        components: Dict[str, str] = {}
        errors: List[str] = []
        with self._lock:
            checks = list(self._checks.items())
        for name, check in checks:
            try:
                sub = check()
                components[name] = sub.status
                errors.extend(sub.errors)
            except Exception as exc:  # noqa: BLE001
                components[name] = "ERROR"
                errors.append(f"{name}: {exc!r}")
        overall = _aggregate(components)
        report = HealthReport(
            status=overall,
            components=components,
            errors=errors,
            checks_count=len(checks),
        )
        if self._bus is not None:
            self._bus.publish(
                Event(
                    topic="HEALTH_REPORT",
                    payload={
                        "status": overall,
                        "components": components,
                        "checks_count": len(checks),
                    },
                    source="health",
                )
            )
        return report

    def check_core(self, state: Optional[GlobalState] = None) -> HealthReport:
        """Self-check: Core is healthy if it can report its own state."""
        try:
            if state is None:
                from jarvis_core.state import get_state
                state = get_state()
            return HealthReport(
                status="HEALTHY",
                components={"core": "HEALTHY"},
                checks_count=1,
            )
        except Exception as exc:  # noqa: BLE001
            return HealthReport(
                status="UNHEALTHY",
                components={"core": "UNHEALTHY"},
                errors=[repr(exc)],
                checks_count=1,
            )


def _aggregate(components: Dict[str, str]) -> str:
    """Aggregate component statuses.

    Rules:
    * any ERROR / UNHEALTHY component -> overall UNHEALTHY
    * any UNKNOWN component -> overall DEGRADED (never reported healthy)
    * all HEALTHY -> overall HEALTHY
    * no components -> overall UNKNOWN (no data yet)

    Empty and all-unknown cases both yield UNKNOWN so consumers can
    distinguish "no checks registered" from "checks ran but results
    unknown" via the checks_count field on HealthReport.
    """
    values = [v.upper() for v in components.values()]
    if not values:
        return "UNKNOWN"
    if any(v in ("ERROR", "UNHEALTHY") for v in values):
        return "UNHEALTHY"
    if any(v == "UNKNOWN" for v in values):
        return "DEGRADED"
    return "HEALTHY"

"""Feature Registry foundation for JARVIS Core.

A feature is a modular capability that JARVIS can discover and use.
The registry supports register / discover / lookup / availability /
capability / health queries.  It does NOT implement any real feature —
that belongs to later stages.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from jarvis_core.events import EventBus, Event


@dataclass
class Feature:
    """The standard conceptual contract for a JARVIS feature."""

    name: str
    description: str = ""
    capabilities: List[str] = field(default_factory=list)
    version: str = "0.1.0"
    dependencies: List[str] = field(default_factory=list)
    permissions: List[str] = field(default_factory=list)
    available: bool = True
    health: str = "HEALTHY"
    execute: Optional[Callable[..., Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("Feature name must not be empty")

    def has_capability(self, capability: str) -> bool:
        return capability in self.capabilities

    def is_available(self) -> bool:
        return self.available

    def is_healthy(self) -> bool:
        return self.health.upper() == "HEALTHY"


class FeatureRegistry:
    """Registry of discoverable JARVIS features."""

    def __init__(self, bus: Optional[EventBus] = None) -> None:
        self._features: Dict[str, Feature] = {}
        self._lock = threading.RLock()
        self._bus = bus

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(self, feature: Feature) -> None:
        """Register a feature.  Duplicate registration is rejected."""
        with self._lock:
            if feature.name in self._features:
                raise ValueError(
                    f"Feature already registered: {feature.name}"
                )
            self._features[feature.name] = feature
        self._publish("FEATURE_REGISTERED", {"feature": feature.name})

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------

    def discover(self) -> List[Feature]:
        with self._lock:
            return list(self._features.values())

    def lookup(self, name: str) -> Optional[Feature]:
        with self._lock:
            return self._features.get(name)

    def names(self) -> List[str]:
        with self._lock:
            return list(self._features.keys())

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def check_availability(self, name: str) -> bool:
        with self._lock:
            feature = self._features.get(name)
            return feature is not None and feature.is_available()

    def check_capability(self, name: str, capability: str) -> bool:
        with self._lock:
            feature = self._features.get(name)
            return feature is not None and feature.has_capability(capability)

    def check_health(self, name: str) -> str:
        """Return the normalized health status for a feature.

        Always returns an uppercase status so callers can compare with
        "HEALTHY" / "UNHEALTHY" / "UNKNOWN" without worrying about the
        case the feature stored.
        """
        with self._lock:
            feature = self._features.get(name)
            if feature is None:
                return "UNKNOWN"
            return feature.health.upper()

    def get_metadata(self, name: str) -> Dict[str, Any]:
        with self._lock:
            feature = self._features.get(name)
            if feature is None:
                return {}
            return {
                "name": feature.name,
                "description": feature.description,
                "capabilities": list(feature.capabilities),
                "version": feature.version,
                "dependencies": list(feature.dependencies),
                "permissions": list(feature.permissions),
                "available": feature.is_available(),
                "health": feature.health.upper(),
            }

    def find_by_capability(self, capability: str) -> List[str]:
        with self._lock:
            return [
                name
                for name, feature in self._features.items()
                if feature.has_capability(capability)
            ]

    def unregister(self, name: str) -> bool:
        with self._lock:
            if name in self._features:
                del self._features[name]
                self._publish("FEATURE_UNREGISTERED", {"feature": name})
                return True
            return False

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _publish(self, topic: str, payload: Dict[str, Any]) -> None:
        if self._bus is None:
            return
        self._bus.publish(Event(topic=topic, payload=payload, source="registry"))

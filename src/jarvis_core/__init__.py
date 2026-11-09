"""J.A.R.V.I.S. Core / Foundation (Stage 0).

Core is the foundation used by every other part of JARVIS.

Core responsibilities
--------------------
* application startup, shutdown and lifecycle management
* global state
* the event / message system
* configuration
* structured logging
* task / session identifiers
* memory interfaces
* security / authorization interfaces
* feature registration and capability discovery
* common data models and module contracts
* health / status

Core must NOT become a dumping ground for UI code, microphone
implementation, Windows automation implementation, individual business
features, complex reasoning, or arbitrary application-specific logic.

The exact boundaries are recorded in ``jarvis_core.boundaries`` and
enforced by ``scripts/audit_boundaries.py``.
"""

from jarvis_core import boundaries
from jarvis_core.lifecycle import LifecycleState, JarvisLifecycle
from jarvis_core.config import Config, ConfigLoader
from jarvis_core.events import EventBus, Event
from jarvis_core.state import GlobalState
from jarvis_core.registry import Feature, FeatureRegistry
from jarvis_core.health import HealthRegistry, HealthReport

__all__ = [
    "LifecycleState",
    "JarvisLifecycle",
    "Config",
    "ConfigLoader",
    "EventBus",
    "Event",
    "GlobalState",
    "Feature",
    "FeatureRegistry",
    "HealthRegistry",
    "HealthReport",
]

__version__ = "0.2.3"
__stage__ = "0-core-foundation"

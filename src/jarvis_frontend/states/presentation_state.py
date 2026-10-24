from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class OperationState(str, Enum):
    SLEEPING = "SLEEPING"
    ACTIVATING = "ACTIVATING"
    LISTENING = "LISTENING"
    UNDERSTANDING = "UNDERSTANDING"
    THINKING = "THINKING"
    PLANNING = "PLANNING"
    ACTING = "ACTING"
    OBSERVING = "OBSERVING"
    VERIFYING = "VERIFYING"
    WAITING = "WAITING"
    RECOVERING = "RECOVERING"
    ERROR = "ERROR"
    DONE = "DONE"
    READY = "READY"
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    DEACTIVATING = "DEACTIVATING"


@dataclass
class ResourceState:
    cpu: float = 0.0
    ram: float = 0.0
    gpu: float = 0.0
    battery: float = 100.0


@dataclass
class PresentationState:
    operation_state: str = OperationState.SLEEPING.value
    resources: ResourceState = field(default_factory=ResourceState)
    notifications: list[str] = field(default_factory=list)

    def set_operation_state(self, value: str) -> None:
        self.operation_state = str(value)

    def set_resources(self, values: dict[str, Any]) -> None:
        for key in ("cpu", "ram", "gpu", "battery"):
            if key in values:
                setattr(self.resources, key, float(values[key]))

    def add_notification(self, message: str) -> None:
        self.notifications.append(str(message))

    def clear_notifications(self) -> None:
        self.notifications.clear()


_STATE = PresentationState()


def get_presentation_state() -> PresentationState:
    return _STATE

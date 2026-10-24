"""Security foundation for JARVIS Core.

Cross-cutting security models: permissions, authorization decisions,
confirmation policy, action classification, audit events.

Rules:
* Security must be cross-cutting, not buried inside automation.
* Never design around bypassing authentication, authorization, passwords,
  MFA, encryption, or operating-system security.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional


class Permission(Enum):
    READ_SYSTEM = "READ_SYSTEM"
    READ_FILES = "READ_FILES"
    WRITE_FILES = "WRITE_FILES"
    EXECUTE_APP = "EXECUTE_APP"
    NETWORK_ACCESS = "NETWORK_ACCESS"
    CAMERA_ACCESS = "CAMERA_ACCESS"
    MICROPHONE_ACCESS = "MICROPHONE_ACCESS"
    DESTRUCTIVE_ACTION = "DESTRUCTIVE_ACTION"


class ActionClass(Enum):
    SAFE = "SAFE"
    SENSITIVE = "SENSITIVE"
    DESTRUCTIVE = "DESTRUCTIVE"


@dataclass
class AuthorizationDecision:
    authorized: bool
    reason: str
    requires_confirmation: bool = False
    action_class: ActionClass = ActionClass.SAFE


@dataclass
class AuditEvent:
    event_type: str
    actor: str
    target: str
    action: str
    decision: AuthorizationDecision
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


# Keywords that classify an action as destructive.
_DESTRUCTIVE_KEYWORDS = ("delete", "remove", "wipe", "format")


def _is_destructive(action: str) -> bool:
    lowered = action.lower()
    return any(kw in lowered for kw in _DESTRUCTIVE_KEYWORDS)


class SecurityContext:
    """Security context foundation for permission checking."""

    def __init__(self, granted_permissions: Optional[List[Permission]] = None) -> None:
        self._permissions: List[Permission] = list(granted_permissions or [])

    def grant(self, permission: Permission) -> None:
        if permission not in self._permissions:
            self._permissions.append(permission)

    def revoke(self, permission: Permission) -> None:
        if permission in self._permissions:
            self._permissions.remove(permission)

    def has_permission(self, permission: Permission) -> bool:
        return permission in self._permissions

    def authorize(
        self, action: str, permission: Optional[Permission] = None
    ) -> AuthorizationDecision:
        """Decide whether an action is authorized.

        Correct logic:
        1. If a permission is required and missing -> NOT authorized.
        2. If the action is destructive -> authorized only if the
           permission is present, and always requires confirmation.
        3. Otherwise -> authorized, no confirmation needed.
        """
        destructive = _is_destructive(action)

        # Missing permission is always a rejection, regardless of action class.
        if permission is not None and not self.has_permission(permission):
            return AuthorizationDecision(
                authorized=False,
                reason=f"Missing permission {permission.value}",
                requires_confirmation=destructive,
                action_class=ActionClass.DESTRUCTIVE if destructive else ActionClass.SENSITIVE,
            )

        if destructive:
            if not self.has_permission(Permission.DESTRUCTIVE_ACTION):
                return AuthorizationDecision(
                    authorized=False,
                    reason="Missing permission DESTRUCTIVE_ACTION for destructive action",
                    requires_confirmation=True,
                    action_class=ActionClass.DESTRUCTIVE,
                )
            return AuthorizationDecision(
                authorized=True,
                reason="Destructive action authorized but requires confirmation",
                requires_confirmation=True,
                action_class=ActionClass.DESTRUCTIVE,
            )

        return AuthorizationDecision(
            authorized=True,
            reason="Action authorized",
            requires_confirmation=False,
            action_class=ActionClass.SAFE,
        )

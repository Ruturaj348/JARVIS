"""Unit tests for JARVIS Core SecurityContext (Stage 0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core.security import (
    SecurityContext,
    Permission,
    ActionClass,
    AuthorizationDecision,
)


def test_safe_action_authorized():
    """An action with no required permission is safe and authorized."""
    ctx = SecurityContext()
    d = ctx.authorize("view status")
    assert d.authorized is True
    assert d.action_class == ActionClass.SAFE
    assert d.requires_confirmation is False


def test_missing_permission_rejected():
    """An action that requires a permission must be rejected if not granted."""
    ctx = SecurityContext()  # no permissions granted
    d = ctx.authorize("read /etc/shadow", Permission.READ_FILES)
    assert d.authorized is False
    assert "Missing permission" in d.reason
    assert d.action_class == ActionClass.SENSITIVE


def test_delete_without_permission_rejected():
    """A destructive action without the required permission must be rejected."""
    ctx = SecurityContext()
    d = ctx.authorize("delete file", Permission.DESTRUCTIVE_ACTION)
    assert d.authorized is False
    assert d.action_class == ActionClass.DESTRUCTIVE


def test_delete_with_permission_requires_confirmation():
    """A destructive action with permission is authorized BUT requires confirmation."""
    ctx = SecurityContext(granted_permissions=[Permission.DESTRUCTIVE_ACTION])
    d = ctx.authorize("delete file", Permission.DESTRUCTIVE_ACTION)
    assert d.authorized is True
    assert d.requires_confirmation is True
    assert d.action_class == ActionClass.DESTRUCTIVE


def test_grant_revoke():
    """Permissions can be granted and revoked."""
    ctx = SecurityContext()
    assert ctx.has_permission(Permission.READ_FILES) is False
    ctx.grant(Permission.READ_FILES)
    assert ctx.has_permission(Permission.READ_FILES) is True
    ctx.revoke(Permission.READ_FILES)
    assert ctx.has_permission(Permission.READ_FILES) is False

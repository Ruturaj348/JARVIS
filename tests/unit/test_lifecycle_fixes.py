"""Unit tests for JARVIS Core Lifecycle fixes (Stage 0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core.lifecycle import JarvisLifecycle, LifecycleState


def test_shutdown_from_failed():
    """Lifecycle must allow shutdown from FAILED state."""
    lc = JarvisLifecycle()
    lc.initialize()
    lc.fail("test failure")
    assert lc.state == LifecycleState.FAILED
    lc.shutdown()  # Should succeed, not raise
    assert lc.state == LifecycleState.STOPPED

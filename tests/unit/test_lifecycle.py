"""Unit tests for JARVIS Core JarvisLifecycle (Stage 0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

import pytest
from jarvis_core.lifecycle import JarvisLifecycle, LifecycleState, LifecycleError


def test_initial_state():
    lc = JarvisLifecycle()
    assert lc.state == LifecycleState.CREATED
    assert lc.is_running is False


def test_startup_flow():
    lc = JarvisLifecycle()
    lc.initialize()
    assert lc.state == LifecycleState.READY
    lc.run()
    assert lc.state == LifecycleState.RUNNING
    assert lc.is_running is True


def test_shutdown_flow():
    lc = JarvisLifecycle()
    lc.initialize()
    lc.run()
    lc.shutdown()
    assert lc.state == LifecycleState.STOPPED
    assert lc.is_stopped is True


def test_invalid_transition():
    lc = JarvisLifecycle()
    with pytest.raises(LifecycleError, match="Invalid lifecycle transition"):
        lc.run()  # CREATED -> RUNNING is invalid


def test_shutdown_hooks():
    lc = JarvisLifecycle()
    hook_called = False
    def hook():
        nonlocal hook_called
        hook_called = True
    lc.on_shutdown(hook)
    lc.initialize()
    lc.run()
    lc.shutdown()
    assert hook_called is True

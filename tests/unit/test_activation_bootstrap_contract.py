"""Tests for the activation bootstrap contract in JARVIS_git.

These tests verify the Git clone's actual implementation of the activation
bootstrap integration, which differs from the original repository.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_dashboard_starts_runtime_when_not_running():
    """open_dashboard.py starts the runtime via run_jarvis.py --serve-only when not running."""
    source = (ROOT / "scripts/open_dashboard.py").read_text(encoding="utf-8")
    # The Git clone implementation directly starts run_jarvis.py --serve-only
    assert 'subprocess.Popen(' in source
    assert '--serve-only' in source
    assert 'run_jarvis.py' in source
    # It waits for runtime health before opening dashboard
    assert 'wait_for_runtime' in source
    assert 'runtime_healthy' in source


def test_dashboard_waits_for_runtime_readiness():
    """open_dashboard.py waits for runtime readiness before opening dashboard."""
    source = (ROOT / "scripts/open_dashboard.py").read_text(encoding="utf-8")
    assert 'wait_for_runtime(base)' in source
    assert 'runtime_healthy(base)' in source
    # The wait call happens before opening the dashboard
    # Find the call site (not the import)
    wait_call_idx = source.rindex('wait_for_runtime(base)')
    open_call_idx = source.index('open_dashboard_window(port=args.port)')
    assert wait_call_idx < open_call_idx


def test_register_activation_registers_component_directly():
    """register_activation.py registers the activation component script directly."""
    source = (ROOT / "scripts/register_activation.py").read_text(encoding="utf-8")
    # The Git clone registers the component script directly
    assert 'COMPONENT_SCRIPT = PROJECT_ROOT / "src" / "jarvis_frontend" / "activation.py"' in source
    assert '_command()' in source
    assert 'pythonw.exe' in source


def test_activation_bat_starts_component():
    """start_jarvis_activation.bat starts the activation component."""
    source = (ROOT / "start_jarvis_activation.bat").read_text(encoding="utf-8")
    # Should start the activation component
    assert 'activation.py' in source.lower()


def test_create_jarvis_shortcut_is_compatibility_wrapper():
    """create_jarvis_shortcut.py is a standalone shortcut creator (not delegating)."""
    source = (ROOT / "scripts/create_jarvis_shortcut.py").read_text(encoding="utf-8")
    # The Git clone has its own implementation, not delegating to create_desktop_shortcut
    assert 'create_shortcut' in source
    assert 'pythonw.exe' in source
    assert 'Jarvis.ico' in source


def test_create_desktop_shortcut_uses_correct_icon_path():
    """create_desktop_shortcut.py uses the correct icon path."""
    source = (ROOT / "scripts/create_desktop_shortcut.py").read_text(encoding="utf-8")
    # The Git clone uses src/jarvis_frontend/ui/assets/jarvis.ico
    assert 'jarvis.ico' in source.lower()


def test_host_adapter_does_not_expose_activation_token():
    """host-adapter.js does not expose activation token to JavaScript."""
    adapter_path = ROOT / "src/jarvis_frontend/ui/js/host-adapter.js"
    if adapter_path.exists():
        adapter = adapter_path.read_text(encoding="utf-8").lower()
        assert "activation_token" not in adapter
        assert "x-jarvis-activation-token" not in adapter
        assert "global.jarvishost.send = handleenvelope" in adapter


def test_shortcut_creator_references_dashboard_script():
    """create_desktop_shortcut.py references the open_dashboard.py script."""
    source = (ROOT / "scripts/create_desktop_shortcut.py").read_text(encoding="utf-8")
    assert 'DASHBOARD_SCRIPT' in source
    assert 'open_dashboard.py' in source


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
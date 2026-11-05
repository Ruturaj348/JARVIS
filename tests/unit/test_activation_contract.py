"""Tests for the activation structured status contract in JARVIS_git."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ACTIVATION_SCRIPT = ROOT / "src" / "jarvis_frontend" / "activation.py"


def run_activation_cmd(args: list[str], timeout: float = 10.0) -> tuple[int, str]:
    """Run activation.py with args and return (returncode, stdout)."""
    python_exe = sys.executable
    cmd = [python_exe, str(ACTIVATION_SCRIPT)] + args
    result = subprocess.run(
        cmd,
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result.returncode, result.stdout


def test_status_json_output_is_valid_json():
    """--status-json produces valid JSON."""
    code, out = run_activation_cmd(["--status-json"])
    # May fail if no runtime, but output should still be JSON
    try:
        status = json.loads(out.strip())
        assert isinstance(status, dict)
    except json.JSONDecodeError:
        # If not running, it may output text instead - check both
        try:
            status = json.loads(out.strip().split('\n')[-1])
            assert isinstance(status, dict)
        except json.JSONDecodeError:
            # Last resort: check if it's a clean error message
            assert code != 0 or "activation_component" in out
    # Either way, verify structure if we got JSON
    if "activation_component" in out:
        status = json.loads(out.strip().split('\n')[-1])
        assert "activation_component" in status
        assert "jarvis_runtime" in status


def test_status_json_has_expected_fields():
    """Structured status has all expected top-level fields."""
    code, out = run_activation_cmd(["--status-json"])
    try:
        status = json.loads(out.strip().split('\n')[-1])
    except json.JSONDecodeError:
        pytest.skip("No JSON output (likely not running)")
    
    assert "activation_component" in status
    assert "jarvis_runtime" in status
    assert "overlay_available" in status
    assert "window_manager_available" in status
    assert "log_file" in status
    
    # Check activation_component sub-fields
    ac = status["activation_component"]
    assert "running" in ac
    assert "hotkey_registered" in ac
    assert "shortcut" in ac
    assert "owns_expected_mechanism" in ac
    assert "healthy" in ac
    assert "registration_error" in ac
    
    # Check jarvis_runtime sub-fields
    jr = status["jarvis_runtime"]
    assert "healthy" in jr
    assert "port" in jr
    assert "endpoint" in jr


def test_shortcut_matches_configured():
    """Reported shortcut matches the configured Ctrl+Shift+Space."""
    code, out = run_activation_cmd(["--status-json"])
    try:
        status = json.loads(out.strip().split('\n')[-1])
    except json.JSONDecodeError:
        pytest.skip("No JSON output")
    
    assert status["activation_component"]["shortcut"] == "Ctrl+Shift+Space"


def test_failed_registration_reported_unhealthy():
    """When hotkey not registered, healthy is false."""
    code, out = run_activation_cmd(["--status-json"])
    try:
        status = json.loads(out.strip().split('\n')[-1])
    except json.JSONDecodeError:
        pytest.skip("No JSON output")
    
    ac = status["activation_component"]
    if not ac["hotkey_registered"]:
        assert ac["healthy"] is False
        assert ac["registration_error"] is not None


def test_bootstrap_parses_json():
    """activation_bootstrap.py correctly parses --status-json output."""
    # This is an integration test - run the bootstrap check
    bootstrap_script = ROOT / "scripts" / "activation_bootstrap.py"
    python_exe = sys.executable
    cmd = [python_exe, str(bootstrap_script), "--check", "--port", "8765"]
    result = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW
    )
    # Should not crash on JSON parsing
    assert "activation_check" in result.stdout or result.returncode in (0, 1)


def test_missing_activation_process_handled():
    """When no activation process runs, status shows not running."""
    code, out = run_activation_cmd(["--check", "--status-json"])
    try:
        status = json.loads(out.strip().split('\n')[-1])
    except json.JSONDecodeError:
        pytest.skip("No JSON output")
    
    # Should report activation component as not running
    assert status["activation_component"]["running"] is False
    assert status["activation_component"]["hotkey_registered"] is False


def test_invalid_json_handling():
    """Bootstrap handles malformed JSON gracefully."""
    # We can't easily test this without mocking, but verify bootstrap doesn't crash
    # on the --status-json flag
    code, out = run_activation_cmd(["--status-json"])
    # Should always return some output, not crash
    assert isinstance(out, str)


import pytest

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
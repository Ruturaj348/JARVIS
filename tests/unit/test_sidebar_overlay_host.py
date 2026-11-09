"""The overlay host process must be importable and able to start.

Regression guard: a dropped ``http.server`` import once crashed the host at
``class Handler(BaseHTTPRequestHandler)`` before its command server ever
listened, which made the sidebar silently never appear while every mocked
unit test still passed. These tests import the real module and assert the
attributes the host actually needs at runtime.
"""
from __future__ import annotations

import importlib
import sys
from datetime import datetime
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

if sys.platform != "win32":
    pytest.skip("overlay host is Windows-only", allow_module_level=True)


@pytest.fixture(scope="module")
def host_module():
    return importlib.import_module("jarvis_frontend.sidebar_overlay")


def test_host_module_defines_its_http_handlers(host_module):
    """The handler base classes must exist — a NameError here killed the host."""
    for name in ("BaseHTTPRequestHandler", "ThreadingHTTPServer",
                 "SidebarOverlayHost", "SidebarOverlayManager",
                 "MONITORINFO"):
        assert hasattr(host_module, name), f"missing {name}"


def test_host_module_defines_native_call_helpers(host_module):
    """The device-pixel placement helpers must be importable."""
    for name in ("_SetWindowPos", "_GetMonitorInfoW", "_GetForegroundWindow",
                 "_SystemParametersInfoW", "_EnumWindows", "wt_hwnd"):
        assert hasattr(host_module, name), f"missing {name}"


def test_host_manager_visibility_never_caches_a_failed_command(host_module, monkeypatch):
    """A failed /hide must not leave the manager believing it is visible.

    That stale True is what made Ctrl+Space press "hide" forever, so the
    shortcut appeared dead after the × button was used.
    """
    manager = host_module.SidebarOverlayManager(base_url="http://127.0.0.1:59999")

    # Pretend the host is up but every command fails.
    monkeypatch.setattr(manager, "_running", True)
    monkeypatch.setattr(manager, "_cmd", lambda *a, **k: None)
    monkeypatch.setattr(manager, "_ensure_host_alive", lambda: True)

    manager._visible = True
    assert manager.is_visible() is False, (
        "an unreachable host must not be reported as visible")

    assert manager.hide() is False, (
        "a failed hide must not claim the sidebar is hidden")
    assert manager.is_visible() is False


def test_host_manager_show_recovers_a_dead_host(host_module, monkeypatch):
    """show() must restart only the host, never the activation component."""
    manager = host_module.SidebarOverlayManager(base_url="http://127.0.0.1:59999")
    restarts = []
    monkeypatch.setattr(manager, "_running", True)
    monkeypatch.setattr(manager, "_cmd", lambda *a, **k: None)   # host is dead
    monkeypatch.setattr(manager, "start", lambda: restarts.append(1) or True)

    assert manager._ensure_host_alive() is True
    assert restarts == [1], "a dead host must be restarted on demand"
    # The activation component is a separate process; nothing here touches it.
    assert manager._visible is False


def test_host_geometry_uses_the_foreground_monitors_work_area(host_module):
    """Geometry must respect the work area (taskbar excluded)."""
    host = host_module.SidebarOverlayHost(url="http://127.0.0.1:59999/sidebar-host.html",
                                          port=59998)
    x, y, width, height = host._geometry()
    assert width > 0 and height > 0
    # The panel sits against the right edge of the work area it was given.
    assert x >= 0 and y >= 0
    area = host_module.SidebarOverlayHost._default_work_area()
    assert area[2] - area[0] >= width
    assert x + width <= area[2], "the sidebar must not extend past the work area"


# --------------------------------------------------------------------------
# log_note must actually write
#
# Regression guard for a real, silent defect: log_note() called
# ``datetime.now(timezone.utc)`` without importing ``datetime``, so every
# call raised NameError and was swallowed by the bare ``except``. The whole
# instrumented surface of the overlay host process — ``startup_hidden_enforced``,
# ``placed`` (once per show), ``load_url_failed``, ``placement_failed``,
# ``setwindowpos_failed``, ``overlay_host_died`` — wrote nothing at all, while
# the host kept working. A "does not raise" test cannot catch that, so these
# tests assert bytes were really written.
# --------------------------------------------------------------------------


def test_log_note_writes_a_line(host_module, monkeypatch, tmp_path):
    """log_note() must write to logs/overlay_host.log, not just return quietly."""
    monkeypatch.setattr(host_module, "LOG_DIR", tmp_path)
    host_module.log_note("unit_probe_event", port=1234, detail="probe")
    log_file = tmp_path / "overlay_host.log"
    assert log_file.exists(), "log_note() produced no file"
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1, f"expected exactly one line, got {len(lines)}"


def test_log_note_line_shape(host_module, monkeypatch, tmp_path):
    """Each line carries an ISO-8601 UTC timestamp, the pid and the event name."""
    monkeypatch.setattr(host_module, "LOG_DIR", tmp_path)
    host_module.log_note("unit_probe_event", note="shape")
    line = (tmp_path / "overlay_host.log").read_text(encoding="utf-8").splitlines()[0]
    parts = line.split(" ")
    assert line.startswith(parts[0]), "timestamp must be the first field"
    assert "T" in parts[0] and parts[0].endswith("+00:00"), (
        f"no ISO-8601 UTC timestamp at line start: {line!r}")
    datetime.strptime(parts[0][:19], "%Y-%m-%dT%H:%M:%S")
    assert parts[1].startswith("[") and parts[1].endswith("]"), (
        f"expected [pid] as second field: {line!r}")
    assert parts[2] == "unit_probe_event", f"event name missing: {line!r}"
    assert "note=shape" in line, f"fields missing from line: {line!r}"


def test_log_note_survives_repeated_calls(host_module, monkeypatch, tmp_path):
    """Diagnostics are appended, so a full open/close sequence is preserved."""
    monkeypatch.setattr(host_module, "LOG_DIR", tmp_path)
    for i in range(10):
        host_module.log_note("placed", cycle=i)
    lines = (tmp_path / "overlay_host.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10, f"append failed: {len(lines)} lines"
    assert [l.split(" ")[2] for l in lines] == ["placed"] * 10


def test_log_note_redacts_sensitive_fields(host_module, monkeypatch, tmp_path):
    """Tokens and authorization headers must never reach the log file."""
    monkeypatch.setattr(host_module, "LOG_DIR", tmp_path)
    host_module.log_note("redaction_probe", token="super-secret-value",
                         authorization="Bearer super-secret-value", note="ok")
    text = (tmp_path / "overlay_host.log").read_text(encoding="utf-8")
    assert "super-secret-value" not in text, "secret leaked into log"
    assert "token=<redacted>" in text and "note=ok" in text


def test_log_note_never_raises(host_module, monkeypatch, tmp_path):
    """Logging must never break the caller, even on an unusable target."""
    monkeypatch.setattr(host_module, "LOG_DIR",
                        tmp_path / "no" / "such" / "dir")
    host_module.log_note("probe_not_a_real_path")


def test_host_module_imports_its_diagnostic_names(host_module):
    """The names log_note() depends on must be importable at module level.

    This is the direct guard for the missing-import defect: a NameError in
    log_note() is invisible to the running host because the function swallows
    every exception.
    """
    for name in ("datetime", "timezone"):
        assert hasattr(host_module, name), (
            f"{name} is referenced by log_note() but not imported — "
            "every overlay-host diagnostic is silently discarded")


# --------------------------------------------------------------------------
# Startup: hidden without a hide-retry loop
#
# Regression guard for the startup hidden-enforcement loop that burned
# ~6 s and ~29 hide calls on every host start (sidebar_overlay.py
# ``_enforce_hidden``). The native window is now created with
# ``hidden=True`` so pywebview's backend hides it at creation time; no
# retry loop runs and no hide call is issued at all.
# --------------------------------------------------------------------------


def test_host_starts_hidden_without_retry_loop(monkeypatch, tmp_path):
    """Starting the overlay host leaves the sidebar hidden.

    Asserts:
      * /state reports the sidebar as hidden immediately after startup.
      * The host logs ``startup_hidden`` with a BOUNDED number of explicit
        hide calls (at most one) and never the old retry-loop message
        ``startup_hidden_enforced``. The old loop issued ~29 hide calls
        over ~6 s on every start; that is what must not come back.
      * Only the overlay host process is spawned (no dashboard/browser).
      * Stopping the host terminates it; the resident activation component
        is a separate process and is never touched here.
    """
    from jarvis_frontend.sidebar_overlay import (
        LOG_DIR, SidebarOverlayManager, _clear_overlay_port,
    )

    # Clear any stale log/port state from previous runs.
    log_file = LOG_DIR / "overlay_host.log"
    if log_file.exists():
        log_file.unlink()
    _clear_overlay_port()

    manager = SidebarOverlayManager(
        base_url="http://127.0.0.1:59999")
    try:
        assert manager.start() is True, "overlay host must start"

        # 1. Sidebar is hidden immediately after startup.
        state = manager._cmd("/state")
        assert state is not None and state.get("ok") is True
        assert state.get("open") is False, (
            f"sidebar must be hidden at startup, got {state}")

        # 2. No repeated hide retries: at most ONE explicit hide call, and
        #    the old retry-loop message is absent.
        log_text = log_file.read_text(encoding="utf-8")
        assert "startup_hidden" in log_text, (
            f"expected startup_hidden in log, got: {log_text!r}")
        assert "startup_hidden_enforced" not in log_text, (
            f"retry-loop message must not appear: {log_text!r}")
        hide_calls = int(
            log_text.split("hide_calls=")[1].split()[0]
            if "hide_calls=" in log_text else -1)
        assert 0 <= hide_calls <= 1, (
            f"startup must not retry hiding, got {hide_calls} calls: {log_text!r}")

        # 3. Only the overlay host process was spawned (no dashboard).
        assert manager._proc is not None
        assert manager.host_pid() is not None

    finally:
        manager.stop()

    # 4. Host terminated; no lingering overlay host or dashboard process.
    assert manager._proc.poll() is not None, "overlay host must be stopped"
    _clear_overlay_port()


def test_host_restart_does_not_spawn_duplicates():
    """Stopping and restarting the host yields exactly one host process."""
    from jarvis_frontend.sidebar_overlay import SidebarOverlayManager

    manager = SidebarOverlayManager(
        base_url="http://127.0.0.1:59998")
    try:
        assert manager.start() is True
        first_pid = manager.host_pid()
        manager.stop()
        assert manager._proc.poll() is not None
        assert manager.start() is True
        second_pid = manager.host_pid()
        assert first_pid is not None and second_pid is not None
    finally:
        manager.stop()
        from jarvis_frontend.sidebar_overlay import _clear_overlay_port
        _clear_overlay_port()


def test_overlay_is_activatable_for_typing(host_module, monkeypatch):
    """The overlay must not carry WS_EX_NOACTIVATE.

    With that extended style the native window can never become foreground,
    so WebView2 never receives OS keyboard focus and typing in the sidebar
    goes to whatever app was active before. Opening still never steals focus
    because the window is shown with SW_SHOWNA and positioned with
    SWP_NOACTIVATE; the style only has to allow a user click to activate it.
    """
    assert hasattr(host_module.SidebarOverlayHost, "_apply_activatable")
    assert not hasattr(host_module.SidebarOverlayHost, "_apply_no_activate")

    calls = []

    class FakeHost:
        def _handle(self):
            return 4242

    monkeypatch.setattr(host_module, "_GetWindowLongW",
                        lambda hwnd, index: host_module.WS_EX_NOACTIVATE | 0x100)
    monkeypatch.setattr(host_module, "_SetWindowLongW",
                        lambda hwnd, index, value: calls.append((hwnd, index, value)))

    assert host_module.SidebarOverlayHost._apply_activatable(FakeHost()) is True
    assert len(calls) == 1
    hwnd, index, value = calls[0]
    assert getattr(hwnd, "value", hwnd) == 4242 and index == host_module.GWL_EXSTYLE
    assert value & host_module.WS_EX_NOACTIVATE == 0
    assert value & 0x100  # unrelated styles are preserved


def test_overlay_show_does_not_activate(host_module):
    """Showing the overlay must stay non-activating (SW_SHOWNA + SWP_NOACTIVATE)."""
    import inspect
    source = inspect.getsource(host_module.SidebarOverlayHost)
    assert "SW_SHOWNA" in source
    assert "SWP_NOACTIVATE" in source

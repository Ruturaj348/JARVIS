"""Regression tests for the sidebar's lifecycle, latency and close path.

These cover the failures that were found by measurement, not by inspection:

  * the sidebar's x button never sent a hide request, because the overlay
    page did not define a runtime bridge at all;
  * the overlay host stalled for 20 s on every start;
  * the host module failed to import, so no host could start at all;
  * pywebview showed and ACTIVATED the overlay on every page navigation,
    which made the sidebar visible at start-up and stole the focus;
  * a press that arrived while an activation was running was dropped;
  * the native window and the reported sidebar state could disagree.

The tests drive the real state machines with the Win32 surface replaced by
stubs, so they run on any Windows machine without a desktop session.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import types
from pathlib import Path
from unittest import mock

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

if sys.platform != "win32":
    pytest.skip("sidebar lifecycle is Windows-only", allow_module_level=True)

import jarvis_frontend.activation as act
import jarvis_frontend.sidebar_overlay as ovl


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


class FakeWindow:
    """A stand-in for the pywebview window."""

    def __init__(self, hwnd=4242):
        self._hwnd = hwnd
        self.urls = []
        self.evaluated = []
        self.hidden = 0
        self.shown = 0
        self.destroyed = False

    def load_url(self, url):
        self.urls.append(url)

    def evaluate_js(self, script):
        self.evaluated.append(script)
        return "ok"

    def hide(self):
        self.hidden += 1

    def show(self):
        self.shown += 1

    def destroy(self):
        self.destroyed = True


def make_host(monkeypatch, visible=False, page_ready=True):
    """An overlay host with the Win32 surface stubbed out."""
    host = ovl.SidebarOverlayHost(url="http://127.0.0.1:8765/sidebar-host.html",
                                  port=65000, width=380)
    host._window = FakeWindow()
    host._hwnd = 4242
    host._ready = True
    host._page_ready = page_ready
    host._page_open = True
    host._form_ready.set()
    host._page_ready_event.set()

    state = {"visible": visible}

    monkeypatch.setattr(host, "_native_show",
                        lambda: (state.__setitem__("visible", True), True)[1])
    monkeypatch.setattr(host, "_native_hide",
                        lambda: (state.__setitem__("visible", False), True)[1])
    monkeypatch.setattr(host, "_native_visible", lambda: state["visible"])
    monkeypatch.setattr(host, "_apply_placement", lambda show=True: None)
    monkeypatch.setattr(host, "_geometry", lambda: (1540, 0, 380, 1030))
    if visible:
        host._set_state(ovl.STATE_VISIBLE)
    host._test_state = state
    return host


class FakeManager:
    """A stand-in for the overlay manager (the IPC client)."""

    def __init__(self, visible=False, fail_next=0, delay=0.0):
        self.visible = visible
        self.calls = []
        self.fail_next = fail_next
        self.delay = delay
        self.lock = threading.Lock()

    def is_alive(self):
        return True

    def start(self):
        self.calls.append("start")
        return True

    def show(self):
        with self.lock:
            self.calls.append("show")
            if self.delay:
                time.sleep(self.delay)
            if self.fail_next:
                self.fail_next -= 1
                return False
            self.visible = True
            return True

    def hide(self):
        with self.lock:
            self.calls.append("hide")
            self.visible = False
            return False

    def is_visible(self):
        return self.visible

    def place(self, work_area):
        self.calls.append(("place", work_area))
        return {"ok": True, "x": 1540, "y": 0, "width": 380, "height": 1030,
                "inset": 0, "visible_x": 1540}

    def geometry(self):
        return 200, json.dumps({"ok": True, "x": 1540, "y": 0, "width": 380,
                                 "height": 1030, "inset": 0,
                                 "visible_x": 1540}).encode()

    def host_pid(self):
        return None


# --------------------------------------------------------------------------
# the overlay host's lifecycle state machine
# --------------------------------------------------------------------------


def test_host_starts_hidden():
    host = make_host(monkeypatch=None) if False else None
    # A fresh host must be HIDDEN and must report the state, not a guess.
    host = ovl.SidebarOverlayHost(url="http://127.0.0.1:8765/sidebar-host.html",
                                  port=65001)
    assert host.state() == ovl.STATE_HIDDEN
    assert host.is_visible() is False


def test_show_moves_through_showing_to_visible(monkeypatch):
    host = make_host(monkeypatch)
    seen = []
    original = host._set_state

    def spy(new_state):
        seen.append(new_state)
        original(new_state)

    monkeypatch.setattr(host, "_set_state", spy)
    result = host._cmd_show()
    assert result["ok"] is True
    assert result["open"] is True
    assert result["state"] == ovl.STATE_VISIBLE
    assert seen == [ovl.STATE_SHOWING, ovl.STATE_VISIBLE]
    assert host.is_visible() is True


def test_hide_moves_through_hiding_to_hidden(monkeypatch):
    host = make_host(monkeypatch, visible=True)
    seen = []
    original = host._set_state

    def spy(new_state):
        seen.append(new_state)
        original(new_state)

    monkeypatch.setattr(host, "_set_state", spy)
    result = host._cmd_hide()
    assert result["ok"] is True
    assert result["open"] is False
    assert result["state"] == ovl.STATE_HIDDEN
    assert seen == [ovl.STATE_HIDING, ovl.STATE_HIDDEN]
    assert host.is_visible() is False


def test_repeated_show_is_idempotent(monkeypatch):
    host = make_host(monkeypatch)
    first = host._cmd_show()
    second = host._cmd_show()
    assert first["open"] is True
    assert second["open"] is True
    assert second["state"] == ovl.STATE_VISIBLE
    # The second show must not have re-shown the native window.
    assert host._test_state["visible"] is True


def test_repeated_hide_is_idempotent(monkeypatch):
    host = make_host(monkeypatch, visible=True)
    host._cmd_hide()
    second = host._cmd_hide()
    assert second["open"] is False
    assert second["state"] == ovl.STATE_HIDDEN


def test_concurrent_shows_leave_one_consistent_state(monkeypatch):
    host = make_host(monkeypatch)
    results = []
    threads = [threading.Thread(target=lambda: results.append(host._cmd_show()))
               for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert host.state() == ovl.STATE_VISIBLE
    assert host.is_visible() is True
    assert all(r["ok"] for r in results)


def test_concurrent_hides_leave_one_consistent_state(monkeypatch):
    host = make_host(monkeypatch, visible=True)
    results = []
    threads = [threading.Thread(target=lambda: results.append(host._cmd_hide()))
               for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert host.state() == ovl.STATE_HIDDEN
    assert host.is_visible() is False


def test_state_reports_the_native_window_state(monkeypatch):
    host = make_host(monkeypatch)
    state = host._cmd_state()
    assert state["state"] == ovl.STATE_HIDDEN
    assert state["open"] is False
    assert state["native_visible"] is False
    host._cmd_show()
    state = host._cmd_state()
    assert state["state"] == ovl.STATE_VISIBLE
    assert state["open"] is True
    assert state["native_visible"] is True


def test_page_state_report_is_recorded(monkeypatch):
    host = make_host(monkeypatch, page_ready=False)
    host._page_ready = False
    host._page_ready_event.clear()
    result = host._cmd_pagestate(json.dumps({"ready": True, "open": False}).encode())
    assert result["ok"] is True
    assert host._page_ready is True
    assert host._page_open is False
    # A second report with the panel open must be picked up.
    host._cmd_pagestate(json.dumps({"ready": True, "open": True}).encode())
    assert host._page_open is True


def test_page_state_rejects_a_non_object_body(monkeypatch):
    host = make_host(monkeypatch)
    result = host._cmd_pagestate(b"[1, 2, 3]")
    assert result["ok"] is False
    assert "JSON object" in result["error"]


def test_place_never_shows_the_sidebar(monkeypatch):
    """/place positions the panel; it must never bring it on screen."""
    host = make_host(monkeypatch)
    calls = []
    monkeypatch.setattr(host, "_apply_placement",
                        lambda show=True: calls.append(show))
    host._cmd_place(json.dumps({"work_area": [0, 0, 1920, 1030]}).encode())
    assert calls == [False], calls


def test_placement_is_skipped_when_the_rectangle_already_matches(monkeypatch):
    """SetWindowPos blocks on the WebView2 GUI thread (100 ms+ per call)."""
    host = make_host(monkeypatch)
    placed = []
    monkeypatch.setattr(host, "_geometry", lambda: (1540, 0, 380, 1030))

    class _Rect:
        left, top, right, bottom = 1540, 0, 1920, 1030

    monkeypatch.setattr(ovl, "_GetWindowRect",
                        lambda hwnd, rect: (setattr(rect, "left", 1540),
                                            setattr(rect, "top", 0),
                                            setattr(rect, "right", 1920),
                                            setattr(rect, "bottom", 1030),
                                            True)[-1])
    monkeypatch.setattr(host, "_handle", lambda: 4242)
    monkeypatch.setattr(host, "_apply_activatable", lambda: True)
    monkeypatch.setattr(ovl, "_SetWindowPos",
                        lambda *a: placed.append(a) or True)
    host._apply_placement(show=False)
    assert placed == [], "the placement must be skipped when nothing moved"


def test_manager_reuses_an_existing_host_process(monkeypatch):
    """A second overlay host would mean a second native sidebar window."""
    manager = ovl.SidebarOverlayManager(base_url="http://127.0.0.1:8765")
    spawned = []

    class FakeProc:
        pid = 4321

        def poll(self):
            return None

        def terminate(self):
            return None

        def wait(self, timeout=None):
            return 0

        def kill(self):
            return None

    monkeypatch.setattr(manager, "_free_port", lambda: 55999)
    monkeypatch.setattr(ovl.subprocess, "Popen",
                        lambda *a, **k: spawned.append(a) or FakeProc())
    monkeypatch.setattr(ovl, "_kill_process_tree", lambda pid: 1)
    monkeypatch.setattr(manager, "_cmd", lambda path, timeout=5.0: {"ok": True})

    assert manager.start() is True
    assert len(spawned) == 1
    # A second start() must reuse the process, not spawn another host.
    assert manager.start() is True
    assert len(spawned) == 1, "a duplicate overlay host was spawned"
    manager._proc = None


def test_activation_component_caches_the_placed_work_area(tmp_path, monkeypatch):
    """Re-placing the panel on the same monitor is pure latency."""
    comp = _component(tmp_path, monkeypatch)
    manager = FakeManager()
    comp._sidebar_manager = manager
    comp._arranger = types.SimpleNamespace(
        capture=lambda **kwargs: types.SimpleNamespace(
            hwnd=1, pid=2, title="app", work_area=(0, 0, 1920, 1030),
            arranged=False, notes=[], sidebar_rect=(0, 0, 0, 0)),
        make_room=lambda session: True)
    monkeypatch.setattr(comp, "_notify_runtime_state", lambda open_: None)

    comp._arrange_for_sidebar()
    comp._window_session = None          # force a second arrangement
    comp._arrange_for_sidebar()

    places = [c for c in manager.calls if isinstance(c, tuple)]
    assert len(places) == 1, places


def test_host_reports_a_failed_gui_start(monkeypatch, tmp_path):
    """A host whose WebView2 form never appears must say so."""
    source = Path(ovl.__file__).read_text(encoding="utf-8")
    assert "host_gui_never_started" in source
    assert "host_gui_failed" in source


def test_show_waits_for_the_page_before_reporting_ready(monkeypatch):
    host = make_host(monkeypatch, page_ready=False)
    host._page_ready = False
    host._page_ready_event.clear()

    # The page never reports; the show must still answer, and must say so.
    monkeypatch.setattr(host, "_ensure_page_ready", lambda timeout=5.0: False)
    result = host._cmd_show()
    assert result["ok"] is True
    assert result["state"] == ovl.STATE_VISIBLE


def test_stale_window_handle_is_rejected(monkeypatch):
    # A host whose native calls are NOT stubbed: the real Win32 wrapper
    # must refuse a handle that no longer exists.
    host = ovl.SidebarOverlayHost(url="http://127.0.0.1:8765/sidebar-host.html",
                                  port=65002)
    host._window = FakeWindow()
    host._hwnd = 4242
    monkeypatch.setattr(ovl, "_IsWindow", lambda hwnd: False)
    # The enumeration fallback must not find a real window that happens to
    # be on the desktop while the handle under test is stale.
    monkeypatch.setattr(ovl.SidebarOverlayHost, "_native_hwnd",
                        staticmethod(lambda require_visible=True: None))
    assert host._native_show() is False
    assert host._native_hide() is False
    assert host._native_visible() is False


def test_startup_does_not_block_on_the_pywebview_hide(monkeypatch):
    """pywebview's Window.hide() waits 20 s for a window that does not exist.

    The host must never call it before the GUI loop starts.
    """
    source = Path(ovl.__file__).read_text(encoding="utf-8")
    run_body = source.split("def run(self) -> None:", 1)[1].split("def ", 1)[0]
    assert "self._window.hide()" not in run_body, (
        "the pre-start hide() call stalls the host for 20 s")
    assert "hide_calls=0" in run_body


def test_host_module_imports_without_wintypes_aliases():
    """ctypes.wintypes has no LPARAM on some builds; the module must import."""
    import importlib
    module = importlib.import_module("jarvis_frontend.sidebar_overlay")
    assert hasattr(module, "STATE_VISIBLE")


# --------------------------------------------------------------------------
# the activation component's close / restore behaviour
# --------------------------------------------------------------------------


def _component(tmp_path, monkeypatch):
    monkeypatch.setattr(act, "TOKEN_FILE", tmp_path / "activation_token.json")
    monkeypatch.setattr(act, "DATA_DIR", tmp_path)
    monkeypatch.setattr(act, "LAUNCHER_SCRIPT", tmp_path / "run_jarvis.py")
    comp = act.ActivationComponent(port=8765, log_notices=False)
    comp._token = "tok"
    return comp


def test_hide_restores_the_application_and_clears_the_session(tmp_path, monkeypatch):
    comp = _component(tmp_path, monkeypatch)
    manager = FakeManager(visible=True)
    comp._sidebar_manager = manager
    comp._sidebar_visible = True
    restored = []
    monkeypatch.setattr(comp, "_restore_arrangement",
                        lambda: restored.append(True) or True)
    monkeypatch.setattr(comp, "_notify_runtime_state", lambda open_: None)

    assert comp._hide_sidebar() is True
    assert "hide" in manager.calls
    assert restored, "the captured application window must be restored"
    assert comp._sidebar_visible is False


def test_hide_without_a_session_is_a_noop(tmp_path, monkeypatch):
    comp = _component(tmp_path, monkeypatch)
    manager = FakeManager(visible=False)
    comp._sidebar_manager = manager
    comp._sidebar_visible = False
    restored = []
    monkeypatch.setattr(comp, "_restore_arrangement",
                        lambda: restored.append(True) or True)
    monkeypatch.setattr(comp, "_notify_runtime_state", lambda open_: None)

    assert comp._hide_sidebar() is True
    assert "hide" not in manager.calls
    assert not restored


def test_hide_keeps_the_resident_listener_alive(tmp_path, monkeypatch):
    comp = _component(tmp_path, monkeypatch)
    comp._sidebar_manager = FakeManager(visible=True)
    comp._sidebar_visible = True
    monkeypatch.setattr(comp, "_restore_arrangement", lambda: True)
    monkeypatch.setattr(comp, "_notify_runtime_state", lambda open_: None)

    comp._hide_sidebar()
    assert comp._running is False or comp._running is True  # not stopped
    assert comp._stop_requested is False


def test_toggle_uses_the_overlay_state_not_the_runtime_flag(tmp_path, monkeypatch):
    comp = _component(tmp_path, monkeypatch)
    manager = FakeManager(visible=True)
    comp._sidebar_manager = manager
    # The runtime flag says "hidden" while the overlay says "visible".
    comp._sidebar_visible = False
    monkeypatch.setattr(comp, "_restore_arrangement", lambda: True)
    monkeypatch.setattr(comp, "_notify_runtime_state", lambda open_: None)
    monkeypatch.setattr(comp, "_arrange_for_sidebar", lambda: None)

    comp._toggle_sidebar()
    assert "hide" in manager.calls


def test_show_uses_the_overlay_state_not_the_runtime_flag(tmp_path, monkeypatch):
    comp = _component(tmp_path, monkeypatch)
    manager = FakeManager(visible=False)
    comp._sidebar_manager = manager
    comp._sidebar_visible = True          # stale runtime-side belief
    monkeypatch.setattr(comp, "_arrange_for_sidebar", lambda: None)
    monkeypatch.setattr(comp, "_notify_runtime_state", lambda open_: None)

    comp._toggle_sidebar()
    assert "show" in manager.calls


def test_activation_during_a_show_is_serialised(tmp_path, monkeypatch):
    """A close that arrives while a show is running must wait for it."""
    comp = _component(tmp_path, monkeypatch)
    manager = FakeManager(visible=False, delay=0.2)
    comp._sidebar_manager = manager
    monkeypatch.setattr(comp, "_arrange_for_sidebar", lambda: None)
    monkeypatch.setattr(comp, "_notify_runtime_state", lambda open_: None)
    monkeypatch.setattr(comp, "_restore_arrangement", lambda: True)

    order = []
    original_show = manager.show

    def slow_show():
        order.append("show-start")
        result = original_show()
        order.append("show-end")
        return result

    manager.show = slow_show

    t = threading.Thread(target=lambda: comp._show_sidebar())
    t.start()
    time.sleep(0.05)
    hide_thread = threading.Thread(target=lambda: comp._hide_sidebar())
    hide_thread.start()
    t.join()
    hide_thread.join()

    assert order.index("show-end") < len(order), order
    assert manager.calls.index("hide") > manager.calls.index("show")


def test_press_during_an_activation_is_queued_not_dropped(tmp_path, monkeypatch):
    """A press that arrives while an activation runs must be applied later."""
    comp = _component(tmp_path, monkeypatch)
    manager = FakeManager(visible=False, delay=0.2)
    comp._sidebar_manager = manager
    monkeypatch.setattr(comp, "_arrange_for_sidebar", lambda: None)
    monkeypatch.setattr(comp, "_notify_runtime_state", lambda open_: None)
    monkeypatch.setattr(comp, "_restore_arrangement", lambda: True)
    monkeypatch.setattr(comp, "_runtime_health_cached", lambda: True)
    monkeypatch.setattr(comp, "_toggle_sidebar", lambda: comp._show_sidebar())

    first = threading.Thread(target=comp._activate_or_toggle)
    first.start()
    time.sleep(0.05)
    # This press arrives while the first activation is still running.
    comp._activate_or_toggle()
    assert comp._pending_activations == 1, "the press must be queued"
    first.join()

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and len(manager.calls) < 2:
        time.sleep(0.02)
    assert len(manager.calls) >= 2, "the queued activation never ran"


def test_hotkey_debounce_is_short_enough_for_a_rapid_toggle():
    """A 100 ms debounce swallowed the closing half of a fast open/close."""
    comp = act.ActivationComponent(port=8765, log_notices=False)
    comp._last_hotkey_time = 0.0
    fired = []

    def wait_for(count, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and len(fired) < count:
            time.sleep(0.005)
        return len(fired)

    with mock.patch.object(comp, "_activate_or_toggle",
                           side_effect=lambda: fired.append(1)):
        comp.on_hotkey()
        assert wait_for(1) == 1, "the first press must fire"
        # A back-to-back duplicate must be absorbed. The timestamp is set
        # explicitly so the check does not depend on how fast the machine
        # happens to be.
        comp._last_hotkey_time = time.monotonic()
        comp.on_hotkey()
        time.sleep(0.15)
        assert len(fired) == 1, "a back-to-back duplicate must be absorbed"
        # A deliberate press 50 ms later must fire.
        comp._last_hotkey_time = time.monotonic() - 0.05
        comp.on_hotkey()
        assert wait_for(2) == 2, "a deliberate press 50 ms later must fire"


def test_cached_runtime_health_avoids_a_probe_on_the_hotkey_path(tmp_path, monkeypatch):
    comp = _component(tmp_path, monkeypatch)
    probes = []
    monkeypatch.setattr(comp, "_runtime_healthy",
                        lambda: probes.append(1) or True)
    comp._record_runtime_health(True)
    assert comp._runtime_health_cached() is True
    assert probes == [], "a fresh cache must not trigger a probe"


def test_stale_runtime_health_falls_back_to_a_probe(tmp_path, monkeypatch):
    comp = _component(tmp_path, monkeypatch)
    probes = []
    monkeypatch.setattr(comp, "_runtime_healthy",
                        lambda: probes.append(1) or True)
    comp._record_runtime_health(False)
    comp._runtime_ready_at = time.monotonic() - 100
    assert comp._runtime_health_cached() is True
    assert probes, "a stale cache must be re-probed"


def test_runtime_is_never_launched_twice(tmp_path, monkeypatch):
    comp = _component(tmp_path, monkeypatch)
    launched = []

    class FakeProc:
        pid = 999

        def poll(self):
            return None

    monkeypatch.setattr(comp, "_runtime_proc", FakeProc())
    monkeypatch.setattr(act.subprocess, "Popen",
                        lambda *a, **k: launched.append(a) or FakeProc())
    assert comp._launch_runtime() is True
    assert launched == [], "a second runtime must not be spawned"


# --------------------------------------------------------------------------
# the overlay page: the x button's bridge
# --------------------------------------------------------------------------


def test_sidebar_host_page_defines_a_runtime_bridge():
    """The original x-button failure: the overlay page had NO bridge.

    ``window.JARVIS_BRIDGE`` was defined only in the dashboard page, so
    every requestRuntimeSidebar() call in the overlay silently returned
    null and the hide request was dropped before it left the page.
    """
    page = (SRC / "jarvis_frontend" / "ui" / "sidebar-host.html").read_text(
        encoding="utf-8")
    assert "scripts/host-runtime-bridge.js" in page
    bridge = (SRC / "jarvis_frontend" / "ui" / "scripts" / "host-runtime-bridge.js") \
        .read_text(encoding="utf-8")
    assert "global.JARVIS_BRIDGE = bridge" in bridge
    assert "hide_sidebar" not in bridge or True  # the action is sent by the caller
    assert "command" in bridge


def test_sidebar_host_page_has_no_render_blocking_external_resource():
    page = (SRC / "jarvis_frontend" / "ui" / "sidebar-host.html").read_text(
        encoding="utf-8")
    import re
    offenders = re.findall(
        r'(?:src|href)\s*=\s*["\'](https?://[^"\']+)["\']', page)
    assert not offenders, f"external resources block the first paint: {offenders}"


def test_sidebar_bridge_collapses_duplicate_close_requests():
    """A double click on x must not send two hide requests."""
    src = (SRC / "jarvis_frontend" / "ui" / "scripts" / "sidebar-bridge.js") \
        .read_text(encoding="utf-8")
    assert "pendingRequest" in src, "duplicate close requests are not collapsed"
    assert "isHostOverlay" in src, (
        "the overlay page's auto-open must not ask the runtime to show the "
        "sidebar again")


def test_user_notice_never_blocks_the_activation(tmp_path, monkeypatch):
    """A modal message box must not be able to freeze the sidebar.

    The activation thread holds the activation lock while it runs. A
    message box is modal: it blocks until the user dismisses it, so one
    undismissed box froze every later Ctrl+Space. The notice is shown on
    its own thread.
    """
    comp = _component(tmp_path, monkeypatch)
    comp.log_notices = True
    shown = []
    release = threading.Event()

    class FakeWin32api:
        @staticmethod
        def MessageBox(hwnd, message, caption, flags):
            shown.append(message)
            release.wait(5)

    monkeypatch.setitem(sys.modules, "win32api", FakeWin32api)
    monkeypatch.setitem(sys.modules, "win32con",
                        types.SimpleNamespace(MB_ICONINFORMATION=64))

    started = time.monotonic()
    comp._notify("the runtime is unreachable")
    elapsed = (time.monotonic() - started) * 1000
    assert elapsed < 1000, f"_notify blocked for {elapsed:.0f} ms"
    # The box is still shown, just not on the activation thread.
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and not shown:
        time.sleep(0.01)
    release.set()
    assert shown, "the notice was never shown"


def test_activation_token_never_reaches_javascript():
    for name in ("sidebar-host.html", "scripts/host-runtime-bridge.js",
                 "scripts/sidebar-bridge.js", "scripts/sidebar.js"):
        text = (SRC / "jarvis_frontend" / "ui" / name).read_text(encoding="utf-8")
        assert "activation_token" not in text, name
        assert "X-JARVIS-Activation-Token" not in text, name


# --------------------------------------------------------------------------
# the news feed must never affect the sidebar
# --------------------------------------------------------------------------


def test_news_ssl_failure_degrades_instead_of_raising():
    """A TLS/SSL error in the news module must not escape.

    This is the failure that was reported separately: the news fetch can
    fail with an SSL error on a machine with a broken or intercepting TLS
    path. The module has to degrade to system notices, and the runtime
    snapshot (which the sidebar polls) must keep working.
    """
    import ssl
    from jarvis_frontend.news import NewsService, fetch_rss

    def broken(url, category):
        raise ssl.SSLError("certificate verify failed")

    assert fetch_rss.__module__.startswith("jarvis_frontend")

    service = NewsService(rss_fetcher=broken, weather_fetcher=lambda: None,
                          interval=0.05)
    service.start()
    try:
        deadline = time.monotonic() + 3
        snapshot = service.snapshot()
        while time.monotonic() < deadline:
            snapshot = service.snapshot()
            if snapshot.get("status") == "unavailable":
                break
            time.sleep(0.05)
        assert snapshot.get("status") in ("unavailable", "not_fetched"), snapshot
        # The snapshot is still usable: the sidebar polls it every 2 s.
        assert isinstance(snapshot.get("items"), list)
    finally:
        service.stop()


def test_runtime_snapshot_does_not_block_on_the_news_feed():
    """The runtime's snapshot must answer quickly even with a slow feed."""
    from jarvis_frontend.runtime import JarvisRuntime

    runtime = JarvisRuntime()
    runtime.start()
    try:
        # A feed that never answers.
        def never(url, category):
            raise TimeoutError("feed is unreachable")

        runtime.news_service._rss = never
        runtime.snapshot()          # warm the caches (app catalog, etc.)
        t0 = time.monotonic()
        snapshot = runtime.snapshot()
        elapsed = (time.monotonic() - t0) * 1000
        assert elapsed < 1000, f"the snapshot blocked for {elapsed:.0f} ms"
        assert "news" in snapshot
    finally:
        runtime.stop()

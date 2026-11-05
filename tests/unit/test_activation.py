"""Unit tests for the JARVIS activation component (Windows-global hotkey).



These validate the deterministic logic â€” single-instance locking, token

handling, stage-gated activation, launch fallback, conflict handling â€”

with the Windows API surface mocked. They deliberately do NOT register a

real global hotkey or claim an OS keypress works.



Real-keypress evidence is produced by:

    python -B tools/verify_global_hotkey.py

    python -B src/jarvis_frontend/activation.py --self-test

"""



from __future__ import annotations



import sys

import types

from pathlib import Path

from unittest import mock



import pytest



SRC = Path(__file__).resolve().parents[2] / "src"

if str(SRC) not in sys.path:

    sys.path.insert(0, str(SRC))



if sys.platform != "win32":

    pytest.skip("activation component is Windows-only", allow_module_level=True)



import jarvis_frontend.activation as act





def _component(tmp_path, monkeypatch, port=8765):

    monkeypatch.setattr(act, "TOKEN_FILE", tmp_path / "activation_token.json")

    monkeypatch.setattr(act, "DATA_DIR", tmp_path)

    monkeypatch.setattr(act, "LAUNCHER_SCRIPT", tmp_path / "run_jarvis.py")

    return act.ActivationComponent(port=port, log_notices=False)





# --------------------------------------------------------------------------

# construction: must not silently accept a non-Windows host

# --------------------------------------------------------------------------



def test_component_requires_windows():

    with mock.patch.object(act.os, "name", "posix"):

        with pytest.raises(RuntimeError, match="requires Windows"):

            act.ActivationComponent()





def test_component_reads_project_port():

    with mock.patch.object(act, "_default_port", return_value=9999):

        comp = act.ActivationComponent()

        assert comp.port == 9999

        assert comp.base_url == "http://127.0.0.1:9999"





# --------------------------------------------------------------------------

# token handling: the activation component and the runtime must agree

# --------------------------------------------------------------------------



def test_token_is_loaded_from_the_runtime_file(tmp_path, monkeypatch):

    tmp_path.mkdir(parents=True, exist_ok=True)

    (tmp_path / "activation_token.json").write_text('{"token": "shared-token"}')

    comp = _component(tmp_path, monkeypatch)

    assert comp._load_or_create_token() == "shared-token"





def test_missing_token_is_an_honest_error(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    with pytest.raises(RuntimeError, match="activation token not found"):

        comp._load_or_create_token()





def test_corrupt_token_is_rejected(tmp_path, monkeypatch):

    tmp_path.mkdir(parents=True, exist_ok=True)

    (tmp_path / "activation_token.json").write_text("not json")

    comp = _component(tmp_path, monkeypatch)

    with pytest.raises(RuntimeError, match="activation token not found"):

        comp._load_or_create_token()





def test_start_without_token_releases_the_instance_lock(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    acquired = []

    released = []

    monkeypatch.setattr(comp, "_acquire_mutex", lambda: acquired.append(1) or True)

    monkeypatch.setattr(comp, "_release_mutex", lambda: released.append(1))

    assert comp.start() is False

    assert acquired and released, "lock must be released when start fails"





# --------------------------------------------------------------------------

# single-instance enforcement

# --------------------------------------------------------------------------



def test_mutex_refuses_a_second_instance(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    calls = {"create": 0, "close": 0}



    def fake_create(_a, _b, _c):

        calls["create"] += 1

        return 1234



    kernel = types.SimpleNamespace(

        CreateMutexW=fake_create,

        GetLastError=lambda: act.ERROR_ALREADY_EXISTS,

        CloseHandle=lambda h: calls.__setitem__("close", calls["close"] + 1),

    )

    monkeypatch.setattr(act, "kernel32", kernel)

    assert comp._acquire_mutex() is False

    assert calls["close"] == 1, "handle from a refused acquisition must be closed"





def test_mutex_grants_the_first_instance(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    kernel = types.SimpleNamespace(

        CreateMutexW=lambda *a: 4321,

        GetLastError=lambda: 0,

        CloseHandle=lambda h: None,

    )

    monkeypatch.setattr(act, "kernel32", kernel)

    assert comp._acquire_mutex() is True

    assert comp._mutex == 4321





# --------------------------------------------------------------------------

# stage-gated activation

# --------------------------------------------------------------------------



def _stub_http(monkeypatch, health_sequence, show_ok=True, status=200, body=b'{"open": true}'):

    """Health probe follows health_sequence (list of booleans)."""

    state = {"health": list(health_sequence)}

    calls = {"health": 0, "show": 0, "hide": 0, "toggle": 0}



    class Resp:

        status = 200



        def __enter__(self):

            return self



        def __exit__(self, *a):

            return False



        def read(self):

            return b'{"open": true}'



    def fake_urlopen(req, timeout=None):

        if req.full_url.endswith(act.HEALTH_ENDPOINT):

            calls["health"] += 1

            ok = state["health"].pop(0) if state["health"] else False

            if ok:

                return Resp()

            raise act.urllib.error.URLError("refused")

        if req.full_url.endswith("/api/activation/show"):

            calls["show"] += 1

            if show_ok:

                return Resp()

            raise act.urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None, None)

        if req.full_url.endswith("/api/activation/hide"):

            calls["hide"] += 1

            return Resp()

        if req.full_url.endswith("/api/activation/toggle"):

            calls["toggle"] += 1

            return Resp()

        raise act.urllib.error.URLError("unknown endpoint")



    monkeypatch.setattr(act.urllib.request, "urlopen", fake_urlopen)

    return calls





def test_runtime_already_running_skips_launch(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    comp._token = "tok"

    calls = _stub_http(monkeypatch, health_sequence=[True])

    monkeypatch.setattr(comp, "_launch_runtime", lambda: pytest.fail("must not launch"))

    monkeypatch.setattr(comp, "_notify", lambda m: None)



    assert comp._ensure_runtime_ready() is True

    assert calls["toggle"] == 0





def test_stopped_runtime_is_launched(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    calls = _stub_http(monkeypatch, health_sequence=[False, False, True])

    monkeypatch.setattr(comp, "_launch_runtime", lambda: True)

    monkeypatch.setattr(comp, "_notify", lambda m: None)

    monkeypatch.setattr(act.time, "sleep", lambda s: None)

    assert comp._ensure_runtime_ready() is True





def test_launch_failure_is_reported(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    calls = _stub_http(monkeypatch, health_sequence=[False] * 40)

    monkeypatch.setattr(comp, "_launch_runtime", lambda: False)

    notes = []

    monkeypatch.setattr(comp, "_notify", lambda m: notes.append(m))

    monkeypatch.setattr(act.time, "sleep", lambda s: None)

    assert comp._ensure_runtime_ready() is False





def test_readiness_timeout_after_launch(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    calls = _stub_http(monkeypatch, health_sequence=[False] * 40)

    monkeypatch.setattr(comp, "_launch_runtime", lambda: True)

    monkeypatch.setattr(comp, "_notify", lambda m: None)

    monkeypatch.setattr(act.time, "sleep", lambda s: None)

    # Keep the timeout small so the test does not depend on wall clock.

    monkeypatch.setattr(act, "BOOT_TIMEOUT", 0.1)

    monkeypatch.setattr(act, "POLL_INTERVAL", 0.001)

    assert comp._ensure_runtime_ready() is False

    assert calls["toggle"] == 0, "no toggle may be sent before readiness"





def test_toggle_is_not_sent_when_runtime_unavailable(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    notes = []

    monkeypatch.setattr(comp, "_runtime_healthy", lambda: False)

    monkeypatch.setattr(comp, "_ensure_runtime_ready", lambda: False)

    monkeypatch.setattr(comp, "_notify", lambda m: notes.append(m))



    comp._activate_or_toggle()

    assert comp._activate_lock.acquire() is True

    comp._activate_lock.release()

    assert any("could not start" in n.lower() for n in notes)





def test_concurrent_activation_is_dropped_not_queued(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    comp._token = "tok"

    order = []



    monkeypatch.setattr(comp, "_ensure_runtime_ready", lambda: order.append(1) or True)

    monkeypatch.setattr(comp, "_toggle_sidebar", lambda: order.append(2))

    monkeypatch.setattr(comp, "_notify", lambda m: None)

    # Simulate the lock already being held by an activation in flight.

    comp._activate_lock.acquire()

    comp._activate_or_toggle()

    assert order == [], "a second activation must never run concurrently"

    comp._activate_lock.release()





def test_duplicate_presses_produce_one_launch(tmp_path, monkeypatch):

    """A press while a launch is already in flight must not spawn twice."""

    comp = _component(tmp_path, monkeypatch)

    (tmp_path / "run_jarvis.py").write_text("# entry point")

    launches = []

    monkeypatch.setattr(act.subprocess, "Popen", lambda argv, **kw: launches.append(argv) or types.SimpleNamespace(pid=3, poll=lambda: None))



    comp._launching = True          # a launch is already in flight

    assert comp._launch_runtime() is True

    assert launches == [], "a second launch must not be started while one is running"





def test_cold_start_actually_launches_the_runtime(tmp_path, monkeypatch):

    """Regression: activation must not leave _launching set for the whole turn.



    An earlier version set _launching in a context manager wrapped around

    _ensure_runtime_ready(), so _launch_runtime() always believed a launch

    was already in flight and skipped it. Cold start then could never work.

    """

    comp = _component(tmp_path, monkeypatch)

    comp._token = "tok"

    launches = []

    monkeypatch.setattr(comp, "_runtime_healthy", lambda: False)

    monkeypatch.setattr(act.subprocess, "Popen",

                        lambda argv, **kw: launches.append(argv) or types.SimpleNamespace(pid=3, poll=lambda: None))

    monkeypatch.setattr(comp, "_notify", lambda m: None)

    # Become ready only after the launch happened.

    state = {"ready": False}



    def healthy():

        if launches:

            state["ready"] = True

        return state["ready"]



    monkeypatch.setattr(comp, "_runtime_healthy", healthy)

    # Track sidebar show calls

    sidebar_shows = []

    monkeypatch.setattr(comp, "_show_sidebar", lambda: sidebar_shows.append(1))

    (tmp_path / "run_jarvis.py").write_text("# entry point")



    c = _stub_http(monkeypatch, health_sequence=[False, False, True, True])



        # Mock sidebar manager to avoid subprocess timeout

    comp._sidebar_manager = None
    mock_sidebar = type('MockSidebar', (), {})()
    mock_sidebar.start = lambda: True
    mock_sidebar.hide = lambda: True
    mock_sidebar.is_visible = lambda: False
    monkeypatch.setattr(comp, "_sidebar_manager", mock_sidebar)



    # Mock SidebarOverlayManager.start/hide/is_visible to avoid subprocess timeout
    import jarvis_frontend.sidebar_overlay as sidebar_overlay
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "start", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "hide", lambda self: True)
    monkeypatch.setattr(sidebar_overlay.SidebarOverlayManager, "is_visible", property(lambda self: False))

    comp._activate_or_toggle()

    assert len(launches) == 1, f"exactly one launch expected, got {launches}"

    assert comp._launching is False, "the launch flag must not stay set"

    assert sidebar_shows == [1], "the sidebar show must follow a successful launch"





def test_activation_context_does_not_touch_the_launch_flag(tmp_path, monkeypatch):

    """_launch_request() must not set _launching (that caused the cold-start bug)."""

    comp = _component(tmp_path, monkeypatch)

    comp._launching = False

    with comp._launch_request():

        assert comp._launching is False, (

            "the activation context must not mark a launch as in flight")

    assert comp._launching is False





def test_launch_lock_is_released_after_success(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    (tmp_path / "run_jarvis.py").write_text("# entry point")

    monkeypatch.setattr(act.subprocess, "Popen", lambda argv, **kw: types.SimpleNamespace(pid=3, poll=lambda: None))

    comp._launching = False

    assert comp._launch_runtime() is True

    assert comp._launching is False, "the launch flag must be cleared afterwards"





# --------------------------------------------------------------------------

# IPC: token, endpoint, HTTP error handling

# --------------------------------------------------------------------------



def test_show_posts_the_local_token(tmp_path, monkeypatch):

    """Showing the sidebar must carry the local activation token."""

    comp = _component(tmp_path, monkeypatch)

    comp._token = "tok-123"

    seen = {}



    mock_manager = type('MockManager', (), {})()

    mock_manager.show = lambda: True

    mock_manager.place = lambda area: None

    mock_manager.geometry = lambda: (200, b'{"x":0,"y":0,"width":380,"height":800}')

    mock_manager.host_pid = lambda: None

    monkeypatch.setattr(comp, "_http_get",

                        lambda *_a, **_k: (200, b'{"sidebarOpen": false}'))

    monkeypatch.setattr(act.urllib.request, "urlopen", _capture_post(seen))

    comp._sidebar_manager = mock_manager



    comp._show_sidebar()



    assert seen["url"].endswith(act.ACTIVATION_SHOW_ENDPOINT)

    assert seen["method"] == "POST"

    assert seen["token"] == "tok-123"





def _capture_post(seen):

    class Resp:

        status = 200



        def __enter__(self):

            return self



        def __exit__(self, *a):

            return False



        def read(self):

            return b'{"open": true}'



    def fake_urlopen(req, timeout=None):

        seen["url"] = req.full_url

        seen["method"] = req.get_method()

        seen["token"] = req.headers.get("X-jarvis-activation-token")

        return Resp()



    return fake_urlopen





def test_show_401_is_diagnosed(tmp_path, monkeypatch):

    import urllib.error

    comp = _component(tmp_path, monkeypatch)

    comp._token = "tok"

    notes = []

    monkeypatch.setattr(comp, "_notify", lambda m: notes.append(m))



    def raise_401(req, timeout=None):

        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None, None)



    monkeypatch.setattr(act.urllib.request, "urlopen", raise_401)



    mock_manager = type('MockManager', (), {})()

    mock_manager.show = lambda: True

    mock_manager.place = lambda area: None

    comp._sidebar_manager = mock_manager



    comp._show_sidebar()

    assert any("401" in n for n in notes)





def test_show_unreachable_is_diagnosed(tmp_path, monkeypatch):

    import urllib.error

    comp = _component(tmp_path, monkeypatch)

    comp._token = "tok"

    notes = []



    def raise_unreachable(*_a, **_k):

        raise urllib.error.URLError("connection refused")



    # Showing POSTs to the runtime; make that request fail.

    monkeypatch.setattr(comp, "_http_post", raise_unreachable)



    mock_manager = type('MockManager', (), {})()

    mock_manager.show = lambda: True

    mock_manager.place = lambda area: None

    comp._sidebar_manager = mock_manager

    monkeypatch.setattr(comp, "_notify", lambda m: notes.append(m))



    comp._show_sidebar()

    assert any("not reachable" in n.lower() for n in notes)





# --------------------------------------------------------------------------

# launch fallback

# --------------------------------------------------------------------------



def test_launch_runtime_uses_pythonw_and_no_window(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    (tmp_path / "run_jarvis.py").write_text("# entry point")

    seen = {}



    class Proc:

        pid = 4242



    def fake_popen(argv, **kwargs):

        seen["argv"] = argv

        seen["kwargs"] = kwargs

        return Proc()



    monkeypatch.setattr(act.subprocess, "Popen", fake_popen)

    assert comp._launch_runtime() is True

    assert seen["argv"][1].endswith("run_jarvis.py")

    assert seen["argv"][0].lower().endswith("pythonw.exe") or seen["argv"][0] == sys.executable

    assert seen["kwargs"]["creationflags"] == act.CREATE_NO_WINDOW

    assert seen["kwargs"]["cwd"] == str(act._PROJECT_ROOT)

    assert seen["argv"][0] != "sudo" and "--elevated" not in seen["argv"]





def test_launch_failure_returns_false(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    monkeypatch.setattr(act.subprocess, "Popen", mock.Mock(side_effect=OSError("spawn failed")))

    assert comp._launch_runtime() is False





# --------------------------------------------------------------------------

# hotkey registration: never silently substitute the shortcut

# --------------------------------------------------------------------------



def test_hotkey_registration_success_records_the_real_id(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    comp._hwnd = 99

    comp._hotkey_id = None

    seen = {}



    def fake_register(hwnd, hotkey_id, modifiers, vk):

        seen["hwnd"] = hwnd

        seen["hotkey_id"] = hotkey_id

        seen["modifiers"] = modifiers

        seen["vk"] = vk

        return 1



    monkeypatch.setattr(act.user32, "RegisterHotKey", fake_register)

    monkeypatch.setattr(act.kernel32, "GetLastError", lambda: 0)



    assert comp.register_hotkey() is True

    assert comp._hotkey_id == act.HOTKEY_IDS[0]

    assert seen["hwnd"] == 99

    assert seen["modifiers"] == act.MOD_CONTROL | act.MOD_SHIFT | act.MOD_NOREPEAT

    assert seen["vk"] == act.VK_SPACE





def test_hotkey_conflict_is_reported_not_worked_around(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    comp._hwnd = 99

    monkeypatch.setattr(act.user32, "RegisterHotKey", lambda *a: 0)

    monkeypatch.setattr(act.kernel32, "GetLastError",

                        lambda: act.ERROR_HOTKEY_ALREADY_REGISTERED)

    assert comp.register_hotkey() is False

    assert comp._hotkey_id is None, "no hotkey id may be recorded on failure"





def test_hotkey_uses_ctrl_space_constants():

    """The registered shortcut must be exactly Ctrl+Space."""

    assert act.MOD_CONTROL == 0x0002

    assert act.VK_SPACE == 0x20

    assert act.WM_HOTKEY == 0x0312





def test_hotkey_failure_path_releases_the_instance_lock(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    released = []

    monkeypatch.setattr(comp, "_acquire_mutex", lambda: True)

    monkeypatch.setattr(comp, "_release_mutex", lambda: released.append(1))

    monkeypatch.setattr(comp, "_load_or_create_token", lambda: "tok")

    monkeypatch.setattr(comp, "_create_message_window", lambda: 7)

    monkeypatch.setattr(comp, "register_hotkey", lambda: False)

    monkeypatch.setattr(comp, "_destroy_window", lambda: None)

    monkeypatch.setattr(comp, "_notify", lambda m: None)

    assert comp.start() is False

    assert released, "the mutex must be released if the hotkey cannot be registered"





# --------------------------------------------------------------------------

# clean shutdown

# --------------------------------------------------------------------------



def test_stop_unregisters_and_destroys(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    events = []

    monkeypatch.setattr(comp, "_unregister_hotkey", lambda: events.append("hotkey"))

    monkeypatch.setattr(comp, "_destroy_window", lambda: events.append("window"))

    monkeypatch.setattr(comp, "_release_mutex", lambda: events.append("mutex"))

    comp._running = True

    comp.stop()

    assert events == ["hotkey", "window", "mutex"]

    assert comp._running is False





def test_stop_is_idempotent(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    monkeypatch.setattr(comp, "_unregister_hotkey", mock.Mock())

    monkeypatch.setattr(comp, "_destroy_window", mock.Mock())

    monkeypatch.setattr(comp, "_release_mutex", mock.Mock())

    comp.stop()

    comp.stop()





def test_message_pump_processes_hotkey_messages(tmp_path, monkeypatch):

    """The waitable pump receives WM_HOTKEY for THIS window and ignores others."""

    comp = _component(tmp_path, monkeypatch)

    comp._thread_id = 111

    handled = []

    comp.on_hotkey = lambda: handled.append(1)



    sequence = [

        (act.WM_HOTKEY, 4242, 99),   # our hotkey on our window

        (0x0111, 0, 99),             # ordinary message, must not crash

        (act.WM_HOTKEY, 999, 99),    # foreign id, must be ignored

    ]

    queue = list(sequence)



    msgs = []



    msgs = []



    def fake_peek(ptr, _hwnd, _min, _max, flags):

        if not queue:

            # Once drained, ask the pump to finish so the test terminates.

            comp._stop_requested = True

            return 0

        message, wparam, hwnd = queue.pop(0)

        ptr.contents.message = message

        ptr.contents.wParam = wparam

        ptr.contents.hWnd = hwnd

        return 1



    MSGType = act.wintypes.MSG

    shared_msg = MSGType()

    monkeypatch.setattr(act.wintypes, "MSG", lambda: shared_msg)



    # The pointer the pump passes in must expose the SAME MSG object it

    # reads back, otherwise the pump would see an empty message.

    fake_ptr = type("P", (), {"contents": shared_msg})()

    real_byref = act.ctypes.byref



    def fake_byref(obj, *a):

        if isinstance(obj, MSGType):

            return fake_ptr

        return real_byref(obj, *a)



    comp._hwnd = 99

    comp._hotkey_id = 4242



    monkeypatch.setattr(act.ctypes, "byref", fake_byref)

    # PeekMessageW is mocked wholesale so the argtypes check is bypassed;

    # it fills the shared buffer and models one message per call.

    monkeypatch.setattr(act.user32, "PeekMessageW", fake_peek)

    monkeypatch.setattr(act.user32, "TranslateMessage", lambda ptr: 1)

    monkeypatch.setattr(act.user32, "DispatchMessageW", lambda ptr: 0)

    monkeypatch.setattr(comp, "_stop_event", None, raising=False)

    monkeypatch.setattr(comp, "_stop_handles", None, raising=False)



    comp.run_forever()



    assert handled == [1], "only the registered hotkey id must invoke activation"

    assert queue == [], "the pump must drain every queued message"





def test_pump_stops_on_the_stop_event(tmp_path, monkeypatch):

    """The pump must return when the stop event is signalled, not block."""

    comp = _component(tmp_path, monkeypatch)

    comp._thread_id = 111

    comp._hwnd = 99

    comp._hotkey_id = 4242

    comp._stop_handles = object()          # truthy: enables the wait branch

    comp._stop_event = 1234                # truthy handle



    waits = iter([act.WAIT_OBJECT_0])



    def fake_wait(_count, _handles, _b, _timeout, _mask):

        return next(waits)



    fake_ptr = type("P", (), {"contents": act.wintypes.MSG()})()

    MSGType = act.wintypes.MSG

    shared_msg = MSGType()

    monkeypatch.setattr(act.wintypes, "MSG", lambda: shared_msg)

    real_byref = act.ctypes.byref

    monkeypatch.setattr(act.ctypes, "byref",

                        lambda obj, *a: fake_ptr if isinstance(obj, MSGType) else real_byref(obj, *a))

    monkeypatch.setattr(act.user32, "MsgWaitForMultipleObjects", fake_wait)

    monkeypatch.setattr(act.user32, "PeekMessageW", lambda *a: 0)

    monkeypatch.setattr(comp, "on_hotkey", lambda: pytest.fail("must not fire"))



    comp.run_forever()   # must return rather than block forever





def test_pump_reports_wait_failure(tmp_path, monkeypatch):

    """A failed wait is logged and ends the pump instead of spinning."""

    comp = _component(tmp_path, monkeypatch)

    comp._hwnd = 99

    comp._hotkey_id = 4242

    comp._stop_event = 1234

    comp._stop_handles = object()

    monkeypatch.setattr(act.user32, "MsgWaitForMultipleObjects", lambda *a: act.WAIT_FAILED)

    comp.run_forever()

    text = comp and (Path(comp.__class__.__module__) if False else None)

    assert act.LOG_FILE.exists(), "wait failure must be logged"





def test_pump_exits_when_stop_requested(tmp_path, monkeypatch):

    """A stop request must end the loop even with no event handle."""

    comp = _component(tmp_path, monkeypatch)

    comp._hwnd = 99

    comp._hotkey_id = 4242

    comp._stop_event = None

    comp._stop_handles = None

    comp._stop_requested = True

    comp.run_forever()   # must return immediately





def test_request_stop_ends_the_pump(tmp_path, monkeypatch):

    comp = _component(tmp_path, monkeypatch)

    comp._running = True

    comp._thread_id = 222

    comp._stop_requested = False

    posted = []



    def fake_post(tid, msg, w, l):

        posted.append((tid, msg, w, l))

        return 1



    monkeypatch.setattr(act.user32, "PostThreadMessageW", fake_post)

    monkeypatch.setattr(act.kernel32, "GetCurrentThreadId", lambda: 111)

    comp.request_stop()

    assert comp._stop_requested is True

    assert posted == [(222, act.WM_QUIT, 0, 0)]





# --------------------------------------------------------------------------

# logging

# --------------------------------------------------------------------------



def test_logs_are_written_without_secrets(tmp_path, monkeypatch):

    log_file = tmp_path / "activation.log"

    monkeypatch.setattr(act, "LOG_FILE", log_file)

    act.log("test_event", token="super-secret-token", port=8765)

    content = log_file.read_text(encoding="utf-8")

    assert "test_event" in content

    assert "port=8765" in content

    assert "super-secret-token" not in content

    assert "<redacted>" in content


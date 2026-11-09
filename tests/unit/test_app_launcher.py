from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import jarvis_frontend.apps as apps
from jarvis_frontend.apps import (
    APP_CATALOG,
    AppLauncher,
    LaunchResult,
    is_safe_url,
    web_search_url,
    youtube_search_url,
    youtube_url,
)


class _FakeProc:
    def __init__(self, pid: int = 4242) -> None:
        self.pid = pid


def _launcher(**kwargs) -> AppLauncher:
    defaults = dict(popen=lambda cmd: _FakeProc(), verify_timeout=0.05,
                    verify_interval=0.0, sleep=lambda _s: None)
    defaults.update(kwargs)
    return AppLauncher(**defaults)


def test_catalog_lists_supported_apps():
    cat = _launcher().catalog()
    ids = [a["id"] for a in cat]
    assert {"notepad", "calculator", "explorer", "chrome"} <= set(ids)
    for entry in cat:
        assert isinstance(entry["available"], bool)


def test_launch_verified_by_pid(monkeypatch):
    # This test exercises launch verification, not whether Windows Notepad is
    # installed on the host running pytest.
    monkeypatch.setattr(apps, "_resolve_windows_exe", lambda name: f"C:\\Windows\\System32\\{name}")
    monkeypatch.setattr(apps._ProcessProbes, "pid_alive", staticmethod(lambda pid: True))
    result = _launcher().launch("notepad")
    assert result.ok is True
    assert result.verified_by == "pid"
    assert result.pid == 4242


def test_launch_unknown_app_reports_honestly():
    result = _launcher().launch("warp_drive")
    assert result.ok is False
    assert result.error == "unknown_app"


def test_launch_missing_app_reports_not_found(monkeypatch):
    monkeypatch.setattr(apps, "_resolve_windows_exe", lambda name: None)
    result = _launcher().launch("notepad")
    assert result.ok is False
    assert result.error == "app_not_found"


def test_launch_failure_is_reported_not_faked(monkeypatch):
    monkeypatch.setattr(apps, "_resolve_windows_exe", lambda name: f"C:\\Windows\\System32\\{name}")
    monkeypatch.setattr(apps._ProcessProbes, "pid_alive", staticmethod(lambda pid: False))
    monkeypatch.setattr(apps, "_visible_windows", lambda: [])
    result = _launcher(verify_timeout=0.01).launch("notepad")
    assert result.ok is False
    assert result.error == "verification_failed"


def test_launch_verified_by_window_title(monkeypatch):
    # Spawned pid exits (delegation) but a real window appears.
    monkeypatch.setattr(apps, "_resolve_windows_exe", lambda name: f"C:\\Windows\\System32\\{name}")
    monkeypatch.setattr(apps._ProcessProbes, "pid_alive", staticmethod(lambda pid: False))
    monkeypatch.setattr(apps, "_visible_windows", lambda: [("Calculator", "ApplicationFrameWindow")])
    result = _launcher().launch("calculator")
    assert result.ok is True
    assert result.verified_by == "window_title"


def test_launch_verified_by_class_delta(monkeypatch):
    from dataclasses import replace
    monkeypatch.setattr(apps, "APP_CATALOG", tuple(
        replace(spec, resolve=lambda: r"C:\Windows\explorer.exe")
        if spec.app_id == "explorer" else spec
        for spec in apps.APP_CATALOG
    ))
    monkeypatch.setattr(apps._ProcessProbes, "pid_alive", staticmethod(lambda pid: False))
    state = {"windows": [("old", "CabinetWClass")]}

    def popen(_cmd):
        # A new Explorer window appears between the pre-launch snapshot
        # and the verification poll.
        state["windows"] = [("old", "CabinetWClass"), ("new", "CabinetWClass")]
        return _FakeProc()

    monkeypatch.setattr(apps, "_visible_windows", lambda: list(state["windows"]))
    result = _launcher(popen=popen).launch("explorer")
    assert result.ok is True
    assert result.verified_by == "class_delta"


def test_launch_requires_exec_app_permission():
    launcher = _launcher()
    launcher._security.revoke(apps.Permission.EXECUTE_APP)
    result = launcher.launch("notepad")
    assert result.ok is False
    assert result.error == "not_authorized"


def test_open_url_rejects_non_http_schemes():
    for bad in ("javascript:alert(1)", "file:///C:/x", "data:text/html,x", "cmd"):
        result = _launcher().open_url(bad)
        assert result.ok is False
        assert result.error == "unsupported_url"


def test_open_url_without_browser_reports_unavailable():
    result = _launcher(browser_resolver=lambda: None).open_url("https://www.youtube.com/")
    assert result.ok is False
    assert result.error == "browser_unavailable"


def test_open_url_verified(monkeypatch):
    monkeypatch.setattr(apps._ProcessProbes, "pid_alive", staticmethod(lambda pid: True))
    result = _launcher().open_url("https://www.youtube.com/", label="YouTube")
    assert result.ok is True
    assert result.verified_by == "pid"


def test_url_builders():
    assert youtube_url() == "https://www.youtube.com/"
    assert youtube_search_url("jarvis Iron Man") == \
        "https://www.youtube.com/results?search_query=jarvis+Iron+Man"
    assert web_search_url("iron man").startswith("https://www.google.com/search?q=")
    assert is_safe_url("https://x.com") and not is_safe_url("javascript:x")


def test_catalog_specs_cover_verification():
    for spec in APP_CATALOG:
        assert spec.verify, f"{spec.app_id} has no verification strategy"

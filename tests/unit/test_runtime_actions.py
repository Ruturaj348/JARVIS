from __future__ import annotations

import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import jarvis_frontend.runtime as rt
from jarvis_frontend.apps import LaunchResult


@pytest.fixture()
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_VOICE_MOCK", "1")
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    r = rt.JarvisRuntime()
    r.start()
    yield r
    r.stop()


def test_launch_app_returns_verified_result(runtime, monkeypatch):
    monkeypatch.setattr(runtime.apps, "launch", lambda app_id: LaunchResult(
        True, app_id, label="Notepad", verified_by="pid", detail="Notepad verified via pid"))
    out = runtime.action("launch_app", {"app_id": "notepad"})
    assert out["ok"] is True
    assert out["verified_by"] == "pid"
    titles = [n["title"] for n in runtime.snapshot()["notifications"]]
    assert any("Notepad" in t for t in titles)


def test_launch_app_failed_result_is_honest(runtime, monkeypatch):
    monkeypatch.setattr(runtime.apps, "launch", lambda app_id: LaunchResult(
        False, app_id, label="Notepad", error="verification_failed", detail="nope"))
    out = runtime.action("launch_app", {"app_id": "notepad"})
    assert out["ok"] is False
    levels = [n["level"] for n in runtime.snapshot()["notifications"]]
    assert "error" in levels


def test_launch_app_requires_app_id(runtime):
    with pytest.raises(ValueError):
        runtime.action("launch_app", {})


def test_open_url_service_mapping(runtime, monkeypatch):
    seen = {}

    def fake_open_url(url, label):
        seen["url"], seen["label"] = url, label
        return LaunchResult(True, url, label=label, verified_by="pid")

    monkeypatch.setattr(runtime.apps, "open_url", fake_open_url)
    runtime.action("open_url", {"service": "youtube"})
    assert seen["url"] == "https://www.youtube.com/"
    runtime.action("open_url", {"service": "youtube_search", "query": "iron man"})
    assert "search_query=iron+man" in seen["url"]
    with pytest.raises(ValueError):
        runtime.action("open_url", {"service": "youtube_search"})


def test_unsupported_action_raises(runtime):
    with pytest.raises(ValueError):
        runtime.action("definitely_not_an_action", {})


def test_assistant_standby_is_real_state(runtime):
    assert runtime.snapshot()["high_level_state"] == "LISTENING"
    runtime.action("assistant_standby", {"standby": True})
    assert runtime.snapshot()["high_level_state"] == "SLEEPING"
    runtime.action("assistant_standby", {"standby": False})
    assert runtime.snapshot()["high_level_state"] == "LISTENING"


def test_mic_action_persists_setting(runtime):
    runtime.action("mic", {"active": True})
    snap = runtime.snapshot()
    assert snap["mic"] is True
    assert snap["settings"]["mic"] is True
    runtime.action("screen_share", {"active": True})
    assert runtime.snapshot()["settings"]["screenShare"] is True


def test_notification_action_stores_entries(runtime):
    runtime.action("notification", {"title": "Hello", "message": "world", "level": "warn"})
    notifs = runtime.snapshot()["notifications"]
    assert notifs and notifs[0]["title"] == "Hello" and notifs[0]["level"] == "warn"


def test_news_is_labeled_not_mocked(runtime):
    mock_markers = ("markets rally", "breakthrough", "spacex", "quantum")
    for item in runtime.snapshot()["news"]:
        assert item["category"] == "Notice"
        assert not any(marker in item["title"].lower() for marker in mock_markers)


def test_snapshot_exposes_apps_and_capabilities(runtime):
    snap = runtime.snapshot()
    assert {"notepad", "calculator", "explorer", "chrome"} <= {a["id"] for a in snap["apps"]}
    caps = snap["capabilities"]
    assert caps["app_launch"] is True and caps["browser_open"] is True
    assert caps["speech_to_text"] is False and caps["desktop_automation"] is False
    assert caps["news_feed"] is False and caps["weather_feed"] is False


def test_gpu_telemetry_absent_not_faked(runtime):
    assert runtime.snapshot()["resources"]["gpu"] is None

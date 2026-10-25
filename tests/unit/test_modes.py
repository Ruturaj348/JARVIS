from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.runtime import JarvisRuntime, parse_mode_intent


def make_runtime(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    monkeypatch.setattr(rt, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    monkeypatch.setattr(rt, "ACTIVATION_TOKEN_FILE", tmp_path / "activation_token.json")
    monkeypatch.setattr(rt, "ACTIVATION_API_FILE", tmp_path / "activation_api.json")
    return JarvisRuntime(news_enabled=False)


def test_parse_combat_mode_case_insensitive():
    assert parse_mode_intent("please COMBAT MODE") == {"mode": "combat", "query": ""}


def test_parse_deep_research_mode_and_following_query():
    assert parse_mode_intent("Deep research mode compare laptop battery life") == {
        "mode": "deep_research", "query": "compare laptop battery life"
    }


def test_latest_mode_phrase_wins_without_reusing_prior_mode_as_query():
    assert parse_mode_intent("Combat mode no, Deep research mode") == {
        "mode": "deep_research", "query": ""
    }


def test_exit_phrases_return_to_normal_without_reentering_mode():
    assert parse_mode_intent("exit combat mode") == {"mode": "normal", "query": ""}
    assert parse_mode_intent("return to normal mode") == {"mode": "normal", "query": ""}


def test_text_command_activates_mode_and_snapshot_reports_engine_limits(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = runtime.send_message("Please switch to deep research mode and compare laptops")
    snap = runtime.snapshot()
    assert result["modeActivated"] is True
    assert result["mode"] == "deep_research"
    assert snap["activeMode"] == "deep_research"
    assert snap["modeQuery"] == "compare laptops"
    assert snap["modeCapabilities"]["liveResearch"] is False
    runtime.stop()


def test_mode_action_can_exit_to_normal(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = runtime.action("activate_mode", {"mode": "combat"})
    assert result["modeActivated"] is True
    assert runtime.snapshot()["activeMode"] == "combat"
    runtime.action("exit_mode", {})
    assert runtime.snapshot()["activeMode"] == "normal"
    runtime.stop()


def test_mode_ui_text_can_switch_modes(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.activate_mode("combat")
    result = runtime.action("mode_event", {
        "mode": "combat", "event_type": "combat:command-submit",
        "payload": {"text": "Deep research mode compare two options"},
    })
    assert result["modeActivated"] is True
    assert runtime.snapshot()["activeMode"] == "deep_research"
    runtime.stop()

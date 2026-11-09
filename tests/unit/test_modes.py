from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.runtime import JarvisRuntime


def make_runtime(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    monkeypatch.setattr(rt, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    monkeypatch.setattr(rt, "ACTIVATION_TOKEN_FILE", tmp_path / "activation_token.json")
    monkeypatch.setattr(rt, "ACTIVATION_API_FILE", tmp_path / "activation_api.json")
    return JarvisRuntime(news_enabled=False)


def test_set_mode_normal_to_combat(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = runtime.set_mode("combat")
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "combat"
    assert runtime.snapshot()["activeMode"] == "combat"
    runtime.stop()


def test_set_mode_combat_to_deep_research(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.set_mode("combat")
    assert runtime.snapshot()["activeMode"] == "combat"

    result = runtime.set_mode("deep_research")
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "deep_research"
    assert runtime.snapshot()["activeMode"] == "deep_research"
    runtime.stop()


def test_set_mode_deep_research_to_normal(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.set_mode("deep_research")
    assert runtime.snapshot()["activeMode"] == "deep_research"

    result = runtime.set_mode("normal")
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "normal"
    assert runtime.snapshot()["activeMode"] == "normal"
    runtime.stop()


def test_set_mode_invalid_raises(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    try:
        runtime.set_mode("invalid_mode")
        assert False, "Expected ValueError"
    except ValueError as e:
        assert "invalid mode" in str(e).lower()
    runtime.stop()


def test_send_message_combat_mode(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = runtime.send_message("combat mode")
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "combat"
    assert runtime.snapshot()["activeMode"] == "combat"
    runtime.stop()


def test_send_message_deep_research(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = runtime.send_message("deep research")
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "deep_research"
    assert runtime.snapshot()["activeMode"] == "deep_research"
    runtime.stop()


def test_send_message_exit_mode(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.set_mode("combat")
    assert runtime.snapshot()["activeMode"] == "combat"

    result = runtime.send_message("exit mode")
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "normal"
    assert runtime.snapshot()["activeMode"] == "normal"
    runtime.stop()


def test_send_message_exit_mode_alt(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.set_mode("deep_research")
    assert runtime.snapshot()["activeMode"] == "deep_research"

    result = runtime.send_message("exit_mode")
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "normal"
    assert runtime.snapshot()["activeMode"] == "normal"
    runtime.stop()


def test_send_message_unknown_not_mode_change(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = runtime.send_message("hello world")
    assert result["ok"] is False
    assert result["reason"] == "no_ai_backend"
    assert runtime.snapshot()["activeMode"] == "normal"
    runtime.stop()


def test_set_mode_action_via_action_method(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = runtime.action("set_mode", {"mode": "combat"})
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "combat"
    assert runtime.snapshot()["activeMode"] == "combat"
    runtime.stop()


def test_set_mode_action_exit_mode(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.set_mode("combat")
    assert runtime.snapshot()["activeMode"] == "combat"

    result = runtime.action("exit_mode", {})
    assert result["ok"] is True
    assert result["result"]["modeActivated"] is True
    assert result["state"]["activeMode"] == "normal"
    assert runtime.snapshot()["activeMode"] == "normal"
    runtime.stop()


def test_mode_published_on_bus(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    received = []

    def listener(event):
        received.append(event)

    runtime.bus.subscribe("MODE_CHANGE", listener)
    runtime.set_mode("combat")
    assert len(received) == 1
    assert received[0].topic == "MODE_CHANGE"
    assert received[0].payload["mode"] == "combat"
    runtime.stop()


def test_snapshot_reports_active_mode(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    snap = runtime.snapshot()
    assert "activeMode" in snap
    assert snap["activeMode"] == "normal"

    runtime.set_mode("combat")
    snap = runtime.snapshot()
    assert snap["activeMode"] == "combat"

    runtime.set_mode("deep_research")
    snap = runtime.snapshot()
    assert snap["activeMode"] == "deep_research"

    runtime.set_mode("normal")
    snap = runtime.snapshot()
    assert snap["activeMode"] == "normal"
    runtime.stop()

def test_voice_mode_change_is_runtime_owned_from_immersive_mode(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    try:
        runtime.set_mode("combat")
        result = runtime._route_voice_command("Normal Mode", "combat")
        assert result.get("ok") is True
        assert runtime.active_mode == "normal"

        runtime.set_mode("deep_research")
        result = runtime._route_voice_command("Combat Mode", "deep_research")
        assert result.get("ok") is True
        assert runtime.active_mode == "combat"
    finally:
        runtime.stop()

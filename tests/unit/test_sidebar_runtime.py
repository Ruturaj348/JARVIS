"""Unit tests for sidebar + activation runtime wiring (JarvisRuntime)."""

from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.runtime import JarvisRuntime


def _runtime(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setenv("JARVIS_VOICE_MOCK", "1")
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    monkeypatch.setattr(rt, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    monkeypatch.setattr(rt, "ACTIVATION_TOKEN_FILE", tmp_path / "activation_token.json")
    monkeypatch.setattr(rt, "ACTIVATION_API_FILE", tmp_path / "activation_api.json")
    runtime = JarvisRuntime()
    runtime.start()
    return runtime


def test_activation_token_is_persistent(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        assert isinstance(runtime.activation_token, str)
        assert len(runtime.activation_token) > 0
        assert (tmp_path / "activation_token.json").exists()
    finally:
        runtime.stop()


def test_activation_token_reused_across_runs(tmp_path, monkeypatch):
    import json
    first = _runtime(tmp_path, monkeypatch)
    token = first.activation_token
    first.stop()

    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    monkeypatch.setattr(rt, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    monkeypatch.setattr(rt, "ACTIVATION_TOKEN_FILE", tmp_path / "activation_token.json")
    second = JarvisRuntime()
    second.start()
    try:
        assert second.activation_token == token
    finally:
        second.stop()


def test_toggle_sidebar_flips_state_and_publishes(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        received = []
        runtime.bus.subscribe("SIDEBAR_STATE", lambda e: received.append(e.payload))
        initial = runtime.sidebar_open
        first = runtime.toggle_sidebar()
        assert first is not initial
        second = runtime.toggle_sidebar()
        assert second is initial
        assert len(received) == 2
        assert received[0] == {"open": first}
        assert received[1] == {"open": second}
    finally:
        runtime.stop()


def test_sidebar_action_toggles_sidebar(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        before = runtime.sidebar_open
        runtime.action("sidebar", {"open": not before})
        assert runtime.sidebar_open is (not before)
        assert runtime.snapshot()["sidebarOpen"] is (not before)
    finally:
        runtime.stop()


def test_sidebar_toggle_wakes_from_standby(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        runtime.standby = True
        first = runtime.toggle_sidebar()
        assert first is True
        assert runtime.standby is False
    finally:
        runtime.stop()


def test_send_message_returns_honest_result(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        result = runtime.send_message("hello jarvis")
        assert result["ok"] is False
        assert result["reason"] == "no_ai_backend"
        assert isinstance(result["text"], str) and result["text"]
    finally:
        runtime.stop()


def test_send_message_action_returns_result(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        result = runtime.action("send_message", {"text": "hi"})
        assert result["ok"] is False
        assert result["reason"] == "no_ai_backend"
    finally:
        runtime.stop()


def test_send_message_rejects_empty_text(tmp_path, monkeypatch):
    import pytest
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        with pytest.raises(ValueError):
            runtime.action("send_message", {"text": "   "})
    finally:
        runtime.stop()


def test_send_message_publishes_user_message_event(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        payloads = []
        runtime.bus.subscribe("USER_MESSAGE", lambda e: payloads.append(e.payload))
        runtime.action("send_message", {"text": "ping"})
        assert payloads and payloads[0]["text"] == "ping"
    finally:
        runtime.stop()


def test_cancel_turn_action_publishes_event(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        payloads = []
        runtime.bus.subscribe("CANCEL_TURN", lambda e: payloads.append(e.payload))
        runtime.action("cancel_turn", {})
        assert payloads and payloads[0]["reason"] == "user"
    finally:
        runtime.stop()


def test_snapshot_includes_session_and_capabilities(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        snap = runtime.snapshot()
        assert "sessionId" in snap and snap["sessionId"]
        assert snap["capabilities"]["thinking"] is False
        assert snap["capabilities"]["speech_to_text"] is False
        assert snap["capabilities"]["app_launch"] is True
    finally:
        runtime.stop()


def test_user_message_marks_no_fake_assistant_reply(tmp_path, monkeypatch):
    runtime = _runtime(tmp_path, monkeypatch)
    try:
        replies = []
        runtime.bus.subscribe("ASSISTANT_RESPONSE", lambda e: replies.append(e.payload))
        runtime.send_message("hello")
        assert replies == [], "no assistant reply must be fabricated"
    finally:
        runtime.stop()
from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import jarvis_frontend.runtime as rt
from jarvis_core.events import Event


@pytest.fixture()
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_VOICE_MOCK", "1")
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    r = rt.JarvisRuntime()
    r.start()
    yield r
    r.stop()


def test_time_mishear_is_corrected(runtime):
    assert runtime._correct_transcript("what is thirteen") == ("what is the time", "what is thirteen")
    assert runtime._correct_transcript("what is the day") == ("what is the date", "what is the day")


def test_wake_word_token_is_corrected_and_kept(runtime):
    corrected, original = runtime._correct_transcript("jervis open notepad")
    assert corrected == "jarvis open notepad"
    assert original == "jervis open notepad"


def test_freeform_speech_is_untouched(runtime):
    text = "tell me about reusable rockets"
    assert runtime._correct_transcript(text) == (text, None)


def test_voice_mishear_routes_time_answer(runtime):
    runtime._voice_speaking_until = 0.0
    runtime.bus.publish(Event(
        topic="voice:transcript",
        payload={"text": "what is thirteen", "transcript_id": uuid.uuid4().hex, "confidence": 0.5},
        source="test",
    ))
    result = (runtime._voice_last_result or {}).get("result") or {}
    assert result.get("intent") == "time"
    assert result.get("answer")


def test_typed_time_question_is_answered(runtime):
    out = runtime.send_message("what is the time")
    assert out["ok"] is True
    assert out["intent"] == "time"
    assert out["answer"].startswith("It is ")


def test_mute_command_variants(runtime):
    assert runtime._is_mute_command("mute")
    assert runtime._is_mute_command("Jarvis, mute!")
    assert runtime._is_mute_command("hey jarvis mute")
    assert runtime._is_mute_command("stop talking")
    assert not runtime._is_mute_command("mute the music")


def test_spoken_mute_stops_speaking_and_listening(runtime):
    runtime._sapi_ok = True
    runtime.apply_setting("mic", True)
    runtime._voice_start({"surface": "normal"})
    assert runtime.voice.active_session is not None
    runtime._voice_speaking_until = time.monotonic() + 5
    runtime._voice_last_spoken_text = "it is six seventeen p m"
    runtime.bus.publish(Event(
        topic="voice:transcript",
        payload={"text": "mute", "transcript_id": uuid.uuid4().hex},
        source="test",
    ))
    assert runtime._speech_cancel.is_set()
    assert runtime.voice.active_session is None
    assert runtime._voice_speaking_until == 0.0
    assert runtime._voice_last_spoken_text == ""


def test_typed_mute(runtime):
    out = runtime.send_message("mute")
    assert out["intent"] == "mute"
    assert out["ok"] is True

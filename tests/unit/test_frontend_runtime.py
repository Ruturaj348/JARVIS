from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.runtime import JarvisRuntime


def test_runtime_starts_and_exposes_core_state(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    runtime = JarvisRuntime()
    runtime.start()
    snap = runtime.snapshot()
    assert snap["lifecycle"] == "RUNNING"
    assert snap["high_level_state"] == "LISTENING"
    assert snap["capabilities"]["frontend"] is True
    assert snap["capabilities"]["thinking"] is False
    runtime.stop()


def test_runtime_settings_persist(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    runtime = JarvisRuntime()
    runtime.apply_setting("sidebarDefault", True)
    assert runtime.snapshot()["settings"]["sidebarDefault"] is True
    assert (tmp_path / "settings.json").exists()


def test_runtime_task_events_persist(tmp_path, monkeypatch):
    import jarvis_frontend.runtime as rt
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    runtime = JarvisRuntime()
    runtime.update_task_event("taskAdd", {"date": "2026-10-08", "task": {"id": "t1", "title": "Test", "done": False}})
    assert runtime.snapshot()["tasks"]["2026-10-08"][0]["id"] == "t1"


def test_load_json_accepts_utf8_bom_settings(tmp_path):
    import json
    from jarvis_frontend.runtime import _load_json

    settings_file = tmp_path / "settings.json"
    settings_file.write_bytes(b"\xef\xbb\xbf" + json.dumps({"mic": True}).encode("utf-8"))

    assert _load_json(settings_file, {"mic": False}) == {"mic": True}

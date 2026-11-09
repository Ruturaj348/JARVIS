from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.sessions import SessionStore


@pytest.fixture()
def store(tmp_path):
    return SessionStore(tmp_path)


def test_empty_store_writes_nothing(store, tmp_path):
    assert store.active_id() is None
    assert store.list()["sessions"] == []
    assert not (tmp_path / "sessions_index.json").exists()
    assert not (tmp_path / "sessions").exists()


def test_create_and_auto_title(store):
    created = store.create()
    sid = created["activeId"]
    assert store.active_id() == sid
    assert store.list()["sessions"][0]["title"] == ""
    store.append(sid, "user", "Plan my trip to Kyoto next spring")
    store.append(sid, "assistant", "Sure, here is a plan.")
    entry = store.list()["sessions"][0]
    assert entry["title"] == "Plan my trip to Kyoto next spring"
    assert entry["messageCount"] == 2
    assert entry["preview"] == "Sure, here is a plan."


def test_titles_are_truncated(store):
    sid = store.create()["activeId"]
    store.append(sid, "user", "x" * 200)
    title = store.list()["sessions"][0]["title"]
    assert len(title) <= 60
    assert title.endswith("\u2026")


def test_search_matches_title_preview_and_body(store):
    a = store.create()["activeId"]
    store.append(a, "user", "Alpha project notes")
    store.append(a, "assistant", "Remember the launch date")
    b = store.create()["activeId"]
    store.append(b, "user", "Groceries for the weekend")

    assert [s["id"] for s in store.list("alpha")["sessions"]] == [a]
    assert [s["id"] for s in store.list("launch date")["sessions"]] == [a]
    assert [s["id"] for s in store.list("groceries")["sessions"]] == [b]
    assert store.list("nothing-here")["sessions"] == []


def test_list_pagination(store):
    ids = []
    for i in range(5):
        sid = store.create()["activeId"]
        store.append(sid, "user", f"message {i}")
        ids.append(sid)
    page = store.list(limit=2, offset=0)
    assert page["total"] == 5
    assert len(page["sessions"]) == 2
    assert page["sessions"][0]["id"] == ids[-1]


def test_get_paginates_messages(store):
    sid = store.create()["activeId"]
    for i in range(7):
        store.append(sid, "user", f"m{i}")
    first = store.get(sid, limit=3)
    assert [m["text"] for m in first["messages"]] == ["m4", "m5", "m6"]
    assert first["hasMore"] is True
    earlier = store.get(sid, limit=3, before=first["oldestTs"])
    assert [m["text"] for m in earlier["messages"]] == ["m1", "m2", "m3"]
    assert earlier["hasMore"] is True
    oldest = store.get(sid, limit=3, before=earlier["oldestTs"])
    assert [m["text"] for m in oldest["messages"]] == ["m0"]
    assert oldest["hasMore"] is False


def test_persists_across_instances(tmp_path):
    first = SessionStore(tmp_path)
    sid = first.create("Kept conversation")["activeId"]
    first.append(sid, "user", "hello")
    second = SessionStore(tmp_path)
    assert second.active_id() == sid
    assert second.get(sid)["session"]["title"] == "Kept conversation"
    assert second.get(sid)["messages"][0]["text"] == "hello"


def test_corrupt_index_rebuilds_from_session_files(tmp_path):
    store = SessionStore(tmp_path)
    sid = store.create()["activeId"]
    store.append(sid, "user", "recover me")
    (tmp_path / "sessions_index.json").write_text("{not json", encoding="utf-8")
    rebuilt = SessionStore(tmp_path)
    sessions = rebuilt.list()["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["id"] == sid
    assert sessions[0]["title"] == "recover me"
    assert rebuilt.active_id() == sid


def test_rename_and_delete(store, tmp_path):
    sid = store.create()["activeId"]
    store.append(sid, "user", "first")
    store.rename(sid, "  Renamed   conversation ")
    assert store.list()["sessions"][0]["title"] == "Renamed conversation"

    other = store.create()["activeId"]
    store.append(other, "user", "second")
    assert store.active_id() == other
    result = store.delete(other)
    assert result["deleted"] == other
    assert result["activeId"] == sid
    assert not (tmp_path / "sessions" / f"{other}.json").exists()
    assert [s["id"] for s in store.list()["sessions"]] == [sid]


def test_delete_last_session_leaves_store_empty(store):
    sid = store.create()["activeId"]
    assert store.delete(sid)["activeId"] is None
    assert store.list()["sessions"] == []


def test_resolve_id_creates_only_when_needed(store):
    sid = store.resolve_id()
    assert store.active_id() == sid
    assert store.resolve_id() == sid
    other = store.create()["activeId"]
    assert store.resolve_id(sid) == sid
    assert store.active_id() == sid
    assert other != sid


def test_resolve_id_ignores_unknown_and_malformed(store):
    real = store.create()["activeId"]
    assert store.resolve_id("../../etc/passwd") == real
    assert store.resolve_id("doesnotexist123") == real
    assert store.resolve_id(12345) == real


def test_invalid_id_cannot_escape_data_dir(store):
    with pytest.raises(ValueError):
        store.get("../secrets")
    with pytest.raises(ValueError):
        store.append("a" * 100, "user", "x")


def test_append_rejects_unknown_role(store):
    sid = store.create()["activeId"]
    with pytest.raises(ValueError):
        store.append(sid, "root", "nope")


def test_index_json_shape(store, tmp_path):
    sid = store.create()["activeId"]
    store.append(sid, "user", "shape check")
    index = json.loads((tmp_path / "sessions_index.json").read_text(encoding="utf-8"))
    assert index["version"] == 1
    assert index["activeId"] == sid
    entry = index["sessions"][0]
    for key in ("id", "title", "createdAt", "updatedAt", "mode",
                "messageCount", "preview", "searchText"):
        assert key in entry


# --------------------------------------------------------------------- runtime
import jarvis_frontend.runtime as rt


@pytest.fixture()
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_VOICE_MOCK", "1")
    monkeypatch.setattr(rt, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(rt, "TASKS_FILE", tmp_path / "tasks.json")
    r = rt.JarvisRuntime()
    r.start()
    yield r
    r.stop()


def test_send_message_persists_the_turn(runtime):
    result = runtime.send_message("what time is it")
    sid = result["sessionId"]
    assert runtime.sessions.active_id() == sid
    doc = runtime.sessions.get(sid)
    roles = [m["role"] for m in doc["messages"]]
    assert roles == ["user", "assistant"]
    assert doc["messages"][0]["text"] == "what time is it"
    assert runtime.snapshot()["sessionsActiveId"] == sid


def test_send_message_requires_text(runtime):
    with pytest.raises(ValueError):
        runtime.send_message("   ")


def test_send_message_continues_a_named_session(runtime):
    first = runtime.send_message("what time is it")["sessionId"]
    second = runtime.send_message("what time is it", session_id=first)["sessionId"]
    assert first == second
    assert runtime.sessions.get(first)["session"]["messageCount"] == 4


def test_session_actions_round_trip(runtime):
    listed = runtime.action("sessions_list", {})
    assert listed["sessions"] == []

    created = runtime.action("sessions_new", {})
    sid = created["activeId"]
    assert runtime.sessions.active_id() == sid

    renamed = runtime.action("sessions_rename", {"session_id": sid, "title": "Mine"})
    assert renamed["session"]["title"] == "Mine"

    got = runtime.action("sessions_get", {"session_id": sid})
    assert got["session"]["id"] == sid

    deleted = runtime.action("sessions_delete", {"session_id": sid})
    assert deleted["deleted"] == sid


def test_news_notifications_are_off_by_default(runtime):
    assert runtime.settings["newsNotificationsEnabled"] is False
    suppressed = runtime.add_notification("Headline", "markets rally", "info", source="news")
    assert suppressed["suppressed"] is True
    assert all(n["title"] != "Headline" for n in runtime.snapshot()["notifications"])

    normal = runtime.add_notification("Reminder", "stand up", "info")
    assert normal.get("suppressed") is None
    assert any(n["title"] == "Reminder" for n in runtime.snapshot()["notifications"])


def test_news_notifications_can_be_enabled(runtime):
    runtime.apply_setting("newsNotificationsEnabled", True)
    delivered = runtime.add_notification("Headline", "markets rally", "info", source="news")
    assert delivered.get("suppressed") is None
    assert any(n["title"] == "Headline" for n in runtime.snapshot()["notifications"])


def test_default_settings_include_news_flag():
    assert rt.DEFAULT_SETTINGS["newsNotificationsEnabled"] is False

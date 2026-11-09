"""Persistent conversation sessions for the JARVIS frontend runtime.

One small JSON index (``data/sessions_index.json``) holds the searchable
summary of every conversation; each conversation's messages live in their
own file under ``data/sessions/<id>.json``. That keeps the list fast on a
4 GB machine (the index alone is read for the panel) and messages lazy:
a session is only read when it is opened.

The store is deliberately plain JSON written with the same atomic
tmp+replace pattern the runtime already uses for settings/tasks, so it
needs no new dependency and no second database.
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

SESSION_VERSION = 1
MAX_TITLE = 60
MAX_PREVIEW = 180
MAX_SEARCH_TEXT = 4000
DEFAULT_LIST_LIMIT = 20
MAX_LIST_LIMIT = 100
DEFAULT_MESSAGE_LIMIT = 50
MAX_MESSAGE_LIMIT = 200
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
_ROLES = ("user", "assistant", "system")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_title(text: str, limit: int = MAX_TITLE) -> str:
    value = " ".join(str(text or "").split())
    if len(value) > limit:
        value = value[: limit - 1].rstrip() + "\u2026"
    return value


def _clean_text(text: Any) -> str:
    return str(text if text is not None else "")


def _load_json(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        pass
    return default


def _save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


class SessionStore:
    """Thread-safe, lazy-loading conversation store."""

    def __init__(self, data_dir: Path) -> None:
        self.root = Path(data_dir)
        self.dir = self.root / "sessions"
        self.index_path = self.root / "sessions_index.json"
        self._lock = threading.RLock()
        self._index = self._load_index()
        self._cache: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # index
    # ------------------------------------------------------------------
    def _load_index(self) -> dict[str, Any]:
        raw = _load_json(self.index_path, None)
        if isinstance(raw, dict) and isinstance(raw.get("sessions"), list):
            sessions = [self._sanitize_entry(e) for e in raw["sessions"]]
            sessions = [e for e in sessions if e]
            active = raw.get("activeId")
            if not isinstance(active, str) or not any(e["id"] == active for e in sessions):
                active = sessions[0]["id"] if sessions else None
            return {"version": SESSION_VERSION, "activeId": active, "sessions": sessions}
        # Missing or corrupt index: rebuild from the per-session files so a
        # damaged index never hides conversations.
        return self._rebuild_index()

    def _sanitize_entry(self, entry: Any) -> Optional[dict[str, Any]]:
        if not isinstance(entry, dict):
            return None
        sid = entry.get("id")
        if not isinstance(sid, str) or not _ID_RE.match(sid):
            return None
        created = entry.get("createdAt") if isinstance(entry.get("createdAt"), str) else _now_iso()
        updated = entry.get("updatedAt") if isinstance(entry.get("updatedAt"), str) else created
        return {
            "id": sid,
            "title": _clean_title(entry.get("title", "")),
            "createdAt": created,
            "updatedAt": updated,
            "mode": str(entry.get("mode") or "normal")[:24],
            "messageCount": max(0, int(entry.get("messageCount") or 0)),
            "preview": _clean_text(entry.get("preview", ""))[:MAX_PREVIEW],
            "searchText": _clean_text(entry.get("searchText", ""))[:MAX_SEARCH_TEXT],
        }

    def _rebuild_index(self) -> dict[str, Any]:
        sessions: list[dict[str, Any]] = []
        try:
            if self.dir.is_dir():
                for path in self.dir.glob("*.json"):
                    if path.name.endswith(".tmp"):
                        continue
                    doc = _load_json(path, None)
                    if not isinstance(doc, dict):
                        continue
                    messages = doc.get("messages")
                    if not isinstance(messages, list):
                        continue
                    sid = str(doc.get("id") or path.stem)
                    if not _ID_RE.match(sid):
                        continue
                    entry = self._entry_from_messages(sid, messages,
                                                       doc.get("title", ""),
                                                       doc.get("mode", "normal"),
                                                       doc.get("createdAt"),
                                                       doc.get("updatedAt"))
                    sessions.append(entry)
        except Exception:
            sessions = []
        sessions.sort(key=lambda e: e.get("updatedAt", ""), reverse=True)
        return {"version": SESSION_VERSION,
                "activeId": sessions[0]["id"] if sessions else None,
                "sessions": sessions}

    def _entry_from_messages(self, sid: str, messages: list[Any], title: Any,
                             mode: Any, created: Any, updated: Any) -> dict[str, Any]:
        clean = [m for m in messages if isinstance(m, dict) and m.get("role") in _ROLES]
        first_user = next((m for m in clean if m.get("role") == "user"), None)
        auto_title = _clean_title(first_user.get("text", "")) if first_user else ""
        last = clean[-1] if clean else {}
        search_parts = []
        total = 0
        for m in clean:
            text = _clean_text(m.get("text", ""))
            if total >= MAX_SEARCH_TEXT:
                break
            search_parts.append(text)
            total += len(text) + 1
        created_iso = created if isinstance(created, str) and created else _now_iso()
        updated_iso = updated if isinstance(updated, str) and updated else created_iso
        return {
            "id": sid,
            "title": _clean_title(title) or auto_title,
            "createdAt": created_iso,
            "updatedAt": updated_iso,
            "mode": str(mode or "normal")[:24],
            "messageCount": len(clean),
            "preview": _clean_text(last.get("text", ""))[:MAX_PREVIEW],
            "searchText": " ".join(search_parts)[:MAX_SEARCH_TEXT],
        }

    def _save_index(self) -> None:
        _save_json(self.index_path, self._index)

    def _entry(self, sid: str) -> Optional[dict[str, Any]]:
        for entry in self._index["sessions"]:
            if entry["id"] == sid:
                return entry
        return None

    # ------------------------------------------------------------------
    # session files
    # ------------------------------------------------------------------
    def _path(self, sid: str) -> Path:
        if not isinstance(sid, str) or not _ID_RE.match(sid):
            raise ValueError("invalid session id")
        return self.dir / f"{sid}.json"

    def _load_session(self, sid: str) -> Optional[dict[str, Any]]:
        cached = self._cache.get(sid)
        if cached is not None:
            return cached
        doc = _load_json(self._path(sid), None)
        if not isinstance(doc, dict) or not isinstance(doc.get("messages"), list):
            return None
        doc["id"] = sid
        doc["messages"] = [m for m in doc["messages"]
                           if isinstance(m, dict) and m.get("role") in _ROLES]
        self._cache[sid] = doc
        if len(self._cache) > 8:
            for key in list(self._cache.keys())[:-8]:
                self._cache.pop(key, None)
        return doc

    def _save_session(self, sid: str, doc: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        _save_json(self._path(sid), doc)
        self._cache[sid] = doc

    # ------------------------------------------------------------------
    # public API
    # ------------------------------------------------------------------
    def active_id(self) -> Optional[str]:
        with self._lock:
            return self._index.get("activeId")

    def resolve_id(self, session_id: Any = None) -> str:
        """Return a usable session id, creating one only when needed."""
        with self._lock:
            if isinstance(session_id, str) and _ID_RE.match(session_id) and self._entry(session_id):
                if self._index.get("activeId") != session_id:
                    self._index["activeId"] = session_id
                    self._save_index()
                return session_id
            active = self._index.get("activeId")
            if isinstance(active, str) and self._entry(active):
                return active
            sessions = self._index["sessions"]
            if sessions:
                self._index["activeId"] = sessions[0]["id"]
                self._save_index()
                return sessions[0]["id"]
            return self._create_locked()

    def _create_locked(self, title: str = "", mode: str = "normal") -> str:
        sid = uuid.uuid4().hex[:12]
        now = _now_iso()
        entry = {
            "id": sid,
            "title": _clean_title(title),
            "createdAt": now,
            "updatedAt": now,
            "mode": str(mode or "normal")[:24],
            "messageCount": 0,
            "preview": "",
            "searchText": "",
        }
        self._index["sessions"].insert(0, entry)
        self._index["activeId"] = sid
        self._save_session(sid, {"id": sid, "version": SESSION_VERSION,
                                 "title": entry["title"], "mode": entry["mode"],
                                 "createdAt": now, "updatedAt": now, "messages": []})
        self._save_index()
        return sid

    def create(self, title: str = "", mode: str = "normal") -> dict[str, Any]:
        with self._lock:
            sid = self._create_locked(title, mode)
            return {"session": dict(self._entry(sid) or {}), "activeId": sid}

    def list(self, query: str = "", limit: int = DEFAULT_LIST_LIMIT,
             offset: int = 0) -> dict[str, Any]:
        try:
            limit = max(1, min(int(limit), MAX_LIST_LIMIT))
        except (TypeError, ValueError):
            limit = DEFAULT_LIST_LIMIT
        try:
            offset = max(0, int(offset))
        except (TypeError, ValueError):
            offset = 0
        needle = " ".join(str(query or "").split()).casefold()
        with self._lock:
            sessions = self._index["sessions"]
            if needle:
                sessions = [e for e in sessions if self._matches(e, needle)]
            total = len(sessions)
            page = [self._public(e) for e in sessions[offset:offset + limit]]
            return {"sessions": page, "total": total, "offset": offset,
                    "limit": limit, "activeId": self._index.get("activeId")}

    def _matches(self, entry: dict[str, Any], needle: str) -> bool:
        haystack = " ".join((
            str(entry.get("title", "")),
            str(entry.get("preview", "")),
            str(entry.get("searchText", "")),
        )).casefold()
        return needle in haystack

    def _public(self, entry: dict[str, Any]) -> dict[str, Any]:
        return {k: entry.get(k) for k in
                ("id", "title", "createdAt", "updatedAt", "mode",
                 "messageCount", "preview")}

    def get(self, session_id: str, limit: int = DEFAULT_MESSAGE_LIMIT,
            before: Any = None) -> dict[str, Any]:
        try:
            limit = max(1, min(int(limit), MAX_MESSAGE_LIMIT))
        except (TypeError, ValueError):
            limit = DEFAULT_MESSAGE_LIMIT
        with self._lock:
            entry = self._entry(session_id)
            if not entry:
                raise ValueError("unknown session")
            doc = self._load_session(session_id) or {"messages": []}
            messages = doc.get("messages", [])
            if before:
                messages = [m for m in messages if str(m.get("ts", "")) < str(before)]
            page = messages[-limit:]
            has_more = len(messages) > len(page)
            if session_id != self._index.get("activeId"):
                self._index["activeId"] = session_id
                self._save_index()
            return {"session": self._public(entry), "messages": [dict(m) for m in page],
                    "hasMore": has_more,
                    "oldestTs": page[0].get("ts") if page else None,
                    "activeId": session_id}

    def activate(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            entry = self._entry(session_id)
            if not entry:
                raise ValueError("unknown session")
            self._index["activeId"] = session_id
            self._save_index()
            return {"session": self._public(entry), "activeId": session_id}

    def rename(self, session_id: str, title: str) -> dict[str, Any]:
        with self._lock:
            entry = self._entry(session_id)
            if not entry:
                raise ValueError("unknown session")
            clean = _clean_title(title)
            if not clean:
                raise ValueError("rename requires a title")
            entry["title"] = clean
            entry["updatedAt"] = _now_iso()
            doc = self._load_session(session_id)
            if doc is not None:
                doc["title"] = clean
                doc["updatedAt"] = entry["updatedAt"]
                self._save_session(session_id, doc)
            self._save_index()
            return {"session": self._public(entry), "activeId": self._index.get("activeId")}

    def delete(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            entry = self._entry(session_id)
            if not entry:
                raise ValueError("unknown session")
            self._index["sessions"] = [e for e in self._index["sessions"]
                                       if e["id"] != session_id]
            self._cache.pop(session_id, None)
            try:
                self._path(session_id).unlink(missing_ok=True)
            except OSError:
                pass
            if self._index.get("activeId") == session_id:
                sessions = self._index["sessions"]
                self._index["activeId"] = sessions[0]["id"] if sessions else None
            self._save_index()
            return {"deleted": session_id, "activeId": self._index.get("activeId")}

    def append(self, session_id: str, role: str, text: Any,
               ts: Optional[str] = None) -> dict[str, Any]:
        if role not in _ROLES:
            raise ValueError("invalid message role")
        body = _clean_text(text)
        with self._lock:
            entry = self._entry(session_id)
            if not entry:
                raise ValueError("unknown session")
            doc = self._load_session(session_id)
            if doc is None:
                doc = {"id": session_id, "version": SESSION_VERSION,
                       "messages": []}
            stamp = ts if isinstance(ts, str) and ts else _now_iso()
            # Windows' clock granularity is ~15.6 ms, so two messages can
            # share the same timestamp. Pagination uses a strict "before"
            # comparison, so equal stamps would make older messages
            # unreachable. Keep timestamps strictly increasing per session.
            previous = doc["messages"][-1].get("ts") if doc["messages"] else None
            if isinstance(previous, str) and stamp <= previous:
                try:
                    stamp = (datetime.fromisoformat(previous)
                             + timedelta(microseconds=1)).isoformat()
                except ValueError:
                    pass
            message = {"id": uuid.uuid4().hex[:16], "role": role,
                       "text": body, "ts": stamp}
            doc["messages"].append(message)
            doc["updatedAt"] = stamp
            if not entry.get("title") and role == "user":
                entry["title"] = _clean_title(body)
                doc["title"] = entry["title"]
            entry["updatedAt"] = stamp
            entry["messageCount"] = len(doc["messages"])
            entry["preview"] = body[:MAX_PREVIEW]
            search = (str(entry.get("searchText", "")) + " " + body)[:MAX_SEARCH_TEXT]
            entry["searchText"] = search
            self._save_session(session_id, doc)
            # Keep the active conversation first without losing order.
            sessions = self._index["sessions"]
            sessions.sort(key=lambda e: e.get("updatedAt", ""), reverse=True)
            self._save_index()
            return {"message": dict(message), "session": self._public(entry)}

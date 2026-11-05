from __future__ import annotations

import json
import os
import platform
import secrets
import threading
import time
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from jarvis_core import Event, EventBus, HealthRegistry, JarvisLifecycle
from jarvis_core.state import get_state

from jarvis_frontend.apps import AppLauncher, is_safe_url, web_search_url, youtube_search_url, youtube_url
from jarvis_frontend.news import NewsService

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    psutil = None


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA_DIR / "settings.json"
TASKS_FILE = DATA_DIR / "tasks.json"
BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
ACTIVATION_TOKEN_FILE = DATA_DIR / "activation_token.json"
# Port file written by the activation component. The runtime uses it to
# forward the sidebar's own open/close controls to the ONE authoritative
# close/hide operation (hide the native overlay + restore the captured
# application window). Same local-state pattern as the token file.
ACTIVATION_API_FILE = DATA_DIR / "activation_api.json"
MAX_BOOKMARKS = 16

DEFAULT_SETTINGS: dict[str, Any] = {
    "mic": False,
    "screenShare": False,
    "sidebarDefault": False,
    "reducedMotion": False,
}

DEFAULT_NEWS = [
    {"id": "s1", "title": "Live news feed could not be reached — showing system notices", "timeAgo": "system", "category": "Notice"},
    {"id": "s2", "title": "Applications and websites can be launched from Quick Actions and the Apps panel", "timeAgo": "system", "category": "Notice"},
    {"id": "s3", "title": "Speech, thinking and automation stages are not implemented yet", "timeAgo": "system", "category": "Notice"},
]


def _load_json(path: Path, default: Any) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return deepcopy(default)


def _save_json(path: Path, value: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


class JarvisRuntime:
    """Small frontend-facing runtime built on the Stage 0 Core contracts.

    It deliberately does not implement Thinking, voice recognition, or desktop
    automation. Those capabilities are reported as unavailable until their
    proper stages exist instead of being faked.
    """

    def __init__(self, news_enabled: bool = True) -> None:
        self.bus = EventBus()
        self.lifecycle = JarvisLifecycle(self.bus)
        self.health = HealthRegistry(self.bus)
        self.state = get_state()
        self.lock = threading.RLock()
        self.news_enabled = news_enabled
        self.news_service = NewsService()
        self.settings = _load_json(SETTINGS_FILE, DEFAULT_SETTINGS)
        self.settings = {**DEFAULT_SETTINGS, **(self.settings if isinstance(self.settings, dict) else {})}
        self.tasks = _load_json(TASKS_FILE, {})
        self.tasks = self.tasks if isinstance(self.tasks, dict) else {}
        loaded_bookmarks = _load_json(BOOKMARKS_FILE, [])
        self.bookmarks: list[dict[str, Any]] = [
            {"id": str(b.get("id")), "name": str(b.get("name", ""))[:40], "url": str(b.get("url", ""))}
            for b in loaded_bookmarks if isinstance(b, dict) and b.get("name") and b.get("url")
        ][:MAX_BOOKMARKS]
        self.news = deepcopy(DEFAULT_NEWS)
        self.resources: dict[str, Any] = {"cpu": 0.0, "ram": 0.0, "gpu": None, "disk": 0.0, "battery": 100.0}
        self.mic = False
        self.screen_share = False
        self.split_screen = False
        self.standby = False
        self.sidebar_open = bool(self.settings.get("sidebarDefault", False))
        self.current_nav = "home"
        self.current_panel = "news"
        self.notifications: list[dict[str, Any]] = []
        self.started_at = datetime.now(timezone.utc).isoformat()
        self._session_id = uuid.uuid4().hex[:12]
        self.apps = AppLauncher(bus=self.bus)
        self._activation_token = self._load_or_create_activation_token()
        self._resource_stop = threading.Event()
        self._resource_thread: threading.Thread | None = None
        self.active_mode = "normal"

        self.bus.subscribe("LIFECYCLE_INITIALIZING", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_READY", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_RUNNING", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_FAILED", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_FROZEN", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_SHUTTING_DOWN", self._on_lifecycle)
        self.bus.subscribe("LIFECYCLE_STOPPED", self._on_lifecycle)
        self.bus.subscribe("SIDEBAR_TOGGLE", self._on_sidebar_toggle)
        self.bus.subscribe("USER_MESSAGE", self._on_user_message)
        self.bus.subscribe("CANCEL_TURN", self._on_cancel_turn)
        self.health.register("core", self.health_check)
        self.health.register("frontend", self.frontend_health_check)

    # ------------------------------------------------------------------
    # Activation token (local, loopback-only, per-session)
    # ------------------------------------------------------------------

    def _load_or_create_activation_token(self) -> str:
        """Return the activation token shared with the resident component.

        The token is generated once and persisted in ``data/`` so the
        activation process and the runtime agree on it. It is never sent
        to any remote party; the HTTP server binds to loopback only.
        """
        try:
            if ACTIVATION_TOKEN_FILE.exists():
                data = json.loads(ACTIVATION_TOKEN_FILE.read_text(encoding="utf-8"))
                token = data.get("token")
                if isinstance(token, str) and token:
                    return token
        except Exception:
            pass
        token = secrets.token_urlsafe(32)
        try:
            ACTIVATION_TOKEN_FILE.write_text(json.dumps({"token": token}), encoding="utf-8")
        except Exception:
            pass
        return token

    @property
    def activation_token(self) -> str:
        return self._activation_token

    # ------------------------------------------------------------------
    # Sidebar / activation events
    # ------------------------------------------------------------------

    def _on_sidebar_toggle(self, event: Event) -> None:
        """Toggle sidebar visibility. This is the single source of truth."""
        with self.lock:
            self.sidebar_open = not self.sidebar_open
            open_state = self.sidebar_open
            if self.standby and open_state:
                # Pressing Ctrl+Space wakes JARVIS from sleep.
                self.standby = False
        self.bus.publish(Event(topic="SIDEBAR_STATE",
                               payload={"open": open_state},
                               source="runtime"))

    def _on_user_message(self, event: Event) -> None:
        """Handle a chat message from the sidebar.

        Stage 3 will connect the real Thinking/AI pipeline here. Until
        then an honest result is returned so the UI can display that no
        backend produced an answer. No fabricated reply is emitted.
        """
        text = str(event.payload.get("text", "")).strip()
        if not text:
            return
        self.add_notification(
            "JARVIS",
            "No AI backend is connected — the Thinking engine is not implemented yet.",
            "warn",
        )

    def _on_cancel_turn(self, event: Event) -> None:
        """Cancel an in-flight response. No backend turn exists yet."""
        self.bus.publish(Event(topic="TURN_CANCELLED", payload={"reason": "user"}, source="runtime"))

    def toggle_sidebar(self) -> bool:
        """Toggle the sidebar from the backend and return the new state."""
        self.bus.publish(Event(topic="SIDEBAR_TOGGLE", payload={}, source="runtime"))
        return self.sidebar_open

    def show_sidebar(self) -> bool:
        """Show the sidebar explicitly and return the new state."""
        with self.lock:
            if not self.sidebar_open:
                self.sidebar_open = True
                self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": True}, source="runtime"))
        return self.sidebar_open

    def hide_sidebar(self) -> bool:
        """Hide the sidebar explicitly and return the new state."""
        with self.lock:
            if self.sidebar_open:
                self.sidebar_open = False
                self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": False}, source="runtime"))
        return self.sidebar_open

    def _forward_to_activation(self, action: str) -> Optional[dict]:
        """Forward a sidebar open/close command to the activation component.

        The sidebar's own × control and the runtime both need the ONE
        authoritative close/hide operation (hide the native overlay and
        restore the captured window). That operation lives in the activation
        component, which owns the overlay manager and the window session.

        Returns the activation component's reply, or None when it is not
        running (the caller then falls back to local flag handling).
        """
        import urllib.request

        try:
            if not ACTIVATION_API_FILE.exists():
                return None
            port = int(json.loads(ACTIVATION_API_FILE.read_text(encoding="utf-8"))["port"])
        except Exception:
            return None

        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/{action}",
                method="POST",
                headers={"X-JARVIS-Activation-Token": self.activation_token},
                data=b"{}",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                return dict(json.load(r))
        except Exception:
            return None

    def send_message(self, text: str) -> dict[str, Any]:
        """Publish a user message onto the bus and return an honest result.

        The returned dict is authoritative for the UI: when no Thinking
        engine is connected the response states exactly that instead of
        pretending an answer was produced.
        """
        # Check for mode change intent first
        intent = self.parse_mode_intent(text)
        if intent and intent.get("mode"):
            mode = intent["mode"]
            query = intent.get("query", "")
            result = self.set_mode(mode, query=query)
            # Return enhanced result for mode changes
            if result.get("ok"):
                return {
                    "ok": True,
                    "modeActivated": True,
                    "result": {"modeActivated": True},
                    "mode": mode,
                    "modeQuery": query,
                    "state": result.get("state", {}),
                }
            return result

        self.bus.publish(Event(topic="USER_MESSAGE", payload={"text": text}, source="runtime"))
        capabilities = self.snapshot()["capabilities"]
        if capabilities.get("thinking"):
            # Not reachable today — Stage 3 will implement the response.
            return {"text": "Thinking engine connected.", "ok": True}
        return {
            "text": (
                "JARVIS cannot answer yet: the AI reasoning engine (Thinking stage) "
                "is not connected. Your message was received by the runtime, but no "
                "assistant response was produced."
            ),
            "ok": False,
            "reason": "no_ai_backend",
        }

    def start(self) -> None:
        with self.lock:
            if self.lifecycle.state.value == "CREATED":
                self.lifecycle.initialize()
                self.lifecycle.run()
            self._update_resources()
            if self._resource_thread is None or not self._resource_thread.is_alive():
                self._resource_stop.clear()
                self._resource_thread = threading.Thread(target=self._resource_loop, daemon=True, name="jarvis-resource-monitor")
                self._resource_thread.start()
            if self.news_enabled:
                self.news_service.start()

    def stop(self) -> None:
        self._resource_stop.set()
        self.news_service.stop()
        try:
            if self.lifecycle.state.value not in {"STOPPED", "SHUTTING_DOWN"}:
                self.lifecycle.shutdown()
        except Exception:
            self.lifecycle.force_stop()

    def _resource_loop(self) -> None:
        while not self._resource_stop.wait(2.0):
            self._update_resources()
            self.bus.publish(Event(topic="HEALTH_REPORT", payload={"resources": self.resources.copy()}, source="frontend-runtime"))

    def _update_resources(self) -> None:
        vals = self.resources.copy()
        if psutil is not None:
            try:
                vals["cpu"] = round(float(psutil.cpu_percent(interval=None)), 1)
                vals["ram"] = round(float(psutil.virtual_memory().percent), 1)
                vals["disk"] = round(float(psutil.disk_usage(str(PROJECT_ROOT.anchor or PROJECT_ROOT)).percent), 1)
                bat = psutil.sensors_battery()
                if bat is not None:
                    vals["battery"] = round(float(bat.percent), 1)
            except Exception:
                pass
        # gpu deliberately stays None: psutil exposes no GPU telemetry and
        # no other source exists yet, so the UI shows "–" instead of a fake 0%.
        with self.lock:
            self.resources = vals

    def _on_lifecycle(self, event: Event) -> None:
        payload = event.payload if isinstance(event.payload, dict) else {}
        to = payload.get("to") or event.topic.removeprefix("LIFECYCLE_")
        mapping = {
            "CREATED": "SLEEPING",
            "INITIALIZING": "ACTIVATING",
            "READY": "WAITING",
            "RUNNING": "LISTENING",
            "SHUTTING_DOWN": "DEACTIVATING",
            "STOPPED": "SLEEPING",
            "FAILED": "ERROR",
            "FROZEN": "RECOVERING",
        }
        self.state.set_lifecycle(str(to))
        self.state.set_system_status("ERROR" if str(to) in {"FAILED", "FROZEN"} else "READY")
        self.state.set_feature_availability("frontend", True)
        self.state.set_feature_availability("voice", False)
        self.state.set_feature_availability("desktop_automation", False)
        self.state.set_feature_availability("thinking", False)
        self.state.set_system_status("READY" if str(to) not in {"FAILED", "FROZEN"} else "ERROR")
        self._high_level_state = mapping.get(str(to), "WAITING")

    @property
    def high_level_state(self) -> str:
        if getattr(self, "standby", False):
            return "SLEEPING"
        return getattr(self, "_high_level_state", "WAITING")

    def health_check(self):
        from jarvis_core.health import HealthReport
        return HealthReport(status="HEALTHY", components={"core": "HEALTHY"}, checks_count=1)

    def frontend_health_check(self):
        from jarvis_core.health import HealthReport
        return HealthReport(status="HEALTHY", components={"frontend": "HEALTHY"}, checks_count=1)

    def add_notification(self, title: str, message: str, level: str = "info") -> dict[str, Any]:
        item = {"id": uuid.uuid4().hex, "title": title, "message": message, "level": level, "time": datetime.now(timezone.utc).isoformat()}
        with self.lock:
            self.notifications.insert(0, item)
            self.notifications = self.notifications[:30]
        self.bus.publish(Event(topic="UI_NOTIFICATION", payload=item, source="frontend-runtime"))
        return item

    def apply_setting(self, key: str, value: Any) -> None:
        if key not in DEFAULT_SETTINGS:
            return
        with self.lock:
            self.settings[key] = bool(value)
            _save_json(SETTINGS_FILE, self.settings)

    def replace_tasks(self, tasks: dict[str, list[dict[str, Any]]]) -> None:
        with self.lock:
            self.tasks = deepcopy(tasks)
            _save_json(TASKS_FILE, self.tasks)

    def update_task_event(self, event_name: str, payload: dict[str, Any]) -> None:
        # The UI already mutates its local model. The backend reconciles known event shapes.
        with self.lock:
            if event_name in {"taskAdd", "add"}:
                date = str(payload.get("date", ""))
                task = payload.get("task") or {}
                if date and task:
                    self.tasks.setdefault(date, []).append(dict(task))
            elif event_name in {"taskUpdate", "update"}:
                date = str(payload.get("date", ""))
                task = payload.get("task") or {}
                for existing in self.tasks.get(date, []):
                    if existing.get("id") == task.get("id"):
                        existing.update(task)
            elif event_name in {"taskDelete", "delete"}:
                date = str(payload.get("date", ""))
                task_id = payload.get("id")
                self.tasks[date] = [t for t in self.tasks.get(date, []) if t.get("id") != task_id]
            elif event_name in {"taskToggle", "toggle"}:
                date = str(payload.get("date", ""))
                task = payload.get("task") or {}
                for existing in self.tasks.get(date, []):
                    if existing.get("id") == task.get("id"):
                        existing.update(task)
            _save_json(TASKS_FILE, self.tasks)

    def add_bookmark(self, name: str, url: str) -> dict[str, Any]:
        if not name:
            raise ValueError("bookmark_add requires 'name'")
        if not url:
            raise ValueError("bookmark_add requires 'url'")
        if "://" not in url:
            url = "https://" + url
        if not is_safe_url(url):
            raise ValueError("bookmark URL must be a plain http(s) website link")
        with self.lock:
            if any(b["url"] == url for b in self.bookmarks):
                raise ValueError("this website is already in Quick Actions")
            if len(self.bookmarks) >= MAX_BOOKMARKS:
                raise ValueError(f"Quick Actions website limit reached ({MAX_BOOKMARKS})")
            bookmark = {"id": uuid.uuid4().hex[:8], "name": name[:40], "url": url}
            self.bookmarks.append(bookmark)
            _save_json(BOOKMARKS_FILE, self.bookmarks)
        return {"ok": True, "bookmark": bookmark}

    def remove_bookmark(self, bookmark_id: str) -> dict[str, Any]:
        with self.lock:
            remaining = [b for b in self.bookmarks if b.get("id") != bookmark_id]
            if len(remaining) == len(self.bookmarks):
                raise ValueError("unknown bookmark id")
            self.bookmarks = remaining
            _save_json(BOOKMARKS_FILE, self.bookmarks)
        return {"ok": True}



    def update_bookmark(self, bookmark_id: str, name: str, url: str) -> dict[str, Any]:
        if not bookmark_id:
            raise ValueError("bookmark_update requires 'id'")
        if not name:
            raise ValueError("bookmark_update requires 'name'")
        if not url:
            raise ValueError("bookmark_update requires 'url'")

        # Check for dangerous protocols before normalizing
        url_lower = url.lower().strip()
        dangerous_protocols = ("javascript:", "data:", "file:", "vbscript:", "mailto:")
        if any(url_lower.startswith(proto) for proto in dangerous_protocols):
            raise ValueError("bookmark URL must be a plain http(s) website link")

        if "://" not in url:
            url = "https://" + url
        if not is_safe_url(url):
            raise ValueError("bookmark URL must be a plain http(s) website link")
        with self.lock:
            bookmark_index = -1
            for i, b in enumerate(self.bookmarks):
                if b.get("id") == bookmark_id:
                    bookmark_index = i
                    break
            if bookmark_index == -1:
                raise ValueError("unknown bookmark id")
            # Check if another bookmark already has this URL
            if any(b["url"] == url for i, b in enumerate(self.bookmarks) if i != bookmark_index):
                raise ValueError("this website is already in Quick Actions")
            # Normalize URL
            if "://" not in url:
                url = "https://" + url
            if not is_safe_url(url):
                raise ValueError("bookmark URL must be a plain http(s) website link")
            # Update the bookmark
            self.bookmarks[bookmark_index] = {
                "id": bookmark_id,
                "name": name[:40],
                "url": url
            }
            _save_json(BOOKMARKS_FILE, self.bookmarks)
        return {"ok": True, "bookmark": self.bookmarks[bookmark_index]}

    def open_file(self, path: str) -> dict[str, Any]:
        if not path:
            raise ValueError("open_file requires 'path'")

        # Resolve path
        path_obj = Path(path).expanduser().resolve()

        # Check if file exists
        if not path_obj.exists():
            raise ValueError(f"file not found: {path}")

        if not path_obj.is_file():
            raise ValueError(f"path is not a file: {path}")

        # Restrict to allowed directories (prevent arbitrary filesystem access)
        # Allowed: user's home directory, project directory, and common user folders
        allowed_roots = [
            Path.home(),
            PROJECT_ROOT,
        ]
        # Add common user folders on Windows
        if os.name == "nt":
            for env_var in ("USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
                env_path = os.environ.get(env_var)
                if env_path:
                    try:
                        allowed_roots.append(Path(env_path).resolve())
                    except Exception:
                        pass
        # Check if path is under any allowed root
        path_allowed = any(
            path_obj.is_relative_to(root) for root in allowed_roots
        )
        if not path_allowed:
            raise ValueError(f"file access denied: path not in allowed directories")

        # Check extension against safe allowlist
        extension = path_obj.suffix.lower()
        if not extension:
            raise ValueError("file has no extension: not allowed")

        # Allowed extensions - non-executable document types
        allowed_extensions = {
            # Documents
            ".txt", ".md", ".pdf", ".doc", ".docx", ".odt", ".rtf", ".tex",
            # Spreadsheets
            ".csv", ".xls", ".xlsx", ".ods", ".tsv",
            # Presentations
            ".ppt", ".pptx", ".odp",
            # Images
            ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".tif", ".webp", ".svg", ".ico",
            # Audio
            ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac",
            # Video
            ".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v",
            # Archives
            ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2",
            # Code/Config (viewable, not executable)
            ".json", ".xml", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".toml",
            ".log",
            # Other
            ".md", ".rst", ".adoc", ".org",
        }

        if extension not in allowed_extensions:
            raise ValueError(f"file extension '{extension}' is not allowed")

        # Try to open the file using the OS default application
        try:
            if os.name == "nt":  # Windows
                os.startfile(str(path_obj))
            else:
                # Linux/macOS fallback
                import subprocess
                subprocess.Popen(["xdg-open", str(path_obj)])
        except Exception as e:
            raise ValueError(f"failed to open file: {e}")

        return {"ok": True, "path": str(path_obj)}

    def set_mode(self, mode: str, query: str = "") -> dict[str, Any]:
        valid_modes = {"normal", "combat", "deep_research"}
        if mode not in valid_modes:
            raise ValueError(f"invalid mode: {mode}. Valid modes: {', '.join(valid_modes)}")
        with self.lock:
            self.active_mode = mode
            self._mode_query = query
        self.bus.publish(Event(topic="MODE_CHANGE", payload={"mode": mode, "query": query}, source="runtime"))
        return {"ok": True, "result": {"modeActivated": True}, "state": {"activeMode": mode, "modeQuery": query}}

    def exit_mode(self) -> dict[str, Any]:
        return self.set_mode("normal")

    def activate_mode(self, mode: str, query: str = "") -> dict[str, Any]:
        """Activate a mode programmatically (used by UI mode buttons)."""
        return self.set_mode(mode, query=query)

    @staticmethod
    def parse_mode_intent(text: str) -> dict | None:
        """Parse natural language text for mode change intent.
        
        Returns a dict with 'mode' and 'query' keys, or None if no mode intent detected.
        """
        text_lower = text.lower().strip()
        
        # First priority: exit/normal phrases (anywhere in text)
        exit_phrases = [
            "exit combat mode", "exit deep research mode", "exit combat", "exit research", 
            "exit mode", "exit_mode", "leave mode", "normal mode", 
            "back to normal", "return to normal mode"
        ]
        for phrase in exit_phrases:
            pos = text_lower.find(phrase)
            if pos >= 0:
                return {"mode": "normal", "query": ""}
        
        # Second priority: find last occurring specific mode phrase
        mode_patterns = [
            ("combat", ["combat mode", "enter combat", "switch to combat", "combat"]),
            ("deep_research", ["deep research mode", "deep research", "research mode", "enter research", "switch to research"]),
        ]
        
        last_match = None
        last_pos = -1
        matched_mode = None
        
        for mode, phrases in mode_patterns:
            for phrase in phrases:
                pos = text_lower.rfind(phrase)
                if pos > last_pos:
                    last_pos = pos
                    last_match = phrase
                    matched_mode = mode
        
        if matched_mode is None:
            return None
        
        # Extract query: text after the matched phrase
        query = ""
        if last_match and last_pos >= 0:
            after = text_lower[last_pos + len(last_match):].strip()
            after = after.lstrip(" ,:;")
            # Strip common connector words
            for connector in ("and ", "to ", "for ", "on ", "about "):
                if after.startswith(connector):
                    after = after[len(connector):]
                    break
            if after:
                query = text[last_pos + len(last_match):].strip().lstrip(" ,:;")
                # Apply same connector stripping to original case query
                for connector in ("and ", "to ", "for ", "on ", "about "):
                    if query.lower().startswith(connector):
                        query = query[len(connector):]
                        break
        
        return {"mode": matched_mode, "query": query}


    def action(self, action: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Execute a UI command. Returns a result dict when an operation ran.

        Raises ValueError for malformed or unsupported requests so the
        server can answer 400 instead of silently doing nothing.
        """
        if action == "mic":
            self.mic = bool(payload.get("active"))
            self.state.set_feature_availability("voice", self.mic)
            # Mic and screen-share settings persist so the settings UI and
            # the header/footer toggles stay one source of truth.
            self.apply_setting("mic", self.mic)
            self.bus.publish(Event(topic="MIC_TOGGLE", payload={"active": self.mic}, source="frontend"))
        elif action == "screen_share":
            self.screen_share = bool(payload.get("active"))
            self.apply_setting("screenShare", self.screen_share)
            self.bus.publish(Event(topic="SCREEN_SHARE_TOGGLE", payload={"active": self.screen_share}, source="frontend"))
        elif action == "split_screen":
            self.split_screen = bool(payload.get("active"))
        elif action == "nav":
            self.current_nav = str(payload.get("id", "home"))
            self.bus.publish(Event(topic="NAV_CHANGE", payload=payload, source="frontend"))
        elif action == "show_sidebar":
            result = self._forward_to_activation("show")
            if result is None:
                self.sidebar_open = True
                self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": True}, source="frontend"))
                return {"ok": False, "reason": "activation component unavailable", "open": True}
            self.sidebar_open = bool(result.get("open"))
            self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": self.sidebar_open}, source="frontend"))
            return {"ok": True, "forwarded": True,
                    "open": self.sidebar_open,
                    "reason": result.get("reason")}
        elif action == "hide_sidebar":
            result = self._forward_to_activation("hide")
            if result is None:
                self.sidebar_open = False
                self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": False}, source="frontend"))
                return {"ok": False, "reason": "activation component unavailable", "open": False}
            self.sidebar_open = bool(result.get("open"))
            self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": self.sidebar_open}, source="frontend"))
            return {"ok": True, "forwarded": True,
                    "open": self.sidebar_open,
                    "reason": result.get("reason")}
        elif action == "sidebar":
            # Legacy toggle: forward to the authoritative close/open operation.
            target = "hide" if self.sidebar_open else "show"
            result = self._forward_to_activation(target)
            if result is not None:
                self.sidebar_open = bool(result.get("open"))
            else:
                self.sidebar_open = not self.sidebar_open
            self.bus.publish(Event(topic="SIDEBAR_STATE", payload={"open": self.sidebar_open}, source="frontend"))
            return {"ok": result is not None, "forwarded": result is not None,
                    "open": self.sidebar_open}
        elif action == "settings":
            self.apply_setting(str(payload.get("key")), payload.get("value"))
        elif action == "assistant_standby":
            self.standby = bool(payload.get("standby"))
            self.bus.publish(Event(topic="UI_STANDBY", payload={"standby": self.standby}, source="frontend"))
        elif action == "send_message":
            text = str(payload.get("text", "")).strip()
            if not text:
                raise ValueError("send_message requires 'text'")
            return self.send_message(text)
        elif action == "cancel_turn":
            self.bus.publish(Event(topic="CANCEL_TURN", payload={"reason": "user"}, source="frontend"))
        elif action.startswith("task_"):
            self.update_task_event(action.removeprefix("task_"), payload)
        elif action == "launch_app":
            app_id = str(payload.get("app_id", "")).strip()
            if not app_id:
                raise ValueError("launch_app requires 'app_id'")
            result = self.apps.launch(app_id)
            self._notify_launch(result)
            return result.to_dict()
        elif action == "open_url":
            url, label = self._resolve_open_url(payload)
            result = self.apps.open_url(url, label)
            self._notify_launch(result)
            return result.to_dict()
        elif action == "notification":
            self.add_notification(
                str(payload.get("title") or "JARVIS"),
                str(payload.get("message") or ""),
                str(payload.get("level") or "info"),
            )
        elif action == "bookmark_add":
            return self.add_bookmark(
                str(payload.get("name", "")).strip(),
                str(payload.get("url", "")).strip(),
            )
        elif action == "bookmark_remove":
            return self.remove_bookmark(str(payload.get("id", "")))

        elif action == "bookmark_update":
            return self.update_bookmark(
                str(payload.get("id", "")),
                str(payload.get("name", "")).strip(),
                str(payload.get("url", "")).strip(),
            )
        elif action == "open_file":
            return self.open_file(str(payload.get("path", "")).strip())
        elif action == "set_mode":
            result = self.set_mode(str(payload.get("mode", "")).strip(), query=str(payload.get("query", "")).strip())
            if result.get("ok"):
                return {"ok": True, "modeActivated": True, "result": {"modeActivated": True}, "state": result.get("state", {})}
            return result
        elif action == "exit_mode":
            result = self.set_mode("normal")
            if result.get("ok"):
                return {"ok": True, "modeActivated": True, "result": {"modeActivated": True}, "state": result.get("state", {})}
            return result
        elif action == "activate_mode":
            result = self.activate_mode(
                str(payload.get("mode", "")).strip(),
                str(payload.get("query", "")).strip(),
            )
            if result.get("ok"):
                return {"ok": True, "modeActivated": True, "result": {"modeActivated": True}, "state": result.get("state", {})}
            return result
        elif action == "mode_event":
            # Handle mode-specific events like combat:command-submit
            event_type = str(payload.get("event_type", ""))
            if event_type.startswith("combat:") or event_type.startswith("research:"):
                # Parse the text from the event payload for mode changes
                event_payload = payload.get("payload", {})
                text = str(event_payload.get("text", ""))
                if text:
                    return self.send_message(text)
            return {"ok": True, "modeActivated": False, "state": self.snapshot()}
        elif action in {"panel", "news_filter", "quick_access", "quick_action"}:
            self.bus.publish(Event(topic=action.upper(), payload=payload, source="frontend"))
        else:
            raise ValueError(f"unsupported action: {action}")
        return None

    def _notify_launch(self, result) -> None:
        if result.ok:
            self.add_notification(result.label or result.app, result.detail or "Started", "success")
        else:
            self.add_notification(f"{result.label or result.app} — not started", result.detail or result.error, "error")

    def _resolve_open_url(self, payload: dict[str, Any]) -> tuple[str, str]:
        service = str(payload.get("service", ""))
        query = str(payload.get("query", "")).strip()
        if service == "youtube":
            return youtube_url(), "YouTube"
        if service == "youtube_search":
            if not query:
                raise ValueError("youtube_search requires a 'query'")
            return youtube_search_url(query), "YouTube search"
        if service == "web_search":
            return (web_search_url(query) if query else "https://www.google.com/"), "Web search"
        url = str(payload.get("url", "")).strip()
        if not url:
            raise ValueError("open_url requires 'service' or 'url'")
        if not is_safe_url(url):
            raise ValueError(f"unsupported URL scheme: only http/https can be opened")
        return url, str(payload.get("label") or "Website")

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            news_snap = self.news_service.snapshot()
            news_items = news_snap["items"] or deepcopy(DEFAULT_NEWS)
            return {
                "lifecycle": self.lifecycle.state.value,
                "high_level_state": self.high_level_state,
                "resources": dict(self.resources),
                "tasks": deepcopy(self.tasks),
                "news": news_items,
                "newsStatus": news_snap["status"],
                "panels": news_snap["panels"],
                "weather": news_snap["weather"],
                "bookmarks": deepcopy(self.bookmarks),
                "notifications": deepcopy(self.notifications),
                "mic": self.mic,
                "screenShare": self.screen_share,
                "splitScreen": self.split_screen,
                "sidebarOpen": self.sidebar_open,
                "currentNav": self.current_nav,
                "currentPanel": self.current_panel,
                "settings": deepcopy(self.settings),
                "standby": self.standby,
                "sessionId": self._session_id,
                "apps": self.apps.catalog(),
                "capabilities": {
                    "frontend": True,
                    "core": True,
                    "app_launch": True,
                    "browser_open": True,
                    "voice_capture": True,
                    "screen_share_capture": True,
                    "speech_to_text": False,
                    "thinking": False,
                    "desktop_automation": False,
                    "browser_automation": False,
                    "news_feed": news_snap["status"] == "ok",
                    "weather_feed": bool(news_snap["weather"]),
                },
                "platform": platform.platform(),
                "startedAt": self.started_at,
                "activeMode": self.active_mode,
                "modeQuery": getattr(self, "_mode_query", ""),
                "modeCapabilities": {
                    "liveResearch": False
                }
            }


def parse_mode_intent(text: str) -> str | None:
    """Module-level wrapper for backward compatibility with tests."""
    return JarvisRuntime.parse_mode_intent(text)

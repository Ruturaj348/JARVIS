"""Application-launch and URL feature layer for the JARVIS frontend runtime.

This is the single command path from the UI to real Windows operations:

    UI action -> JarvisRuntime.action() -> AppLauncher
              -> Core security authorization -> subprocess
              -> verification -> event/notification back to the UI

The UI never executes anything directly and never reports success before
the real operation has been verified.

Verification is deliberately read-only observation:
* process existence via psutil (pid alive / process name);
* top-level window enumeration via ctypes (window-title match, or a
  delta count of a window class for shell-delegating applications such
  as File Explorer and browsers, where the spawned pid exits after
  handing the work to the existing shell/browser process).

No input injection, no cursor control, no window closing, no destructive
operations. Every launch requires the Core ``EXECUTE_APP`` permission and
publishes an audit event.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote_plus

from jarvis_core.events import EventBus, Event
from jarvis_core.security import Permission, SecurityContext

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    psutil = None

IS_WINDOWS = os.name == "nt"


# ---------------------------------------------------------------------------
# Browser resolution (Chrome first — JARVIS's configured default browser)
# ---------------------------------------------------------------------------

_CHROME_CANDIDATES = [
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
    r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
    r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
]
_EDGE_CANDIDATES = [
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
]
_FALLBACK_BROWSER_CANDIDATES = _EDGE_CANDIDATES


def find_browser() -> Optional[str]:
    """Return the JARVIS default browser executable (Chrome), else a fallback."""
    if os.name != "nt":
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            hit = shutil.which(name)
            if hit:
                return hit
        return None
    for candidates in (_CHROME_CANDIDATES, _FALLBACK_BROWSER_CANDIDATES):
        for raw in candidates:
            p = Path(os.path.expandvars(raw))
            if p.exists():
                return str(p)
    hit = shutil.which("chrome.exe") or shutil.which("msedge.exe")
    return str(hit) if hit else None


# ---------------------------------------------------------------------------
# URL builders (pure functions; only https URLs are ever produced)
# ---------------------------------------------------------------------------

def youtube_url() -> str:
    return "https://www.youtube.com/"


def youtube_search_url(query: str) -> str:
    return "https://www.youtube.com/results?search_query=" + quote_plus(query)


def web_search_url(query: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(query)


def is_safe_url(url: str) -> bool:
    """Only plain https/http URLs may be opened; anything else is rejected."""
    return url.startswith("https://") or url.startswith("http://")


# ---------------------------------------------------------------------------
# Read-only verification helpers
# ---------------------------------------------------------------------------

def _visible_windows() -> list[tuple[str, str]]:
    """Return (title, window_class) for all visible top-level windows."""
    if not IS_WINDOWS:
        return []
    user32 = ctypes.windll.user32
    out: list[tuple[str, str]] = []
    cb_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            out.append((title.value, cls.value))
        return True

    user32.EnumWindows(cb_type(_cb), 0)
    return out


class _ProcessProbes:
    """Process-oriented probes; psutil is optional."""

    @staticmethod
    def pid_alive(pid: Optional[int]) -> Optional[bool]:
        if pid is None or psutil is None:
            return None  # unknown, not a failure
        try:
            return psutil.pid_exists(pid) and psutil.Process(pid).is_running()
        except psutil.Error:
            return False

    @staticmethod
    def process_name(pid: Optional[int]) -> Optional[str]:
        if pid is None or psutil is None:
            return None
        try:
            return psutil.Process(pid).name().lower()
        except psutil.Error:
            return None


# ---------------------------------------------------------------------------
# Application catalog
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AppSpec:
    app_id: str
    label: str
    resolve: Callable[[], Optional[str]]
    # Verification strategies, tried in order each poll cycle.
    #   pid             -> spawned process still alive
    #   window_title    -> a visible window title contains `match`
    #   class_delta     -> count of visible windows of class `match` grew
    verify: tuple[str, ...] = ("pid",)
    match: str = ""
    args: tuple[str, ...] = field(default_factory=tuple)


def _resolve_windows_exe(name: str) -> Optional[str]:
    hit = shutil.which(name)
    if hit:
        return hit
    p = Path(os.path.expandvars(r"%SystemRoot%")) / "System32" / name
    return str(p) if p.exists() else None


def _resolve_explorer() -> Optional[str]:
    p = Path(os.path.expandvars(r"%SystemRoot%")) / "explorer.exe"
    return str(p) if p.exists() else None


APP_CATALOG: tuple[AppSpec, ...] = (
    AppSpec(
        app_id="notepad",
        label="Notepad",
        resolve=lambda: _resolve_windows_exe("notepad.exe"),
        verify=("pid", "window_title"),
        match="Notepad",
    ),
    AppSpec(
        app_id="calculator",
        label="Calculator",
        resolve=lambda: _resolve_windows_exe("calc.exe"),
        # On Windows 10 calc.exe hands off to the UWP shell app and the
        # spawned pid exits, so the window check runs first.
        verify=("window_title", "pid"),
        match="Calculator",
    ),
    AppSpec(
        app_id="explorer",
        label="File Explorer",
        resolve=_resolve_explorer,
        # explorer.exe delegates to the running shell process.
        verify=("class_delta",),
        match="CabinetWClass",
    ),
    AppSpec(
        app_id="chrome",
        label="Chrome",
        resolve=find_browser,
        # pid covers a fresh browser; process_exists covers delegation to
        # an already-running Chrome/Edge; class_delta covers a new window.
        verify=("pid", "process_exists", "class_delta"),
        match="Chrome_WidgetWin_1",
    ),
)


@dataclass
class LaunchResult:
    ok: bool
    app: str
    label: str = ""
    detail: str = ""
    pid: Optional[int] = None
    verified_by: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "app": self.app,
            "label": self.label,
            "detail": self.detail,
            "pid": self.pid,
            "verified_by": self.verified_by,
            "error": self.error,
        }


# ---------------------------------------------------------------------------
# AppLauncher — the command layer
# ---------------------------------------------------------------------------

class AppLauncher:
    """Launches whitelisted applications and URLs with verification.

    Every launch passes through the Core security context (EXECUTE_APP)
    and publishes its outcome on the EventBus so the UI reflects real
    state instead of optimistic guesses.
    """

    def __init__(
        self,
        bus: Optional[EventBus] = None,
        popen: Optional[Callable[..., Any]] = None,
        verify_timeout: float = 5.0,
        verify_interval: float = 0.25,
        sleep: Callable[[float], None] = time.sleep,
        browser_resolver: Optional[Callable[[], Optional[str]]] = None,
    ) -> None:
        self._bus = bus
        self._popen = popen or subprocess.Popen
        self._verify_timeout = verify_timeout
        self._verify_interval = verify_interval
        self._sleep = sleep
        self._browser_resolver = browser_resolver or find_browser
        # The launcher is granted EXECUTE_APP only; destructive operations
        # remain impossible through this layer by construction.
        self._security = SecurityContext([Permission.EXECUTE_APP])

    # -- catalog ----------------------------------------------------------

    def catalog(self) -> list[dict[str, Any]]:
        out = []
        for spec in APP_CATALOG:
            available = True
            try:
                available = spec.resolve() is not None
            except Exception:
                available = False
            out.append({"id": spec.app_id, "label": spec.label, "available": available})
        return out

    # -- launching ---------------------------------------------------------

    def launch(self, app_id: str) -> LaunchResult:
        spec = next((s for s in APP_CATALOG if s.app_id == app_id), None)
        if spec is None:
            return LaunchResult(False, app_id, error="unknown_app",
                                detail=f"'{app_id}' is not a supported application")
        return self._launch_spec(spec, list(spec.args))

    def open_url(self, url: str, label: str = "Website") -> LaunchResult:
        if not is_safe_url(url):
            return LaunchResult(False, url, label=label, error="unsupported_url",
                                detail="Only http/https URLs can be opened")
        browser = self._browser_resolver()
        if not browser:
            return LaunchResult(False, url, label=label, error="browser_unavailable",
                                detail="No Chrome/Edge installation was found")
        spec = AppSpec(app_id="browser", label=label, resolve=lambda: browser,
                       verify=("pid", "process_exists", "class_delta"),
                       match="Chrome_WidgetWin_1")
        return self._launch_spec(spec, [url])

    # -- internals ----------------------------------------------------------

    def _audit(self, topic: str, payload: dict[str, Any]) -> None:
        if self._bus is not None:
            self._bus.publish(Event(topic=topic, payload=payload, source="app-launcher"))

    def _launch_spec(self, spec: AppSpec, args: list[str]) -> LaunchResult:
        decision = self._security.authorize(f"launch_app:{spec.app_id}", Permission.EXECUTE_APP)
        if not decision.authorized:
            self._audit("SECURITY_AUDIT", {
                "action": f"launch_app:{spec.app_id}",
                "authorized": False,
                "reason": decision.reason,
            })
            return LaunchResult(False, spec.app_id, label=spec.label,
                                error="not_authorized", detail=decision.reason)

        exe = spec.resolve()
        if not exe:
            return LaunchResult(False, spec.app_id, label=spec.label,
                                error="app_not_found",
                                detail=f"{spec.label} was not found on this system")

        pre_windows = _visible_windows() if "class_delta" in spec.verify else []
        self._audit("APP_LAUNCH_STARTED", {"app": spec.app_id, "label": spec.label})

        try:
            proc = self._popen([exe, *args])
        except OSError as exc:
            self._audit("APP_LAUNCH_FAILED", {"app": spec.app_id, "error": repr(exc)})
            return LaunchResult(False, spec.app_id, label=spec.label,
                                error="launch_failed", detail=repr(exc))

        result = self._verify(spec, proc, pre_windows, exe)
        if result.ok:
            self._audit("APP_LAUNCHED", result.to_dict())
        else:
            self._audit("APP_LAUNCH_FAILED", {**result.to_dict(), "pid": proc.pid if proc else None})
        return result

    def _verify(self, spec: AppSpec, proc: Any, pre_windows: list[tuple[str, str]],
                exe: Optional[str]) -> LaunchResult:
        pid = getattr(proc, "pid", None)
        deadline = time.monotonic() + self._verify_timeout
        last_detail = ""
        while True:
            for strategy in spec.verify:
                outcome = self._run_strategy(strategy, spec, pid, pre_windows, exe)
                if outcome is True:
                    return LaunchResult(
                        True, spec.app_id, label=spec.label, pid=pid,
                        verified_by=strategy,
                        detail=f"{spec.label} verified via {strategy}",
                    )
                if outcome is False:
                    last_detail = strategy
            if time.monotonic() >= deadline:
                break
            self._sleep(self._verify_interval)

        return LaunchResult(
            False, spec.app_id, label=spec.label, pid=pid,
            error="verification_failed",
            detail=f"Could not verify that {spec.label} started"
                   f" (last unsuccessful check: {last_detail or 'none'})",
        )

    def _run_strategy(
        self, strategy: str, spec: AppSpec, pid: Optional[int],
        pre_windows: list[tuple[str, str]], exe: Optional[str],
    ) -> Optional[bool]:
        """Return True (verified), False (not verified) or None (unknown)."""
        if strategy == "pid":
            return _ProcessProbes.pid_alive(pid)
        if strategy == "window_title":
            return any(spec.match.lower() in title.lower()
                       for title, _cls in _visible_windows())
        if strategy == "class_delta":
            before = sum(1 for _t, cls in pre_windows if cls == spec.match)
            after = sum(1 for _t, cls in _visible_windows() if cls == spec.match)
            return after > before
        if strategy == "process_exists":
            if psutil is None or exe is None:
                return None
            want = Path(exe).name.lower()
            for proc in psutil.process_iter(["name"]):
                try:
                    if (proc.info.get("name") or "").lower() == want:
                        return True
                except psutil.Error:
                    continue
            return False
        return None

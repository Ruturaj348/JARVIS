#!/usr/bin/env python3
"""JARVIS Global Activation Component (Windows).

Resident, low-memory process that owns the Windows-global Ctrl+Shift+Space
shortcut and activates the JARVIS native overlay sidebar on demand.

Execution path
--------------
Ctrl + Space (any application focused)
  -> user32.RegisterHotKey posted WM_HOTKEY to THIS thread's message queue
  -> the waitable pump below receives WM_HOTKEY
  -> activation handler runs on a worker thread
  -> runtime readiness is checked / the runtime is launched if stopped
  -> the foreground application is captured and rearranged to make room
  -> the overlay is placed on that application's monitor and shown
A second press hides the overlay and restores the application's geometry.

Start-up is PASSIVE: nothing is shown and no window is rearranged until a
genuine Ctrl+Shift+Space arrives.

Design rules enforced here
--------------------------
* RegisterHotKey, the window, and the message pump all live on the SAME
  thread (WM_HOTKEY is delivered to the queue of the creating thread).
* No busy keyboard polling, no simulated keystrokes, no browser listener.
* The requested shortcut is never silently changed. Conflicts are
  diagnosed and reported with the Windows error code.
* A named mutex prevents a second activation instance.
* IPC is loopback-only, token-authenticated, and time-bounded.
* Native UI (pywebview) operations happen in the overlay host process,
  never on the hotkey thread.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

# --------------------------------------------------------------------------
# Make src/ importable so the component can reuse project constants.
# --------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

# --------------------------------------------------------------------------
# Overlay (pywebview) and window arrangement. Both are guarded so the
# activation component still runs if either stack is unavailable.
# --------------------------------------------------------------------------
try:
    from jarvis_frontend.sidebar_overlay import SidebarOverlayManager
    SIDEBAR_OVERLAY_AVAILABLE = True
except Exception:
    SidebarOverlayManager = None
    SIDEBAR_OVERLAY_AVAILABLE = False

try:
    from jarvis_frontend import window_manager as _wm
    WindowArranger = _wm.WindowArranger
    WindowSession = _wm.WindowSession
    WINDOW_MANAGER_AVAILABLE = True
except Exception:
    _wm = None
    WindowArranger = None
    WindowSession = None
    WINDOW_MANAGER_AVAILABLE = False

# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------
#
# The log write is handed to a background writer thread.
#
# The project directory lives on OneDrive, and a file write there can
# block for an unbounded time while the cloud client re-syncs the file.
# A synchronous write therefore froze the whole activation path: the
# thread that was writing the log held the activation lock, every later
# press was queued behind it, and the sidebar stopped responding
# altogether. The writer thread keeps the log off the critical path, and
# the caller waits for the write only briefly.

LOG_DIR = _PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "activation.log"

_LOG_QUEUE: "queue.Queue" = queue.Queue(maxsize=8192)
_LOG_WRITER: Optional[threading.Thread] = None
_LOG_WRITER_LOCK = threading.Lock()
# How long a caller waits for its own line to reach the file. The line is
# always written eventually; the wait only keeps the log readable in
# tests and in a live tail.
_LOG_WRITE_WAIT = 0.5


def _log_writer_loop() -> None:
    while True:
        item = _LOG_QUEUE.get()
        if item is None:
            break
        line, done = item
        try:
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(line)
        except Exception:
            pass
        finally:
            if done is not None:
                done.set()


def _ensure_log_writer() -> None:
    global _LOG_WRITER
    if _LOG_WRITER is not None and _LOG_WRITER.is_alive():
        return
    with _LOG_WRITER_LOCK:
        if _LOG_WRITER is not None and _LOG_WRITER.is_alive():
            return
        _LOG_WRITER = threading.Thread(target=_log_writer_loop, daemon=True,
                                       name="jarvis-log-writer")
        _LOG_WRITER.start()


def flush_log(timeout: float = 2.0) -> bool:
    """Wait until the queued log lines have been written."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _LOG_QUEUE.unfinished_tasks == 0:
            return True
        time.sleep(0.02)
    return _LOG_QUEUE.unfinished_tasks == 0


def log(event: str, **fields) -> None:
    """Append one timestamped line to LOG_FILE. Never log secret material.

    The line is queued for the background writer. The caller waits a
    short time for it to be written, so the log still reads in order for
    a live tail, but a blocked cloud file can never block the caller.
    """
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        safe = {k: ("<redacted>" if k.lower() in {"token", "authorization"} else v)
                for k, v in fields.items()}
        detail = " ".join(f"{k}={v}" for k, v in safe.items())
        stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        line = f"{stamp} [{os.getpid()}] {event} {detail}".rstrip() + "\n"
        _ensure_log_writer()
        done = threading.Event()
        try:
            _LOG_QUEUE.put_nowait((line, done))
        except queue.Full:
            return
        done.wait(_LOG_WRITE_WAIT)
    except Exception:
        pass


# --------------------------------------------------------------------------
# Activation request instrumentation
# --------------------------------------------------------------------------
#
# Every activation is measured stage by stage with a monotonic clock. The
# stages are the ones the sidebar's latency actually consists of:
#
#   hotkey_received -> runtime_check -> arrange -> ipc_show -> native_visible
#
# The request id ties the lines of one activation together, and every line
# carries the process id and the thread id so a stage can be attributed to
# the message pump, the activation worker or the overlay host.

_ACTIVATION_STAGES = (
    "hotkey_received",
    "runtime_check",
    "arrange",
    "ipc_show",
    "native_visible",
    "restore",
)


class ActivationTimer:
    """Monotonic stage timings for a single activation request."""

    def __init__(self, request_id: str, kind: str = "toggle") -> None:
        self.request_id = request_id
        self.kind = kind
        self.t0 = time.monotonic()
        self._last = self.t0
        self.stages: list[tuple[str, int, int]] = []

    def mark(self, stage: str, **fields) -> None:
        """Record the end of a stage. Returns the stage duration in ms."""
        now = time.monotonic()
        delta = int((now - self._last) * 1000)
        total = int((now - self.t0) * 1000)
        self._last = now
        self.stages.append((stage, delta, total))
        detail = " ".join(f"{k}={v}" for k, v in fields.items())
        log("activation_stage", request_id=self.request_id, kind=self.kind,
            stage=stage, stage_ms=delta, total_ms=total,
            thread_id=kernel32.GetCurrentThreadId() if kernel32 else 0,
            detail=detail)

    @property
    def total_ms(self) -> int:
        return int((time.monotonic() - self.t0) * 1000)

    def summary(self) -> str:
        return ",".join(f"{name}={delta}" for name, delta, _ in self.stages)


# --------------------------------------------------------------------------
# Project constants
# --------------------------------------------------------------------------
DEFAULT_PORT = 8765
DATA_DIR = _PROJECT_ROOT / "data"
TOKEN_FILE = DATA_DIR / "activation_token.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
TASKS_FILE = DATA_DIR / "tasks.json"
BOOKMARKS_FILE = DATA_DIR / "bookmarks.json"
MAX_BOOKMARKS = 16

LAUNCHER_SCRIPT = _PROJECT_ROOT / "run_jarvis.py"

# The activation component's own loopback command API. The runtime forwards
# the sidebar's own close/open controls here so there is exactly one
# authoritative close/hide operation (hide the native overlay, restore the
# captured window, clear the session) instead of the panel merely hiding
# its HTML and leaving the native window on top.
ACTIVATION_API_FILE = _PROJECT_ROOT / "data" / "activation_api.json"

HEALTH_ENDPOINT = "/api/health"
ACTIVATION_SHOW_ENDPOINT = "/api/activation/show"
ACTIVATION_HIDE_ENDPOINT = "/api/activation/hide"
ACTIVATION_TOGGLE_ENDPOINT = "/api/activation/toggle"

BOOT_TIMEOUT = float(os.environ.get("JARVIS_ACTIVATION_TIMEOUT", "45"))
POLL_INTERVAL = 0.25
HTTP_TIMEOUT = 5.0
# How often the background monitor refreshes the cached runtime health.
# The cache is only trusted while it is younger than this.
HEALTH_REFRESH_INTERVAL = 1.0
HEALTH_CACHE_MAX_AGE = 2.0
# How many presses may wait behind a running activation. The queue exists
# so a rapid open/close is not lost; it is bounded so a stuck activation
# cannot build an unbounded backlog of toggles.
MAX_PENDING_ACTIVATIONS = 4
# How long a sidebar state transition may wait for the previous one.
LIFECYCLE_LOCK_TIMEOUT = 30.0

# Width of the sidebar overlay, in CSS pixels.
SIDEBAR_WIDTH = 380

# --------------------------------------------------------------------------
# Win32 layer. Every type and prototype is declared explicitly: ctypes
# defaults to 32-bit int arguments, which silently truncates 64-bit
# pointers/handles on Windows and causes access violations.
# --------------------------------------------------------------------------
LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
HWND_MESSAGE = -3          # (HWND)-3

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_DESTROY = 0x0002
PM_REMOVE = 0x0001
PM_NOREMOVE = 0x0000
QS_ALLINPUT = 0x04FF
WAIT_OBJECT_0 = 0
WAIT_FAILED = 0xFFFFFFFF

MOD_CONTROL = 0x0002
MOD_ALT = 0x0001
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_SPACE = 0x20

ERROR_ALREADY_EXISTS = 183
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
ERROR_HOTKEY_NOT_REGISTERED = 1419
ERROR_CLASS_ALREADY_EXISTS = 1410

CREATE_NO_WINDOW = 0x08000000
SYNCHRONIZE = 0x00100000
# SetEvent requires EVENT_MODIFY_STATE; SYNCHRONIZE alone only allows waiting.
EVENT_MODIFY_STATE = 0x0002
STOP_EVENT_ACCESS = SYNCHRONIZE | EVENT_MODIFY_STATE

WINDOW_CLASS = "JARVIS_Activation_Message_Window"

WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", wintypes.LPVOID),
        ("bInheritHandle", wintypes.BOOL),
    ]


class SECURITY_DESCRIPTOR(ctypes.Structure):
    """Absolute security descriptor; a NULL DACL is applied to it."""
    _fields_ = [
        ("Revision", ctypes.c_ubyte),
        ("Sbz1", ctypes.c_ubyte),
        ("Control", wintypes.WORD),
        ("Owner", wintypes.LPVOID),
        ("Group", wintypes.LPVOID),
        ("Sacl", wintypes.LPVOID),
        ("Dacl", wintypes.LPVOID),
    ]


# Cached (SECURITY_ATTRIBUTES, SECURITY_DESCRIPTOR) holder. The descriptor
# must outlive every CreateMutexW / CreateEventW call, so both are cached
# at module level instead of being created per call.
_SA_CACHE = None


# Hotkey identifiers. The first free ID is used; the requested key
# combination (Ctrl+Shift+Space) is never substituted.
HOTKEY_IDS = (0xA1A1, 0xA1A2, 0xA1A3, 0xA1A4, 0xA1A5)
HOTKEY_ID = 0xA1A1

# Set to True to trace every MsgWaitForMultipleObjects return value.
DEBUG_WAIT = os.environ.get("JARVIS_ACTIVATION_DEBUG_WAIT") == "1"


def _declare_prototypes() -> None:
    """Declare user32/kernel32/advapi32 prototypes (no 32-bit truncation)."""
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    a = ctypes.windll.advapi32

    u.CreateWindowExW.restype = wintypes.HWND
    u.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    u.DefWindowProcW.restype = LRESULT
    u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    u.RegisterClassExW.restype = wintypes.ATOM
    u.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEX)]
    u.UnregisterClassW.restype = wintypes.BOOL
    u.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    u.DestroyWindow.restype = wintypes.BOOL
    u.DestroyWindow.argtypes = [wintypes.HWND]
    u.RegisterHotKey.restype = wintypes.BOOL
    u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    u.UnregisterHotKey.restype = wintypes.BOOL
    u.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetMessageW.restype = wintypes.BOOL
    u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                              wintypes.UINT, wintypes.UINT]
    u.TranslateMessage.restype = wintypes.BOOL
    u.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    u.DispatchMessageW.restype = LRESULT
    u.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    u.PostThreadMessageW.restype = wintypes.BOOL
    u.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, WPARAM, LPARAM]
    u.PostQuitMessage.restype = None
    u.PostQuitMessage.argtypes = [ctypes.c_int]
    u.PeekMessageW.restype = wintypes.BOOL
    u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                               wintypes.UINT, wintypes.UINT, wintypes.UINT]
    u.MsgWaitForMultipleObjects.restype = wintypes.DWORD
    u.MsgWaitForMultipleObjects.argtypes = [
        wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL,
        wintypes.DWORD, wintypes.DWORD,
    ]

    k.CreateMutexW.restype = wintypes.HANDLE
    k.CreateMutexW.argtypes = [ctypes.POINTER(SECURITY_ATTRIBUTES),
                               wintypes.BOOL, wintypes.LPCWSTR]
    k.CreateEventW.restype = wintypes.HANDLE
    k.CreateEventW.argtypes = [ctypes.POINTER(SECURITY_ATTRIBUTES),
                               wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenEventW.restype = wintypes.HANDLE
    k.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.SetEvent.restype = wintypes.BOOL
    k.SetEvent.argtypes = [wintypes.HANDLE]
    k.ReleaseMutex.restype = wintypes.BOOL
    k.ReleaseMutex.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.GetModuleHandleW.restype = wintypes.HMODULE
    k.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    k.GetCurrentThreadId.restype = wintypes.DWORD
    k.GetCurrentThreadId.argtypes = []

    a.InitializeSecurityDescriptor.restype = wintypes.BOOL
    a.InitializeSecurityDescriptor.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    a.SetSecurityDescriptorDacl.restype = wintypes.BOOL
    a.SetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, wintypes.BOOL,
                                            wintypes.LPVOID, wintypes.BOOL]


class WNDCLASSEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HANDLE),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HANDLE),
    ]


if os.name == "nt":
    # The libraries must be bound before declaring prototypes, because the
    # declaration itself references advapi32.
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    advapi32 = ctypes.windll.advapi32
    _declare_prototypes()
else:  # pragma: no cover - Windows-only component
    user32 = None
    kernel32 = None
    advapi32 = None


def _default_port() -> int:
    """The project's real HTTP port, from the server module itself."""
    try:
        from jarvis_frontend.server import DEFAULT_PORT
        return int(DEFAULT_PORT)
    except Exception:
        return DEFAULT_PORT


def _open_security_attributes() -> SECURITY_ATTRIBUTES:
    """SECURITY_ATTRIBUTES with a NULL DACL (full access for everyone).

    The named mutex and stop event in the Global namespace carry no secrets
    -- they only coordinate processes of the same user. The default DACL for
    Global objects created by an unelevated process denies cross-process
    access (win error 5 / ACCESS_DENIED), which would make `--stop` and
    `--check` fail against a healthy resident component, so both objects are
    created with an explicit permissive DACL.

    Both the descriptor and the attributes are cached at module level and
    reused: the SECURITY_DESCRIPTOR must outlive the call (a dangling
    pointer makes CreateEventW fail with ERROR_NOACCESS / 998), and it is
    immutable once the NULL DACL is applied.
    """
    global _SA_CACHE
    if _SA_CACHE is not None:
        return _SA_CACHE._sa

    sd = SECURITY_DESCRIPTOR()
    if not advapi32.InitializeSecurityDescriptor(ctypes.byref(sd), 1):
        raise RuntimeError("InitializeSecurityDescriptor failed")
    if not advapi32.SetSecurityDescriptorDacl(ctypes.byref(sd), True, None, False):
        raise RuntimeError("SetSecurityDescriptorDacl(NULL) failed")

    sa = SECURITY_ATTRIBUTES()
    sa.nLength = ctypes.sizeof(SECURITY_ATTRIBUTES)
    sa.lpSecurityDescriptor = ctypes.cast(ctypes.byref(sd), wintypes.LPVOID)
    sa.bInheritHandle = False

    # Keep sa and sd alive together for the process lifetime.
    _SA_CACHE = type("_SecurityHolder", (), {"_sa": sa, "_sd": sd})()
    log("security_attributes_created", dacl="NULL(full)", size=sa.nLength)
    return sa


def _win_error_text(code: int) -> str:
    texts = {
        ERROR_HOTKEY_ALREADY_REGISTERED: "hotkey already registered (another application owns it)",
        ERROR_HOTKEY_NOT_REGISTERED: "hotkey not registered",
        ERROR_CLASS_ALREADY_EXISTS: "window class already exists",
        ERROR_ALREADY_EXISTS: "already exists",
    }
    return texts.get(code, "unknown error")


# --------------------------------------------------------------------------
# Activation component
# --------------------------------------------------------------------------


def _free_loopback_port() -> int:
    """Ask the OS for a free loopback port."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ActivationComponent:
    """Owns the Windows-global Ctrl+Shift+Space shortcut for JARVIS."""

    def __init__(self, port: int | None = None, log_notices: bool = True) -> None:
        if os.name != "nt":
            raise RuntimeError("The JARVIS activation component requires Windows.")
        self.port = port or _default_port()
        self.host = "127.0.0.1"
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.log_notices = log_notices

        self._mutex: Optional[int] = None
        self._owns_mutex = False
        self._hwnd: Optional[int] = None
        self._wndproc_ref: Optional[WNDPROC] = None   # keep alive: GC would crash
        self._class_registered = False
        self._hotkey_id: Optional[int] = None
        self._thread_id: Optional[int] = None
        self._running = False
        self._stop_requested = False
        self._stop_event: Optional[int] = None
        self._stop_handles = None
        self._activate_lock = threading.Lock()
        # Presses that arrive while an activation is running are queued
        # rather than dropped, so a rapid open/close is honoured.
        self._pending_lock = threading.Lock()
        self._pending_activations = 0
        # The longest an activation may take. A stage that blocks (a dead
        # runtime, a frozen overlay host, a stalled file write) must never
        # be able to jam the activation path for good.
        self._deadline_expired = False
        # Serialises every sidebar state transition (show / hide / toggle).
        # A close that arrives while a show is still being applied must wait
        # for it, otherwise the two could interleave and leave the native
        # window visible while the application window was already restored
        # (or the other way round). Re-entrant: _toggle_sidebar calls the
        # show/hide paths.
        self._lifecycle_lock = threading.RLock()
        self._launching = False
        self._token: Optional[str] = None
        # Stage timings for the request currently being handled.
        self._active_timer: Optional[ActivationTimer] = None
        self._health_checked = False
        # The work area the overlay was last placed on, and the geometry the
        # host reported for it. Used to skip a redundant /place round trip
        # when the user has not changed monitor.
        self._placed_work_area: Optional[tuple] = None
        self._last_placement: Optional[dict] = None
        # Cached runtime health, refreshed by the background monitor.
        self._runtime_ready = False
        self._runtime_ready_at = time.monotonic()
        self._health_lock = threading.Lock()
        self._runtime_proc = None

        # Native overlay manager (pywebview / WebView2)
        self._sidebar_manager: Optional[SidebarOverlayManager] = None
        self._sidebar_visible = False

        # Loopback command API used by the runtime to reach the authoritative
        # show/hide operations (the sidebar's own controls use this path).
        self._api_port: Optional[int] = None
        self._api_server: Optional[ThreadingHTTPServer] = None
        self._api_thread: Optional[threading.Thread] = None

        # Window arrangement for this sidebar session
        self._arranger = WindowArranger(sidebar_width=SIDEBAR_WIDTH) if WINDOW_MANAGER_AVAILABLE else None
        self._window_session: Optional[WindowSession] = None

        # The overlay host creates a top-level window of its own and Windows
        # activates it. The foreground window is therefore JARVIS's own
        # window by the time the user presses Ctrl+Shift+Space, so the window
        # that must make room is remembered here instead. A short history is
        # kept because the remembered window may have been closed.
        self._user_foreground_history: list[int] = []
        self._foreground_hook = None
        self._foreground_callback = None

        # Arrangement monitor thread (prevents re-maximize race)
        self._arrangement_monitor_thread: Optional[threading.Thread] = None
        self._arrangement_monitor_stop: Optional[threading.Event] = None
        self._arrangement_monitor_hook: Optional[int] = None

        # Hotkey debounce: ignore events within 45ms of previous (absorbs
        # duplicate WM_HOTKEY from key repeat while allowing intentional
        # rapid open/close cycles).
        self._last_hotkey_time: float = 0.0
        self._hotkey_debounce_s = 0.045

        # Sidebar manager readiness: only True after the overlay host has
        # started, the page is loaded, and the host is responsive. Prevents
        # hotkey processing before the sidebar pipeline is ready.
        self._sidebar_ready = threading.Event()

    # -- foreground tracking ------------------------------------------------

    def _install_foreground_tracker(self) -> None:
        """Remember the foreground windows that are not one of ours.

        The overlay host creates its own top-level window when it starts and
        Windows activates it. When the user later presses Ctrl+Shift+Space the
        foreground window is therefore the overlay, not the application that
        has to make room. Tracking the foreground window as it changes lets
        the arrangement still find the right application.
        """
        if self._foreground_hook is not None or not WINDOW_MANAGER_AVAILABLE:
            return
        try:
            def on_foreground(h_event, event, hwnd, id_object, id_child,
                              event_thread, event_time):
                try:
                    if not hwnd:
                        return
                    if self._is_jarvis_window(hwnd):
                        return
                    if _wm.is_valid(hwnd) and _wm.is_visible(hwnd):
                        self._remember_user_foreground(int(hwnd))
                except Exception:
                    pass

            self._foreground_callback = ctypes.WINFUNCTYPE(
                None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD
            )(on_foreground)
            hook = user32.SetWinEventHook(
                0x0003, 0x0003, None, self._foreground_callback, 0, 0, 0x0000)
            if hook:
                self._foreground_hook = hook
                log("foreground_tracker_installed")
            else:
                log("foreground_tracker_failed",
                    win_error=kernel32.GetLastError())
        except Exception as exc:
            log("foreground_tracker_error", error=repr(exc))

    def _remember_user_foreground(self, hwnd: int) -> None:
        """Record a user window, most recent first, without duplicates."""
        history = self._user_foreground_history
        if hwnd in history:
            history.remove(hwnd)
        history.insert(0, hwnd)
        del history[8:]

    def _is_jarvis_window(self, hwnd: int) -> bool:
        """True when the window belongs to JARVIS (overlay or activation)."""
        if self._arranger is None:
            return False
        try:
            return self._arranger.is_jarvis_owned(
                hwnd, self._own_pids(),
                ("J.A.R.V.I.S.", "JARVIS Activation"))
        except Exception:
            return False

    # -- single instance ---------------------------------------------------

    def _acquire_mutex(self) -> bool:
        """Acquire the named mutex; False means another instance owns it."""
        sa = _open_security_attributes()
        handle = kernel32.CreateMutexW(ctypes.byref(sa), False,
                                       "Global\\JARVIS_Activation_Mutex")
        if not handle:
            log("mutex_create_failed", error=kernel32.GetLastError())
            return False
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            log("mutex_already_held", detail="another activation instance is resident")
            return False
        self._mutex = handle
        self._owns_mutex = True
        log("mutex_acquired", mutex="Global\\JARVIS_Activation_Mutex")
        return True

    def _release_mutex(self) -> None:
        if self._mutex and self._owns_mutex:
            kernel32.ReleaseMutex(self._mutex)
            kernel32.CloseHandle(self._mutex)
            log("mutex_released")
        self._mutex = None
        self._owns_mutex = False

    # -- token -------------------------------------------------------------

    def _load_or_create_token(self) -> str:
        """Read the local activation token the runtime also uses.

        The token file is created by the JARVIS runtime on first start. The
        activation component only reads it; it never generates one, so a
        missing file means the runtime has not been started yet.

        This method is robust against test environments that may override
        module-level paths.
        """
        try:
            # Use the module-level TOKEN_FILE constant which points to the
            # project's data directory. In test environments, this may be
            # overridden, so we also check the default project location.
            token_paths = [TOKEN_FILE]
            # Also check the default project data directory as fallback
            # Only add fallback if TOKEN_FILE is the default (not monkeypatched)
            default_token_path = _PROJECT_ROOT / "data" / "activation_token.json"
            if TOKEN_FILE == default_token_path:
                token_paths.append(default_token_path)

            for path in token_paths:
                if path.exists():
                    data = json.loads(path.read_text(encoding="utf-8"))
                    token = data.get("token")
                    if isinstance(token, str) and token:
                        return token
        except Exception:
            pass
        raise RuntimeError(
            f"activation token not found at {TOKEN_FILE}; "
            "start the JARVIS runtime once so it can create it."
        )

    # -- window + hotkey (must run on the pumping thread) -----------------

    def _create_message_window(self) -> int:
        """Create the message-only window. Returns the HWND or raises."""
        wc = WNDCLASSEX()
        wc.cbSize = ctypes.sizeof(WNDCLASSEX)
        wc.style = 0
        # Wrap the bound method once and keep a strong reference: if the
        # ctypes callback object were collected, the process would crash
        # on the next window message.
        self._wndproc_ref = WNDPROC(self._wnd_proc)
        wc.lpfnWndProc = self._wndproc_ref
        wc.cbClsExtra = 0
        wc.cbWndExtra = 0
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.hIcon = None
        wc.hCursor = None
        wc.hbrBackground = None
        wc.lpszMenuName = None
        wc.lpszClassName = WINDOW_CLASS
        wc.hIconSm = None

        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            err = kernel32.GetLastError()
            if err != ERROR_CLASS_ALREADY_EXISTS:
                raise RuntimeError(f"RegisterClassExW failed (error {err})")
            log("window_class_already_present", note="reusing class object")
        else:
            self._class_registered = True

        hwnd = user32.CreateWindowExW(
            0, WINDOW_CLASS, None, 0, 0, 0, 0, 0,
            HWND_MESSAGE, None, wc.hInstance, None,
        )
        if not hwnd:
            raise RuntimeError(f"CreateWindowExW failed (error {kernel32.GetLastError()})")
        return hwnd

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        """Window procedure. Must stay minimal; the pump handles hotkeys."""
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def register_hotkey(self) -> bool:
        """Register Ctrl+Shift+Space. Never substitutes a different shortcut.

        Idempotent: safe to call multiple times; returns True if already registered.
        """
        # Guard against double registration in the same process
        if self._hotkey_id is not None:
            log("hotkey_already_registered", hotkey_id=self._hotkey_id)
            return True

        modifiers = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
        last_error = 0
        for hotkey_id in HOTKEY_IDS:
            if user32.RegisterHotKey(self._hwnd, hotkey_id, modifiers, VK_SPACE):
                self._hotkey_id = hotkey_id
                log("hotkey_registered", hotkey_id=hotkey_id, key="ctrl+shift+space",
                    modifiers="MOD_CONTROL|MOD_SHIFT|MOD_NOREPEAT", vk=VK_SPACE)
                return True
            last_error = kernel32.GetLastError()
            log("hotkey_registration_attempt_failed", hotkey_id=hotkey_id,
                win_error=last_error, detail=_win_error_text(last_error))
            if last_error != ERROR_HOTKEY_ALREADY_REGISTERED:
                break
        log("hotkey_registration_failed", win_error=last_error,
            detail=_win_error_text(last_error),
            hint="another application owns Ctrl+Shift+Space; it must release it")
        return False

    def _unregister_hotkey(self) -> None:
        """Unregister the hotkey that was actually registered."""
        if self._hwnd and self._hotkey_id is not None:
            ok = user32.UnregisterHotKey(self._hwnd, self._hotkey_id)
            if not ok:
                err = kernel32.GetLastError()
                log("hotkey_unregister_failed", hotkey_id=self._hotkey_id,
                    win_error=err, detail=_win_error_text(err))
            else:
                log("hotkey_unregistered", hotkey_id=self._hotkey_id)
            self._hotkey_id = None

    def _destroy_window(self) -> None:
        if self._hwnd:
            user32.DestroyWindow(self._hwnd)
            self._hwnd = None
        if self._class_registered:
            user32.UnregisterClassW(WINDOW_CLASS, kernel32.GetModuleHandleW(None))
            self._class_registered = False

    # -- waitable stop event ----------------------------------------------

    def _create_stop_event(self) -> None:
        """Create the named waitable stop event used to wake the pump."""
        sa = _open_security_attributes()
        self._stop_event = kernel32.CreateEventW(ctypes.byref(sa), True, False,
                                                 "Global\\JARVIS_Activation_Stop")
        if not self._stop_event:
            log("stop_event_create_failed", win_error=kernel32.GetLastError())
        else:
            log("stop_event_created", name="Global\\JARVIS_Activation_Stop")
        self._stop_handles = (wintypes.HANDLE * 1)(self._stop_event or 0)

    def _signal_stop_event(self) -> None:
        if self._stop_event:
            kernel32.SetEvent(self._stop_event)

    def _close_stop_event(self) -> None:
        if self._stop_event:
            kernel32.SetEvent(self._stop_event)
            kernel32.CloseHandle(self._stop_event)
            self._stop_event = None
            self._stop_handles = None

    # -- message pump ------------------------------------------------------

    def run_forever(self) -> None:
        """Pump this thread's message queue until asked to stop.

        Waitable message loop: MsgWaitForMultipleObjects waits on the stop
        event and the queue, then PeekMessage(PM_REMOVE) drains whatever
        arrived without ever blocking. A blocking GetMessage cannot observe
        the stop event and would strand the loop with the hotkey still
        registered.

        Nothing is shown here: start-up is passive until a real hotkey.
        """
        msg = wintypes.MSG()
        log("message_loop_started", thread=threading.current_thread().name,
            thread_id=kernel32.GetCurrentThreadId())
        try:
            while not self._stop_requested:
                if self._stop_event and self._stop_handles is not None:
                    wait = user32.MsgWaitForMultipleObjects(
                        1, self._stop_handles, False, 250, QS_ALLINPUT,
                    )
                    if wait == WAIT_FAILED:
                        log("msg_wait_failed", win_error=kernel32.GetLastError())
                        break
                    if wait == WAIT_OBJECT_0:
                        log("stop_event_signalled")
                        break
                    if DEBUG_WAIT:
                        log("wait_returned", value=hex(wait))

                if not user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                    if not (self._stop_event and self._stop_handles is not None):
                        time.sleep(0.02)
                    continue
                if msg.message == WM_QUIT:
                    log("wm_quit_received")
                    return
                if (msg.message == WM_HOTKEY
                        and msg.hWnd == self._hwnd
                        and msg.wParam == self._hotkey_id):
                    log("hotkey_event_received", wParam=msg.wParam)
                    self.on_hotkey()
                    continue
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            log("message_loop_stopped")

    def request_stop(self) -> None:
        """Ask the pump to exit. Safe from any thread or signal handler."""
        self._stop_requested = True
        self._signal_stop_event()
        if self._thread_id is not None and self._thread_id != kernel32.GetCurrentThreadId():
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)

    # -- activation dispatch ----------------------------------------------

    def on_hotkey(self) -> None:
        """Run the activation stages without blocking the message pump.

        A short debounce absorbs the duplicate WM_HOTKEY that Windows
        delivers when a hotkey is pressed while the key is still down. It is
        deliberately short (well under a second) so that two deliberate
        presses still toggle twice.

        The hotkey is registered with MOD_NOREPEAT and a measured synthetic
        press produced exactly ONE WM_HOTKEY, so the debounce only has to
        absorb a back-to-back duplicate (a few milliseconds). 45 ms leaves
        a wide margin while still letting a deliberate rapid open/close
        register instead of being swallowed: a 100 ms window was measured
        to drop the closing half of a fast open/close cycle.
        """
        now = time.monotonic()
        elapsed_ms = int((now - self._last_hotkey_time) * 1000)
        if elapsed_ms < self._hotkey_debounce_s * 1000:
            log("hotkey_debounced", elapsed_ms=elapsed_ms,
                debounce_ms=int(self._hotkey_debounce_s * 1000),
                last_hotkey_ms=int(self._last_hotkey_time * 1000),
                now_ms=int(now * 1000))
            return

        self._last_hotkey_time = now
        threading.Thread(target=self._activate_or_toggle,
                         name="jarvis-activate", daemon=True).start()

    def _activate_or_toggle(self) -> None:
        """Activate if runtime not ready, otherwise toggle sidebar visibility."""
        timer = ActivationTimer(uuid.uuid4().hex[:12], kind="toggle")
        timer.mark("hotkey_received")
        if not self._activate_lock.acquire(blocking=False):
            # An activation is already running. The press is QUEUED, not
            # dropped: dropping it lost the second half of a rapid
            # open/close, and the sidebar then stayed open (or stayed
            # closed) against the user's intent.
            with self._pending_lock:
                self._pending_activations += 1
                pending = self._pending_activations
            if pending > MAX_PENDING_ACTIVATIONS:
                # A stuck activation must not build an unbounded backlog of
                # toggles that would all fire later.
                with self._pending_lock:
                    self._pending_activations = MAX_PENDING_ACTIVATIONS
                    pending = self._pending_activations
                log("activation_queue_truncated",
                    reason="an activation appears to be stuck", pending=pending)
            log("activation_queued", reason="another activation is already in flight",
                request_id=timer.request_id, pending=pending)
            return
        self._begin_request(timer)
        try:
            # ONE health check. It used to run twice (here and again inside
            # _ensure_runtime_ready), and because a missing runtime can only
            # be detected by TIMING OUT, the cold path burned 2 x 2 s = 4 s
            # of dead waiting before the runtime was even launched.
            #
            # The answer comes from the background monitor's cache, so the
            # hotkey path does not wait for a loopback round trip.
            healthy = self._runtime_health_cached()
            self._health_checked = True
            self._timer_mark("runtime_check", healthy=healthy, cached=True)
            if healthy:
                log("runtime_already_running", port=self.port)
                self._toggle_sidebar()
            else:
                if not self._ensure_runtime_ready():
                    self._notify("JARVIS could not start. "
                                 r"See logs\activation.log for the failing stage.")
                    return
                self._timer_mark("runtime_ready")
                self._show_sidebar()
        finally:
            self._end_request()
            self._activate_lock.release()
            log("activation_complete", request_id=timer.request_id,
                total_ms=timer.total_ms, stages=timer.summary())
            self._run_pending_activation()

    def _run_pending_activation(self) -> None:
        """Run one queued activation, if any press arrived during the last one."""
        with self._pending_lock:
            if self._pending_activations <= 0:
                return
            self._pending_activations -= 1
        log("activation_dequeued", remaining=self._pending_activations)
        threading.Thread(target=self._activate_or_toggle, daemon=True,
                         name="jarvis-activate").start()

    def _activate(self) -> None:
        """Full activation: launch if needed, then show the sidebar."""
        timer = ActivationTimer(uuid.uuid4().hex[:12], kind="activate")
        timer.mark("hotkey_received")
        if not self._activate_lock.acquire(blocking=False):
            log("activation_ignored", reason="another activation is already in flight",
                request_id=timer.request_id)
            return
        self._begin_request(timer)
        try:
            if not self._ensure_runtime_ready():
                self._notify("JARVIS could not start. "
                             r"See logs\activation.log for the failing stage.")
                return
            self._show_sidebar()
        finally:
            self._end_request()
            self._activate_lock.release()
            log("activation_complete", request_id=timer.request_id,
                total_ms=timer.total_ms, stages=timer.summary())

    def _timer_mark(self, stage: str, **fields) -> None:
        """Record a stage on the current request's timer, if there is one."""
        timer = self._active_timer
        if timer is not None:
            timer.mark(stage, **fields)

    def _request_id(self) -> Optional[str]:
        timer = self._active_timer
        return timer.request_id if timer is not None else None

    def _timer_total_ms(self) -> Optional[int]:
        timer = self._active_timer
        return timer.total_ms if timer is not None else None

    def _begin_request(self, timer: ActivationTimer) -> None:
        """Attach a stage timer to the current request."""
        self._active_timer = timer
        self._health_checked = False

    def _end_request(self) -> None:
        self._active_timer = None
        self._health_checked = False

    def _launch_request(self):
        """No per-activation launch guard is needed.

        The activation lock in _activate_or_toggle() serialises presses and
        _launch_runtime() owns the _launching flag itself. An earlier version
        set _launching for the entire activation window, which made
        _launch_runtime() believe a launch was already in flight and always
        skip it -- that broke cold start. This no-op documents the contract:
        the flag must never be raised for the whole activation.
        """
        outer = self
        captured = {"before": outer._launching}

        class _NullCtx:
            def __enter__(self):
                return None

            def __exit__(self, *a):
                if outer._launching != captured["before"]:
                    raise AssertionError(
                        "activation context must not modify the _launching flag")
                return False

        return _NullCtx()

    # -- HTTP helpers ------------------------------------------------------

    def _http_get(self, path: str, timeout: float = HTTP_TIMEOUT):
        started = time.monotonic()
        req = urllib.request.Request(self.base_url + path, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status, body = resp.status, resp.read()
        elapsed = int((time.monotonic() - started) * 1000)
        if elapsed > 2000:
            log("slow_http_get", path=path, elapsed_ms=elapsed, timeout=timeout)
        return status, body

    def _http_post(self, path: str, token: str = "", timeout: float = HTTP_TIMEOUT):
        """POST to the runtime with a hard deadline.

        A socket timeout is not a guarantee: when the runtime is killed
        the port can be accepted by a socket that never answers, and the
        caller waits for an unbounded time. One such wait is enough to jam
        the whole activation path, so the request runs on a worker thread
        with a deadline.
        """
        result = {"status": None, "body": b""}
        finished = threading.Event()

        def _post() -> None:
            try:
                headers = {"Content-Type": "application/json"}
                if token:
                    headers["X-JARVIS-Activation-Token"] = token
                req = urllib.request.Request(self.base_url + path, method="POST",
                                             headers=headers, data=b"{}")
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    result["status"] = resp.status
                    result["body"] = resp.read()
            except urllib.error.HTTPError as exc:
                result["status"] = exc.code
                try:
                    result["body"] = exc.read()
                except Exception:
                    result["body"] = b""
            except Exception:
                result["status"] = None
            finally:
                finished.set()

        worker = threading.Thread(target=_post, daemon=True,
                                  name="jarvis-runtime-post")
        worker.start()
        if not finished.wait(timeout + 1.0):
            log("runtime_post_deadline", path=path, timeout=timeout)
            return None, b""
        return result["status"], result["body"]

    def _runtime_healthy(self) -> bool:
        """Ask the runtime's health endpoint.

        The request is made on a worker thread with a hard deadline. A
        socket timeout is not a guarantee: a socket that is accepted but
        never answered (the runtime was killed and the port was taken
        over by a process that has not started its server yet) can leave
        the caller waiting for an unbounded time, and one such wait is
        enough to jam the whole activation path.
        """
        timeout = getattr(self, "_health_timeout", 2.0)
        result = {"ok": False}
        finished = threading.Event()

        def _probe() -> None:
            try:
                status, _ = self._http_get(HEALTH_ENDPOINT, timeout=timeout)
                result["ok"] = (status == 200)
            except Exception:
                result["ok"] = False
            finally:
                finished.set()

        worker = threading.Thread(target=_probe, daemon=True,
                                  name="jarvis-health-probe")
        worker.start()
        if not finished.wait(timeout + 1.0):
            log("health_probe_deadline", timeout=timeout)
            return False
        return bool(result["ok"])

    def _runtime_health_cached(self, max_age: float = HEALTH_CACHE_MAX_AGE) -> bool:
        """The runtime's health, from a background probe.

        Probing the runtime on the hotkey path cost 15-110 ms in the warm
        case and 4.3 s in the cold case (the connection was accepted while
        the runtime was still booting, so the read timed out). The answer
        is almost always the same, so a background thread keeps it fresh
        and the hotkey path only reads the cache.

        The cache is trusted while it is fresh; a stale cache falls back to
        a SHORT probe, so a runtime that died is still detected without
        the hotkey path waiting on a dead socket.
        """
        with self._health_lock:
            fresh = (time.monotonic() - self._runtime_ready_at) <= max_age
            cached = self._runtime_ready
        if fresh:
            return cached
        previous = getattr(self, "_health_timeout", 2.0)
        self._health_timeout = 1.0
        try:
            healthy = self._runtime_healthy()
        finally:
            self._health_timeout = previous
        self._record_runtime_health(healthy)
        return healthy

    def _record_runtime_health(self, healthy: bool) -> None:
        with self._health_lock:
            self._runtime_ready = healthy
            self._runtime_ready_at = time.monotonic()

    # -- runtime readiness -------------------------------------------------

    def _ensure_runtime_ready(self) -> bool:
        """Stages 1-3: running / launch / wait-for-ready.

        The health probe is skipped when the caller already performed one
        for this request. That probe costs a full HTTP timeout (2 s) when
        the runtime is not running, and it used to be paid twice.
        """
        if not self._health_checked:
            if self._runtime_healthy():
                log("runtime_already_running", port=self.port)
                self._timer_mark("runtime_check", healthy=True)
                return True
        else:
            self._timer_mark("runtime_check", healthy=False, skipped=True)

        if not self._launch_runtime():
            return False

        deadline = time.monotonic() + BOOT_TIMEOUT
        previous_timeout = getattr(self, "_health_timeout", 2.0)
        self._health_timeout = 1.0
        try:
            while time.monotonic() < deadline:
                if self._stop_requested:
                    return False
                if self._runtime_healthy():
                    waited = int((BOOT_TIMEOUT - (deadline - time.monotonic())) * 1000)
                    self._record_runtime_health(True)
                    log("runtime_became_ready", waited_ms=waited)
                    return True
                time.sleep(POLL_INTERVAL)
        finally:
            self._health_timeout = previous_timeout
        self._record_runtime_health(False)
        log("runtime_ready_timeout", timeout_seconds=BOOT_TIMEOUT)
        return False

    def _launch_runtime(self) -> bool:
        """Launch the project's real entry point exactly once."""
        if self._launching:
            log("runtime_launch_skipped", reason="launch already in progress")
            return True
        # A runtime this component already started must never be started a
        # second time: the warm-up thread and a hotkey press can both ask
        # for it, and two runtimes mean one of them loses the port race and
        # dies, leaving the activation waiting on a runtime that is not
        # serving.
        if self._runtime_proc is not None and self._runtime_proc.poll() is None:
            log("runtime_launch_skipped", reason="runtime already running",
                pid=self._runtime_proc.pid)
            return True
        self._launching = True
        try:
            if not LAUNCHER_SCRIPT.exists():
                log("runtime_launch_failed", reason="entry point missing",
                    script=str(LAUNCHER_SCRIPT))
                return False

            pythonw = Path(sys.executable).with_name("pythonw.exe")
            interpreter = str(pythonw) if pythonw.exists() else sys.executable

            log("runtime_launching", interpreter=interpreter,
                script=str(LAUNCHER_SCRIPT), mode="serve-only")
            proc = subprocess.Popen(
                # --serve-only: backend starts, but NO browser/dashboard opens.
                [interpreter, str(LAUNCHER_SCRIPT), "--serve-only"],
                cwd=str(_PROJECT_ROOT),
                creationflags=CREATE_NO_WINDOW,
                close_fds=True,
            )
            self._runtime_proc = proc
            log("runtime_launched", pid=proc.pid)
            return True
        except Exception as exc:
            log("runtime_launch_failed", error=repr(exc))
            return False
        finally:
            self._launching = False

    # -- window arrangement -------------------------------------------------

    def _own_pids(self) -> set:
        """PIDs this component must never rearrange."""
        pids = {os.getpid()}
        if self._sidebar_manager is not None:
            try:
                host_pid = self._sidebar_manager.host_pid()
                if host_pid:
                    pids.add(host_pid)
            except Exception:
                pass
        return pids

    def _sidebar_rect(self, geometry: Optional[dict] = None) -> tuple:
        """The sidebar's real on-screen rectangle, from the overlay host.

        ``geometry`` may carry the rectangle the host already reported for
        the placement it just performed, which saves one IPC round trip on
        the activation path.
        """
        try:
            geo = geometry
            if not geo or "x" not in geo:
                status, body = self._sidebar_manager.geometry()
                if status != 200 or not body:
                    raise ValueError("no geometry")
                geo = json.loads(body.decode("utf-8"))
            # The application is arranged against the sidebar's VISIBLE
            # left edge. Using the outer edge leaves the invisible DWM
            # resize border exposed as a strip of wallpaper between the
            # two windows.
            left = geo.get("visible_x")
            if left is None:
                left = geo["x"] + geo.get("inset", 0)
            # Left edge is the VISIBLE edge; right/bottom stay the
            # window's outer edges, so the rectangle still describes
            # the panel's real extent on screen.
            return (left, geo["y"],
                    geo["x"] + geo["width"], geo["y"] + geo["height"])
        except Exception:
            pass
        # Fall back to the right edge of the real work area. The value must
        # come from the OS, not a hardcoded screen size: a DPI-unaware
        # assumption puts the panel off the edge of the display.
        try:
            wa = _wm.work_area_for(_wm.get_foreground_window() or 0)
            return (wa[2] - SIDEBAR_WIDTH, wa[1], wa[2], wa[3])
        except Exception:
            return (0, 0, 0, 0)

    def _arrange_for_sidebar(self) -> None:
        """Capture the foreground window and make room for the sidebar.

        Called BEFORE the overlay is shown, so the overlay never captures
        itself as the target. The captured window's monitor also decides
        which screen the sidebar opens on, so panel and application always
        end up on the same display.
        """
        if self._window_session is not None:
            return
        if self._arranger is None:
            log("arrange_skipped", reason="window manager unavailable")
            return
        if self._sidebar_manager is None:
            log("arrange_skipped", reason="no overlay manager")
            return

        # Capture first with a placeholder rect: we need the target monitor
        # before we know where the sidebar will sit.
        t_cap = time.monotonic()
        try:
            session = self._arranger.capture(
                own_pids=self._own_pids(),
                jarvis_window_titles=("J.A.R.V.I.S.", "JARVIS Activation"),
                sidebar_rect=(0, 0, 0, 0),
            )
        except Exception as exc:
            log("arrange_capture_error", error=repr(exc))
            return
        capture_ms = int((time.monotonic() - t_cap) * 1000)

        if session is None:
            # The foreground window is JARVIS's own overlay (the overlay
            # host activates its window when it starts). Fall back to the
            # windows the USER had in the foreground, most recent first.
            for fallback in list(self._user_foreground_history):
                log("arrange_capture_using_fallback", fallback=fallback)
                try:
                    session = self._arranger.capture_window(
                        fallback,
                        own_pids=self._own_pids(),
                        jarvis_window_titles=("J.A.R.V.I.S.", "JARVIS Activation"),
                        sidebar_rect=(0, 0, 0, 0),
                    )
                except Exception as exc:
                    log("arrange_capture_fallback_error", error=repr(exc))
                    session = None
                if session is not None:
                    break

        target_area = session.work_area if session is not None else self._probe_foreground_work_area()
        placement = None
        t_place = time.monotonic()
        if target_area is not None:
            # The host answers /place with the geometry it actually used, so
            # the arrangement and the panel can never disagree.
            #
            # /place is only sent when the target monitor actually changed:
            # the round trip costs 20-100 ms (the host's SetWindowPos waits
            # for the WebView2 GUI thread) and re-placing the panel on the
            # same monitor every single time is pure latency.
            if tuple(target_area) == self._placed_work_area:
                placement = self._last_placement
            else:
                placement = self._sidebar_manager.place(target_area)
                self._placed_work_area = tuple(target_area)
                self._last_placement = placement
        place_ms = int((time.monotonic() - t_place) * 1000)

        t_geo = time.monotonic()
        sidebar_rect = self._sidebar_rect(placement)
        geometry_ms = int((time.monotonic() - t_geo) * 1000)

        if session is None:
            log("arrange_capture_none",
                reason="no suitable foreground window to rearrange")
            self._timer_mark("arrange", captured=False)
            return

        session.sidebar_rect = sidebar_rect
        self._window_session = session
        log("arrange_captured", hwnd=session.hwnd, pid=session.pid,
            title=session.title, sidebar=sidebar_rect, work=session.work_area)

        t_room = time.monotonic()
        try:
            ok = self._arranger.make_room(session)
            log("arrange_make_room", hwnd=session.hwnd, ok=ok,
                arranged=session.arranged, notes="; ".join(session.notes[-3:]))
        except Exception as exc:
            log("arrange_make_room_error", hwnd=session.hwnd, error=repr(exc))
        make_room_ms = int((time.monotonic() - t_room) * 1000)
        log("arrange_stage_timings", capture_ms=capture_ms, place_ms=place_ms,
            geometry_ms=geometry_ms, make_room_ms=make_room_ms)
        self._timer_mark("arrange", captured=True, hwnd=session.hwnd,
                         capture_ms=capture_ms, place_ms=place_ms,
                         geometry_ms=geometry_ms, make_room_ms=make_room_ms)

    def _probe_foreground_work_area(self):
        """Work area of the monitor holding the foreground window, if any."""
        if not WINDOW_MANAGER_AVAILABLE:
            return None
        try:
            hwnd = _wm.get_foreground_window()
            if not hwnd:
                return None
            if _wm.get_window_pid(hwnd) in self._own_pids():
                return None
            if "J.A.R.V.I.S." in _wm.get_window_title(hwnd):
                return None
            return _wm.monitor_work_area(hwnd)
        except Exception as exc:
            log("probe_work_area_error", error=repr(exc))
            return None

    def _restore_arrangement(self) -> None:
        """Restore the captured window's original geometry and clear it."""
        session = self._window_session
        self._window_session = None
        if session is None:
            return
        try:
            ok = self._arranger.restore(session)
            log("arrange_restored", hwnd=session.hwnd, restored=ok,
                arranged=session.arranged, notes="; ".join(session.notes[-4:]))
        except Exception as exc:
            log("arrange_restore_error", hwnd=session.hwnd, error=repr(exc))

    # -- sidebar visibility -------------------------------------------------

    def _notify_runtime_state(self, open_: bool) -> None:
        """Mirror the new visibility into the runtime's own flag.

        The runtime keeps a ``sidebar_open`` flag for the dashboard UI. It
        is a MIRROR of the native state, not the authority, so this call
        happens AFTER the native window has already been shown or hidden:
        the user is never waiting for a cross-process round trip to see the
        sidebar.

        The request itself has a hard deadline (see _http_post), so a
        runtime that does not answer can delay the activation by a couple
        of seconds at most - it can never block it for good.

        If a 401 (token mismatch) is received, the token is reloaded from
        disk and the request is retried once. This handles runtime restarts
        that invalidate the previous token.
        """
        endpoint = ACTIVATION_SHOW_ENDPOINT if open_ else ACTIVATION_HIDE_ENDPOINT
        for attempt in range(2):  # Original + one retry on 401
            try:
                status, body_bytes = self._http_post(endpoint, self._token or "",
                                                     timeout=HTTP_TIMEOUT)
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    log("activation_state_sync_token_mismatch_reloading", endpoint=endpoint)
                    try:
                        self._token = self._load_or_create_token()
                    except Exception as exc:
                        log("token_reload_failed", error=repr(exc))
                    continue  # Retry with new token
                log("activation_state_sync_http_error", endpoint=endpoint, status=exc.code,
                    hint=("token mismatch" if exc.code == 401 else ""))
                self._notify(f"JARVIS activation failed: HTTP {exc.code}. "
                             r"See logs\activation.log.")
                return
            except urllib.error.URLError as exc:
                log("activation_state_sync_unreachable", endpoint=endpoint,
                    reason=str(exc.reason))
                self._notify(f"JARVIS is not reachable on 127.0.0.1:{self.port}.")
                return
            except Exception as exc:
                log("activation_state_sync_error", endpoint=endpoint, error=repr(exc))
                return
            if status is None:
                log("activation_state_sync_unreachable", endpoint=endpoint)
                self._notify(f"JARVIS is not reachable on 127.0.0.1:{self.port}.")
                return
            if status == 401 and attempt == 0:
                log("activation_state_sync_token_mismatch_reloading", endpoint=endpoint)
                try:
                    self._token = self._load_or_create_token()
                except Exception as exc:
                    log("token_reload_failed", error=repr(exc))
                continue  # Retry with new token
            if status >= 400:
                log("activation_state_sync_http_error", endpoint=endpoint, status=status)
                self._notify(f"JARVIS activation failed: HTTP {status}. "
                             r"See logs\activation.log.")
                return
            try:
                body = json.loads(body_bytes.decode("utf-8"))
            except Exception:
                body = {}
            log("activation_state_sync_ok", endpoint=endpoint, status=status,
            sidebar_open=body.get("open"))

    def _show_sidebar(self) -> bool:
        """Make room, then show the overlay. Returns the resulting visibility."""
        if self._sidebar_manager is None:
            if not SIDEBAR_OVERLAY_AVAILABLE:
                log("sidebar_show_failed", reason="overlay stack unavailable")
                self._notify("JARVIS sidebar overlay is unavailable. "
                             "See logs\\activation.log.")
                return False
            self._sidebar_manager = SidebarOverlayManager(base_url=self.base_url)
            self._sidebar_manager.start()
            # The host is watched so a host that dies on its own is
            # restarted instead of leaving the sidebar permanently dead.
            self._sidebar_manager.start_supervisor()

        if not self._lifecycle_lock.acquire(timeout=LIFECYCLE_LOCK_TIMEOUT):
            log("sidebar_show_failed", reason="another sidebar transition is stuck")
            return False
        try:
            return self._show_sidebar_locked()
        finally:
            self._lifecycle_lock.release()

    def _ensure_overlay_ready(self) -> bool:
        """Make sure the overlay host is alive before the arrangement runs.

        The arrangement asks the host where the panel goes, and the show
        asks it to show the panel. If the host is still starting, those
        requests either block or time out. The host's command API comes up
        in well under a second now, so this wait is short.
        """
        manager = self._sidebar_manager
        if manager is None:
            return False
        probe = getattr(manager, "is_alive", None)
        if callable(probe):
            try:
                if probe():
                    return True
            except Exception:
                pass
        else:
            # A manager without the probe is assumed to be reachable.
            return True
        try:
            return bool(manager.start())
        except Exception as exc:
            log("overlay_start_error", error=repr(exc))
            return False

    def _wait_host_responsive(self, timeout: float = 45.0) -> bool:
        """Wait until the overlay host answers again.

        The host freezes while pywebview creates its WebView2 form: the GUI
        thread holds the interpreter lock, so the command API does not
        answer either. Every command issued during that window burns its
        full timeout, which is what made a recovery after a host crash
        take a minute instead of a few seconds.

        The wait happens ONCE, before the arrangement and the show, so the
        individual commands can stay short.
        """
        manager = self._sidebar_manager
        if manager is None:
            return False
        probe = getattr(manager, "is_alive", None)
        if not callable(probe):
            # A manager without the probe is assumed to be reachable.
            return True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if manager.is_alive():
                    return True
            except Exception:
                pass
            time.sleep(0.25)
        log("overlay_still_unresponsive", waited_ms=int(timeout * 1000))
        return False

    def _show_sidebar_locked(self) -> bool:
        """The body of _show_sidebar, run under the lifecycle lock."""
        if self._sidebar_manager is None:
            if not SIDEBAR_OVERLAY_AVAILABLE:
                log("sidebar_show_failed", reason="overlay stack unavailable")
                self._notify("JARVIS sidebar overlay is unavailable. "
                             "See logs\\activation.log.")
                return False
            self._sidebar_manager = SidebarOverlayManager(base_url=self.base_url)

        # The overlay host must be reachable BEFORE the arrangement: the
        # arrangement asks the host where the panel goes, and a request to
        # a host that is still starting blocks or times out.
        if not self._ensure_overlay_ready():
            log("sidebar_show_failed", reason="overlay host is not reachable")
            self._notify("JARVIS sidebar overlay is unavailable. "
                         "See logs\\activation.log.")
            return False

        # The page must be loaded before the sidebar is shown, otherwise the
        # user gets an empty window. Waiting for the page also means the
        # host's GUI thread is alive: a host that is still creating its
        # WebView2 form cannot answer, and every request to it would burn
        # a full timeout.
        self._wait_host_responsive(timeout=45.0)
        try:
            self._sidebar_manager.wait_page_ready(timeout=30.0)
        except Exception:
            pass

        # Sidebar pipeline is now ready: host is responsive, page is loaded.
        # Signal readiness so queued hotkeys can be processed.
        if not self._sidebar_ready.is_set():
            self._sidebar_ready.set()
            log("sidebar_ready", detail="host responsive and page loaded")

        # Make room for the sidebar BEFORE showing it, so the captured
        # foreground window is the user's application and never the overlay.
        self._arrange_for_sidebar()

        # The overlay is shown FIRST: it is what the user is waiting for.
        # The runtime's mirrored flag is updated afterwards, off the
        # critical path.
        visible = self._sidebar_manager.show()
        self._sidebar_visible = visible
        self._timer_mark("ipc_show", open=visible)

        if visible:
            # The sidebar IS on screen at this point. The timestamp is taken
            # here, BEFORE the focus hand-back, because restoring the
            # foreground window is not part of "the user can see the
            # sidebar" and it costs 47-186 ms on its own.
            self._timer_mark("native_visible", open=True)

            # Showing the overlay activates the overlay's own window, which
            # takes the foreground away from the user's application. Hand the
            # focus back so the application stays in the foreground and the
            # next activation still finds it.
            if self._window_session is not None:
                try:
                    if _wm.get_foreground_window() != self._window_session.hwnd:
                        _wm.set_foreground_window(self._window_session.hwnd)
                except Exception:
                    pass

            # The runtime's mirrored flag is updated last: it is bookkeeping
            # for the dashboard, not part of showing the sidebar.
            self._notify_runtime_state(True)

        if not visible:
            log("sidebar_show_failed", reason="overlay manager returned False")
            # Nothing is on screen, so do not leave the user's window shrunk.
            self._restore_arrangement()

        log("sidebar_show_complete", open=visible,
            request_id=self._request_id(),
            total_ms=self._timer_total_ms())
        return visible

    def _start_arrangement_monitor(self) -> None:
        """Start a high-frequency polling monitor that aggressively prevents
        re-maximization by clearing WS_MAXIMIZE style and forcing normal state."""
        if self._arrangement_monitor_thread is not None:
            return
        if not WINDOW_MANAGER_AVAILABLE:
            return
        self._arrangement_monitor_stop = threading.Event()
        self._arrangement_monitor_thread = threading.Thread(
            target=self._arrangement_monitor_loop,
            name="jarvis-arrange-monitor",
            daemon=True,
        )
        self._arrangement_monitor_thread.start()
        log("arrange_monitor_started")

    def _stop_arrangement_monitor(self) -> None:
        """Stop the arrangement monitor thread."""
        if self._arrangement_monitor_thread is None:
            return
        self._arrangement_monitor_stop.set()
        self._arrangement_monitor_thread.join(timeout=2.0)
        self._arrangement_monitor_thread = None
        self._arrangement_monitor_stop = None
        self._arrangement_monitor_hook = None
        log("arrange_monitor_stopped")

    def _hide_sidebar(self) -> bool:
        """THE authoritative close/hide operation.

        Used by the sidebar's x control, by Ctrl+Shift+Space when the sidebar is
        visible, and by any supported close command. Idempotent: calling it
        again when nothing is open is a no-op that never re-resizes the
        underlying application or corrupts saved geometry.

        Controlled sequence:
          1. Hide the native overlay.
          2. Restore the captured application's placement and maximized state.
          3. Clear the active sidebar/arrangement session.
          4. Update the runtime's mirrored flag (off the critical path).
          5. Leave the activation listener running.

        The native window is hidden BEFORE the application is restored, so
        the user never sees the shrunken application jump back while the
        sidebar is still on top of it.

        Returns True if a session was active and has been closed, False if
        there was no session to close.
        """
        if not self._lifecycle_lock.acquire(timeout=LIFECYCLE_LOCK_TIMEOUT):
            log("sidebar_hide_failed", reason="another sidebar transition is stuck")
            return False
        try:
            return self._hide_sidebar_locked()
        finally:
            self._lifecycle_lock.release()

    def _hide_sidebar_locked(self) -> bool:
        """The body of _hide_sidebar, run under the lifecycle lock."""
        if self._sidebar_manager is None:
            log("sidebar_hide_skipped", reason="no sidebar manager")
            return False

        # The mirrored flag can be out of sync with the overlay: the
        # component may have been restarted, or the flag may never have
        # been set. The OVERLAY's own state is the ground truth, so it is
        # asked directly before deciding that there is nothing to close.
        # Trusting the flag alone made the x button a no-op while the
        # sidebar was still on screen.
        try:
            overlay_visible = bool(self._sidebar_manager.is_visible())
        except Exception:
            overlay_visible = bool(self._sidebar_visible)

        had_session = (self._sidebar_visible
                       or self._window_session is not None
                       or overlay_visible)
        if not had_session:
            log("sidebar_hide_noop", reason="no open session")
            self._sidebar_visible = False
            return True

        # --- 1. hide the native overlay --------------------------------------
        still_visible = self._sidebar_manager.hide()
        if still_visible:
            log("sidebar_hide_overlay_failed",
                reason="overlay still reports visible after hide")
        else:
            log("sidebar_hide_overlay_ok")

        # --- 2/3. restore the captured window, then clear the session -------
        self._restore_arrangement()
        self._sidebar_visible = still_visible

        # --- 4. mirror the state to the runtime (never on the critical path)
        self._notify_runtime_state(False)

        log("sidebar_hide_complete", hidden=not still_visible,
            activation_alive=self._running,
            backend_left_running=True,
            request_id=self._request_id())
        self._timer_mark("restore", hidden=not still_visible)
        return not still_visible

    def _toggle_sidebar(self) -> bool:
        """Toggle visibility, keeping window arrangement consistent.

        Both directions go through _show_sidebar / _hide_sidebar, which are
        the only methods that arrange the foreground window and restore it.
        Calling the manager's toggle() directly used to bypass both, so the
        window stayed shrunk after the sidebar was hidden.

        The direction is decided from the OVERLAY's real window state (the
        ground truth), not the runtime's flag, which can lag.
        """
        if not self._lifecycle_lock.acquire(timeout=LIFECYCLE_LOCK_TIMEOUT):
            log("sidebar_toggle_failed", reason="another sidebar transition is stuck")
            return False
        try:
            return self._toggle_sidebar_locked()
        finally:
            self._lifecycle_lock.release()

    def _toggle_sidebar_locked(self) -> bool:
        """The body of _toggle_sidebar, run under the lifecycle lock."""
        if self._sidebar_manager is None:
            log("sidebar_toggle_skipped", reason="no sidebar manager")
            return False

        try:
            currently_visible = self._sidebar_manager.is_visible()
        except Exception:
            currently_visible = self._sidebar_visible

        if currently_visible:
            log("toggle_direction", action="hide", source="overlay")
            result = self._hide_sidebar()
            log("activation_toggle_ok", action="hide", open=not result,
                request_id=self._request_id())
            return result

        log("toggle_direction", action="show", source="overlay")
        result = self._show_sidebar()
        log("activation_toggle_ok", action="show", open=bool(result),
            request_id=self._request_id())
        return result







    def _arrangement_monitor_loop(self) -> None:
        """High-frequency polling loop (5ms interval) that aggressively
        prevents re-maximization by clearing WS_MAXIMIZE style and forcing
        normal state. Runs at ~200Hz with proper handle validation and
        consecutive failure detection."""
        assert self._arrangement_monitor_stop is not None
        assert self._window_session is not None
        import ctypes
        import ctypes.wintypes as wt
        GWL_STYLE = -16
        WS_MAXIMIZE = 0x01000000
        SW_SHOWNORMAL = 1
        _IsWindow = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND)(
            ("IsWindow", ctypes.windll.user32))
        _GetWindowLongW = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.wintypes.HWND, ctypes.c_int)(
            ("GetWindowLongW", ctypes.windll.user32))
        _SetWindowLongW = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.wintypes.HWND, ctypes.c_int, ctypes.c_long)(
            ("SetWindowLongW", ctypes.windll.user32))
        _ShowWindow = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.c_int)(
            ("ShowWindow", ctypes.windll.user32))
        hwnd = self._window_session.hwnd
        log("arrange_monitor_started_polling", interval_ms=5)
        consecutive_failures = 0
        while not self._arrangement_monitor_stop.is_set():
            try:
                if self._window_session is not None and self._sidebar_visible:
                    # Check if window handle is still valid
                    if not _IsWindow(ctypes.wintypes.HWND(hwnd)):
                        log("arrange_monitor_window_gone", hwnd=hwnd)
                        break
                    # Aggressively clear WS_MAXIMIZE style bit
                    try:
                        style = ctypes.windll.user32.GetWindowLongW(
                            ctypes.wintypes.HWND(hwnd), GWL_STYLE)
                        if style & 0x01000000:
                            ctypes.windll.user32.SetWindowLongW(
                                ctypes.wintypes.HWND(hwnd), GWL_STYLE,
                                style & ~0x01000000)
                    except Exception:
                        pass
                    # Force normal state
                    try:
                        ctypes.windll.user32.ShowWindow(
                            ctypes.wintypes.HWND(hwnd), SW_SHOWNORMAL)
                    except Exception:
                        pass
                    # Re-apply arrangement
                    self._arranger.make_room(self._window_session)
                    consecutive_failures = 0
            except Exception as exc:
                consecutive_failures += 1
                if consecutive_failures > 10:
                    log("arrange_monitor_too_many_failures", error=repr(exc))
                    break
                log("arrange_monitor_error", error=repr(exc))
            self._arrangement_monitor_stop.wait(0.005)  # 5ms = 200Hz
        log("arrange_monitor_stopped")



    # -- user notification ---------------------------------------------------

    def _notify(self, message: str) -> None:
        """Non-fatal user notice. Logged always; boxed only when enabled.

        The message box is shown on its OWN thread. A modal box blocks
        until somebody dismisses it, and the activation thread holds the
        activation lock while it waits: one message box (for example
        "JARVIS is not reachable" after the runtime was killed) was enough
        to freeze the sidebar completely, because every later press was
        queued behind the undismissed box.
        """
        log("user_notice", message=message)
        if not self.log_notices:
            return

        def _show() -> None:
            try:
                import win32api
                import win32con
                win32api.MessageBox(0, message, "JARVIS Activation",
                                     win32con.MB_ICONINFORMATION)
            except Exception:
                pass

        threading.Thread(target=_show, daemon=True,
                         name="jarvis-user-notice").start()

    # -- loopback command API ------------------------------------------------

    def _start_command_api(self) -> None:
        """Serve show/hide/toggle/state on 127.0.0.1 for the runtime.

        The sidebar page cannot reach the activation component directly.
        The runtime forwards the sidebar's own controls here, authenticating
        with the activation token it already owns. This keeps the token out
        of the frontend while giving the page a real close path.
        """
        try:
            self._api_port = _free_loopback_port()
            component = self

            class ApiHandler(BaseHTTPRequestHandler):
                def log_message(self, fmt, *args):
                    return

                def _reply(self, status: int, payload: dict) -> None:
                    data = json.dumps(payload).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)

                def _authorized(self) -> bool:
                    token = self.headers.get("X-JARVIS-Activation-Token", "")
                    return bool(token) and token == component._token

                def _route(self) -> None:
                    path = self.path.split("?")[0]
                    if not self._authorized():
                        self._reply(401, {"ok": False, "error": "invalid activation token"})
                        return
                    # The x button arrives here. It is timed and serialised
                    # against an activation that is still in flight, so a
                    # close that races a show can never leave the sidebar
                    # and the captured application window inconsistent.
                    timer = ActivationTimer(uuid.uuid4().hex[:12], kind="close")
                    timer.mark("hotkey_received")
                    component._begin_request(timer)
                    try:
                        if self.command == "POST" and path == "/show":
                            component._show_sidebar()
                            self._reply(200, {"ok": True, "open": component.is_sidebar_visible()})
                        elif self.command == "POST" and path == "/hide":
                            component._hide_sidebar()
                            self._reply(200, {"ok": True, "open": component.is_sidebar_visible()})
                        elif self.command == "POST" and path == "/toggle":
                            component._toggle_sidebar()
                            self._reply(200, {"ok": True, "open": component.is_sidebar_visible()})
                        elif self.command == "GET" and path == "/state":
                            self._reply(200, {"ok": True, "open": component.is_sidebar_visible()})
                        else:
                            self._reply(404, {"ok": False, "error": "not found"})
                    finally:
                        component._end_request()
                        log("activation_complete", request_id=timer.request_id,
                            total_ms=timer.total_ms, stages=timer.summary())

                do_GET = _route
                do_POST = _route

            self._api_server = ThreadingHTTPServer(("127.0.0.1", self._api_port), ApiHandler)
            self._api_server.daemon_threads = True
            self._api_thread = threading.Thread(
                target=self._api_server.serve_forever,
                daemon=True, name="jarvis-activation-api")
            self._api_thread.start()

            ACTIVATION_API_FILE.parent.mkdir(parents=True, exist_ok=True)
            ACTIVATION_API_FILE.write_text(
                json.dumps({"port": self._api_port}), encoding="utf-8")
            log("command_api_started", port=self._api_port)
        except Exception as exc:
            self._api_server = None
            self._api_thread = None
            log("command_api_start_failed", error=repr(exc))

    def _stop_command_api(self) -> None:
        if self._api_server is not None:
            try:
                self._api_server.shutdown()
                self._api_server.server_close()
            except Exception:
                pass
            self._api_server = None
            self._api_thread = None
            log("command_api_stopped")
        try:
            ACTIVATION_API_FILE.unlink()
        except Exception:
            pass

    def _forward_to_activation(self, action: str) -> Optional[dict]:
        """Call the running activation component's command API."""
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
                headers={"X-JARVIS-Activation-Token": self._token or ""},
                data=b"{}",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.load(r)
        except Exception:
            return None

    # -- lifecycle -----------------------------------------------------------

    def start(self) -> bool:
        """Acquire the lock, create the window, register the hotkey.

        PASSIVE: the overlay host is initialised hidden and nothing is
        shown or rearranged. Only a genuine Ctrl+Shift+Space changes visibility.
        """
        log("component_starting", port=self.port)
        if not self._acquire_mutex():
            log("component_start_aborted", reason="single-instance lock held")
            return False

        try:
            self._token = self._load_or_create_token()
        except Exception as exc:
            log("token_unavailable", error=repr(exc))
            self._notify(
                "JARVIS activation token is missing. Start the JARVIS runtime once, "
                r"then restart this component (see logs\activation.log)."
            )
            self._release_mutex()
            return False

        try:
            self._hwnd = self._create_message_window()
        except Exception as exc:
            log("window_creation_failed", error=repr(exc))
            self._release_mutex()
            return False

        self._thread_id = kernel32.GetCurrentThreadId()
        self._create_stop_event()

        if not self.register_hotkey():
            self._destroy_window()
            self._close_stop_event()
            self._release_mutex()
            self._notify(
                "Could not register Ctrl+Shift+Space -- another application owns it. "
                r"See logs\activation.log for the conflicting application."
            )
            return False

        self._running = True
        log("component_started", hwnd=int(self._hwnd), port=self.port,
            thread_id=self._thread_id, hotkey_id=self._hotkey_id)

        # Track the user's foreground window BEFORE the overlay host starts.
        # The overlay creates a top-level window of its own and Windows
        # activates it, so by the time Ctrl+Shift+Space arrives the foreground
        # window is JARVIS's own. Remembering the user's window first is
        # what lets the arrangement still find the right application.
        self._install_foreground_tracker()
        try:
            seed = _wm.get_foreground_window()
            if seed and not self._is_jarvis_window(seed):
                self._remember_user_foreground(seed)
                log("foreground_seeded", hwnd=seed)
        except Exception:
            pass

        # Initialise the native overlay host, HIDDEN. This never shows the
        # sidebar and never touches any other window's geometry.
        try:
            self._sidebar_manager = SidebarOverlayManager(base_url=self.base_url)
            if not self._sidebar_manager.start():
                log("sidebar_manager_start_failed", reason="overlay host failed to start")
                self._sidebar_manager = None
            else:
                log("sidebar_manager_started", base_url=self.base_url)
                # The host is watched so a host that dies on its own is
                # restarted instead of leaving the sidebar permanently dead.
                self._sidebar_manager.start_supervisor()
        except Exception as exc:
            log("sidebar_manager_start_failed", error=repr(exc))
            self._sidebar_manager = None
            # Non-fatal: hotkey still works, just no sidebar overlay

        # Loopback command API so the runtime can reach the authoritative
        # show/hide operations (used by the sidebar's own x control).
        self._start_command_api()

        # Warm the runtime in the BACKGROUND so the first Ctrl+Shift+Space does
        # not have to wait for it.
        #
        # Measured: launching the runtime on demand cost 8.3 s before the
        # sidebar could even be requested. The runtime is a service, not a
        # UI: the sidebar page needs it for /api/state and /api/action (the
        # x button's hide request goes through it), so a resident listener
        # without a resident runtime cannot open a working sidebar at all.
        #
        # The warm-up runs in its own thread, so registering the hotkey is
        # never delayed by it, and it never touches any window geometry.
        threading.Thread(target=self._warm_runtime, daemon=True,
                         name="jarvis-runtime-warm").start()

        return True

    def _warm_runtime(self) -> None:
        """Start the runtime in the background and keep its health fresh.

        Two jobs:
          * make sure the runtime exists, so the first Ctrl+Shift+Space does not
            have to launch it (that measured 8.3 s);
          * keep the cached health answer up to date, so the hotkey path
            never has to wait for a loopback probe before it can show the
            sidebar (that measured 15-110 ms per press).
        """
        t0 = time.monotonic()
        try:
            if self._runtime_healthy():
                self._record_runtime_health(True)
                log("runtime_warm_already_running")
            else:
                if not self._launch_runtime():
                    log("runtime_warm_launch_failed")
                    return
                deadline = time.monotonic() + BOOT_TIMEOUT
                while time.monotonic() < deadline:
                    if self._stop_requested:
                        return
                    if self._runtime_healthy():
                        self._record_runtime_health(True)
                        waited_ms = int((time.monotonic() - t0) * 1000)
                        # The same event name is used wherever the runtime
                        # becomes ready, so a log reader does not have to
                        # know whether the warm-up or an activation did it.
                        log("runtime_became_ready", waited_ms=waited_ms,
                            source="warm_up")
                        log("runtime_warm_ready", waited_ms=waited_ms)
                        break
                    time.sleep(POLL_INTERVAL)
                else:
                    log("runtime_warm_timeout", timeout_seconds=BOOT_TIMEOUT)
                    return
        except Exception as exc:
            log("runtime_warm_error", error=repr(exc))
            return

        # Keep the health answer fresh for the hotkey path.
        while not self._stop_requested:
            time.sleep(HEALTH_REFRESH_INTERVAL)
            try:
                self._record_runtime_health(self._runtime_healthy())
            except Exception:
                self._record_runtime_health(False)

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        log("component_stopping")

        # Restore the user's window before the overlay disappears, so a
        # shutdown never leaves an application shrunk.
        try:
            self._restore_arrangement()
        except Exception as exc:
            log("arrange_restore_error", error=repr(exc))

        if self._sidebar_manager:
            try:
                self._sidebar_manager.stop()
                log("sidebar_manager_stopped")
            except Exception as exc:
                log("sidebar_manager_stop_failed", error=repr(exc))
            finally:
                self._sidebar_manager = None

        self._stop_command_api()
        self._unregister_hotkey()
        self._destroy_window()
        self._close_stop_event()
        self._release_mutex()
        log("component_stopped")

    def is_running(self) -> bool:
        return self._running

    def is_sidebar_visible(self) -> bool:
        return self._sidebar_visible


# --------------------------------------------------------------------------
# Resident-state helpers (used by --stop and --check)
# --------------------------------------------------------------------------


def resident_state() -> dict:
    """Report whether a resident activation component is alive."""
    try:
        # Presence-only probe: SYNCHRONIZE is enough to know the object exists.
        handle = kernel32.OpenEventW(SYNCHRONIZE, False,
                                     "Global\\JARVIS_Activation_Stop")
        resident = bool(handle)
        if handle:
            kernel32.CloseHandle(handle)
        return {"resident": resident}
    except Exception as exc:
        return {"resident": False, "error": repr(exc)}


def request_existing_instance_stop() -> bool:
    """Signal a running instance to shut down via its named stop event."""
    try:
        handle = kernel32.OpenEventW(STOP_EVENT_ACCESS, False,
                                     "Global\\JARVIS_Activation_Stop")
        if not handle:
            log("stop_request_failed", reason="no running instance found",
                win_error=kernel32.GetLastError())
            return False
        try:
            if not kernel32.SetEvent(handle):
                log("stop_request_failed", win_error=kernel32.GetLastError())
                return False
            log("stop_request_sent")
            return True
        finally:
            kernel32.CloseHandle(handle)
    except Exception as exc:
        log("stop_request_error", error=repr(exc))
        return False


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def _self_test() -> int:
    """Register Ctrl+Shift+Space, post a synthetic WM_HOTKEY, verify delivery.

    Proves the message-delivery design. NOT a substitute for the physical
    keypress test, which must be performed on the target machine.
    """
    component = ActivationComponent(log_notices=False)
    if not component._acquire_mutex():
        print("SELF-TEST FAIL: another activation instance holds the mutex")
        return 1
    received: list[int] = []
    try:
        component._hwnd = component._create_message_window()
        component._thread_id = kernel32.GetCurrentThreadId()
        if not component.register_hotkey():
            print("SELF-TEST FAIL: RegisterHotKey returned FALSE")
            print(f"  -> see {LOG_FILE} for the Windows error code")
            return 1
        print(f"SELF-TEST: registered ctrl+space (hotkey_id={component._hotkey_id})")

        threading.Timer(0.4, lambda: user32.PostMessageW(
            component._hwnd, WM_HOTKEY, component._hotkey_id, 0)).start()

        msg = wintypes.MSG()
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline and not received:
            if user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                if (msg.message == WM_HOTKEY
                        and msg.hWnd == component._hwnd
                        and msg.wParam == component._hotkey_id):
                    received.append(int(msg.wParam))
                    continue
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            else:
                time.sleep(0.02)
    finally:
        component._unregister_hotkey()
        component._destroy_window()
        component._close_stop_event()
        component._release_mutex()

    if received:
        print(f"SELF-TEST PASS: message loop received WM_HOTKEY (wParam={received[0]})")
        print("NOTE: this proves native delivery, not a physical keypress.")
        return 0
    print("SELF-TEST FAIL: no WM_HOTKEY was delivered to the message loop")
    return 1


def main(argv: Optional[list[str]] = None) -> int:
    # Become DPI aware before ANY window exists. A DPI-unaware process gets
    # virtualised geometry (a 1920x1030 work area reads as 1536x824 at
    # 125%), so the sidebar would be positioned in the wrong coordinate
    # system and land off the edge of the screen.
    try:
        from jarvis_frontend.dpi import enable_dpi_awareness
        _dpi_mode = enable_dpi_awareness()
    except Exception:
        _dpi_mode = "unavailable"

    parser = argparse.ArgumentParser(description="JARVIS global activation component")
    parser.add_argument("--check", action="store_true",
                        help="report whether a resident component is alive and whether "
                             "the JARVIS runtime is healthy; exit 0 if resident")
    parser.add_argument("--status", action="store_true",
                        help="report registration and runtime state, then exit")
    parser.add_argument("--status-json", action="store_true",
                        help="report registration and runtime state as JSON, then exit")
    parser.add_argument("--self-test", action="store_true",
                        help="prove WM_HOTKEY delivery on the real message loop, then exit")
    parser.add_argument("--stop", action="store_true",
                        help="ask the running activation component to shut down cleanly")
    parser.add_argument("--port", type=int, default=None,
                        help="JARVIS runtime port (default: the project's server port, "
                             "or JARVIS_ACTIVATION_PORT)")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()

    port = args.port
    if port is None:
        env_port = os.environ.get("JARVIS_ACTIVATION_PORT")
        if env_port:
            try:
                port = int(env_port)
            except ValueError:
                log("invalid_port_env", value=env_port)

    if args.stop:
        ok = request_existing_instance_stop()
        print("JARVIS activation component stop requested." if ok
              else "No running JARVIS activation component was found.")
        return 0 if ok else 1

    component = ActivationComponent(port=port)

    # Configure window_manager logger to write to activation.log
    if WINDOW_MANAGER_AVAILABLE:
        import logging
        wm_logger = logging.getLogger("jarvis.windowmanager")
        wm_logger.setLevel(logging.INFO)
        # Remove any existing handlers to avoid duplicates
        for h in list(wm_logger.handlers):
            wm_logger.removeHandler(h)
        # Add a handler that writes to activation.log
        class _LogFileHandler(logging.Handler):
            def emit(self, record):
                try:
                    LOG_DIR.mkdir(parents=True, exist_ok=True)
                    msg = self.format(record)
                    with LOG_FILE.open("a", encoding="utf-8") as fh:
                        fh.write(msg + "\n")
                except Exception:
                    pass
        handler = _LogFileHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s [%(process)d] %(message)s"))
        wm_logger.addHandler(handler)
        wm_logger.propagate = False
        log("window_manager_logger_configured", log_file=str(LOG_FILE))

    log("dpi_awareness", mode=_dpi_mode)

    # Build structured status
    state = resident_state()
    healthy = component._runtime_healthy()
    hotkey_registered = state.get("resident", False)
    status = {
        "activation_component": {
            "running": hotkey_registered,
            "hotkey_registered": hotkey_registered,
            "shortcut": "Ctrl+Shift+Space",
            "owns_expected_mechanism": hotkey_registered,
            "healthy": hotkey_registered,
            "registration_error": None if hotkey_registered else "no resident instance found"
        },
        "jarvis_runtime": {
            "healthy": healthy,
            "port": component.port,
            "endpoint": f"http://127.0.0.1:{component.port}"
        },
        "overlay_available": SIDEBAR_OVERLAY_AVAILABLE,
        "window_manager_available": WINDOW_MANAGER_AVAILABLE,
        "log_file": str(LOG_FILE)
    }

    if args.check:
        log("check_requested", resident=state["resident"], runtime_healthy=healthy)
        if args.status_json:
            print(json.dumps(status))
        else:
            print(f"activation component : "
                  f"{'RUNNING (owns Ctrl+Shift+Space)' if state['resident'] else 'not running'}")
            print(f"jarvis runtime       : "
                  f"{'healthy on 127.0.0.1:%d' % component.port if healthy else 'not running'}")
            print(f"log file              : {LOG_FILE}")
        return 0 if state["resident"] else 1

    if args.status or args.status_json:
        log("status_requested", resident=state["resident"], runtime_healthy=healthy)
        if args.status_json:
            print(json.dumps(status))
        else:
            print(f"activation component : "
                  f"{'RUNNING (owns Ctrl+Shift+Space)' if state['resident'] else 'not running'}")
            print(f"jarvis runtime       : "
                  f"{'healthy on 127.0.0.1:%d' % component.port if healthy else 'not running'}")
            print(f"overlay available    : {SIDEBAR_OVERLAY_AVAILABLE}")
            print(f"window manager       : {WINDOW_MANAGER_AVAILABLE}")
            print(f"log file              : {LOG_FILE}")
        return 0

    if not component.start():
        return 1

    import signal

    def _handle_signal(signum, _frame):
        log("signal_received", signal=signum)
        component.request_stop()

    for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_signal)
            except (ValueError, OSError):
                pass

    try:
        component.run_forever()
    finally:
        component.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
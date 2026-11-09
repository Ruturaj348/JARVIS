"""JARVIS Sidebar Overlay — native frameless WebView2 overlay in its own process.

Why a separate process?
-----------------------
`webview.start()` (pywebview / WebView2) must be called from the **main
thread** of a process — it raises ``WebViewException`` otherwise. The
activation component needs its main thread for the Win32 global-hotkey
message pump. Both cannot share one thread, so the overlay GUI runs in a
dedicated host process and the activation component drives it over a
loopback-only HTTP command API.

Process model
-------------
    activation.py (main thread: RegisterHotKey + WM_HOTKEY pump)
        |
        |  loopback HTTP: /show  /hide  /state  /quit
        v
    sidebar_overlay.py --host  (main thread: pywebview / WebView2 GUI loop)
                              (daemon thread: command server)

The command API binds to 127.0.0.1 only and accepts no credentials,
secrets, filesystem paths or shell commands — only show / hide / toggle /
quit for the overlay window that already exists.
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
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_DATA_DIR = _PROJECT_ROOT / "data"
LOG_DIR = _PROJECT_ROOT / "logs"
# The activation component and diagnostics read this to find the running
# overlay host's command port. Same local-state pattern as the token file.
OVERLAY_PORT_FILE = _DATA_DIR / "overlay_port.json"
# The overlay's own WebView2 profile. A dedicated profile keeps the
# overlay's browser data away from every other pywebview application on
# the machine and makes a leftover WebView2 process identifiable, so a
# stale one can be cleaned up before a new host starts.
_WEBVIEW_STORAGE = _DATA_DIR / "webview2_profile"

# This module is also run as a standalone script (the overlay host process),
# in which case the package root is not on sys.path. Put it there so the
# shared helpers (jarvis_frontend.dpi) can be imported.
_SRC_ROOT = str(_PROJECT_ROOT / "src")
if _SRC_ROOT not in sys.path:
    sys.path.insert(0, _SRC_ROOT)


def _write_overlay_port(port: int) -> None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    OVERLAY_PORT_FILE.write_text(json.dumps({"port": int(port)}), encoding="utf-8")
    # Write a debug marker file to confirm the function was called
    debug_file = Path(os.environ.get("TEMP", ".")) / "overlay_port_debug.txt"
    debug_file.write_text(f"port={port} path={OVERLAY_PORT_FILE} pid={os.getpid()}\n", encoding="utf-8")


def _read_overlay_port() -> Optional[int]:
    try:
        if OVERLAY_PORT_FILE.exists():
            return int(json.loads(OVERLAY_PORT_FILE.read_text(encoding="utf-8")).get("port"))
    except Exception:
        pass
    return None


def _clear_overlay_port() -> None:
    try:
        if OVERLAY_PORT_FILE.exists():
            OVERLAY_PORT_FILE.unlink()
    except Exception:
        pass

# ---------------------------------------------------------------- overlay host

class MONITORINFO(ctypes.Structure):
    """Win32 MONITORINFO; rcWork excludes the Windows taskbar."""
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def kernel_last_error() -> int:
    try:
        return int(ctypes.GetLastError())
    except Exception:
        return -1


# Dedicated function pointers instead of assigning ``windll.user32.X.argtypes``.
# The windll object is process-global and shared with pywebview, so setting
# argtypes there clobbers (or is clobbered by) another library's declarations
# and raises TypeError for structures that library does not know about.
# A private WINFUNCTYPE pointer keeps our prototypes isolated and safe.

def _proc(dll_name: str, name: str, restype, argtypes):
    return ctypes.WINFUNCTYPE(restype, *argtypes)((name, getattr(ctypes.windll, dll_name)))


_GetForegroundWindow = _proc("user32", "GetForegroundWindow", wintypes.HWND, [])
_MonitorFromWindow = _proc("user32", "MonitorFromWindow", wintypes.HANDLE,
                           [wintypes.HWND, wintypes.DWORD])
_GetMonitorInfoW = _proc("user32", "GetMonitorInfoW", wintypes.BOOL,
                         [wintypes.HANDLE, ctypes.c_void_p])
_SystemParametersInfoW = _proc("user32", "SystemParametersInfoW", wintypes.BOOL,
                               [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT])
_SetWindowPos = _proc("user32", "SetWindowPos", wintypes.BOOL,
                      [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                       ctypes.c_int, ctypes.c_int, wintypes.UINT])
_GetWindowRect = _proc("user32", "GetWindowRect", wintypes.BOOL,
                       [wintypes.HWND, ctypes.c_void_p])
_IsWindowVisible = _proc("user32", "IsWindowVisible", wintypes.BOOL, [wintypes.HWND])
_GetWindowTextLengthW = _proc("user32", "GetWindowTextLengthW", ctypes.c_int, [wintypes.HWND])
_GetWindowTextW = _proc("user32", "GetWindowTextW", ctypes.c_int,
                         [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int])
_GetClassNameW = _proc("user32", "GetClassNameW", ctypes.c_int,
                        [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int])
_EnumWindows = _proc("user32", "EnumWindows", wintypes.BOOL,
                      [ctypes.c_void_p, wintypes.LPARAM])
_ShowWindow = _proc("user32", "ShowWindow", wintypes.BOOL,
                     [wintypes.HWND, ctypes.c_int])
_IsWindow = _proc("user32", "IsWindow", wintypes.BOOL, [wintypes.HWND])
_GetWindowLongW = _proc("user32", "GetWindowLongW", ctypes.c_long,
                         [wintypes.HWND, ctypes.c_int])
_SetWindowLongW = _proc("user32", "SetWindowLongW", ctypes.c_long,
                         [wintypes.HWND, ctypes.c_int, ctypes.c_long])
_DwmGetWindowAttribute = _proc("dwmapi", "DwmGetWindowAttribute", ctypes.c_long,
                               [wintypes.HWND, ctypes.c_uint, ctypes.c_void_p,
                                ctypes.c_uint])
SPI_GETWORKAREA = 0x0030
MONITOR_DEFAULTTONEAREST = 2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_HIDEWINDOW = 0x0080
SWP_NOSENDCHANGING = 0x0400
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
SW_HIDE = 0
SW_SHOWNA = 8
DWM_EXTENDED_FRAME_BOUNDS = 9


# ---------------------------------------------------------------- lifecycle
#
# The sidebar has ONE authoritative lifecycle state. It lives in the overlay
# host, because the host owns the native window. Every other component
# (activation component, runtime, page) asks the host instead of keeping
# its own guess.
#
#   HIDDEN  -> the native window is hidden; no sidebar on screen
#   SHOWING -> a show request is being applied
#   VISIBLE -> the native window is on screen
#   HIDING  -> a hide request is being applied
#
# Transitions are guarded so that a repeated command can never produce an
# inconsistent state: a hide arriving while HIDING is a no-op, a show
# arriving while SHOWING is a no-op, and both are answered with the
# resulting state.
STATE_HIDDEN = "HIDDEN"
STATE_SHOWING = "SHOWING"
STATE_VISIBLE = "VISIBLE"
STATE_HIDING = "HIDING"
OVERLAY_STATES = (STATE_HIDDEN, STATE_SHOWING, STATE_VISIBLE, STATE_HIDING)
# Minimized ("minus") sidebar: the page collapses its panel to the 240x56
# header bar (see .jvs--minimized in sidebar.css). The NATIVE window has to
# shrink with it, or the user is left with a full-height transparent window
# covering the desktop (and swallowing clicks). 12px of panel inset on every
# side -> 264x80.
COMPACT_WIDTH = 264
COMPACT_HEIGHT = 80
# How long the overlay host may stop answering before it is treated as hung
# and restarted. pywebview creates the WebView2 form on a separate thread,
# and a slow start-up can leave the host unresponsive for several seconds.
HOST_HANG_TIMEOUT = 25.0
# How long the host must stay healthy before the restart counter is reset.
HOST_HEALTHY_RESET = 30.0
# How many times the host may be restarted in a row before the supervisor
# gives up. The counter is reset once the host has been healthy for
# HOST_HEALTHY_RESET seconds, so a long-lived host that crashes hours
# later is still recovered.
HOST_RESTART_LIMIT = 5


def wt_hwnd(hwnd):
    """Normalise a handle coming from a ctypes callback to an opaque pointer."""
    return wintypes.HWND(int(hwnd)) if int(hwnd) else wintypes.HWND()


# A blank in-memory page used to create the native window WITHOUT navigating
# to the sidebar URL yet. Two reasons:
#   1. it loads instantly, so the window exists as early as possible;
#   2. it avoids the WebView2 navigation-error path, which re-shows the
#      window and defeats `hidden=True` at startup (the observed flash).
# The real sidebar page is loaded on the first /show command.
_BLANK_PAGE = (
    "<!DOCTYPE html><html><head><meta charset='utf-8'>"
    "<style>html,body{margin:0;height:100%;background:#0a1120}</style>"
    "</head><body></body></html>"
)


class SidebarOverlayHost:
    """Runs the native overlay GUI. `run()` must be called on the main thread."""

    def __init__(self, url: str, port: int, width: int = 380,
                 on_show: Optional[callable] = None,
                 on_hide: Optional[callable] = None) -> None:
        self.url = url
        self.port = port
        self.width = width
        self.on_show = on_show
        self.on_hide = on_hide
        self._window = None
        self._lock = threading.Lock()
        # Authoritative lifecycle state. See the OVERLAY_STATES block.
        self._state = STATE_HIDDEN
        self._state_changed_at = time.monotonic()
        self._generation = 0
        self._ready = False
        self._loaded = False
        self._page_ready = False
        self._page_open = False
        self._hwnd: Optional[int] = None
        self._form_ready = threading.Event()
        self._page_ready_event = threading.Event()
        self._load_lock = threading.Lock()
        self._work_area_override: Optional[tuple] = None
        # True while the page shows its collapsed header bar; the window is
        # resized to COMPACT_WIDTH x COMPACT_HEIGHT for as long as it is set.
        self._compact = False
        self._server: ThreadingHTTPServer | None = None
        self._last_timings: dict = {}
        self._last_state_signature = None
        self._started_at = time.monotonic()

    # ---- lifecycle state -------------------------------------------------

    def state(self) -> str:
        """The authoritative sidebar lifecycle state."""
        with self._lock:
            return self._state

    def is_visible(self) -> bool:
        """True only when the native window is on screen."""
        return self.state() == STATE_VISIBLE

    def _set_state(self, new_state: str) -> None:
        with self._lock:
            if self._state == new_state:
                return
            previous = self._state
            self._state = new_state
            self._state_changed_at = time.monotonic()
        log_note("state_change", **{"from": previous, "to": new_state,
                                    "generation": self._generation})

    def _next_generation(self) -> int:
        with self._lock:
            self._generation += 1
            return self._generation

    # ---- geometry (DPI-aware, work area = screen minus taskbar) ----------

    def _geometry(self) -> tuple[int, int, int, int]:
        """Rectangle the sidebar occupies: right edge of the TARGET work area.

        The work area comes from `_work_area_override` when the activation
        component has told us which monitor the user is working on. Using
        the primary work area unconditionally would put the sidebar on the
        wrong screen in multi-monitor setups, and then it would overlap
        nothing (and cover nothing) on the screen the user actually sees.
        """
        if self._work_area_override:
            left, top, right, bottom = self._work_area_override
        else:
            left, top, right, bottom = self._default_work_area()
        width = min(self.width, max(240, right - left))
        height = bottom - top
        if self._compact:
            # Collapsed sidebar: a small bar at the same right edge.
            width = min(COMPACT_WIDTH, width)
            height = min(COMPACT_HEIGHT, height)
        return right - width, top, width, height

    @staticmethod
    def _default_work_area() -> tuple[int, int, int, int]:
        """Work area of the monitor that currently holds the foreground window.

        Using the PRIMARY monitor unconditionally put the sidebar on the
        wrong screen in multi-monitor setups and, because pywebview scales
        resize()/move() by the form's DPI, left the window somewhere other
        than the computed rectangle.
        """
        try:
            hmon = _MonitorFromWindow(_GetForegroundWindow(), MONITOR_DEFAULTTONEAREST)
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if hmon and _GetMonitorInfoW(hmon, ctypes.byref(info)):
                w = info.rcWork
                return (w.left, w.top, w.right, w.bottom)
        except Exception as exc:
            log_note("monitor_work_area_failed", error=repr(exc))
        try:
            work = wintypes.RECT()
            if _SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0):
                return (work.left, work.top, work.right, work.bottom)
        except Exception:
            pass
        return 0, 0, 1920, 1080

    @staticmethod
    def _native_hwnd(require_visible: bool = True) -> Optional[int]:
        """The overlay's native HWND.

        pywebview exposes the platform handle directly as ``Window.native``,
        which works even while the window is still hidden. The Win32
        enumeration is only a fallback, and it must be able to see hidden
        windows while the overlay is starting up.
        """
        try:
            found = []

            def cb(hwnd, _l):
                if require_visible and not _IsWindowVisible(wt_hwnd(hwnd)):
                    return True
                n = _GetWindowTextLengthW(wt_hwnd(hwnd))
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    _GetWindowTextW(wt_hwnd(hwnd), buf, n + 1)
                    if buf.value.strip() == "J.A.R.V.I.S.":
                        found.append(int(hwnd))
                return True

            enum_cb = ctypes.WINFUNCTYPE(
                wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb)
            _EnumWindows(enum_cb, 0)
            return found[0] if found else None
        except Exception as exc:
            log_note("native_hwnd_failed", error=repr(exc))
            return None

    def _handle(self) -> Optional[int]:
        """The overlay's native HWND, hidden or not.

        pywebview exposes the platform handle as ``Window.native``. On the
        WinForms backend that is the Form object, whose ``Handle`` is the
        real HWND. The Win32 enumeration is only a fallback, and it must be
        able to see hidden windows while the overlay is starting up.
        """
        if self._hwnd:
            return self._hwnd
        try:
            native = getattr(self._window, "native", None)
            if native is not None:
                # A WinForms Form exposes its HWND as .Handle.
                handle = getattr(native, "Handle", None)
                if handle is not None:
                    self._hwnd = int(handle)
                    return self._hwnd
                if isinstance(native, int):
                    self._hwnd = int(native)
                    return self._hwnd
        except Exception:
            pass
        found = self._native_hwnd(require_visible=False)
        if found:
            self._hwnd = found
        return found

    # ---- native show / hide ---------------------------------------------
    #
    # pywebview's Window.show()/hide() marshal the call onto the WinForms
    # GUI thread and WAIT for it. When the GUI thread is busy (loading the
    # page, painting) that wait measured 530 ms for a hide, which is a
    # visible lag on the close button. Win32 ShowWindow/SetWindowPos act on
    # the window directly and never touch the GUI thread, so the sidebar
    # appears and disappears in well under a millisecond.

    def _patch_transparent_navigation_show(self) -> None:
        """Stop pywebview from showing and activating the overlay on navigation.

        pywebview's Edge backend contains this:

            def on_navigation_start(self, sender, args):
                if self.pywebview_window.transparent:
                    self.form.Show()
                    self.form.Activate()

        So EVERY navigation pops the overlay on screen AND steals the
        focus. That is the source of two separate, observed defects:

          * the overlay was visible at Windows start-up, because the host
            pre-loads the sidebar page and that navigation shows the form;
          * the arrangement sometimes captured JARVIS's own window instead
            of the user's application ("foreground window belongs to
            JARVIS, skipping"), because the navigation had just activated
            it.

        The overlay host owns the native window: it is shown with Win32
        (ShowWindow) only when it is asked to be, and it is shown WITHOUT
        activation (SW_SHOWNA) so opening it never steals focus. It is
        still activatable on purpose: the user's click focuses the window,
        which is what lets WebView2 receive the keyboard and type. The
        transparency hack pywebview needs is preserved (the form is shown
        once with opacity 0), it is just never activated and never left
        visible.
        """
        try:
            from webview.platforms import edgechromium
        except Exception as exc:
            log_note("navigation_patch_unavailable", error=repr(exc))
            return
        if getattr(edgechromium, "_jarvis_navigation_patched", False):
            return

        original = edgechromium.EdgeChrome.on_navigation_start

        def _jarvis_on_navigation_start(self, sender, args):
            if self.pywebview_window.transparent:
                try:
                    self.form.Opacity = 0
                    self.form.Show()
                    self.form.Hide()
                    self.form.Opacity = 1
                except Exception:
                    pass

        edgechromium.EdgeChrome.on_navigation_start = _jarvis_on_navigation_start
        edgechromium._jarvis_navigation_patched = True
        log_note("navigation_show_patched")

    def _visibility_guard_loop(self) -> None:
        """Enforce the invariant: state HIDDEN means the window is hidden.

        Anything that shows the overlay behind the host's back (a stray
        pywebview Show(), another component, a DWM quirk) is corrected
        immediately, so the sidebar can never be left on screen while the
        state machine says it is hidden.
        """
        while True:
            time.sleep(0.2)
            try:
                if self.state() != STATE_HIDDEN:
                    continue
                if not self._native_visible():
                    continue
                log_note("stray_visibility_corrected")
                self._native_hide()
            except Exception:
                continue

    def _native_show(self) -> bool:
        """Show the native window without involving the GUI thread."""
        hwnd = self._handle()
        if not hwnd:
            return False
        try:
            if not _IsWindow(wt_hwnd(hwnd)):
                self._hwnd = None
                return False
            return bool(_ShowWindow(wt_hwnd(hwnd), SW_SHOWNA))
        except Exception as exc:
            log_note("native_show_failed", error=repr(exc))
            return False

    def _native_hide(self) -> bool:
        """Hide the native window without involving the GUI thread."""
        hwnd = self._handle()
        if not hwnd:
            return False
        try:
            if not _IsWindow(wt_hwnd(hwnd)):
                self._hwnd = None
                return False
            return bool(_ShowWindow(wt_hwnd(hwnd), SW_HIDE))
        except Exception as exc:
            log_note("native_hide_failed", error=repr(exc))
            return False

    def _native_visible(self) -> bool:
        hwnd = self._handle()
        if not hwnd:
            return False
        try:
            return bool(_IsWindowVisible(wt_hwnd(hwnd)))
        except Exception:
            return False

    def _frame_inset(self) -> int:
        """The invisible DWM resize border on the sidebar's left edge.

        The window's OUTER rectangle is wider than what the user sees, so
        the visible content starts this many pixels further right.

        NOTE: this used to reference an undefined name (``wt.RECT``) and an
        undefined ``_DwmGetWindowAttribute``; the bare ``except Exception``
        swallowed the NameError and the function ALWAYS returned 0. The
        application was therefore arranged against the outer edge and a
        strip of wallpaper stayed visible between the app and the sidebar.
        """
        hwnd = self._handle()
        if not hwnd:
            return 0
        try:
            frame = wintypes.RECT()
            if _DwmGetWindowAttribute(wt_hwnd(hwnd), DWM_EXTENDED_FRAME_BOUNDS,
                                       ctypes.byref(frame),
                                       ctypes.sizeof(frame)) != 0:
                return 0
            r = wintypes.RECT()
            if not _GetWindowRect(wt_hwnd(hwnd), ctypes.byref(r)):
                return 0
            return max(0, frame.left - r.left)
        except Exception as exc:
            log_note("frame_inset_failed", error=repr(exc))
            return 0

    def _apply_activatable(self) -> bool:
        """Keep the overlay activatable by a user click.

        Opening the overlay still never steals focus (it is shown with
        ``SW_SHOWNA`` and positioned with ``SWP_NOACTIVATE``), but the
        window itself must NOT carry ``WS_EX_NOACTIVATE``: with that style
        the window can never become foreground, so WebView2 never receives
        OS keyboard focus and typing goes to whatever app was active
        before. Clearing it lets the user's click focus the overlay and
        type normally. Returns True when the window is activatable.
        """
        hwnd = self._handle()
        if not hwnd:
            return False
        try:
            style = _GetWindowLongW(wt_hwnd(hwnd), GWL_EXSTYLE)
            if style & WS_EX_NOACTIVATE:
                _SetWindowLongW(wt_hwnd(hwnd), GWL_EXSTYLE,
                                style & ~WS_EX_NOACTIVATE)
            return True
        except Exception as exc:
            log_note("activatable_failed", error=repr(exc))
            return False

    def _apply_placement(self, show: bool = True) -> None:
        """Place the native window in DEVICE pixels using Win32 directly.

        pywebview's ``Window.move()`` / ``Window.resize()`` scale their
        arguments by the form's DPI, so passing CSS pixels leaves the
        window short of the intended rectangle — that missing strip is the
        visible border/gap between the application and the sidebar.
        ``SetWindowPos`` on the native HWND takes physical screen
        coordinates, which is what the geometry math produces.

        With ``show=False`` the window is positioned but stays hidden, so
        the sidebar can never appear at a stale position for one frame.
        """
        if self._window is None:
            return
        try:
            x, y, width, height = self._geometry()
            hwnd = self._handle()
            if not hwnd:
                # The native form does not exist yet. There is nothing to
                # place, and calling pywebview's move()/resize() here would
                # marshal onto the GUI thread and BLOCK until WebView2 had
                # finished initialising: that measured 13.6 s and stalled
                # the entire activation. The next show places the window
                # once it exists.
                log_note("placement_skipped", reason="native window not created yet")
                return

            # The overlay stays activatable so a user click can focus it
            # and type; showing it never activates it (SW_SHOWNA below).
            applied = self._apply_activatable()
            if not applied:
                log_note("activatable_not_applied", hwnd=hwnd)

            # SetWindowPos is SYNCHRONOUS with the window's own thread:
            # it waits for the GUI thread to process the position
            # messages. On a busy WebView2 GUI thread that measured
            # 100 ms+ per call, on every single activation. When the
            # window is already where it belongs there is nothing to
            # do, so the call is skipped entirely.
            current = wintypes.RECT()
            if _GetWindowRect(wt_hwnd(hwnd), ctypes.byref(current)):
                if (current.left == x and current.top == y
                        and (current.right - current.left) == width
                        and (current.bottom - current.top) == height):
                    log_note("placement_unchanged",
                             rect=(current.left, current.top,
                                   current.right - current.left,
                                   current.bottom - current.top))
                    return

            flags = SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOSENDCHANGING
            if show:
                flags |= SWP_SHOWWINDOW
            if _SetWindowPos(wt_hwnd(hwnd), None, x, y, width, height, flags):
                # Report where the window actually ended up, so a
                # mis-placement is visible in the log instead of being
                # discovered later as a gap on the desktop.
                r = wintypes.RECT()
                if _GetWindowRect(wt_hwnd(hwnd), ctypes.byref(r)):
                    log_note("placed", requested=(x, y, width, height),
                             actual=(r.left, r.top, r.right, r.bottom),
                             shown=show)
                return
            log_note("setwindowpos_failed", error=kernel_last_error())
            # Fall back to pywebview's own scaling if Win32 was unavailable.
            try:
                self._window.resize(width, height)
                self._window.move(x, y)
            except Exception:
                pass
        except Exception as exc:
            log_note("placement_failed", error=repr(exc))

    # ---- page loading ----------------------------------------------------

    def _page_url(self) -> str:
        """The sidebar URL, carrying the host port so the page can report back.

        The page needs the host's command port to send its readiness and
        open-state reports. The port is a loopback port of this process; no
        secret is exposed.
        """
        separator = "&" if "?" in self.url else "?"
        return f"{self.url}{separator}hostport={int(self.port)}"

    def _load_page(self) -> bool:
        """Navigate the overlay to the sidebar page. Never raises."""
        if self._window is None:
            return False
        try:
            self._window.load_url(self._page_url())
            return True
        except Exception as exc:
            log_note("load_url_failed", error=repr(exc))
            return False

    def _ensure_page_ready(self, timeout: float = 5.0) -> bool:
        """Wait until the sidebar page is loaded and its bridge is alive.

        This waits on an explicit readiness EVENT (the page posts its state
        to ``/pagestate``), not on a fixed sleep. The page is normally
        already loaded: the host pre-loads it in the background as soon as
        the native form exists, so the first Ctrl+Space does not pay for a
        navigation.
        """
        if self._page_ready:
            return True
        with self._load_lock:
            if self._page_ready:
                return True
            if not self._loaded:
                self._loaded = True
                started = time.monotonic()
                if self._load_page():
                    log_note("page_load_started",
                             elapsed_ms=int((time.monotonic() - started) * 1000))
                else:
                    self._loaded = False
                    return False
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if self._page_ready_event.wait(0.02):
                    return self._page_ready
            return self._page_ready

    def _reopen_page_panel(self) -> None:
        """Make sure the page's own panel is open before the window shows.

        The page closes its panel when the user presses ×, but the native
        window is what actually hides. On the next show the page must be
        open again, otherwise the user gets a visible but EMPTY sidebar.

        The page reports its own panel state, so the JS round trip is only
        needed when the page actually said it is closed. Skipping it in the
        common case keeps the activation path free of a GUI-thread hop
        (the very first show after the page loaded measured 593 ms for
        that hop alone, because the GUI thread was busy painting).
        """
        if not self._page_ready:
            return
        if self._page_open:
            return
        try:
            self._window.evaluate_js(
                "(function(){try{"
                "if(window.JARVIS_SIDEBAR&&window.JARVIS_SIDEBAR.open)"
                "{window.JARVIS_SIDEBAR.open();return 'opened';}"
                "return 'no-sidebar';}catch(e){return 'error:'+e;}})()"
            )
            self._page_open = True
        except Exception as exc:
            log_note("reopen_panel_failed", error=repr(exc))

    def _preload_loop(self) -> None:
        """Keep the sidebar page loaded and ready in the background.

        The runtime may not be up yet when the host starts, so the first
        attempt can fail. The loop retries until the page reports ready.
        This is what makes a warm activation fast: the page is already
        parsed and its bridge is already alive when the hotkey arrives.
        """
        self._form_ready.wait(60.0)
        attempt = 0
        while True:
            attempt += 1
            if self._page_ready:
                return
            if not self._loaded:
                self._loaded = True
                if not self._load_page():
                    self._loaded = False
            if self._page_ready_event.wait(2.0):
                log_note("page_ready", attempts=attempt,
                         elapsed_ms=int((time.monotonic() - self._started_at) * 1000))
                return
            if attempt >= 60:
                log_note("page_preload_gave_up", attempts=attempt)
                return
            time.sleep(0.5)

    # ---- command handlers (daemon thread) ---------------------------------

    def _cmd_show(self) -> dict:
        """Show the sidebar. Idempotent and safe against concurrent requests."""
        request_id = self._next_generation()
        t0 = time.monotonic()
        timings: dict = {"request_id": request_id}

        current = self.state()
        if current == STATE_VISIBLE:
            timings["result"] = "already_visible"
            timings["total_ms"] = int((time.monotonic() - t0) * 1000)
            return {"ok": True, "open": True, "state": STATE_VISIBLE,
                    "request_id": request_id}
        if current == STATE_SHOWING:
            timings["result"] = "show_in_progress"
            timings["total_ms"] = int((time.monotonic() - t0) * 1000)
            return {"ok": True, "open": False, "state": STATE_SHOWING,
                    "request_id": request_id}

        self._set_state(STATE_SHOWING)
        try:
            t_page = time.monotonic()
            page_ready = self._ensure_page_ready()
            timings["page_ms"] = int((time.monotonic() - t_page) * 1000)
            timings["page_ready"] = page_ready

            t_place = time.monotonic()
            try:
                # Position first (while still hidden) so the sidebar can
                # never appear at a stale position for one frame. A show
                # always starts expanded, even if the previous session
                # ended minimized.
                self._compact = False
                self._apply_placement(show=False)
            except Exception as exc:
                log_note("apply_placement_on_show_failed", error=repr(exc))
            timings["placement_ms"] = int((time.monotonic() - t_place) * 1000)

            t_panel = time.monotonic()
            self._reopen_page_panel()
            timings["panel_ms"] = int((time.monotonic() - t_panel) * 1000)

            t_show = time.monotonic()
            shown = self._native_show()
            timings["show_ms"] = int((time.monotonic() - t_show) * 1000)
            timings["native_visible"] = self._native_visible()

            if not shown:
                # The native form may not exist yet (WebView2 is still
                # starting). Wait for it instead of falling back to
                # pywebview, whose show() marshals onto the GUI thread and
                # would block for the whole WebView2 start-up.
                if self._form_ready.wait(3.0) and self._handle():
                    shown = self._native_show()
                    timings["show_ms"] = int((time.monotonic() - t_show) * 1000)
                    timings["native_visible"] = self._native_visible()

            if not shown:
                log_note("show_failed", reason="native window is not available")
                self._set_state(STATE_HIDDEN)
                timings["total_ms"] = int((time.monotonic() - t0) * 1000)
                self._last_timings = timings
                return {"ok": False, "error": "native window is not available",
                        "open": False, "state": STATE_HIDDEN,
                        "request_id": request_id}

            self._set_state(STATE_VISIBLE)
            if self.on_show:
                try:
                    self.on_show()
                except Exception:
                    pass
            timings["total_ms"] = int((time.monotonic() - t0) * 1000)
            self._last_timings = timings
            log_note("show", **timings)
            return {"ok": True, "open": True, "state": STATE_VISIBLE,
                    "request_id": request_id, "timings": timings}
        except Exception as exc:
            log_note("show_failed", error=repr(exc), request_id=request_id)
            self._set_state(STATE_HIDDEN)
            timings["total_ms"] = int((time.monotonic() - t0) * 1000)
            self._last_timings = timings
            return {"ok": False, "error": repr(exc), "open": False,
                    "state": STATE_HIDDEN, "request_id": request_id}

    def _cmd_hide(self) -> dict:
        """Hide the sidebar. Idempotent and safe against concurrent requests."""
        request_id = self._next_generation()
        t0 = time.monotonic()
        timings: dict = {"request_id": request_id}

        current = self.state()
        if current in (STATE_HIDDEN,):
            timings["result"] = "already_hidden"
            timings["total_ms"] = int((time.monotonic() - t0) * 1000)
            return {"ok": True, "open": False, "state": STATE_HIDDEN,
                    "request_id": request_id}
        if current == STATE_HIDING:
            timings["result"] = "hide_in_progress"
            timings["total_ms"] = int((time.monotonic() - t0) * 1000)
            return {"ok": True, "open": False, "state": STATE_HIDING,
                    "request_id": request_id}

        self._set_state(STATE_HIDING)
        try:
            t_hide = time.monotonic()
            hidden = self._native_hide()
            self._compact = False
            timings["hide_ms"] = int((time.monotonic() - t_hide) * 1000)
            timings["native_visible"] = self._native_visible()
            if not hidden:
                try:
                    self._window.hide()
                except Exception as exc:
                    log_note("hide_failed", error=repr(exc))
            self._set_state(STATE_HIDDEN)
            if self.on_hide:
                try:
                    self.on_hide()
                except Exception:
                    pass
            timings["total_ms"] = int((time.monotonic() - t0) * 1000)
            self._last_timings = timings
            log_note("hide", **timings)
            return {"ok": True, "open": False, "state": STATE_HIDDEN,
                    "request_id": request_id, "timings": timings}
        except Exception as exc:
            log_note("hide_failed", error=repr(exc), request_id=request_id)
            self._set_state(STATE_HIDDEN)
            timings["total_ms"] = int((time.monotonic() - t0) * 1000)
            self._last_timings = timings
            return {"ok": False, "error": repr(exc), "open": False,
                    "state": STATE_HIDDEN, "request_id": request_id}

    def _cmd_state(self) -> dict:
        state = self.state()
        native_visible = self._native_visible()
        # Only log a state query when something actually changed. Logging
        # every query filled the log with thousands of identical lines per
        # minute (a poll every 5 ms writes ~17 000 lines/minute) and made
        # the log unusable for diagnosis.
        signature = (state, native_visible, self._page_ready, self._page_open)
        if signature != self._last_state_signature:
            self._last_state_signature = signature
            log_note("state_queried", state=state, ready=self._ready,
                     page_ready=self._page_ready, hwnd=self._hwnd,
                     native_visible=native_visible)
        return {"ok": True, "open": state == STATE_VISIBLE, "state": state,
                "ready": self._ready, "page_ready": self._page_ready,
                "page_open": self._page_open, "hwnd": self._hwnd,
                "native_visible": native_visible,
                "pid": os.getpid()}

    def _cmd_pagestate(self, body: bytes) -> dict:
        """The page reports its readiness and its own panel state.

        The page cannot be trusted to be open just because the native window
        is: the user pressed ×, the page closed its panel and the native
        hide request is still in flight. The host needs to know the panel
        state so it can reopen the panel on the next show.
        """
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except Exception as exc:
            return {"ok": False, "error": repr(exc)}
        if not isinstance(payload, dict):
            return {"ok": False, "error": "expected a JSON object"}
        ready = bool(payload.get("ready"))
        open_ = bool(payload.get("open"))
        if ready:
            self._page_ready = True
            self._page_ready_event.set()
        self._page_open = open_
        log_note("page_state", ready=ready, open=open_)
        return {"ok": True, "ready": self._page_ready, "open": self._page_open}

    def _cmd_compact(self, body: bytes) -> dict:
        """Shrink the native window to the minimized header bar, or restore it.

        The page's minus button collapses only the HTML panel; without this
        the native window kept its full height and stayed on screen as an
        invisible, click-blocking sheet. Body: {"compact": true|false}.
        """
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except Exception as exc:
            return {"ok": False, "error": repr(exc)}
        if not isinstance(payload, dict):
            return {"ok": False, "error": "expected a JSON object"}
        compact = bool(payload.get("compact", True))
        self._compact = compact
        if self.state() != STATE_VISIBLE:
            log_note("compact_deferred", compact=compact, state=self.state())
            return {"ok": True, "compact": compact, "visible": False}
        self._apply_placement(show=True)
        rect = self._current_rect()
        log_note("compact", compact=compact, rect=rect)
        return {"ok": True, "compact": compact, "visible": True, "rect": rect}

    def _current_rect(self) -> Optional[list]:
        """The window's current [x, y, width, height] in device pixels."""
        hwnd = self._handle()
        if not hwnd:
            return None
        rect = wintypes.RECT()
        if _GetWindowRect(wt_hwnd(hwnd), ctypes.byref(rect)):
            return [rect.left, rect.top,
                    rect.right - rect.left, rect.bottom - rect.top]
        return None


    def _cmd_geometry(self) -> dict:
        """The on-screen rectangle the sidebar occupies (or will occupy).

        Used by the activation component to arrange the foreground window,
        so it must report the same coordinates the window is actually placed
        at, not an estimate.

        ``x``/``width`` are the OUTER window rectangle. ``visible_x`` is
        where the sidebar's *visible* content actually starts: every
        frameless top-level window has an invisible DWM resize border, so
        the visible edge sits ``inset`` pixels inside the outer rectangle.
        The application must be arranged against the VISIBLE edge, or a
        few pixels of wallpaper stay visible between the two windows.
        """
        try:
            x, y, width, height = self._geometry()
            return {"ok": True, "x": x, "y": y,
                    "width": width, "height": height,
                    "inset": self._frame_inset(),
                    "visible_x": x + self._frame_inset()}
        except Exception as exc:
            return {"ok": False, "error": repr(exc)}

    def _cmd_place(self, body: bytes) -> dict:
        """Place the sidebar on the monitor the user is working on.

        Body: {"work_area": [left, top, right, bottom]}. The activation
        component sends the work area of the window it just captured, so the
        sidebar opens on the correct screen instead of the primary one.
        """
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
            raw = payload.get("work_area")
            if (not isinstance(raw, (list, tuple)) or len(raw) != 4
                    or not all(isinstance(v, (int, float)) for v in raw)):
                return {"ok": False, "error": "work_area must be [l,t,r,b]"}
        except Exception as exc:
            return {"ok": False, "error": repr(exc)}

        with self._lock:
            self._work_area_override = tuple(int(v) for v in raw)
            # Placement only: /place must never show the sidebar.
            self._apply_placement(show=False)
        geo = self._cmd_geometry()
        log_note("placed", work_area=self._work_area_override, geometry=geo)
        return geo

    def _cmd_quit(self) -> dict:
        def _destroy():
            try:
                if self._window:
                    self._window.destroy()
            except Exception:
                pass
        threading.Thread(target=_destroy, daemon=True).start()
        return {"ok": True, "quitting": True}

    def _cmd_ping(self) -> dict:
        return {"ok": True, "pid": os.getpid()}

    def _cmd_diag(self) -> dict:
        """Report the rendered page state. Diagnostics only.

        Enabled only when JARVIS_OVERLAY_DIAG=1: it evaluates JS in the
        overlay page, which is useful while diagnosing rendering problems and
        should not be available in normal operation.
        """
        if os.environ.get("JARVIS_OVERLAY_DIAG") != "1":
            return {"ok": False, "error": "diagnostics disabled"}
        try:
            script = (
                "(function(){"
                "var b=getComputedStyle(document.body);"
                "var h=getComputedStyle(document.documentElement);"
                "var p=document.querySelector('.jvs');"
                "var pr=p?p.getBoundingClientRect():null;"
                "var root=document.querySelector('.jvs-root');"
                "var rr=root?root.getBoundingClientRect():null;"
                "var pc=p?getComputedStyle(p):null;"
                "return JSON.stringify({"
                "ready:document.readyState,"
                "url:location.href,"
                "bodyBg:b.backgroundColor,"
                "htmlBg:h.backgroundColor,"
                "innerW:window.innerWidth,"
                "innerH:window.innerHeight,"
                "dpr:window.devicePixelRatio,"
                "root:rr?{l:rr.left,t:rr.top,r:rr.right,b:rr.bottom,w:rr.width,h:rr.height}:null,"
                "panel:pr?{l:pr.left,t:pr.top,r:pr.right,b:pr.bottom,w:pr.width,h:pr.height}:null,"
                "panelLeft:pc?pc.left:null,"
                "panelRight:pc?pc.right:null,"
                "panelWidth:pc?pc.width:null,"
                "widthVar:pc?pc.getPropertyValue('--jvs-width'):null,"
                "insetVar:pc?pc.getPropertyValue('--jvs-inset'):null,"
                "panelClass:p?p.className:null"
                "});})()"
            )
            raw = self._window.evaluate_js(script)
            return {"ok": True, "diag": raw}
        except Exception as exc:
            return {"ok": False, "error": repr(exc)}

    # ---- command server ---------------------------------------------------

    def _start_command_server(self) -> None:
        host = self

        class Handler(BaseHTTPRequestHandler):
            # HTTP/1.1 so the command API can be used over a keep-alive
            # connection. Opening a new TCP connection for every command
            # cost 30-60 ms of the activation path.
            protocol_version = "HTTP/1.1"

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

            def _route(self) -> None:
                try:
                    self._dispatch()
                except Exception as exc:
                    # A command handler must never drop the connection
                    # without an answer: the caller would see a generic
                    # transport error and could not tell a failure from a
                    # crash. Log the cause and answer with the error.
                    import traceback
                    log_note("command_handler_failed", path=self.path,
                             error=repr(exc),
                             traceback=traceback.format_exc().replace("\n", " | "))
                    try:
                        self._reply(500, {"ok": False, "error": repr(exc)})
                    except Exception:
                        pass

            def _dispatch(self) -> None:
                path = self.path.split("?")[0]
                # The request body MUST be consumed for every POST, even
                # when the route ignores it: with HTTP/1.1 keep-alive an
                # unread body would desynchronise the next request on the
                # same connection.
                body = b""
                if self.command == "POST":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                    except (TypeError, ValueError):
                        length = 0
                    if length:
                        body = self.rfile.read(length)
                if self.command == "POST" and path == "/show":
                    self._reply(200, host._cmd_show())
                elif self.command == "POST" and path == "/hide":
                    self._reply(200, host._cmd_hide())
                elif self.command == "POST" and path == "/place":
                    self._reply(200, host._cmd_place(body))
                elif self.command == "POST" and path == "/pagestate":
                    self._reply(200, host._cmd_pagestate(body))
                elif self.command == "POST" and path == "/compact":
                    self._reply(200, host._cmd_compact(body))
                elif self.command == "POST" and path == "/quit":
                    self._reply(200, host._cmd_quit())
                elif self.command == "GET" and path == "/state":
                    self._reply(200, host._cmd_state())
                elif self.command == "GET" and path == "/geometry":
                    self._reply(200, host._cmd_geometry())
                elif self.command == "GET" and path == "/ping":
                    self._reply(200, host._cmd_ping())
                elif self.command == "GET" and path == "/diag":
                    self._reply(200, host._cmd_diag())
                else:
                    self._reply(404, {"ok": False, "error": "not found"})

            do_GET = _route
            do_POST = _route
            # No do_OPTIONS: the command API deliberately does not allow
            # cross-origin browser access. The sidebar page reports its
            # state with a no-cors simple request, which needs no
            # preflight and no CORS headers.

        try:
            self._server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
            self._server.daemon_threads = True
            t = threading.Thread(target=self._server.serve_forever, daemon=True,
                                 name="jarvis-overlay-cmd")
            t.start()
            # Verify server is listening
            import socket
            time.sleep(0.1)
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            result = sock.connect_ex(("127.0.0.1", self.port))
            sock.close()
            log_note("command_server_started", port=self.port, listening=result==0)
        except Exception as exc:
            log_note("command_server_failed", error=repr(exc))
            raise

    # ---- GUI loop (MAIN THREAD) -------------------------------------------

    def _on_before_show(self) -> None:
        """Runs on the GUI thread just after the native form was created.

        pywebview sets ``before_show`` immediately after constructing the
        WinForms form and immediately BEFORE showing it, so this is the
        only place where the window's styles can be fixed before it ever
        becomes visible.

        Two things have to happen here:
          * no ``WS_EX_NOACTIVATE`` —             the window stays activatable so a user
            click can focus it and type. Opening still never steals focus
            because the window is shown with SW_SHOWNA.
          * ``AutoScaleMode = None`` — pywebview creates the form with
            ``AutoScaleMode.Dpi`` and sizes it as ``width * dpi_scale``.
            When the form is later shown, WinForms re-applies that scale to
            the form's bounds, which undid the physical-pixel placement:
            the panel asked for x=1540 and ended up at 1925 - entirely off a
            1920px screen. The overlay is positioned with SetWindowPos in
            physical pixels, so automatic scaling must be switched off.
        """
        t0 = time.monotonic()
        try:
            native = getattr(self._window, "native", None)
            if native is not None:
                self._hwnd = int(native.Handle.ToInt32())
                try:
                    # The WinForms enum must be assigned as the enum member:
                    # pythonnet refuses a bare int ("int can not be converted
                    # to Enum implicitly"), so ``AutoScaleMode = 0`` raised
                    # and the DPI auto-scaling was NEVER switched off.
                    # The member is called "None", which is a Python keyword,
                    # so it has to be fetched with getattr().
                    from System.Windows.Forms import AutoScaleMode
                    native.AutoScaleMode = getattr(AutoScaleMode, "None")
                    log_note("autoscale_disabled")
                except Exception as exc:
                    log_note("autoscale_disable_failed", error=repr(exc))
        except Exception as exc:
            log_note("before_show_failed", error=repr(exc))
        activatable = self._apply_activatable()
        log_note("activatable_applied", applied=activatable,
                 hwnd=self._hwnd,
                 elapsed_ms=int((time.monotonic() - t0) * 1000))
        self._form_ready.set()

    def run(self) -> None:
        """Entry point for the host process. Blocks until the window closes."""
        import webview

        t_start = time.monotonic()

        # Write a marker file immediately to confirm process start
        try:
            marker = Path(os.environ.get("TEMP", ".")) / "jarvis_host_run_started.marker"
            marker.write_text(f"{os.getpid()}\n", encoding="utf-8")
        except BaseException:
            pass

        x, y, width, height = self._geometry()
        # NOTE: html= (in-memory blank page), NOT url=. See _BLANK_PAGE.
        self._window = webview.create_window(
            title="J.A.R.V.I.S.",
            html=_BLANK_PAGE,
            width=width,
            height=height,
            x=x,
            y=y,
            frameless=True,
            transparent=True,
            on_top=True,
            resizable=False,
            hidden=True,
            shadow=False,
            easy_drag=False,
        )

        # Fix the window styles before the form is ever shown. See
        # _on_before_show for why this hook exists.
        try:
            self._window.events.before_show += self._on_before_show
        except Exception as exc:
            log_note("before_show_hook_failed", error=repr(exc))

        # Stop pywebview from showing/activating the overlay on every page
        # navigation. See _patch_transparent_navigation_show.
        self._patch_transparent_navigation_show()

        # The native window is created with ``hidden=True``. pywebview's
        # WinForms backend shows it with opacity 0 and hides it again
        # immediately, so it never becomes visible at startup.
        #
        # There is deliberately NO explicit hide() call here any more:
        # pywebview's Window.hide() is wrapped in a decorator that WAITS
        # up to 20 seconds for the window to be shown before it runs, and
        # it then raised "Main window failed to start" because the form
        # does not exist yet. That single call delayed every host start by
        # 20.0 s and was measured on every start.
        #
        # The event is logged BEFORE the command API opens, so a caller that
        # can reach /ping also sees the start-up state in the log.
        log_note("startup_hidden", hide_calls=0,
                 elapsed_ms=int((time.monotonic() - t_start) * 1000))

        # The command API comes up BEFORE the GUI loop so a caller can reach
        # the overlay immediately, instead of waiting for WebView2 to
        # initialise. It used to start last, which meant the host was
        # unreachable for the whole WebView2 start-up.
        self._start_command_server()
        log_note("host_command_api_up",
                 elapsed_ms=int((time.monotonic() - t_start) * 1000))

        self._ready = True

        # Pre-load the sidebar page in the background so the first
        # Ctrl+Space does not have to navigate (and does not have to wait
        # for a page load). The loop retries until the page reports ready,
        # because the JARVIS runtime may not be up yet.
        threading.Thread(target=self._preload_loop, daemon=True,
                         name="jarvis-overlay-preload").start()

        # Enforce "state HIDDEN => the window is really hidden".
        threading.Thread(target=self._visibility_guard_loop, daemon=True,
                         name="jarvis-overlay-visibility").start()

        # A dedicated WebView2 profile for the overlay. The default
        # profile is shared with every other pywebview application on the
        # machine, and a leftover WebView2 process from a previous host
        # keeps the folder locked: the next host then fails to create its
        # form, which pywebview swallows inside its GUI thread and which
        # used to kill the host silently.
        try:
            webview.start(debug=False, storage_path=str(_WEBVIEW_STORAGE))
        except Exception as exc:
            log_note("host_gui_failed", error=repr(exc))
            self._ready = False
            if self._server:
                self._server.shutdown()
                self._server.server_close()
            raise

        # webview.start() returns when the GUI thread ends. If the native
        # form was never created the GUI failed and pywebview swallowed the
        # reason, so the failure is reported here instead of the host
        # exiting silently.
        if not self._form_ready.is_set():
            log_note("host_gui_never_started",
                     detail="the WebView2 form was not created")
            self._ready = False
            if self._server:
                self._server.shutdown()
                self._server.server_close()
            raise RuntimeError("the WebView2 overlay window failed to start")

        self._ready = False
        if self._server:
            self._server.shutdown()
            self._server.server_close()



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
LOG_FILE = LOG_DIR / "overlay_host.log"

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
            # The path is resolved at write time so a redirected log
            # directory is honoured.
            with (LOG_DIR / "overlay_host.log").open("a", encoding="utf-8") as fh:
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
                                       name="jarvis-overlay-log-writer")
        _LOG_WRITER.start()


def flush_log(timeout: float = 2.0) -> bool:
    """Wait until the queued log lines have been written."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _LOG_QUEUE.unfinished_tasks == 0:
            return True
        time.sleep(0.02)
    return _LOG_QUEUE.unfinished_tasks == 0


def log_note(event: str, **fields) -> None:
    """Append one timestamped line to the overlay host log."""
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


def _run_host(url: str, port: int, width: int) -> int:
    """Run the host process. Must be invoked on the main thread."""
    # Become DPI aware before ANY window exists. This host is the process
    # that POSITIONS the sidebar, so a virtualised work area would place
    # the panel off the right edge of the screen (measured: real x=1925
    # on a 1920px display).
    try:
        from jarvis_frontend.dpi import enable_dpi_awareness
        dpi_mode = enable_dpi_awareness()
    except Exception:
        dpi_mode = "unavailable"
    log_note("dpi_awareness", mode=dpi_mode)

    host = SidebarOverlayHost(url=url, port=port, width=width)
    host.run()   # main thread: the ONLY webview.start() call
    return 0


# ---------------------------------------------------------------- manager


@dataclass(frozen=True)
class _ProbeResult:
    """Outcome of a command sent to the overlay host.

    ``reached`` is False when the host did not answer or the reply was not
    ``ok`` — in which case ``visible`` carries no information and callers
    must not treat the cached visibility as truthful.
    """
    reached: bool
    visible: bool


def _kill_process_tree(pid: int) -> int:
    """Kill a process together with its children.

    The overlay host's WebView2 children keep the browser profile locked
    when the host dies, and the next host then fails to create its form.
    ``taskkill /T`` takes the whole tree down in one call, which is both
    faster and more precise than enumerating every WebView2 process on
    the machine (that enumeration took seconds and could also touch
    unrelated applications).
    """
    if not pid:
        return 0
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                       capture_output=True, timeout=10)
        return 1
    except Exception as exc:
        log_note("process_tree_kill_failed", pid=pid, error=repr(exc))
        return 0


class SidebarOverlayManager:
    """Client for the overlay host process. Reuses one window for every press."""

    def __init__(self, base_url: str = "http://127.0.0.1:8765", sidebar_width: int = 380):
        self.base_url = base_url.rstrip("/")
        self.sidebar_width = sidebar_width
        self.sidebar_url = f"{self.base_url}/sidebar-host.html"
        self._port: Optional[int] = None
        self._proc: Optional[subprocess.Popen] = None
        self._visible = False
        self._running = False
        # One keep-alive connection to the host's command API.
        #
        # urllib opens a NEW TCP connection for every single command, and
        # the measured per-command overhead was 30-60 ms. The commands are
        # tiny and frequent (show / hide / state / geometry), so a
        # persistent connection removes that cost from the activation path.
        self._conn = None
        self._conn_lock = threading.Lock()
        self._supervisor_conn = None
        # Supervisor state: the host is watched so a host that dies is
        # restarted instead of leaving the sidebar permanently dead.
        self._supervisor = None
        self._supervisor_stop = threading.Event()
        self._supervisor_lock = threading.Lock()
        self._start_lock = threading.RLock()
        self._restarts = 0
        self._restart_times: list[float] = []

    # -- process lifecycle --------------------------------------------------

    @staticmethod
    def _free_port() -> int:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        return port

    def _request(self, path: str, method: str = "GET", body: bytes = b"",
                 timeout: float = 5.0) -> Optional[dict]:
        """Send one command to the host over a keep-alive connection."""
        if self._port is None:
            return None
        with self._conn_lock:
            for attempt in (0, 1):
                started = time.monotonic()
                try:
                    if self._conn is None:
                        import http.client
                        self._conn = http.client.HTTPConnection(
                            "127.0.0.1", self._port, timeout=timeout)
                        self._conn.connect()
                    else:
                        # The socket keeps the timeout of the FIRST request
                        # it was created for. A /ping with a 2 s timeout
                        # would then abort a later /show that legitimately
                        # takes longer, and the host's reply would fail
                        # with "connection aborted".
                        try:
                            if self._conn.sock is not None:
                                self._conn.sock.settimeout(timeout)
                        except Exception:
                            pass
                    headers = {"Content-Type": "application/json"} if body else {}
                    self._conn.request(method, path, body=body or None, headers=headers)
                    response = self._conn.getresponse()
                    data = response.read()
                    if response.status >= 400:
                        return None
                    return json.loads(data.decode("utf-8")) if data else {}
                except Exception:
                    # A dropped keep-alive connection is retried once on a
                    # fresh connection before the command is given up on.
                    elapsed = int((time.monotonic() - started) * 1000)
                    if elapsed > 2000:
                        log_note("slow_command", path=path, elapsed_ms=elapsed,
                                 attempt=attempt)
                    self._close_conn()
                    if attempt == 0:
                        continue
                    return None
        return None

    def _supervisor_ping(self) -> Optional[dict]:
        """Ping the host on a DEDICATED connection.

        The supervisor must never compete with the activation path for the
        shared keep-alive connection: when the host is unresponsive every
        ping holds the shared connection for the full timeout, and the
        activation's own commands then queue up behind it. A separate
        connection keeps the health check off the critical path entirely.
        """
        if self._port is None:
            return None
        conn = self._supervisor_conn
        try:
            if conn is None:
                import http.client
                conn = http.client.HTTPConnection("127.0.0.1", self._port,
                                                   timeout=1.5)
                conn.connect()
            conn.request("GET", "/ping")
            response = conn.getresponse()
            data = response.read()
            self._supervisor_conn = conn
            return json.loads(data.decode("utf-8")) if data else {}
        except Exception:
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass
            self._supervisor_conn = None
            return None

    def _close_conn(self) -> None:
        conn = self._conn
        self._conn = None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        sup = self._supervisor_conn
        self._supervisor_conn = None
        if sup is not None:
            try:
                sup.close()
            except Exception:
                pass

    def _cmd(self, path: str, timeout: float = 5.0) -> Optional[dict]:
        method = "POST" if path in ("/show", "/hide", "/quit") else "GET"
        # A cold /show has to wait for the sidebar page to finish loading
        # (the host waits up to 5 s for it), so it needs a much longer
        # deadline than the usual round trip.
        if path in ("/show", "/hide") and timeout < 20.0:
            timeout = 20.0
        return self._request(path, method=method,
                             body=b"{}" if method == "POST" else b"",
                             timeout=timeout)

    def geometry(self):
        """The overlay's on-screen rectangle: (status_code, body_bytes)."""
        if self._port is None:
            return None, b""
        with self._conn_lock:
            try:
                if self._conn is None:
                    import http.client
                    self._conn = http.client.HTTPConnection(
                        "127.0.0.1", self._port, timeout=2)
                    self._conn.connect()
                elif self._conn.sock is not None:
                    try:
                        self._conn.sock.settimeout(2)
                    except Exception:
                        pass
                self._conn.request("GET", "/geometry")
                response = self._conn.getresponse()
                return response.status, response.read()
            except Exception:
                self._close_conn()
                return None, b""

    def place(self, work_area: tuple) -> Optional[dict]:
        """Ask the host to place the sidebar on the given monitor work area."""
        if not self._running:
            return None
        body = json.dumps({"work_area": list(work_area)}).encode("utf-8")
        return self._request("/place", method="POST", body=body, timeout=2.0)

    def host_pid(self) -> Optional[int]:
        """PID of the overlay host process (used to exclude it from resizing)."""
        if self._proc is not None and self._proc.poll() is None:
            return self._proc.pid
        return None

    def start(self) -> bool:
        """Start (or reuse) the overlay host process and the command API.

        Reuses an existing host process: a second host would mean a second
        native sidebar window, which is exactly the "duplicated sidebar"
        defect this must never produce. The lock makes sure the supervisor
        and an activation cannot both spawn a host at the same time.
        """
        with self._start_lock:
            return self._start_locked()

    def _start_locked(self) -> bool:
        if self._running and self._cmd("/ping") is not None:
            return True

        t0 = time.monotonic()
        if self._proc is None or self._proc.poll() is not None:
            self._port = self._free_port()
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            interpreter = str(pythonw) if pythonw.exists() else sys.executable
            script = str(Path(__file__).resolve())
            # Take the previous host's whole process tree down. Its
            # WebView2 children keep the browser profile locked, and the
            # next host then fails to create its form.
            if self._proc is not None:
                _kill_process_tree(self._proc.pid)
            # The host's stderr is redirected to a file: a pythonw host that
            # dies leaves NO trace anywhere, and the activation component
            # then waits 30 s for a command API that will never answer.
            stderr_file = None
            try:
                LOG_DIR.mkdir(parents=True, exist_ok=True)
                stderr_file = open(LOG_DIR / "overlay_host_stderr.log", "a",
                                   encoding="utf-8", errors="replace")
                stderr_file.write(f"--- host start {time.time():.3f} "
                                  f"pid_pending port={self._port} ---\n")
                stderr_file.flush()
            except Exception:
                stderr_file = None
            try:
                self._proc = subprocess.Popen(
                    [interpreter, script, "--host", "--url", self.sidebar_url,
                     "--port", str(self._port), "--width", str(self.sidebar_width)],
                    cwd=str(_PROJECT_ROOT),
                    creationflags=0x08000000,  # CREATE_NO_WINDOW
                    stdout=stderr_file,
                    stderr=stderr_file,
                )
            except Exception:
                self._proc = None
                return False
            finally:
                if stderr_file is not None:
                    try:
                        stderr_file.close()
                    except Exception:
                        pass

        # Wait for the command API to answer (bounded). The host now starts
        # its command server BEFORE the WebView2 GUI, so this succeeds in
        # well under a second instead of after a 20 s start-up stall.
        #
        # A host that is alive but not answering is treated as hung and is
        # replaced: pywebview creates the WebView2 form on a separate
        # thread, and a stalled start-up leaves the whole process
        # unresponsive. Waiting 30 s for a dead host would be the single
        # biggest stall in the activation path.
        deadline = time.monotonic() + 20.0
        respawn_at = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if self._cmd("/ping", timeout=2.0) is not None:
                self._running = True
                _write_overlay_port(self._port)
                log_note("host_command_api_up",
                         port=self._port, pid=self._proc.pid,
                         elapsed_ms=int((time.monotonic() - t0) * 1000))
                return True
            if self._proc and self._proc.poll() is not None:
                log_note("host_process_died", poll=self._proc.poll(),
                         elapsed_ms=int((time.monotonic() - t0) * 1000))
                self._proc = None
                self._running = False
                return False
            if time.monotonic() > respawn_at and self._proc is not None:
                log_note("host_unresponsive_at_startup",
                         elapsed_ms=int((time.monotonic() - t0) * 1000))
                self._kill_host()
                # Spawn a fresh host and try again.
                return self.start()
            time.sleep(0.05)
        log_note("host_command_api_timeout",
                 elapsed_ms=int((time.monotonic() - t0) * 1000))
        return False

    def host_state(self) -> Optional[dict]:
        """The host's authoritative sidebar state, or None when unreachable."""
        if not self._running:
            return None
        out = self._cmd("/state", timeout=2.0)
        if out is None or out.get("ok") is not True:
            return None
        return out

    def is_alive(self) -> bool:
        """True when the host's command API answers."""
        if self._port is None:
            return False
        out = self._cmd("/ping", timeout=2.0)
        if out is None or out.get("ok") is not True:
            self._running = False
            return False
        self._running = True
        return True

    def start_supervisor(self) -> None:
        """Watch the host process and restart it when it dies or hangs.

        The host can die on its own (a WebView2 failure that pywebview
        swallows inside its GUI thread, for example), and it can also
        STOP ANSWERING while the WebView2 GUI is being created: pywebview
        creates the form on a separate STA thread, and a slow WebView2
        start-up can leave the whole process unresponsive. Without a
        watchdog the sidebar would simply stop responding until the next
        logon.

        The supervisor restarts the host and reports the exit code, so a
        failure is visible in the log instead of being a mystery.
        """
        if self._supervisor is not None:
            return

        def _watch() -> None:
            last_ok = time.monotonic()
            ever_ok = False
            while not self._supervisor_stop.wait(2.0):
                proc = self._proc
                if proc is None:
                    continue
                code = proc.poll()
                if code is not None:
                    log_note("host_process_exited", code=code)
                    self._running = False
                    self._proc = None
                    if self._supervisor_stop.is_set():
                        return
                    if not self._restart_host("host died"):
                        return
                    last_ok = time.monotonic()
                    ever_ok = False
                    continue

                if self._supervisor_ping() is not None:
                    now = time.monotonic()
                    last_ok = now
                    ever_ok = True
                    continue

                # The host answered before but not now.
                if ever_ok and (time.monotonic() - last_ok) > HOST_HANG_TIMEOUT:
                    log_note("host_unresponsive", silent_for_ms=int(
                        (time.monotonic() - last_ok) * 1000))
                    self._kill_host()
                    if not self._restart_host("host stopped answering"):
                        return
                    last_ok = time.monotonic()
                    ever_ok = False

        self._supervisor = threading.Thread(target=_watch, daemon=True,
                                            name="jarvis-overlay-supervisor")
        self._supervisor.start()

    def _kill_host(self) -> None:
        proc = self._proc
        self._proc = None
        self._running = False
        self._close_conn()
        if proc is None:
            return
        try:
            _kill_process_tree(proc.pid)
        except Exception:
            pass
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass

    def _restart_host(self, reason: str) -> bool:
        """Restart the host, unless it is in a crash loop.

        The limit is a RATE limit, not a lifetime limit: five restarts
        inside the crash-loop window means the host cannot start at all,
        and retrying forever would only hide the fault. A host that
        crashes once an hour is restarted every time.
        """
        now = time.monotonic()
        with self._supervisor_lock:
            self._restart_times = [t for t in self._restart_times
                                   if now - t < HOST_HEALTHY_RESET]
            self._restart_times.append(now)
            restarts = len(self._restart_times)
            self._restarts = restarts
            if restarts > HOST_RESTART_LIMIT:
                log_note("host_restart_limit_reached", restarts=restarts)
                return False
        log_note("host_restart", restarts=restarts, reason=reason)
        try:
            return bool(self.start())
        except Exception as exc:
            log_note("host_restart_failed", error=repr(exc))
            return False

    def stop_supervisor(self) -> None:
        if self._supervisor_stop is not None:
            self._supervisor_stop.set()
        self._supervisor = None

    def wait_page_ready(self, timeout: float = 10.0) -> bool:
        """Wait until the sidebar page is loaded and its bridge is alive.

        The host pre-loads the page in the background, so this normally
        returns immediately. It exists so a caller can distinguish "the
        host is up but the page is not ready yet" from "the host is dead".
        """
        if not self._running:
            return False
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = self.host_state()
            if state is None:
                return False
            if state.get("page_ready"):
                return True
            time.sleep(0.05)
        return False

    def stop(self) -> None:
        self.stop_supervisor()
        if self._running:
            self._cmd("/quit", timeout=3.0)
            self._running = False
        self._visible = False
        self._close_conn()
        _clear_overlay_port()
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=8)
            except Exception:
                self._proc.kill()

    # -- visibility ---------------------------------------------------------
    #
    # All three operations return the RESULTING VISIBILITY STATE
    # (True = window visible, False = window hidden). Mixing in a
    # "operation succeeded" meaning is what previously made a toggle path
    # believe the sidebar was visible when it had just been hidden.

    def _probe(self, path: str) -> Optional["_ProbeResult"]:
        """Talk to the host and report the outcome honestly.

        Returns None when the host could not be reached or the reply was
        unusable. The distinction matters: a failed /hide() must NOT leave
        the manager believing the sidebar is still visible, because then
        every later Ctrl+Space would choose "hide" and the shortcut would
        look dead. When the host is unreachable we confirm it is genuinely
        gone before treating the sidebar as hidden.
        """
        if not self._running:
            return None
        out = self._cmd(path)
        if out is not None and out.get("ok") is True:
            return _ProbeResult(reached=True, visible=bool(out.get("open")))
        return _ProbeResult(reached=False, visible=False)

    def _ensure_host_alive(self) -> bool:
        """Make sure the host process is alive, restarting only it if needed.

        The resident activation process and its hotkey registration are
        untouched: only the overlay GUI is (re)started.
        """
        if self._running and self._cmd("/ping") is not None:
            return True
        if self._running:
            log_note("overlay_host_died", port=self._port)
        self._running = False
        return self.start()

    def show(self) -> bool:
        """Show the overlay window and return the resulting visibility."""
        if not self._ensure_host_alive():
            return False
        probe = self._probe("/show")
        if probe is None:
            return self._visible
        if probe.reached:
            self._visible = probe.visible
        else:
            # The host did not confirm: do not claim the window is visible.
            self._visible = self.is_visible()
        return self._visible

    def hide(self) -> bool:
        """Hide the overlay window and return the resulting visibility."""
        if not self._running:
            self._visible = False
            return False
        probe = self._probe("/hide")
        if probe is None:
            self._visible = False
            return False
        if probe.reached:
            self._visible = probe.visible
        else:
            # /hide was not confirmed, so re-read the truth rather than
            # trusting a cached value (that is what stranded the shortcut).
            self._visible = self.is_visible()
        return self._visible

    def toggle(self) -> bool:
        """Toggle the overlay window and return the resulting visibility."""
        if self.is_visible():
            return self.hide()
        return self.show()

    def is_visible(self) -> bool:
        """Actual native-window visibility, or a safe False when unreachable."""
        if not self._running:
            self._visible = False
        else:
            probe = self._probe("/state")
            if probe is not None and probe.reached:
                self._visible = probe.visible
            else:
                # Unreachable host: the window cannot be seen, so report
                # False rather than a stale True.
                self._visible = False
        return self._visible

    def is_running(self) -> bool:
        return self._running

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *a):
        self.stop()


# ---------------------------------------------------------------- entry point


def main() -> int:
    parser = argparse.ArgumentParser(description="JARVIS sidebar overlay")
    parser.add_argument("--host", action="store_true",
                        help="run the native overlay host process (blocking)")
    parser.add_argument("--url", help="sidebar host URL (with --host)")
    parser.add_argument("--port", type=int, help="loopback command port (with --host)")
    parser.add_argument("--width", type=int, default=380)
    args = parser.parse_args()

    if args.host:
        if not args.url or not args.port:
            parser.error("--host requires --url and --port")
        return _run_host(url=args.url, port=args.port, width=args.width)

    # Convenience: run a standalone overlay for inspection (main thread).
    if not args.url or not args.port:
        print("Usage: sidebar_overlay.py --host --url <url> --port <port> [--width N]")
        print("       (run via SidebarOverlayManager from the activation component)")
        return 1
    return _run_host(url=args.url, port=args.port, width=args.width)


if __name__ == "__main__":
    sys.exit(main())
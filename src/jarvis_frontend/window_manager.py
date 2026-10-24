"""Windows window arrangement for the JARVIS sidebar overlay.

When the sidebar opens, the application that had focus must make room for
it instead of being covered. When the sidebar hides, that application's
original geometry is restored.

Design constraints
------------------
* Only ONE window is managed per sidebar session -- the window that had
  focus when the sidebar opened (captured *before* the sidebar is shown,
  so the overlay never captures itself).
* Geometry is saved as a full ``WINDOWPLACEMENT``, so a maximised window
  can be arranged and later returned to maximised. This is why repeated
  toggles never shrink an application progressively: the saved placement
  is the pristine restore rectangle, never the already-reduced one.
* All positioning uses the monitor's *work area* via
  ``MonitorFromWindow`` + ``GetMonitorInfoW`` (DPI- and multi-monitor
  aware), so nothing is hardcoded to one resolution and the taskbar is
  never covered.
* Anything that cannot be arranged safely is left untouched and reported.

The pure geometry decisions live in ``plan_arrangement`` so they can be
unit-tested without a real desktop.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger("jarvis.windowmanager")

# --------------------------------------------------------------------------
# Win32 prototypes. Declared explicitly because ctypes defaults to 32-bit
# int arguments, which silently truncates 64-bit handles.
# --------------------------------------------------------------------------
SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_SHOWMINIMIZED = 2
SW_SHOWMAXIMIZED = 3
SW_SHOWNOACTIVATE = 4
SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9

# Window style constants
GWL_STYLE = -16
WS_MAXIMIZE = 0x01000000
SEAM_OVERLAP = 6

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_FRAMECHANGED = 0x0020
SWP_NOSENDCHANGING = 0x0400

# Window style constants
GWL_STYLE = -16
WS_MAXIMIZE = 0x01000000
SEAM_OVERLAP = 6

# WinEvent hook constants
WINEVENT_OUTOFCONTEXT = 0x0000
EVENT_OBJECT_STATECHANGE = 0x800A
STATE_SYSTEM_MAXIMIZED = 0x00000001
OBJID_WINDOW = 0x00000000

# Windows hook constants for intercepting maximize messages
WH_CALLWNDPROC = 4
WM_SYSCOMMAND = 0x0112
SC_MAXIMIZE = 0xF030

# System metrics (verified against GetSystemMetrics on this machine).
SM_CXMINTRACK = 34   # minimum window tracking width
SM_CYMINTRACK = 35   # minimum window tracking height

MONITOR_DEFAULTTONEAREST = 2


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("showCmd", wintypes.UINT),
        ("ptMinPosition", POINT),
        ("ptMaxPosition", POINT),
        ("rcNormalPosition", RECT),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


# --------------------------------------------------------------------------
# Win32 prototypes. Declared explicitly because ctypes defaults to 32-bit
# int arguments, which silently truncates 64-bit handles.
# --------------------------------------------------------------------------
def _fn(restype, argtypes, name: str):
    return ctypes.WINFUNCTYPE(restype, *argtypes)((name, ctypes.windll.user32))


if hasattr(ctypes, "windll"):
    _GetForegroundWindow = _fn(wintypes.HWND, [], "GetForegroundWindow")
    _SetForegroundWindow = _fn(wintypes.BOOL, [wintypes.HWND], "SetForegroundWindow")
    _GetWindowRect = _fn(wintypes.BOOL, [wintypes.HWND, ctypes.c_void_p], "GetWindowRect")
    _GetWindowPlacement = _fn(wintypes.BOOL, [wintypes.HWND, ctypes.c_void_p],
                              "GetWindowPlacement")
    _SetWindowPlacement = _fn(wintypes.BOOL, [wintypes.HWND, ctypes.c_void_p],
                              "SetWindowPlacement")
    _GetWindowThreadProcessId = _fn(wintypes.DWORD, [wintypes.HWND, ctypes.c_void_p],
                                    "GetWindowThreadProcessId")
    _IsWindowVisible = _fn(wintypes.BOOL, [wintypes.HWND], "IsWindowVisible")
    _IsWindow = _fn(wintypes.BOOL, [wintypes.HWND], "IsWindow")
    _IsIconic = _fn(wintypes.BOOL, [wintypes.HWND], "IsIconic")
    _IsZoomed = _fn(wintypes.BOOL, [wintypes.HWND], "IsZoomed")
    _MonitorFromWindow = _fn(wintypes.HANDLE, [wintypes.HWND, wintypes.DWORD],
                             "MonitorFromWindow")
    _GetMonitorInfoW = _fn(wintypes.BOOL, [wintypes.HANDLE, ctypes.c_void_p],
                           "GetMonitorInfoW")
    _SystemParametersInfoW = _fn(wintypes.BOOL,
                                 [wintypes.UINT, wintypes.UINT,
                                  ctypes.c_void_p, wintypes.UINT],
                                 "SystemParametersInfoW")
    _GetSystemMetrics = _fn(ctypes.c_int, [ctypes.c_int], "GetSystemMetrics")
    _EnumWindows = _fn(wintypes.BOOL, [ctypes.c_void_p, wintypes.LPARAM],
                       "EnumWindows")
    _GetWindowTextLengthW = _fn(ctypes.c_int, [wintypes.HWND], "GetWindowTextLengthW")
    _GetWindowTextW = _fn(ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int],
                          "GetWindowTextW")
    _ShowWindow = _fn(wintypes.BOOL, [wintypes.HWND, ctypes.c_int], "ShowWindow")
    _GetWindowLongW = _fn(wintypes.LONG, [wintypes.HWND, ctypes.c_int], "GetWindowLongW")
    _SetWindowLongW = _fn(wintypes.LONG, [wintypes.HWND, ctypes.c_int, wintypes.LONG], "SetWindowLongW")
    _SetWindowPos = _fn(wintypes.BOOL, [wintypes.HWND, wintypes.HWND,
                                        wintypes.INT, wintypes.INT,
                                        wintypes.INT, wintypes.INT,
                                        wintypes.UINT], "SetWindowPos")
    # LRESULT is not in ctypes.wintypes on all Python versions; use c_long
    LRESULT = ctypes.c_long
    _SetWindowsHookEx = ctypes.WINFUNCTYPE(
        wintypes.HHOOK,
        ctypes.c_int, ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM), wintypes.HINSTANCE, wintypes.DWORD
    )(("SetWindowsHookExW", ctypes.windll.user32))
    _UnhookWindowsHookEx = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HHOOK
    )(("UnhookWindowsHookEx", ctypes.windll.user32))
    _CallNextHookEx = ctypes.WINFUNCTYPE(
        LRESULT, wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
    )(("CallNextHookEx", ctypes.windll.user32))
    _DwmGetWindowAttribute = ctypes.WINFUNCTYPE(
        wintypes.LONG, wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
    )(("DwmGetWindowAttribute", ctypes.windll.dwmapi))
    # IsWindowArranged exists from Windows 11 22H2 (build 22621). It is the
    # only reliable way to tell a *snapped* window from a plain one, because
    # a snapped window still reports SW_SHOWNORMAL in WINDOWPLACEMENT.
    try:
        _IsWindowArranged = _fn(wintypes.BOOL, [wintypes.HWND], "IsWindowArranged")
    except OSError:  # pragma: no cover - older Windows
        _IsWindowArranged = None
    # GetDpiForWindow (Windows 10 1607+)
    try:
        _GetDpiForWindow = _fn(wintypes.UINT, [wintypes.HWND], "GetDpiForWindow")
    except OSError:  # pragma: no cover - older Windows
        _GetDpiForWindow = None
    _GetDpiForSystem = _fn(wintypes.UINT, [], "GetDpiForSystem")
    _GetSystemMetricsForDpi = _fn(ctypes.c_int, [ctypes.c_int, ctypes.c_int],
                                   "GetSystemMetricsForDpi")
else:  # pragma: no cover - Windows-only module
    _GetForegroundWindow = None


def visible_frame(hwnd: int) -> Optional[tuple]:
    """The window's actual on-screen rectangle (what the user sees).

    ``GetWindowRect`` includes the invisible DWM resize border, so using it
    alone leaves a seam between the application and the sidebar. Querying
    the extended frame bounds gives the real visible edge so the two
    windows can be aligned without guessing an offset.
    """
    _require_windows()
    r = RECT()
    ok = _GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    if not ok:
        return None
    # Try to get the DWM extended frame bounds (visible frame).
    try:
        frame = RECT()
        if _DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(frame), ctypes.sizeof(frame)) == 0:
            # Some windows report the frame inset from the window rect.
            # We want the *visible* outer rectangle.
            if frame.right > frame.left and frame.bottom > frame.top:
                return (frame.left, frame.top, frame.right, frame.bottom)
    except Exception:
        pass
    return (r.left, r.top, r.right, r.bottom)


def get_window_rect(hwnd: int) -> Optional[tuple]:
    _require_windows()
    r = RECT()
    if _GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return (r.left, r.top, r.right, r.bottom)
    return None


def get_placement(hwnd: int) -> Optional[WINDOWPLACEMENT]:
    _require_windows()
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    if _GetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(wp)):
        return wp
    return None


def set_placement(hwnd: int, wp: WINDOWPLACEMENT, show_cmd: int = None) -> bool:
    """Apply a window placement.

    ``show_cmd`` overrides the placement's own show command. Passing
    SW_SHOWNORMAL is what turns a maximised window into a restored one at a
    new rectangle; restoring the saved placement (with its original show
    command) puts a maximised window back to maximised.
    """
    _require_windows()
    new = WINDOWPLACEMENT()
    ctypes.memmove(ctypes.byref(new), ctypes.byref(wp), ctypes.sizeof(new))
    new.length = ctypes.sizeof(WINDOWPLACEMENT)
    if show_cmd is not None:
        new.showCmd = show_cmd
    ok = _SetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(new))
    if not ok:
        logger.warning("SetWindowPlacement failed hwnd=%s err=%s",
                       hwnd, ctypes.GetLastError())
    return bool(ok)


def get_window_pid(hwnd: int) -> Optional[int]:
    _require_windows()
    pid = wintypes.DWORD()
    if _GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid)):
        return int(pid.value)
    return None


def is_valid(hwnd: int) -> bool:
    _require_windows()
    return bool(_IsWindow(wintypes.HWND(hwnd)))


def is_visible(hwnd: int) -> bool:
    """True when the window is currently shown on the desktop."""
    _require_windows()
    return bool(_IsWindowVisible(wintypes.HWND(hwnd)))


def is_minimized(hwnd: int) -> bool:
    _require_windows()
    return bool(_IsIconic(wintypes.HWND(hwnd)))


def is_maximized(hwnd: int) -> bool:
    """True when the window is maximized.

    Uses ``IsZoomed`` (the authoritative "is this window maximized?"
    answer) rather than ``WINDOWPLACEMENT.showCmd``. A snapped window
    reports SW_SHOWNORMAL in its placement, so showCmd alone cannot
    distinguish maximized from snapped.
    """
    _require_windows()
    if _IsZoomed is not None:
        return bool(_IsZoomed(wintypes.HWND(hwnd)))
    wp = get_placement(hwnd)
    return bool(wp is not None and wp.showCmd == SW_SHOWMAXIMIZED)


def is_arranged(hwnd: int) -> bool:
    """True when the window is snapped/arranged by the shell.

    ``IsWindowArranged`` is only available on Windows 11 22H2 and later.
    Where it is unavailable the answer is None (unknown) rather than False,
    so callers can fall back to the placement show command.
    """
    if _IsWindowArranged is None:
        return None
    _require_windows()
    return bool(_IsWindowArranged(wintypes.HWND(hwnd)))


def is_snapped(hwnd: int) -> bool:
    """True when the window is snapped to a screen edge/half.

    A snapped window is *arranged*: it occupies a screen-edge rectangle but
    is not maximized and not restored-to-normal. It must still be treated
    as "occupying the work area" for docking purposes.
    """
    arranged = is_arranged(hwnd)
    if arranged is None:
        return False
    return bool(arranged and not is_maximized(hwnd))


def window_dpi(hwnd: int) -> int:
    """DPI of the window's monitor (96 when it cannot be determined)."""
    if _GetDpiForWindow is not None:
        try:
            dpi = int(_GetDpiForWindow(wintypes.HWND(hwnd)))
            if dpi > 0:
                return dpi
        except Exception:
            pass
    return 96


def system_dpi() -> int:
    """System DPI (96 when it cannot be determined)."""
    try:
        dpi = int(_GetDpiForSystem())
        return dpi if dpi > 0 else 96
    except Exception:
        return 96


def get_foreground_window() -> Optional[int]:
    _require_windows()
    hwnd = _GetForegroundWindow()
    return int(hwnd) if hwnd else None


def set_foreground_window(hwnd: int) -> bool:
    """Give a window the foreground, if the system allows it.

    The overlay host's window is activated when it is shown, which takes
    the foreground away from the user's application. Handing the focus
    back keeps the user's window in the foreground, so the arrangement
    still finds the right application the next time.
    """
    _require_windows()
    if not hwnd:
        return False
    return bool(_SetForegroundWindow(wintypes.HWND(hwnd)))


def get_window_title(hwnd: int) -> str:
    _require_windows()
    length = _GetWindowTextLengthW(wintypes.HWND(hwnd))
    if length == 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    _GetWindowTextW(wintypes.HWND(hwnd), buf, length + 1)
    return buf.value


def _require_windows() -> None:
    if not hasattr(ctypes, "windll"):
        raise RuntimeError("Windows-only module imported on non-Windows platform")


def frame_inset(hwnd: int) -> int:
    """Return the DWM frame inset (invisible resize border) on the right edge.

    If the extended frame bounds cannot be read, fall back to a conservative
    default of 6 pixels which works for typical Windows 10/11 configurations.
    """
    try:
        frame = RECT()
        if _DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(frame), ctypes.sizeof(frame)) == 0:
            # The frame rect is in screen coordinates; inset is the difference
            # between the window rect and the visible frame rect on the right.
            r = RECT()
            if _GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
                return max(0, r.right - frame.right)
    except Exception:
        pass
    return 6


def minimum_window_width() -> int:
    _require_windows()
    value = _GetSystemMetrics(SM_CXMINTRACK)
    return int(value) if value and value > 0 else 160


def work_area_for(hwnd: int) -> tuple:
    """The work area of the monitor that holds ``hwnd``.

    The work area must come from the window that is going to be arranged,
    not from whatever happens to be in the foreground: the overlay host
    owns the foreground window while the sidebar is open, and that window
    may live on a different monitor.
    """
    _require_windows()
    if hwnd:
        hmon = _MonitorFromWindow(wintypes.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
        if hmon:
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if _GetMonitorInfoW(hmon, ctypes.byref(info)):
                wa = info.rcWork
                return (wa.left, wa.top, wa.right, wa.bottom)
    return _default_work_area()


def _default_work_area() -> tuple:
    """Return the work area of the monitor that currently holds the foreground window."""
    _require_windows()
    hwnd = _GetForegroundWindow()
    if not hwnd:
        # Fallback to primary monitor
        r = RECT()
        _SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
        return (r.left, r.top, r.right, r.bottom)
    hmon = _MonitorFromWindow(wintypes.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
    if not hmon:
        r = RECT()
        _SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
        return (r.left, r.top, r.right, r.bottom)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if _GetMonitorInfoW(hmon, ctypes.byref(info)):
        wa = info.rcWork
        return (wa.left, wa.top, wa.right, wa.bottom)
    r = RECT()
    _SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
    return (r.left, r.top, r.right, r.bottom)


@dataclass
class ArrangementPlan:
    action: str          # "resize" | "skip"
    reason: str
    new_rect: Optional[tuple]   # (left, top, right, bottom); None when skipped


def plan_arrangement(current_rect: tuple, work_area: tuple,
                     sidebar_rect: tuple,
                     min_width: int = 320,
                     fill: bool = True,
                     frame_inset: int = 0) -> ArrangementPlan:
    """Compute the target rectangle for the application window.

    The sidebar sits at the right edge of the work area. The application
    should occupy the remaining width, with its *visible* right edge
    landing exactly on the sidebar's visible left edge.

    Two corrections are combined:

    ``frame_inset``
        The window's OUTER rectangle is wider than what the user sees by
        the invisible DWM resize border. To put the visible edge on the
        sidebar's visible edge, the outer rectangle must reach
        ``sidebar_left + frame_inset``.

    ``SEAM_OVERLAP``
        A few extra pixels are pushed under the sidebar so no background
        strip can appear between the two windows.

    ``fill`` selects the behaviour: a maximized/snapped window must fill
    the whole remaining work area, while a normal window keeps its own
    position and height and only has its right edge pulled in.

    Returns a plan with the action to take and the new rectangle. A
    skipped plan carries ``new_rect=None`` because nothing should change.
    """
    cur_left, cur_top, cur_right, cur_bottom = current_rect
    wa_left, wa_top, wa_right, wa_bottom = work_area
    sb_left, sb_top, sb_right, sb_bottom = sidebar_rect

    # A rectangle that is not a rectangle cannot be arranged.
    if cur_right <= cur_left or cur_bottom <= cur_top:
        return ArrangementPlan("skip", "degenerate window rectangle", None)

    cur_width = cur_right - cur_left

    # ``sidebar_rect`` carries the sidebar's VISIBLE left edge, and
    # ``frame_inset`` is the invisible DWM border of the application, so
    # the application's VISIBLE right edge is cur_right - frame_inset.
    cur_visible_right = cur_right - frame_inset

    # Already clear of the sidebar: leave the window completely alone.
    if cur_visible_right <= sb_left:
        return ArrangementPlan("skip", "already clear of the sidebar", None)

    # The outer rectangle must reach past the sidebar's visible edge by
    # the invisible border plus the small seam overlap.
    target_right = sb_left + frame_inset + SEAM_OVERLAP

    if fill:
        # Maximized/snapped: occupy the whole remaining work area.
        new_left = wa_left
        new_top = wa_top
        new_bottom = wa_bottom
    else:
        # Normal window: keep its own placement, pull in the right edge.
        new_left = cur_left
        new_top = cur_top
        new_bottom = cur_bottom

    new_width = target_right - new_left
    if new_width < min_width:
        return ArrangementPlan(
            "skip",
            f"would shrink below the {min_width}px minimum width",
            None)

    reason = (f"resize {cur_width}px -> {new_width}px to fit the "
              f"available area left of the sidebar at {sb_left}px")
    return ArrangementPlan("resize", reason,
                          (new_left, new_top, target_right, new_bottom))


# --------------------------------------------------------------------------
# Arranger
# --------------------------------------------------------------------------


class WindowArranger:
    """Captures the foreground window and makes room for / restores it."""

    def __init__(self, sidebar_width: int = 380):
        self.sidebar_width = sidebar_width
        self._anti_maximize_hook = None
        self._anti_maximize_hwnd = None
        self._anti_maximize_thread_id = None
        self._anti_maximize_stop = None
        self._anti_maximize_thread = None
        self._anti_maximize_callback = None

    # -- identification ----------------------------------------------------

    def _own_pids(self) -> set:
        """PIDs this component must never rearrange."""
        pids = {os.getpid()}
        return pids

    def _is_jarvis_owned(self, hwnd: int, own_pids: set, jarvis_window_titles) -> bool:
        """Never rearrange JARVIS's own windows."""
        title = get_window_title(hwnd)
        if title and any(t.lower() in title.lower() for t in jarvis_window_titles):
            return True
        try:
            return get_window_pid(hwnd) in own_pids
        except Exception:
            return False

    def is_jarvis_owned(self, hwnd: int, own_pids: set,
                         jarvis_window_titles) -> bool:
        """Public form of _is_jarvis_owned, for the activation component."""
        return self._is_jarvis_owned(hwnd, own_pids, jarvis_window_titles)

    def _probe_foreground_work_area(self) -> Optional[tuple]:
        return _default_work_area()

    def _sidebar_rect(self, work_area: Optional[tuple] = None) -> tuple:
        """The sidebar's on-screen rectangle (right edge of work area)."""
        wa = work_area or self._probe_foreground_work_area()
        if not wa:
            return (0, 0, 0, 0)
        left = wa[2] - self.sidebar_width
        return (left, wa[1], wa[2], wa[3])

    # -- capture / arrange / restore --------------------------------------

    def capture(self, own_pids: set, jarvis_window_titles,
                sidebar_rect: tuple) -> Optional["WindowSession"]:
        """Capture the window that should make room for the sidebar.

        Must be called BEFORE the sidebar is shown, otherwise the overlay
        would be the foreground window and we would try to move ourselves.
        """
        hwnd = get_foreground_window()
        if not hwnd:
            logger.info("capture: no foreground window")
            return None
        return self.capture_window(hwnd, own_pids, jarvis_window_titles,
                                   sidebar_rect)

    def capture_window(self, hwnd: int, own_pids: set, jarvis_window_titles,
                       sidebar_rect: tuple) -> Optional["WindowSession"]:
        """Capture a KNOWN window as the arrangement target.

        Used directly when the foreground window is JARVIS's own overlay
        and the caller's tracked "last user window" must be used instead.
        """
        if not hwnd:
            logger.info("capture: no window to capture")
            return None
        if not is_valid(hwnd):
            logger.info("capture: window %s is not valid", hwnd)
            return None

        title = get_window_title(hwnd)
        pid = get_window_pid(hwnd)
        logger.info("capture: hwnd=%s pid=%s title=%r", hwnd, pid, title)

        if self._is_jarvis_owned(hwnd, own_pids, jarvis_window_titles):
            logger.info("capture: window %s belongs to JARVIS, skipping", hwnd)
            return None

        if not _IsWindowVisible(wintypes.HWND(hwnd)):
            logger.info("capture: window %s is hidden, skipping", hwnd)
            return None

        if is_minimized(hwnd):
            logger.info("capture: window %s is minimised, skipping", hwnd)
            return None

        placement = get_placement(hwnd)
        if placement is None:
            logger.info("capture: could not read placement for %s", hwnd)
            return None

        rc = placement.rcNormalPosition
        if (rc.right - rc.left) <= 0 or (rc.bottom - rc.top) <= 0:
            logger.info("capture: degenerate rectangle for %s, skipping", hwnd)
            return None

        session = WindowSession(
            hwnd=hwnd,
            pid=get_window_pid(hwnd),
            title=get_window_title(hwnd),
            placement=placement,
            work_area=work_area_for(hwnd),
            sidebar_rect=self._sidebar_rect(work_area_for(hwnd)),
        )
        logger.info("capture: captured hwnd=%s pid=%s title=%r",
                    hwnd, pid, title)
        return session

    def make_room(self, session: "WindowSession") -> bool:
        """Arrange the captured window so the sidebar does not cover it.

        The arrangement is based on the rectangle the window occupies on
        screen NOW (GetWindowRect), not on its restore rectangle: a
        maximised window must keep filling the space that is left of the
        sidebar, while a normal window keeps its own position and only gets
        its right edge pulled in.

        Returns True when the window was arranged or was already clear of
        the sidebar. Returns False when it could not be arranged, so the
        caller can report the limitation honestly.
        """
        current_rect = get_window_rect(session.hwnd)
        if current_rect is None:
            session.notes.append("could not read current window rect")
            logger.info("make_room: GetWindowRect failed for %s", session.hwnd)
            return False

        maximized = is_maximized(session.hwnd)
        # Invisible DWM resize border on the right edge: subtracting it makes
        # the window's VISIBLE edge meet the sidebar's visible edge.
        inset = frame_inset(session.hwnd)
        session.notes.append(f"current={current_rect} maximized={maximized}")

        plan = plan_arrangement(current_rect, session.work_area,
                                session.sidebar_rect,
                                min_width=max(320, minimum_window_width()),
                                fill=maximized,
                                frame_inset=inset)

        session.notes.append(f"plan: {plan.action} ({plan.reason})")
        if inset:
            session.notes.append(f"dwm_frame_inset={inset}px")

        if plan.action == "skip":
            logger.info("make_room: %s", plan.reason)
            session.arranged = False
            # Nothing needed or possible: not a failure, but report it.
            return True

        left, top, right, bottom = plan.new_rect

        # For maximized windows, we must explicitly restore them first.
        # SetWindowPos with SWP_SHOWWINDOW is ignored for foreground
        # maximized windows. We need to restore first, then resize.
        if maximized:
            _require_windows()
            restore_ok = _ShowWindow(wintypes.HWND(session.hwnd), SW_RESTORE)
            session.notes.append(f"ShowWindow(SW_RESTORE) returned {restore_ok}")
            logger.info("make_room: ShowWindow(SW_RESTORE) hwnd=%s ok=%s",
                        session.hwnd, restore_ok)
            # Small delay to let the window state change propagate
            time.sleep(0.05)

        # Use SetWindowPos for reliable positioning. This works for
        # foreground windows (unlike SetWindowPlacement with SW_SHOWNORMAL).
        # For formerly-maximized windows, the window is now restored and
        # SetWindowPos will set the new size/position.
        # SWP_NOSENDCHANGING prevents the window from receiving
        # WM_WINDOWPOSCHANGING, which may trigger re-maximize in some apps.
        _require_windows()
        ok = _SetWindowPos(
            wintypes.HWND(session.hwnd), None, left, top,
            right - left, bottom - top,
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_FRAMECHANGED | SWP_NOSENDCHANGING)
        if not ok:
            err = ctypes.GetLastError()
            session.notes.append(f"SetWindowPos failed err={err}")
            logger.warning("make_room: SetWindowPos failed hwnd=%s err=%s",
                           session.hwnd, err)
            return False

        # Check state after SetWindowPos
        r_after_pos = get_window_rect(session.hwnd)
        wp_after_pos = get_placement(session.hwnd)
        logger.info("make_room: after SetWindowPos rect=%s showCmd=%s",
                    r_after_pos, wp_after_pos.showCmd if wp_after_pos else None)

        # Clear WS_MAXIMIZE style bit to prevent the window from re-maximizing.
        # Some applications (e.g. Notepad) re-maximize themselves if this bit
        # remains set, even after being restored and resized.
        try:
            style = _GetWindowLongW(wintypes.HWND(session.hwnd), GWL_STYLE)
            if style & WS_MAXIMIZE:
                new_style = style & ~WS_MAXIMIZE
                _SetWindowLongW(wintypes.HWND(session.hwnd), GWL_STYLE, new_style)
                session.notes.append("cleared WS_MAXIMIZE style bit")
                logger.info("make_room: cleared WS_MAXIMIZE style bit (was 0x%08x, now 0x%08x)", style, new_style)
        except Exception as exc:
            logger.warning("make_room: failed to clear WS_MAXIMIZE style: %s", exc)

        # Verify the arrangement took effect
        actual_rect = get_window_rect(session.hwnd)
        if actual_rect:
            session.notes.append(f"actual={actual_rect}")
            logger.info("make_room: arranged to %s, actual=%s",
                        plan.new_rect, actual_rect)
        else:
            logger.warning("make_room: could not verify arrangement for %s",
                           session.hwnd)

        # Update the window's WINDOWPLACEMENT to reflect the new normal
        # position and show state. This prevents Windows from trying to
        # restore the old maximized geometry. For foreground windows, the
        # showCmd update may be ignored, but the normal position will be used
        # when the window is later restored.
        try:
            wp = get_placement(session.hwnd)
            if wp:
                wp.rcNormalPosition = RECT(left, top, right, bottom)
                wp.showCmd = SW_SHOWNORMAL
                wp.length = ctypes.sizeof(WINDOWPLACEMENT)
                _SetWindowPlacement(wintypes.HWND(session.hwnd), ctypes.byref(wp))
                session.notes.append("placement updated to restored state")
                # Verify placement update
                wp_after = get_placement(session.hwnd)
                logger.info("make_room: after SetWindowPlacement showCmd=%s normal=%s",
                            wp_after.showCmd if wp_after else None,
                            (wp_after.rcNormalPosition.left, wp_after.rcNormalPosition.top, wp_after.rcNormalPosition.right, wp_after.rcNormalPosition.bottom) if wp_after else None)
        except Exception as exc:
            session.notes.append(f"placement update failed: {exc}")
            logger.warning("make_room: failed to update placement for %s: %s",
                           session.hwnd, exc)

        session.arranged = True
        session.notes.append(f"arranged to {plan.new_rect}")
        logger.info("make_room: arranged %s -> %s", plan.reason, plan.new_rect)
        return True

    # -- restore -----------------------------------------------------------

    def restore(self, session: Optional["WindowSession"]) -> bool:
        """Return the captured window to its saved geometry and state."""
        if session is None:
            return True

        if not is_valid(session.hwnd):
            session.notes.append("target window no longer exists")
            logger.info("restore: window %s is gone, skipping", session.hwnd)
            return False

        try:
            current_pid = get_window_pid(session.hwnd)
        except Exception:
            current_pid = None
        if current_pid is not None and current_pid != session.pid:
            session.notes.append("window handle reused by another process")
            logger.info("restore: hwnd %s now owned by pid %s, skipping",
                        session.hwnd, current_pid)
            return False

        ok = set_placement(session.hwnd, session.placement)
        if not ok:
            session.notes.append("restore SetWindowPlacement failed")
            return False

        # If the window was originally maximized, explicitly maximize it.
        # SetWindowPlacement restores the normal position but doesn't change
        # the show state for foreground windows. Use ShowWindow which works
        # for foreground windows.
        try:
            original_show_cmd = session.placement.showCmd
            if original_show_cmd == SW_SHOWMAXIMIZED:
                _require_windows()
                _ShowWindow(wintypes.HWND(session.hwnd), SW_SHOWMAXIMIZED)
                session.notes.append("restored maximized state via ShowWindow")
        except Exception as exc:
            session.notes.append(f"maximize restore failed: {exc}")
            logger.warning("restore: failed to re-maximize hwnd=%s: %s",
                           session.hwnd, exc)

        session.notes.append("restored saved placement")
        logger.info("restore: hwnd=%s restored to saved placement", session.hwnd)
        return True

    # -- hook-based anti-maximize monitor -----------------------------------
    #
    # Uses a thread-specific WH_CALLWNDPROC hook on the target window's thread
    # to intercept WM_SYSCOMMAND / SC_MAXIMIZE and block it. This is far more
    # responsive than polling because the OS calls our hook *before* the window
    # is maximized, letting us block the operation entirely.

    def start_anti_maximize_monitor(self, hwnd: int) -> bool:
        """Install a WH_CALLWNDPROC hook on the target window's thread to
        intercept and block WM_SYSCOMMAND / SC_MAXIMIZE messages.

        Returns True if the hook was installed successfully."""
        if self._anti_maximize_hook is not None:
            return True

        if not hasattr(self, '_anti_maximize_hook'):
            self._anti_maximize_hook = None
            self._anti_maximize_hwnd = None
            self._anti_maximize_thread_id = None
            self._anti_maximize_stop = None
            self._anti_maximize_thread = None
            self._anti_maximize_callback = None

        _require_windows()
        self._anti_maximize_hwnd = hwnd
        thread_id = ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), None)
        if not thread_id:
            logger.warning("anti_maximize: could not get thread ID for hwnd=%s", hwnd)
            return False

        self._anti_maximize_thread_id = thread_id

        # Hook callback: intercept WM_SYSCOMMAND / SC_MAXIMIZE
        def hook_proc(nCode: int, wParam: wintypes.WPARAM, lParam: wintypes.LPARAM) -> wintypes.LRESULT:
            try:
                if nCode >= 0:
                    cwp = ctypes.cast(lParam, ctypes.POINTER(ctypes.wintypes.MSG)).contents
                    if (cwp.hwnd == hwnd and cwp.message == WM_SYSCOMMAND and
                            (wParam & 0xFFF0) == SC_MAXIMIZE):
                        # Block the maximize by returning non-zero
                        logger.info("anti_maximize: blocked SC_MAXIMIZE for hwnd=%s", hwnd)
                        return 1
            except Exception:
                pass
            return _CallNextHookEx(self._anti_maximize_hook, nCode, wParam, lParam)

        self._anti_maximize_callback = ctypes.WINFUNCTYPE(
            wintypes.LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)(hook_proc)

        hook = _SetWindowsHookEx(WH_CALLWNDPROC, self._anti_maximize_callback, None, self._anti_maximize_thread_id)
        if not hook:
            err = ctypes.GetLastError()
            logger.warning("anti_maximize: SetWindowsHookEx failed err=%s", err)
            return False

        self._anti_maximize_hook = hook
        self._anti_maximize_stop = threading.Event()
        self._anti_maximize_thread = threading.Thread(
            target=self._anti_maximize_message_pump,
            name="jarvis-anti-maximize",
            daemon=True,
        )
        self._anti_maximize_thread.start()
        logger.info("anti_maximize_monitor_started", hwnd=hwnd, thread_id=self._anti_maximize_thread_id)
        return True

    def stop_anti_maximize_monitor(self) -> None:
        """Remove the WH_CALLWNDPROC hook and stop the message pump."""
        if self._anti_maximize_hook is not None:
            try:
                _UnhookWindowsHookEx(self._anti_maximize_hook)
            except Exception:
                pass
            self._anti_maximize_hook = None

        if self._anti_maximize_stop is not None:
            self._anti_maximize_stop.set()
            if self._anti_maximize_thread is not None:
                self._anti_maximize_thread.join(timeout=2.0)
            self._anti_maximize_thread = None
            self._anti_maximize_stop = None
            self._anti_maximize_callback = None
            self._anti_maximize_hwnd = None
            self._anti_maximize_thread_id = None
            logger.info("anti_maximize_monitor_stopped")

    def _anti_maximize_message_pump(self) -> None:
        """Message pump for the hook thread."""
        msg = ctypes.wintypes.MSG()
        while not self._anti_maximize_stop.is_set():
            if ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):  # PM_REMOVE
                ctypes.windll.user32.TranslateMessage(ctypes.byref(msg))
                ctypes.windll.user32.DispatchMessageW(ctypes.byref(msg))
            else:
                self._anti_maximize_stop.wait(0.01)


@dataclass
class WindowSession:
    hwnd: int
    pid: int
    title: str
    placement: WINDOWPLACEMENT
    work_area: tuple
    sidebar_rect: tuple
    arranged: bool = False
    notes: list = field(default_factory=list)
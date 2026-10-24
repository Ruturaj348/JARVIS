"""DPI awareness for the JARVIS desktop processes.

Why this matters
----------------
Windows virtualises geometry for processes that are not DPI aware. On a
125% display (DPI 120) a DPI-unaware process sees a 1920x1030 work area
as 1536x824 — exactly 96/120 of the real size. Every rectangle measured
or applied by such a process is therefore in a *different* coordinate
space from the one the window manager actually uses.

The consequences were observed directly:

* the sidebar was placed at real x=1925 on a 1920px screen, i.e. entirely
  off the right edge of the display, so the application never appeared to
  make room for it;
* the application's ``GetWindowRect`` reported 1938px wide while its DWM
  frame was 1920px, so the seam compensation was computed against the
  wrong numbers.

The fix is to make every process that measures or positions a window
per-monitor DPI aware *before* it creates any window. From then on the
work area, ``GetWindowRect``, ``SetWindowPos`` and the DWM frame bounds
all speak the same physical-pixel coordinate system.

This must run early: ``SetProcessDpiAwarenessContext`` only succeeds
before the first window is created, so it belongs at the very top of each
process entry point rather than inside the window manager.
"""

from __future__ import annotations

import ctypes
import sys

# DPI_AWARENESS_CONTEXT_* values (winuser.h). Negative values are the
# "new" contexts introduced with Windows 10 1607.
_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE = -3

# PROCESS_PER_MONITOR_DPI_AWARE (shcore.h)
_PROCESS_PER_MONITOR_DPI_AWARE = 2

# SPI_AWARENESS / PROCESS_DPI_AWARENESS (winuser.h)
_PROCESS_DPI_AWARENESS = 2


def enable_dpi_awareness() -> str:
    """Make this process per-monitor DPI aware.

    Returns a short token describing the mode that was actually reached
    ("per-monitor-v2", "per-monitor", "system" or "unaware"). The call is
    best-effort: on a system that does not support the newer contexts the
    older APIs are tried in turn.
    """
    if not sys.platform.startswith("win"):
        return "not-windows"

    user32 = ctypes.windll.user32
    try:
        if user32.SetProcessDpiAwarenessContext(
                ctypes.c_void_p(_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)):
            return "per-monitor-v2"
    except Exception:
        pass

    try:
        if user32.SetProcessDpiAwarenessContext(
                ctypes.c_void_p(_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE)):
            return "per-monitor"
    except Exception:
        pass

    try:
        shcore = ctypes.windll.shcore
        if shcore.SetProcessDpiAwareness(_PROCESS_PER_MONITOR_DPI_AWARE) == 0:
            return "per-monitor"
    except Exception:
        pass

    try:
        if user32.SetProcessDPIAware():
            return "system"
    except Exception:
        pass

    return "unaware"


def dpi_awareness_mode() -> str:
    """Report the DPI awareness mode this process is running in."""
    if not sys.platform.startswith("win"):
        return "not-windows"
    try:
        user32 = ctypes.windll.user32
        ctx = user32.GetThreadDpiAwarenessContext()
        awareness = user32.GetAwarenessFromDpiAwarenessContext(ctx)
    except Exception:
        return "unknown"
    return {
        0: "unaware",
        1: "system",
        2: "per-monitor",
    }.get(awareness, f"unknown({awareness})")

"""Measure DPI awareness and real vs virtualized screen geometry.

The work area reported by a non-DPI-aware process is scaled by
(96 / dpi), while DWM extended frame bounds are always physical
pixels. Comparing the two exposes a coordinate-system mismatch.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import sys

u = ctypes.windll.user32
dwm = ctypes.windll.dwmapi

print(f"python: {sys.version.split()[0]}  pid={ctypes.windll.kernel32.GetCurrentProcessId()}")

# --- DPI awareness -----------------------------------------------------
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    print("SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2) ok")
except Exception as exc:
    print(f"SetProcessDpiAwarenessContext failed: {exc}")

try:
    ctx = ctypes.windll.user32.GetThreadDpiAwarenessContext()
    awareness = ctypes.windll.user32.GetAwarenessFromDpiAwarenessContext(ctx)
    names = {0: "DPI_UNAWARE", 1: "SYSTEM_DPI_AWARE", 2: "PER_MONITOR_DPI_AWARE"}
    print(f"thread DPI awareness: {names.get(awareness, awareness)}")
except Exception as exc:
    print(f"dpi awareness query failed: {exc}")

try:
    dpi = ctypes.windll.user32.GetDpiForSystem()
    print(f"GetDpiForSystem: {dpi}")
except Exception as exc:
    print(f"GetDpiForSystem failed: {exc}")

# --- virtual screen (what this process sees) ---------------------------
try:
    SM_XVIRTUALSCREEN = 76
    SM_YVIRTUALSCREEN = 77
    SM_CXVIRTUALSCREEN = 78
    SM_CYVIRTUALSCREEN = 79
    vx = u.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = u.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = u.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    vh = u.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    print(f"virtual screen (GetSystemMetrics): ({vx}, {vy}, {vw}, {vh})")
except Exception as exc:
    print(f"virtual screen failed: {exc}")

# --- SPI_GETWORKAREA ----------------------------------------------------
wa = wt.RECT()
u.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)
print(f"SPI_GETWORKAREA: ({wa.left}, {wa.top}, {wa.right}, {wa.bottom})  "
      f"size={wa.right-wa.left}x{wa.bottom-wa.top}")

# --- monitor enumeration (real pixels for a DPI-aware process) ---------
class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

MONITOR_DEFAULTTONEAREST = 2
hwnd = u.GetForegroundWindow()
print(f"foreground hwnd={hwnd}")


def cb(hmon, _l):
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if u.GetMonitorInfoW(hmon, ctypes.byref(info)):
        m = info.rcMonitor
        w = info.rcWork
        print(f"  monitor: physical=({m.left},{m.top},{m.right},{m.bottom}) "
              f"work=({w.left},{w.top},{w.right},{w.bottom}) "
              f"work_size={w.right-w.left}x{w.bottom-w.top}")
    return True


cbf = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HMONITOR, wt.LPARAM)(cb)
u.EnumDisplayMonitors(None, None, cbf, None)

# --- every visible top-level window with its rect and DWM frame ---------
print("visible top-level windows:")


def cb2(h, _l):
    if not u.IsWindowVisible(h):
        return True
    n = u.GetWindowTextLengthW(h)
    if not n:
        return True
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, buf, n + 1)
    r = wt.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    fr = wt.RECT()
    has_frame = dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(fr), ctypes.sizeof(fr)) == 0
    frame = (fr.left, fr.top, fr.right, fr.bottom) if has_frame else None
    print(f"  hwnd={h} title={buf.value!r}")
    print(f"      GetWindowRect={r.left},{r.top},{r.right},{r.bottom} "
          f"(size {r.right-r.left}x{r.bottom-r.top})")
    print(f"      DWM frame     ={frame}")
    return True


cbf2 = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb2)
u.EnumWindows(cbf2, None)
"""External high-frequency observer for window state transitions.

Runs in its OWN process so it cannot perturb the target application, and
samples the target window's state fast enough to catch a transient
restore-then-re-maximize sequence that a slow poll would miss.

Usage:
    python tools/observe_window_state.py --hwnd <hwnd> --seconds 20 \
        [--label notepad] [--out logs/observe_notepad.log]
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import time
from pathlib import Path

u = ctypes.windll.user32
u.GetWindowRect.restype = wt.BOOL
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u.GetWindowPlacement.restype = wt.BOOL
u.GetWindowPlacement.argtypes = [wt.HWND, ctypes.POINTER(_ := type("WP", (ctypes.Structure,), {
    "_fields_": [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT),
                 ("ptMinPosition", type("PT", (ctypes.Structure,), {
                     "_fields_": [("x", wt.LONG), ("y", wt.LONG)]})),
                 ("ptMaxPosition", type("PT", (ctypes.Structure,), {
                     "_fields_": [("x", wt.LONG), ("y", wt.LONG)]})),
                 ("rcNormalPosition", type("RC", (ctypes.Structure,), {
                     "_fields_": [("left", wt.LONG), ("top", wt.LONG),
                                 ("right", wt.LONG), ("bottom", wt.LONG)]}))]}))]
u.IsWindowVisible.restype = wt.BOOL
u.IsWindowVisible.argtypes = [wt.HWND]
u.IsIconic.restype = wt.BOOL
u.IsIconic.argtypes = [wt.HWND]
u.IsZoomed.restype = wt.BOOL
u.IsZoomed.argtypes = [wt.HWND]
u.IsWindow.restype = wt.BOOL
u.IsWindow.argtypes = [wt.HWND]
u.GetWindowThreadProcessId.restype = wt.DWORD
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
u.GetForegroundWindow.restype = wt.HWND

# IsWindowArranged (Windows 11+). Absent on older builds.
try:
    u.IsWindowArranged.restype = wt.BOOL
    u.IsWindowArranged.argtypes = [wt.HWND]
    _HAS_IS_WINDOW_ARRANGED = True
except AttributeError:
    _HAS_IS_WINDOW_ARRANGED = False

dwm = ctypes.windll.dwmapi
dwm.DwmGetWindowAttribute.restype = ctypes.c_long


def sample(hwnd: int) -> dict:
    h = wt.HWND(hwnd)
    if not u.IsWindow(h):
        return {"gone": True}

    pid = wt.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))

    r = wt.RECT()
    rect = None
    if u.GetWindowRect(h, ctypes.byref(r)):
        rect = (r.left, r.top, r.right, r.bottom)

    wp = _()
    wp.length = ctypes.sizeof(wp)
    placement = None
    normal = None
    show_cmd = None
    if u.GetWindowPlacement(h, ctypes.byref(wp)):
        placement = True
        show_cmd = int(wp.showCmd)
        n = wp.rcNormalPosition
        normal = (n.left, n.top, n.right, n.bottom)

    frame = None
    fr = wt.RECT()
    if dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(fr), ctypes.sizeof(fr)) == 0:
        frame = (fr.left, fr.top, fr.right, fr.bottom)

    fg = int(u.GetForegroundWindow() or 0)

    return {
        "pid": int(pid.value),
        "rect": rect,
        "frame": frame,
        "showCmd": show_cmd,
        "normal": normal,
        "visible": bool(u.IsWindowVisible(h)),
        "iconic": bool(u.IsIconic(h)),
        "zoomed": bool(u.IsZoomed(h)),
        "arranged": bool(u.IsWindowArranged(h)) if _HAS_IS_WINDOW_ARRANGED else None,
        "is_foreground": fg == hwnd,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hwnd", type=int, required=True)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--interval", type=float, default=0.005)
    ap.add_argument("--label", default="target")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    out_path = Path(args.out) if args.out else None
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)

    def emit(rec: dict) -> None:
        line = json.dumps(rec)
        if out_path:
            with out_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        else:
            print(line, flush=True)

    t0 = time.monotonic()
    deadline = t0 + args.seconds
    prev = None
    emit({"event": "observe_start", "hwnd": args.hwnd, "label": args.label,
          "t": round(time.monotonic() - t0, 4)})

    while time.monotonic() < deadline:
        now = round(time.monotonic() - t0, 4)
        s = sample(args.hwnd)
        s["t"] = now
        # Only record CHANGES so transitions are unambiguous.
        key = (s.get("rect"), s.get("showCmd"), s.get("zoomed"), s.get("iconic"),
               s.get("arranged"), s.get("visible"), s.get("is_foreground"))
        if key != prev:
            emit({"event": "state", **s})
            prev = key
        time.sleep(args.interval)

    emit({"event": "observe_end", "t": round(time.monotonic() - t0, 4)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
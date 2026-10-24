"""Reproduce the docking behaviour and capture a time-sequenced trace.

Starts a real application window, runs the real JARVIS activation
component, and samples the target window's state from a SEPARATE process
so the observation cannot influence what is observed.

The trace distinguishes the possible causes the task lists:
  1. the window never leaves maximized/snapped;
  2. the window is restored and then re-maximized;
  3. the window is restored but another operation moves it;
  4. the window is correct and only frame/DPI geometry looks wrong.

Usage:
    python tools/trace_docking.py --app notepad.exe --seconds 25
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
u = ctypes.windll.user32
u.GetWindowRect.restype = wt.BOOL
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u.GetWindowPlacement.restype = wt.BOOL
u.GetWindowPlacement.argtypes = None
u.GetWindowThreadProcessId.restype = wt.DWORD
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
u.IsWindowVisible.restype = wt.BOOL
u.IsWindowVisible.argtypes = [wt.HWND]
u.IsIconic.restype = wt.BOOL
u.IsIconic.argtypes = [wt.HWND]
u.IsZoomed.restype = wt.BOOL
u.IsZoomed.argtypes = [wt.HWND]
u.IsWindow.restype = wt.BOOL
u.IsWindow.argtypes = [wt.HWND]
u.GetForegroundWindow.restype = wt.HWND
u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
dwm = ctypes.windll.dwmapi

try:
    u.IsWindowArranged.restype = wt.BOOL
    u.IsWindowArranged.argtypes = [wt.HWND]
    HAS_ARRANGED = True
except AttributeError:
    HAS_ARRANGED = False

SW_SHOWMAXIMIZED = 3


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG),
                ("right", wt.LONG), ("bottom", wt.LONG)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT),
                ("ptMinPosition", POINT), ("ptMaxPosition", POINT),
                ("rcNormalPosition", RECT)]


def find_window(exe: str, timeout: float = 15.0,
                pid: int | None = None) -> int | None:
    """Find the main window of a running process by executable name.

    When ``pid`` is given, only that process is considered, so a leftover
    instance of the same application cannot be mistaken for the one under
    test.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        pids = set()
        if pid is not None:
            pids.add(int(pid))
        else:
            out = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {exe}", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=30)
            for line in out.stdout.splitlines():
                parts = [p.strip('"') for p in line.split('","')]
                if len(parts) >= 2 and parts[1].isdigit():
                    pids.add(int(parts[1]))
        if pids:
            found: list[int] = []

            def cb(hwnd, _l):
                pid = wt.DWORD()
                u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if int(pid.value) in pids and u.IsWindowVisible(hwnd) \
                        and u.GetWindowTextLengthW(hwnd) > 0:
                    found.append(int(hwnd))
                return True

            cbf = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb)
            u.EnumWindows(cbf, 0)
            if found:
                return found[0]
        time.sleep(0.3)
    return None


def snapshot(hwnd: int) -> dict:
    h = wt.HWND(hwnd)
    if not u.IsWindow(h):
        return {"gone": True}
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    r = wt.RECT()
    rect = None
    if u.GetWindowRect(h, ctypes.byref(r)):
        rect = [r.left, r.top, r.right, r.bottom]
    fr = wt.RECT()
    frame = None
    if dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(fr), ctypes.sizeof(fr)) == 0:
        frame = [fr.left, fr.top, fr.right, fr.bottom]
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(wp)
    show_cmd = normal = None
    if u.GetWindowPlacement(h, ctypes.byref(wp)):
        show_cmd = int(wp.showCmd)
        n = wp.rcNormalPosition
        normal = [n.left, n.top, n.right, n.bottom]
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
        "arranged": bool(u.IsWindowArranged(h)) if HAS_ARRANGED else None,
        "foreground": fg == hwnd,
    }


def work_area() -> list:
    wa = wt.RECT()
    u.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)
    return [wa.left, wa.top, wa.right, wa.bottom]


def overlay_port() -> int | None:
    f = ROOT / "data" / "overlay_port.json"
    if not f.exists():
        return None
    try:
        return int(json.loads(f.read_text(encoding="utf-8"))["port"])
    except Exception:
        return None


def overlay_state() -> dict | None:
    port = overlay_port()
    if not port:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def overlay_geometry() -> dict | None:
    port = overlay_port()
    if not port:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/geometry", timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="notepad.exe")
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--out", default="logs/docking_trace.jsonl")
    args = ap.parse_args()

    out_path = ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    def emit(rec: dict) -> None:
        with out_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")

    t0 = time.monotonic()

    def el() -> float:
        return round(time.monotonic() - t0, 4)

    # 1. Start the application and maximize it.
    #    Close any leftover instance first so the tracked foreground window
    #    is never a stale one.
    subprocess.run(["taskkill", "/F", "/IM", args.app],
                   capture_output=True, text=True)
    time.sleep(0.5)
    proc = subprocess.Popen([args.app])
    hwnd = find_window(args.app, pid=proc.pid)
    if not hwnd:
        emit({"event": "error", "reason": "no window found"})
        return 1
    u.ShowWindow(wt.HWND(hwnd), SW_SHOWMAXIMIZED)
    time.sleep(1.0)

    # Bring the target to the foreground so the arrangement targets it.
    # Windows blocks SetForegroundWindow from a background process, so a
    # real click is used (the same approach the sibling tools use).
    _click_to_foreground(hwnd)
    time.sleep(0.6)

    emit({"event": "app_started", "hwnd": hwnd, "pid": proc.pid,
          "t": el(), "work_area": work_area(),
          "snapshot": snapshot(hwnd)})

    # 2. Start the observer in a separate process.
    obs = subprocess.Popen(
        [sys.executable, str(ROOT / "tools" / "observe_window_state.py"),
         "--hwnd", str(hwnd), "--seconds", str(args.seconds),
         "--label", args.app,
         "--out", str((ROOT / "logs") / f"observe_{args.app}.jsonl")],
        cwd=str(ROOT))
    time.sleep(0.5)

    # 3. Start the real activation component.
    bat = ROOT / "start_jarvis_activation.bat"
    with (ROOT / "logs" / "_trace_bat.txt").open("w", encoding="utf-8") as fh:
        subprocess.run(["cmd.exe", "/c", str(bat)], stdout=fh,
                       stderr=subprocess.STDOUT, timeout=120)
    time.sleep(3.0)

    emit({"event": "activation_started", "t": el(),
          "overlay_port": overlay_port(), "overlay_state": overlay_state()})

    # 4. Press Ctrl+Space and watch.
    emit({"event": "hotkey_pressed", "t": el(),
          "snapshot": snapshot(hwnd)})
    _send_ctrl_space()

    deadline = time.time() + args.seconds
    last = None
    while time.time() < deadline:
        s = snapshot(hwnd)
        key = (str(s.get("rect")), s.get("showCmd"), s.get("zoomed"),
               s.get("arranged"), s.get("visible"), s.get("foreground"))
        if key != last:
            emit({"event": "app_state", "t": el(), **s,
                  "overlay_state": overlay_state(),
                  "overlay_geometry": overlay_geometry()})
            last = key
        st = overlay_state()
        if st and st.get("open"):
            pass
        time.sleep(0.05)

    # 5. Press Ctrl+Space again to close.
    emit({"event": "hotkey_pressed_2", "t": el()})
    _send_ctrl_space()
    time.sleep(2.0)
    emit({"event": "final", "t": el(), "snapshot": snapshot(hwnd),
          "overlay_state": overlay_state()})

    try:
        obs.wait(timeout=10)
    except Exception:
        obs.kill()

    try:
        proc.terminate()
    except Exception:
        pass

    print(f"trace written to {out_path}")
    print(f"observer log: {ROOT / 'logs' / f'observe_{args.app}.jsonl'}")
    return 0


def _click_to_foreground(hwnd: int) -> None:
    """Click the target window so it really is the foreground window."""
    r = wt.RECT()
    if not u.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r)):
        return
    x = (r.left + r.right) // 2
    y = (r.top + r.bottom) // 2
    try:
        u.SetCursorPos(int(x), int(y))
        time.sleep(0.1)
        u.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
        time.sleep(0.05)
        u.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP
    except Exception:
        pass


def _send_ctrl_space() -> None:
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class KI(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD),
                    ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                    ("dwExtraInfo", ULONG_PTR)]

    class U(ctypes.Union):
        _fields_ = [("ki", KI), ("pad", ctypes.c_ubyte * 32)]

    class I(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", U)]

    def send(vk: int, up: bool = False) -> None:
        ev = I()
        ev.type = 1
        ev.u.ki = KI(wVk=vk, wScan=0, dwFlags=0x0002 if up else 0,
                      time=0, dwExtraInfo=0)
        u.SendInput(1, ctypes.byref(ev), ctypes.sizeof(ev))

    send(0xA2)                 # LCtrl down
    time.sleep(0.06)
    send(0x20)                 # Space down
    time.sleep(0.05)
    send(0x20, up=True)        # Space up
    time.sleep(0.06)
    send(0xA2, up=True)        # LCtrl up


if __name__ == "__main__":
    raise SystemExit(main())
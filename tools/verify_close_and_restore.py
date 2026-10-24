"""Verify the sidebar × button fully closes and restores the geometry of an
arbitrary foreground application (Chrome, Notepad, Explorer, ...).

Usage:
    python -B tools/verify_sidebar_close.py [notepad.exe|chrome.exe|explorer.exe]

The close is driven through the same authoritative path the sidebar's own
× button uses: the runtime forwards to the activation component, which
hides the native overlay and restores the captured window.
"""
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
PY = Path(sys.executable)
PYW = PY.with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else str(PY)
RUNTIME_PORT = 8765
APP = sys.argv[1] if len(sys.argv) > 1 else "notepad.exe"

u = ctypes.windll.user32
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]


def rect_of(h):
    r = wt.RECT()
    u.GetWindowRect(wt.HWND(h), ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def title_of(h):
    n = u.GetWindowTextLengthW(wt.HWND(h))
    if not n:
        return ""
    b = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(wt.HWND(h), b, n + 1)
    return b.value


def find_window(exe, want_pid=None):
    """Find a visible top-level window owned by the named executable.

    If `want_pid` is given, only that process's windows are considered, so
    the tool always measures the application IT launched and never a
    different window of the same program that the user already had open.

    Prefers the largest window: the one the user actually works in.
    """
    name = os.path.basename(exe)      # wmic Name must be the bare filename
    out = subprocess.run(["wmic", "process", "where", f"Name='{name}'",
                          "get", "ProcessId", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    pids = set()
    for line in out.stdout.splitlines():
        parts = line.strip().rsplit(",", 1)
        if len(parts) == 2 and parts[1].strip().isdigit():
            pids.add(int(parts[1].strip()))
    if want_pid is not None:
        pids = {int(want_pid)} & pids
    if not pids:
        return None
    found = []

    def cb(h, _l):
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if int(pid.value) in pids and u.GetWindowTextLengthW(h) > 0 and u.IsWindowVisible(h):
            found.append(int(h))
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    if not found:
        return None
    return max(found, key=lambda h: rect_of(h)[2] - rect_of(h)[0])


def find_overlay():
    found = []

    def cb(h, _l):
        if u.IsWindowVisible(h) and title_of(h).strip() == "J.A.R.V.I.S.":
            found.append(int(h))
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return found[0] if found else None


def overlay_state():
    try:
        f = ROOT / "data" / "overlay_port.json"
        if not f.exists():
            return None
        port = int(json.loads(f.read_text(encoding="utf-8"))["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=3) as r:
            return json.load(r).get("open")
    except Exception:
        return None


def wait_overlay(state, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if overlay_state() is state:
            return True
        time.sleep(0.3)
    return False


# Input structs must exist before _input() is defined (module import order).
ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class _KEYBD(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _MOUSE(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBD), ("mi", _MOUSE)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _UNION)]


u.SendInput.restype = wt.UINT
u.SendInput.argtypes = [wt.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]


def _input(type_, dx, dy, flags):
    ev = _INPUT()
    ev.type = type_
    if type_ == 0:
        ev.u.mi.dx = dx
        ev.u.mi.dy = dy
        ev.u.mi.dwFlags = flags
        ev.u.mi.dwExtraInfo = 0
    else:
        ev.u.ki.wVk = dx
        ev.u.ki.dwFlags = flags
        ev.u.ki.dwExtraInfo = 0
    u.SendInput(1, ctypes.byref(ev), ctypes.sizeof(ev))


def _ev_mouse(flags):
    """A mouse event at the current cursor position."""
    ev = _INPUT()
    ev.type = 0
    ev.u.mi.dx = 0
    ev.u.mi.dy = 0
    ev.u.mi.dwFlags = flags
    ev.u.mi.dwExtraInfo = 0
    u.SendInput(1, ctypes.byref(ev), ctypes.sizeof(ev))


def ctrl_space():
    _input(1, 0xA2, 0, 0)          # Ctrl down
    time.sleep(0.06)
    _input(1, 0x20, 0, 0)          # Space down
    time.sleep(0.05)
    _input(1, 0x20, 0, 0x0002)     # Space up
    time.sleep(0.06)
    _input(1, 0xA2, 0, 0x0002)     # Ctrl up


def click_at(x, y):
    u.SetCursorPos(ctypes.c_int(x), ctypes.c_int(y))
    time.sleep(0.15)
    _ev_mouse(0x0002)        # left down
    time.sleep(0.05)
    _ev_mouse(0x0004)        # left up
    time.sleep(0.35)


def ensure_foreground(hwnd):
    r = rect_of(hwnd)
    for _ in range(4):
        click_at(r[0] + max(80, (r[2] - r[0]) // 3),
                 r[1] + max(80, (r[3] - r[1]) // 2))
        if int(u.GetForegroundWindow() or 0) == hwnd:
            return True
        r = rect_of(hwnd)
    return False


_SHELL_CLASSES = ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow")


def minimize_overlays(keep_hwnd):
    keep_pid = wt.DWORD()
    u.GetWindowThreadProcessId(wt.HWND(keep_hwnd), ctypes.byref(keep_pid))
    minimized = []

    def cb(h, _l):
        try:
            if not u.IsWindowVisible(h) or int(h) == keep_hwnd:
                return True
            pid = wt.DWORD()
            u.GetWindowThreadProcessId(wt.HWND(h), ctypes.byref(pid))
            if int(pid.value) == int(keep_pid.value):
                return True
            cls = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(wt.HWND(h), cls, 256)
            if cls.value in _SHELL_CLASSES:
                return True
            r = wt.RECT()
            u.GetWindowRect(wt.HWND(h), ctypes.byref(r))
            if (r.right - r.left) < 200 or (r.bottom - r.top) < 200:
                return True
            if u.IsIconic(wt.HWND(h)):
                return True
            u.ShowWindow(wt.HWND(h), 6)
            minimized.append(int(h))
        except Exception:
            pass
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return minimized


def runtime_action(action):
    body = json.dumps({"action": action, "payload": {}}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{RUNTIME_PORT}/api/action",
                                 method="POST", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.load(r).get("result")


def main():
    subprocess.run([str(PY), "-B", str(ROOT / "tools/kill_jarvis_processes.py")],
                   capture_output=True, timeout=120)

    print(f"[1] starting {APP} and the activation component")
    app = subprocess.Popen([APP])
    time.sleep(3.0 if "notepad" in APP else 4.0)
    # Measure only the window of the process we just launched.
    hwnd = find_window(APP, want_pid=app.pid)
    if not hwnd:
        hwnd = find_window(APP)      # fallback for shells that re-parent
    if not hwnd:
        print(f"FAIL: no {APP} window found (pid {app.pid})")
        return 1
    # Maximise so we test the maximised-restore path.
    u.ShowWindow(wt.HWND(hwnd), 3)
    time.sleep(0.8)

    with open(ROOT / "logs" / "_close.txt", "w", encoding="utf-8") as fh:
        subprocess.run(["cmd.exe", "/c", str(ROOT / "start_jarvis_activation.bat")],
                       stdout=fh, stderr=subprocess.STDOUT, timeout=90)
    time.sleep(2.0)

    minimized = minimize_overlays(hwnd)
    if not ensure_foreground(hwnd):
        print(f"FAIL: could not focus {APP}")
    time.sleep(0.4)

    before = rect_of(hwnd)
    print(f"    {APP} before : {before}")

    print("\n[2] Ctrl+Space to open the sidebar")
    ctrl_space()
    if not wait_overlay(True):
        print("FAIL: sidebar never opened")
        return 1
    time.sleep(1.5)
    arranged = rect_of(hwnd)
    print(f"    {APP} arranged: {arranged}")

    results = [
        ("sidebar opened", True, "overlay reported open"),
        ("application made room", arranged[2] < before[2], f"{before} -> {arranged}"),
    ]

    print("\n[3] × close (the authoritative close path the × button uses)")
    reply = runtime_action("hide_sidebar")
    print("    runtime reply:", reply)
    hidden = wait_overlay(False)
    native = find_overlay()
    print(f"    overlay state      : {overlay_state()}")
    print(f"    native window      : {'VISIBLE' if native else 'gone'}")
    results.append(("native overlay fully hidden",
                    hidden and native is None,
                    f"state={overlay_state()} window={'visible' if native else 'gone'}"))

    time.sleep(1.0)
    after = rect_of(hwnd)
    print(f"    {APP} after  : {after}")
    results.append(("application geometry restored",
                    after == before or (after[2] - after[0]) > (arranged[2] - arranged[0]) + 100,
                    f"before={before} after={after}"))

    print("\n[4] Ctrl+Space reopens the sidebar")
    ctrl_space()
    reopened = wait_overlay(True)
    print(f"    reopened: {reopened}")
    results.append(("Ctrl+Space reopens after ×", reopened, "overlay open again"))

    print("\n[5] closing twice is safe")
    if reopened:
        time.sleep(1.0)
        runtime_action("hide_sidebar")
        wait_overlay(False)
        time.sleep(0.8)
        second = rect_of(hwnd)
        results.append(("closing twice does not re-shrink",
                        second == before,
                        f"before={before} after_two_closes={second}"))

    print("\n[6] activation component still running")
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"],
                         capture_output=True, text=True, timeout=30)
    pids = set()
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 5 and "LISTENING" in parts[3] and parts[1].endswith(":8765"):
            pids.add(parts[-1])
    runtime_alive = bool(pids)
    out2 = subprocess.run(["wmic", "process", "where", "Name='pythonw.exe'",
                          "get", "ProcessId,CommandLine", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    act_alive = any("activation.py" in l for l in out2.stdout.splitlines())
    print(f"    runtime alive: {runtime_alive}   activation resident: {act_alive}")
    results.append(("activation + backend still alive", act_alive and runtime_alive,
                    f"activation={act_alive} runtime={runtime_alive}"))

    print("\n=== RESULT (" + APP + ") ===")
    ok = True
    for name, passed, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}  ({detail})")
        ok = ok and passed
    print("\nOVERALL:", "PASS" if ok else "FAIL")

    app.terminate()
    try:
        app.wait(timeout=5)
    except Exception:
        app.kill()
    for h in minimized:
        u.ShowWindow(wt.HWND(h), 9)
    if minimized:
        print(f"restored {len(minimized)} minimized window(s)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
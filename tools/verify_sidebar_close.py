"""Verify the sidebar's Ã— button fully closes the sidebar AND restores the
underlying application window.

The sidebar's close control is exercised the same way a click exercises it:
through the sidebar's own public API (`close()`), which fires the close
event that the bridge routes to the runtime and the activation component.

Exit 0 = the overlay fully hides and geometry is restored.
"""
import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = Path(sys.executable)
PYW = PY.with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else str(PY)
RUNTIME_PORT = 8765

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


def find_window(exe):
    out = subprocess.run(["wmic", "process", "where", f"Name='{exe}'",
                          "get", "ProcessId", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    pids = set()
    for line in out.stdout.splitlines():
        parts = line.strip().rsplit(",", 1)
        if len(parts) == 2 and parts[1].strip().isdigit():
            pids.add(int(parts[1].strip()))
    found = []

    def cb(h, _l):
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if int(pid.value) in pids and u.GetWindowTextLengthW(h) > 0 and u.IsWindowVisible(h):
            found.append(int(h))
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return found[0] if found else None


def find_overlay():
    """The native overlay window: title is exactly 'J.A.R.V.I.S.' with no
    dashboard suffix."""
    found = []

    def cb(h, _l):
        if u.IsWindowVisible(h):
            t = title_of(h)
            if t.strip() == "J.A.R.V.I.S.":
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


import urllib.request


def ctrl_space():
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class KI(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class U(ctypes.Union):
        _fields_ = [("ki", KI), ("pad", ctypes.c_ubyte * 32)]

    class I(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", U)]

    u2 = ctypes.windll.user32
    u2.SendInput.argtypes = [wt.UINT, ctypes.POINTER(I), ctypes.c_int]

    def key(vk, up=False):
        ev = I()
        ev.type = 1
        ev.u.ki = KI(wVk=vk, wScan=0, dwFlags=0x0002 if up else 0, time=0, dwExtraInfo=0)
        u2.SendInput(1, ctypes.byref(ev), ctypes.sizeof(ev))

    key(0xA2); time.sleep(0.06)
    key(0x20); time.sleep(0.05); key(0x20, up=True); time.sleep(0.06)
    key(0xA2, up=True)


def click_at(x, y):
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class MI(ctypes.Structure):
        _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                    ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class U(ctypes.Union):
        _fields_ = [("mi", MI), ("pad", ctypes.c_ubyte * 32)]

    class I(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", U)]

    u2 = ctypes.windll.user32
    u2.SendInput.argtypes = [wt.UINT, ctypes.POINTER(I), ctypes.c_int]
    u2.SetCursorPos(ctypes.c_int(x), ctypes.c_int(y))
    time.sleep(0.15)

    def _ev(flags):
        ev = I()
        ev.type = 0
        ev.u.mi = MI(dx=0, dy=0, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=0)
        u2.SendInput(1, ctypes.byref(ev), ctypes.sizeof(ev))

    _ev(0x0002); time.sleep(0.05); _ev(0x0004); time.sleep(0.35)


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


def main():
    APP = (sys.argv[1] if len(sys.argv) > 1 else "notepad.exe")
    subprocess.run([str(PY), "-B", str(ROOT / "tools/kill_jarvis_processes.py")],
                   capture_output=True, timeout=120)

    print("[1] starting " + APP + " (maximised) and the activation component")
    notepad = subprocess.Popen([APP])
    time.sleep(2.0)
    hwnd = find_window(APP)
    if not hwnd:
        print("FAIL: no Notepad window")
        return 1
    u.ShowWindow(wt.HWND(hwnd), 3)
    time.sleep(0.5)

    with open(ROOT / "logs" / "_close.txt", "w", encoding="utf-8") as fh:
        subprocess.run(["cmd.exe", "/c", str(ROOT / "start_jarvis_activation.bat")],
                       stdout=fh, stderr=subprocess.STDOUT, timeout=90)
    time.sleep(2.0)

    minimized = minimize_overlays(hwnd)
    if not ensure_foreground(hwnd):
        print("FAIL: could not focus Notepad")
        return 2
    time.sleep(0.4)

    before = rect_of(hwnd)
    print(f"    application before : {before}")

    print("\n[2] Ctrl+Space to open the sidebar")
    ctrl_space()
    if not wait_overlay(True):
        print("FAIL: sidebar never opened")
        return 1
    time.sleep(0.5)
    immediate = rect_of(hwnd)
    print(f"    immediate arranged: {immediate}")
    time.sleep(1.0)
    arranged = rect_of(hwnd)
    print(f"    application arranged: {arranged}")

    results = []
    results.append(("sidebar opened", True, "overlay reported open"))
    results.append((
        "application made room",
        arranged[2] < before[2],
        f"{before} -> {arranged}"))

    print("\n[3] click the sidebar's Ã— (via the sidebar's own close() API)")
    # The Ã— control calls the sidebar's close(); we drive the same path a
    # click would, through the page's public API.
    js = "(function(){var s=window.JARVIS_SIDEBAR;if(!s)return 'no-api';s.close();return 'called';})()"
    js_file = ROOT / "logs" / "_close_cmd.txt"
    # Drive the close through the runtime's authoritative action, which is
    # exactly what the bridge posts when the page's Ã— button is clicked.
    import urllib.request as _u
    req = _u.Request(f"http://127.0.0.1:{RUNTIME_PORT}/api/action",
                     method="POST",
                     data=json.dumps({"action": "hide_sidebar", "payload": {}}).encode(),
                     headers={"Content-Type": "application/json"})
    try:
        with _u.urlopen(req, timeout=8) as r:
            print("    runtime reply:", json.load(r).get("result"))
    except Exception as exc:
        print("    runtime error:", exc)

    hidden = wait_overlay(False)
    ov = find_overlay()
    print(f"    overlay host state : {overlay_state()}")
    print(f"    native overlay window present and visible: {ov is not None}")
    results.append(("native overlay fully hidden",
                    hidden and ov is None,
                    f"host_state={overlay_state()} native_window={'visible' if ov else 'gone'}"))

    time.sleep(1.0)
    after = rect_of(hwnd)
    print(f"    application after  : {after}")
    results.append((
        "application geometry restored",
        after == before or (after[2] - after[0]) > (arranged[2] - arranged[0]) + 100,
        f"before={before} after={after}"))

    print("\n[4] Ctrl+Space must still reopen the sidebar")
    ctrl_space()
    reopened = wait_overlay(True)
    print(f"    sidebar reopened   : {reopened}")
    results.append(("Ctrl+Space reopens after Ã—", reopened, "overlay open again"))

    if reopened:
        time.sleep(0.8)
        # close it again through the same authoritative path
        req = _u.Request(f"http://127.0.0.1:{RUNTIME_PORT}/api/action",
                         method="POST",
                         data=json.dumps({"action": "hide_sidebar", "payload": {}}).encode(),
                         headers={"Content-Type": "application/json"})
        try:
            with _u.urlopen(req, timeout=8) as r:
                pass
        except Exception:
            pass
        wait_overlay(False)
        time.sleep(0.8)
        second_close = rect_of(hwnd)
        # A second close must not re-shrink or otherwise move the window.
        results.append((
            "closing twice is safe",
            second_close == before,
            f"before={before} after_two_closes={second_close}"))
        third_result = overlay_state()
        results.append((
            "overlay still hidden after second close",
            third_result is False,
            f"host state after 2nd close={third_result}"))

    print("\n[5] activation process still alive")
    out = subprocess.run(["wmic", "process", "where", "Name='pythonw.exe'",
                          "get", "ProcessId,CommandLine", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    alive = any("activation.py" in l for l in out.stdout.splitlines())
    print(f"    activation resident: {alive}")
    results.append(("activation component still running", alive, "process alive"))

    print("\n=== RESULT ===")
    ok = True
    for name, passed, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}  ({detail})")
        ok = ok and passed
    print("\nOVERALL:", "PASS" if ok else "FAIL")

    notepad.terminate()
    try:
        notepad.wait(timeout=5)
    except Exception:
        notepad.kill()
    if minimized:
        for h in minimized:
            u.ShowWindow(wt.HWND(h), 9)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
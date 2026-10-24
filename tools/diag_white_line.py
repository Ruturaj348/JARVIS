"""Locate the sidebar's native window and sample pixels across its full width
plus the boundary, to find where (and whether) the white line is."""
import json
import subprocess
import sys
import time
from pathlib import Path

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parents[1]
PY = Path(sys.executable)
PYW = PY.with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else str(PY)


def ctrl_space():
    import ctypes
    import ctypes.wintypes as wt
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class KI(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class U(ctypes.Union):
        _fields_ = [("ki", KI), ("pad", ctypes.c_ubyte * 32)]

    class I(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", U)]

    u = ctypes.windll.user32
    u.SendInput.argtypes = [wt.UINT, ctypes.POINTER(I), ctypes.c_int]
    u.SendInput.restype = wt.UINT

    def key(vk, up=False):
        x = I()
        x.type = 1
        x.u.ki = KI(wVk=vk, wScan=0, dwFlags=0x0002 if up else 0, time=0, dwExtraInfo=0)
        u.SendInput(1, ctypes.byref(x), ctypes.sizeof(x))

    key(0xA2); time.sleep(0.06)
    key(0x20); time.sleep(0.05); key(0x20, up=True); time.sleep(0.06)
    key(0xA2, up=True)


def find_window(generic=False):
    """Enumerate ALL windows whose title mentions JARVIS, visible or not."""
    import ctypes
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    found = []

    def cb(hwnd, _l):
        n = u.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            if "jarvis" in buf.value.lower():
                r = rect_of(int(hwnd))
                style = u.GetWindowLongW(wt.HWND(hwnd), -16)
                exstyle = u.GetWindowLongW(wt.HWND(hwnd), -20)
                found.append((int(hwnd), buf.value, r,
                              bool(u.IsWindowVisible(hwnd)), style, exstyle))
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return found


def rect_of(hwnd):
    import ctypes
    import ctypes.wintypes as wt

    class R(ctypes.Structure):
        _fields_ = [("left", wt.LONG), ("top", wt.LONG),
                    ("right", wt.LONG), ("bottom", wt.LONG)]

    u = ctypes.windll.user32
    r = R()
    u.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def overlay_state():
    try:
        import urllib.request
        f = ROOT / "data" / "overlay_port.json"
        port = int(json.loads(f.read_text(encoding="utf-8"))["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=3) as r:
            return json.load(r).get("open")
    except Exception:
        return None


def overlay_geometry():
    try:
        import urllib.request
        f = ROOT / "data" / "overlay_port.json"
        port = int(json.loads(f.read_text(encoding="utf-8"))["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/geometry", timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def wait_overlay(state, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if overlay_state() is state:
            return True
        time.sleep(0.3)
    return False


def main():
    subprocess.run([str(PY), "-B", str(ROOT / "tools/kill_jarvis_processes.py")],
                   capture_output=True, timeout=120)

    notepad = subprocess.Popen(["notepad.exe"])
    time.sleep(2.0)
    import ctypes
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    out = subprocess.run(["wmic", "process", "where", "Name='notepad.exe'",
                          "get", "ProcessId", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    pids = set()
    for line in out.stdout.splitlines():
        p = line.strip().rsplit(",", 1)
        if len(p) == 2 and p[1].strip().isdigit():
            pids.add(int(p[1].strip()))
    np_hwnd = None

    def cb(hwnd, _l):
        nonlocal np_hwnd
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) in pids and u.GetWindowTextLengthW(hwnd) > 0 and u.IsWindowVisible(hwnd):
            np_hwnd = int(hwnd)
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    u.ShowWindow(wt.HWND(np_hwnd), 3)
    time.sleep(0.5)
    u.SetForegroundWindow(wt.HWND(np_hwnd))
    time.sleep(0.5)

    with open(ROOT / "logs" / "_wl2.txt", "w", encoding="utf-8") as fh:
        subprocess.run(["cmd.exe", "/c", str(ROOT / "start_jarvis_activation.bat")],
                       stdout=fh, stderr=subprocess.STDOUT, timeout=90)
    time.sleep(2.0)
    ctrl_space()
    wait_overlay(True)
    time.sleep(2.5)

    sb = find_window()
    print("JARVIS windows (hwnd, title, rect, visible, style, exstyle):")
    for hwnd, title, r, vis, style, exstyle in sb:
        print(f"  hwnd={hwnd} title={title!r} rect={r} visible={vis}")
        print(f"      style=0x{style:08x} exstyle=0x{exstyle:08x}")
    print("overlay /geometry:", overlay_geometry())
    print("notepad rect:", rect_of(np_hwnd))

    # Enumerate ALL top-level windows so we can find the overlay regardless
    # of whether its title is set.
    print("\n--- all visible top-level windows (rect + title) ---")

    def cb_all(hwnd, _l):
        try:
            import ctypes
            import ctypes.wintypes as wt
            u2 = ctypes.windll.user32
            if u2.IsWindowVisible(hwnd) and u2.GetWindowTextLengthW(hwnd) > 0:
                n = u2.GetWindowTextLengthW(hwnd)
                buf = ctypes.create_unicode_buffer(n + 1)
                u2.GetWindowTextW(hwnd, buf, n + 1)
                r = rect_of(int(hwnd))
                w, h = r[2] - r[0], r[3] - r[1]
                if 200 <= w <= 500 and h >= 400:      # sidebar-sized
                    print(f"    hwnd={int(hwnd)} rect={r} size={w}x{h} title={buf.value!r}")
        except Exception:
            pass
        return True

    import ctypes
    import ctypes.wintypes as wt
    ctypes.windll.user32.EnumWindows(
        ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb_all), 0)

    shot = ImageGrab.grab(all_screens=True)
    print("screenshot size:", shot.size)
    shot.save(str(ROOT / "logs" / "sidebar_capture.png"))
    print("saved: logs/sidebar_capture.png")

    # Coarse map of the sidebar band: 1140..1560 x 0..860 every 40px.
    print("\n--- coarse brightness map (1140..1560 x 0..860, step 40) ---")
    print("      " + "".join(f"{x:>4d}" for x in range(1140, 1561, 80)))
    for y in range(0, 861, 80):
        row = []
        for x in range(1140, 1561, 80):
            try:
                r, g, b = shot.getpixel((x, y))[:3]
                row.append(f"{(r+g+b)//3:4d}")
            except Exception:
                row.append("????")
        print(f"y={y:4d} " + "".join(row))

    # Sample a wide band at several rows.
    rows = [40, 200, 400, 700, 810]
    for y in rows:
        print(f"\n--- row y={y} ---")
        run_start, prev_state = None, None
        for x in range(1140, 1200):
            try:
                r, g, b = shot.getpixel((x, y))[:3]
            except Exception:
                continue
            white = r > 235 and g > 235 and b > 235
            if white and prev_state is not True:
                run_start = x
            if not white and prev_state is True and run_start is not None:
                print(f"   white run {run_start}..{x-1}  (len {x-run_start})")
                run_start = None
            prev_state = white
        if prev_state is True and run_start is not None:
            print(f"   white run {run_start}..1999  (open-ended)")

    # A vertical scan at a fixed x across the sidebar to find its dark area
    print("\n--- column x=1200 (should be inside the sidebar) ---")
    for y in range(0, 1080, 120):
        try:
            print(f"   y={y}: {shot.getpixel((1200, y))[:3]}")
        except Exception:
            pass

    print("\n--- second Ctrl+Space ---")
    ctrl_space()
    wait_overlay(False)
    time.sleep(1.5)
    print("notepad rect after hide:", rect_of(np_hwnd))

    notepad.terminate()
    try:
        notepad.wait(timeout=5)
    except Exception:
        notepad.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
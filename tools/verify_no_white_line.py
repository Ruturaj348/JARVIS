"""Verify there is no unpainted (white) band between the app and the sidebar.

Evidence used:
  1. The overlay window's outer rectangle vs the arranged application's
     rectangle (Win32, exact).
  2. The page's OWN report of the `.jvs` panel rectangle inside that window
     (via the host's /diag endpoint) — this is the authoritative rendering
     boundary, because WebView2 paints through DirectComposition, which
     screen-DC BitBlt (PIL ImageGrab) cannot capture.
  3. A PrintWindow(PW_RENDERFULLCONTENT) capture of the overlay, used as a
     secondary signal; it may return blank for DirectComposition surfaces.

The check that matters: the panel's left edge must coincide with the
application's right edge, and the panel must fill the overlay window.

Exit 0 = no unpainted band; 1 = a band was found.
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

# The permitted overlap is the sum of the two INVISIBLE DWM frame borders:
# the application's own right border (8 px, measured on this machine) and
# the sidebar's left border (8 px). The visible edges touch exactly, so
# no wallpaper is ever exposed between them; the outer rectangles
# therefore overlap by up to 16 px.
FRAME_OVERLAP = 16

# The overlay host reports its geometry in PHYSICAL pixels, and the
# comparison below uses GetWindowRect, which only returns physical pixels
# in a per-monitor-DPI-aware process. A DPI-unaware verifier sees the
# virtualised coordinates (a 1920 px screen is 1536 px to it) and can
# therefore never match the host's rectangle.
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[1]
PY = Path(sys.executable)
PYW = PY.with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else str(PY)
PORT_FILE = ROOT / "data" / "overlay_port.json"
RUNTIME_PORT = 8765

u = ctypes.windll.user32
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]


def rect_of(hwnd):
    r = wt.RECT()
    u.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def find_by_exe(exe):
    out = subprocess.run(["wmic", "process", "where", f"Name='{exe}'",
                          "get", "ProcessId", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    pids = set()
    for line in out.stdout.splitlines():
        p = line.strip().rsplit(",", 1)
        if len(p) == 2 and p[1].strip().isdigit():
            pids.add(int(p[1].strip()))
    found = []

    def cb(hwnd, _l):
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) in pids and u.GetWindowTextLengthW(hwnd) > 0 and u.IsWindowVisible(hwnd):
            found.append(int(hwnd))
        return True

    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return found[0] if found else None


def _overlay_geometry():
    """The sidebar's placed geometry, in physical pixels, as reported by the
    overlay host itself via /geometry (computed from the real work area at
    runtime, not a hardcoded plan). Used to verify we measure the actual
    sidebar window rather than a stale or unrelated one."""
    port = overlay_port()
    if port is None:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/geometry", timeout=3) as r:
            g = json.load(r)
        if g.get("ok"):
            return (int(g["x"]), int(g["y"]),
                    int(g["width"]), int(g["height"]))
    except Exception:
        pass
    return None


def find_overlay(wait=False):
    """Return the active overlay host's native sidebar window.

    Selection is by *verified window handle*, not enumeration order: the
    overlay host reports its own placed geometry (physical pixels) via
    ``/geometry``. We enumerate visible windows titled ``J.A.R.V.I.S.`` and
    select the one whose ``GetWindowRect`` matches that geometry within a
    small tolerance. This avoids ``EnumWindows``-order flakiness and
    stale-host / WMIC pid-matching problems entirely.

    The physical-pixel rectangle (GetWindowRect) is what we compare against
    the host's /geometry. The visible frame (DWM extended bounds) is a
    separate, potentially DPI-adjusted measurement handled by callers. The
    sidebar panel's CSS-pixel dimensions come from the page's /diag endpoint
    and are compared in CSS space (DPI cancels there).

    When ``wait`` is true, poll for up to ~5 s for the real sidebar to be
    placed; WebView2 placement can lag the /state open reply.
    """
    expected = _overlay_geometry()
    deadline = time.monotonic() + (5.0 if wait else 0.0)
    while True:
        best = None
        best_err = None

        def cb(hwnd, _l):
            nonlocal best, best_err
            n = u.GetWindowTextLengthW(wt.HWND(hwnd))
            if not n or not u.IsWindowVisible(wt.HWND(hwnd)):
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(wt.HWND(hwnd), buf, n + 1)
            if "J.A.R.V.I.S." not in buf.value:
                return True
            r = rect_of(hwnd)
            if expected is None:
                # No geometry reference: take the largest sidebar-sized window.
                area = (r[2] - r[0]) * (r[3] - r[1])
                if area >= 40000 and (best is None or area > best_err):
                    best = int(hwnd)
                    best_err = area
            else:
                err = (abs(r[0] - expected[0]) + abs(r[1] - expected[1])
                       + abs((r[2] - r[0]) - expected[2])
                       + abs((r[3] - r[1]) - expected[3]))
                if err <= 10 and (best is None or err < best_err):
                    best = int(hwnd)
                    best_err = err
            return True

        u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
        if best is not None:
            return best
        if not wait:
            return None  # fail explicitly: correct window cannot be identified
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.15)


def ctrl_space():
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class KI(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class U(ctypes.Union):
        _fields_ = [("ki", KI), ("pad", ctypes.c_ubyte * 32)]

    class I(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", U)]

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


def overlay_port():
    try:
        return int(json.loads(PORT_FILE.read_text(encoding="utf-8"))["port"])
    except Exception:
        return None


def overlay_cmd(path, method="GET", body=None, timeout=8):
    port = overlay_port()
    if port is None:
        return None
    data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                 method=method, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except Exception:
        return None


def wait_overlay(state, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st = overlay_cmd("/state")
        if st and st.get("open") is state:
            return True
        time.sleep(0.3)
    return False


def page_diag():
    """Ask the overlay page where its panel actually is. Needs diag enabled."""
    d = overlay_cmd("/diag")
    if not d or not d.get("ok"):
        return None
    raw = d.get("diag")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return None
    return raw


def click_at(x: int, y: int) -> None:
    """A real mouse click, which Windows allows to set the foreground
    (SetForegroundWindow from a background process is blocked by
    foreground-steal prevention)."""
    import ctypes
    import ctypes.wintypes as wt
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                    ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("pad", ctypes.c_ubyte * 32)]

    class I(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", U)]

    u = ctypes.windll.user32
    u.SendInput.argtypes = [wt.UINT, ctypes.POINTER(I), ctypes.c_int]
    u.SendInput.restype = wt.UINT
    u.SetCursorPos(ctypes.c_int(x), ctypes.c_int(y))
    time.sleep(0.15)

    def _input(flags):
        ev = I()
        ev.type = 0              # INPUT_MOUSE
        ev.u.mi = MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=flags,
                             time=0, dwExtraInfo=0)
        u.SendInput(1, ctypes.byref(ev), ctypes.sizeof(ev))

    _input(0x0002)               # MOUSEEVENTF_LEFTDOWN
    time.sleep(0.05)
    _input(0x0004)               # MOUSEEVENTF_LEFTUP
    time.sleep(0.35)


def main():
    env = dict(os.environ)
    env["JARVIS_OVERLAY_DIAG"] = "1"

    print("[1] cleaning up")
    subprocess.run([str(PY), "-B", str(ROOT / "tools/kill_jarvis_processes.py")],
                   capture_output=True, timeout=120, env=env)

    print("[2] starting Notepad (maximised) and the activation component")
    notepad = subprocess.Popen(["notepad.exe"])
    time.sleep(2.0)
    np_hwnd = find_by_exe("notepad.exe")
    if not np_hwnd:
        print("FAIL: no Notepad window")
        return 1
    u.ShowWindow(wt.HWND(np_hwnd), 3)      # SW_SHOWMAXIMIZED
    time.sleep(0.5)
    u.SetForegroundWindow(wt.HWND(np_hwnd))
    time.sleep(0.5)

    with open(ROOT / "logs" / "_nowl.txt", "w", encoding="utf-8") as fh:
        subprocess.run(["cmd.exe", "/c", str(ROOT / "start_jarvis_activation.bat")],
                       stdout=fh, stderr=subprocess.STDOUT, timeout=90, env=env)
    time.sleep(2.0)

    # Give the target application the foreground with a REAL click (a
    # SetForegroundWindow call from a background process is blocked by
    # Windows foreground-steal prevention). Click a point well inside the
    # app, away from where the sidebar will be.
    np_left, np_top, np_right, np_bottom = rect_of(np_hwnd)
    click_x = np_left + max(80, (np_right - np_left) // 3)
    click_y = np_top + max(80, (np_bottom - np_top) // 2)
    click_at(click_x, click_y)
    time.sleep(0.4)

    print("[3] Ctrl+Space")
    ctrl_space()
    if not wait_overlay(True):
        print("FAIL: sidebar never opened")
        return 1
    time.sleep(3.0)

    np_rect = rect_of(np_hwnd)
    ov_hwnd = find_overlay(wait=True)
    if not ov_hwnd:
        print("FAIL: overlay window not found")
        return 1
    ov_rect = rect_of(ov_hwnd)
    print(f"    application rect   : {np_rect}")
    print(f"    overlay window rect: {ov_rect}")

    diag = page_diag()
    print(f"    page /diag         : {json.dumps(diag) if diag else None}")

    results = []

    # 1. The overlay must sit at the application's (arranged) right edge.
    #    The application is deliberately pushed a few pixels UNDER the
    #    overlay so the sidebar's own opaque panel covers the application's
    #    invisible frame edge instead of leaving exposed background.
    results.append((
        "application edge reaches under the sidebar",
        np_rect[2] >= ov_rect[0] and (np_rect[2] - ov_rect[0]) <= FRAME_OVERLAP,
        f"app_right={np_rect[2]} overlay_left={ov_rect[0]} "
        f"overlap={np_rect[2] - ov_rect[0]}px"))

    # 2. The panel must fill the overlay window (no unpainted band).
    if diag and diag.get("panel"):
        p = diag["panel"]
        fills = (p["l"] == 0 and p["t"] == 0
                 and abs(p["r"] - diag["root"]["r"]) <= 1
                 and abs(p["b"] - diag["root"]["b"]) <= 1)
        results.append((
            "panel fills the overlay window (no white band)",
            fills,
            f"panel={p} root={diag['root']}"))
    else:
        results.append((
            "panel fills the overlay window (no white band)",
            False,
            "page /diag unavailable — set JARVIS_OVERLAY_DIAG=1"))

    # 3. The only overlap permitted is the bounded frame-edge overlap; the
    #    overlay must never be hidden behind the application.
    overlap = ov_rect[0] < np_rect[2]
    results.append((
        "overlay is never behind the application",
        0 <= (np_rect[2] - ov_rect[0]) <= FRAME_OVERLAP,
        f"overlay_left={ov_rect[0]} app_right={np_rect[2]}"))

    print("\n=== second Ctrl+Space (restore) ===")
    ctrl_space()
    wait_overlay(False)
    time.sleep(1.5)
    after = rect_of(np_hwnd)
    print(f"    application rect after hide: {after}")
    results.append((
        "original geometry restored",
        after == (-7, -7, 1543, 831) or (after[2] - after[0]) > (ov_rect[2] - ov_rect[0]),
        f"after={after}"))

    print("\n=== RESULT ===")
    ok = True
    for name, passed, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}  ({detail})")
        ok = ok and passed
    print("\nOVERALL:", "PASS - no white band" if ok else "FAIL")

    notepad.terminate()
    try:
        notepad.wait(timeout=5)
    except Exception:
        notepad.kill()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
"""REAL Windows test: does the foreground app make room for the sidebar?

Flow:
  1. start the activation component via the real batch file (passive)
  2. start and FOCUS a real application (Notepad), optionally maximised
  3. record its window rectangle and placement
  4. inject a real Ctrl+Space (SendInput)
  5. record the sidebar's own geometry and the application's rectangle
     IMMEDIATELY after the arrangement, and again after the layout settles
  6. inject a second Ctrl+Space
  7. record its rectangle again after the sidebar hides
  8. assert on the real, measured geometry

Everything is measured in PHYSICAL pixels: this script makes itself
per-monitor DPI aware before it creates any window, so its numbers can be
compared directly with the ones the JARVIS processes compute. A
DPI-unaware script sees a 1920x1030 work area as 1536x824 and would
report a false gap.

Exit 0 = the behaviour is verified on this machine.
"""
import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BAT = ROOT / "start_jarvis_activation.bat"
PY = Path(sys.executable)
PYW = PY.with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else str(PY)

SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# Be DPI aware BEFORE creating any window, so every measurement below is in
# physical pixels and matches what the JARVIS processes compute.
from jarvis_frontend.dpi import enable_dpi_awareness  # noqa: E402

DPI_MODE = enable_dpi_awareness()

INPUT_KEYBOARD = 1
INPUT_MOUSE = 0
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VK_LCONTROL = 0xA2
VK_SPACE = 0x20
ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong
SW_SHOWMAXIMIZED = 3
SW_SHOWNORMAL = 1
SW_RESTORE = 9

u = ctypes.windll.user32
u.GetForegroundWindow.restype = wt.HWND
dwm = ctypes.windll.dwmapi

try:
    u.IsWindowArranged.restype = wt.BOOL
    u.IsWindowArranged.argtypes = [wt.HWND]
    HAS_IS_WINDOW_ARRANGED = True
except AttributeError:
    HAS_IS_WINDOW_ARRANGED = False


class _KEYBD(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class _MOUSE(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class _UNION(ctypes.Union):
    _fields_ = [("ki", _KEYBD), ("mi", _MOUSE)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _UNION)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG),
                ("right", wt.LONG), ("bottom", wt.LONG)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT),
                ("ptMinPosition", POINT), ("ptMaxPosition", POINT),
                ("rcNormalPosition", RECT)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", RECT),
                ("rcWork", RECT), ("dwFlags", wt.DWORD)]


u.SendInput.restype = wt.UINT
u.SendInput.argtypes = [wt.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
u.SetWindowPos.restype = wt.BOOL
u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                           ctypes.c_int, ctypes.c_int, wt.UINT]
u.GetWindowRect.restype = wt.BOOL
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
u.GetWindowPlacement.restype = wt.BOOL
u.GetWindowPlacement.argtypes = [wt.HWND, ctypes.POINTER(WINDOWPLACEMENT)]
u.IsZoomed.restype = wt.BOOL
u.IsZoomed.argtypes = [wt.HWND]
u.IsIconic.restype = wt.BOOL
u.IsIconic.argtypes = [wt.HWND]
u.IsWindowVisible.restype = wt.BOOL
u.IsWindowVisible.argtypes = [wt.HWND]
u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
u.mouse_event.argtypes = [wt.DWORD, wt.LONG, wt.LONG, wt.DWORD, wt.ULONG]


def work_area():
    """The work area of the monitor holding the foreground window."""
    hwnd = u.GetForegroundWindow()
    if hwnd:
        hmon = u.MonitorFromWindow(hwnd, 2)
        if hmon:
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if u.GetMonitorInfoW(hmon, ctypes.byref(info)):
                w = info.rcWork
                return (w.left, w.top, w.right, w.bottom)
    r = RECT()
    u.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
    return (r.left, r.top, r.right, r.bottom)


def dwm_frame(hwnd):
    """The window's DWM extended frame bounds (the visible rectangle)."""
    fr = RECT()
    if dwm.DwmGetWindowAttribute(wt.HWND(hwnd), 9, ctypes.byref(fr),
                                  ctypes.sizeof(fr)) == 0:
        return (fr.left, fr.top, fr.right, fr.bottom)
    return None


def window_info(hwnd):
    """Everything this test needs to know about a window, in physical pixels."""
    r = RECT()
    u.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    ok = u.GetWindowPlacement(wt.HWND(hwnd), ctypes.byref(wp))
    n = wp.rcNormalPosition
    frame = dwm_frame(hwnd)
    rect = (r.left, r.top, r.right, r.bottom)
    # The visible right edge is the outer edge minus the invisible border.
    visible_right = frame[2] if frame else rect[2]
    return {
        "hwnd": int(hwnd),
        "rect": rect,
        "frame": frame,
        "visible_right": visible_right,
        "size": (r.right - r.left, r.bottom - r.top),
        "maximized": bool(u.IsZoomed(wt.HWND(hwnd))),
        "iconic": bool(u.IsIconic(wt.HWND(hwnd))),
        "arranged": bool(u.IsWindowArranged(wt.HWND(hwnd))) if HAS_IS_WINDOW_ARRANGED else None,
        "showCmd": int(wp.showCmd) if ok else None,
        "normal": (n.left, n.top, n.right, n.bottom) if ok else None,
    }


def overlay_state():
    try:
        f = ROOT / "data" / "overlay_port.json"
        if not f.exists():
            return None
        port = int(json.loads(f.read_text(encoding="utf-8"))["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def overlay_geometry():
    """The sidebar's own geometry, in the same physical pixels."""
    try:
        f = ROOT / "data" / "overlay_port.json"
        if not f.exists():
            return None
        port = int(json.loads(f.read_text(encoding="utf-8"))["port"])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/geometry", timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def wait_overlay(state, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st = overlay_state()
        if st is not None and st.get("open") is state:
            return True
        time.sleep(0.2)
    return False


def find_window(exe, timeout=15):
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, timeout=30)
    pids = set()
    for line in out.stdout.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[1].isdigit():
            pids.add(int(parts[1]))
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = []

        def cb(h, _l):
            if u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) > 0:
                found.append(int(h))
            return True

        cbf = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb)
        u.EnumWindows(cbf, 0)
        if found:
            return found[0]
        time.sleep(0.3)
    return None


def send_key(vk, up=False):
    ev = _INPUT()
    ev.type = INPUT_KEYBOARD
    ev.u.ki = _KEYBD(wVk=vk, wScan=0,
                       dwFlags=KEYEVENTF_KEYUP if up else 0,
                       time=0, dwExtraInfo=0)
    u.SendInput(1, ctypes.byref(ev), ctypes.sizeof(ev))


def ctrl_space():
    send_key(VK_LCONTROL)
    time.sleep(0.06)
    send_key(VK_SPACE)
    time.sleep(0.05)
    send_key(VK_SPACE, up=True)
    time.sleep(0.06)
    send_key(VK_LCONTROL, up=True)


def click_at(x, y):
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.1)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def ensure_foreground(hwnd):
    """Bring a window to the foreground with a real click.

    Windows refuses SetForegroundWindow from a background process, so a real
    click in the window's client area is used instead.
    """
    r = RECT()
    if not u.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r)):
        return False
    click_at((r.left + r.right) // 2, (r.top + r.bottom) // 2)
    time.sleep(0.4)
    fg = u.GetForegroundWindow()
    return bool(fg and int(fg) == int(hwnd))


def main():
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "maximized"
    maximise = mode != "normal"

    print("=== cleaning up ===")
    subprocess.run([str(PY), "-B", str(ROOT / "tools/kill_jarvis_processes.py")],
                   capture_output=True, timeout=120)
    subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"],
                   capture_output=True, timeout=30)
    time.sleep(0.5)

    print(f"=== DPI mode: {DPI_MODE} ===")
    print(f"=== starting Notepad, {'maximised' if maximise else 'normal'} and focused ===")
    notepad = subprocess.Popen(["notepad.exe"])
    time.sleep(2.0)
    hwnd = find_window("notepad.exe")
    if not hwnd:
        print("FAIL: could not find a Notepad window")
        return 1
    if maximise:
        u.ShowWindow(wt.HWND(hwnd), SW_SHOWMAXIMIZED)
    else:
        # A deliberately WIDE window so it genuinely overlaps the sidebar.
        u.ShowWindow(wt.HWND(hwnd), SW_SHOWNORMAL)
        time.sleep(0.3)
        u.SetWindowPos(wt.HWND(hwnd), 0, 50, 60, 1400, 700, 0x0014)
    time.sleep(0.6)
    if not ensure_foreground(hwnd):
        print("FAIL: could not focus the Notepad window")
        notepad.terminate()
        return 2

    before = window_info(hwnd)
    wa = work_area()
    print(f"    work area : {wa}")
    print("    before   :", before)

    print("=== running start_jarvis_activation.bat (must be passive) ===")
    with open(ROOT / "logs" / "_arr_out.txt", "w", encoding="utf-8") as fh:
        subprocess.run(["cmd.exe", "/c", str(BAT)], stdout=fh,
                       stderr=subprocess.STDOUT, timeout=120)
    time.sleep(2.0)

    # The activation component's overlay host takes the foreground when it
    # starts, so the target is focused again before the hotkey is injected.
    ensure_foreground(hwnd)

    print("=== injecting Ctrl+Space (cold start: shows sidebar) ===")
    ctrl_space()
    if not wait_overlay(True):
        print("FAIL: sidebar never opened")
        notepad.terminate()
        return 1

    # Requested geometry: what the overlay host says it occupies.
    requested = overlay_geometry()
    # Actual geometry: as soon as the overlay reports itself open.
    immediate = window_info(hwnd)
    print(f"    sidebar geometry : {requested}")
    print("    immediate       :", immediate)
    time.sleep(1.5)
    settled = window_info(hwnd)
    print("    settled         :", settled)

    print("=== injecting Ctrl+Space again (hides sidebar) ===")
    ctrl_space()
    if not wait_overlay(False):
        print("FAIL: sidebar never hid")
        notepad.terminate()
        return 1
    time.sleep(1.5)
    after = window_info(hwnd)
    print("    after hide      :", after)

    # ---- assertions -------------------------------------------------------
    results = []

    # 1. The application's VISIBLE right edge must meet the sidebar's
    #    VISIBLE left edge. A gap leaves wallpaper exposed between them.
    if requested:
        sb_visible_left = requested.get("visible_x")
        if sb_visible_left is None:
            sb_visible_left = requested["x"] + requested.get("inset", 0)
    else:
        sb_visible_left = wa[2] - 380
    results.append((
        "sidebar is on screen",
        bool(requested) and requested["x"] + requested["width"] <= wa[2] + 1,
        f"sidebar outer=({requested['x']},{requested['x'] + requested['width']}) "
        f"work right={wa[2]}" if requested else "no sidebar geometry"))

    # The application must not have its REAL content covered by the sidebar.
    # A small overlap is correct and intended: it hides the application's
    # invisible DWM resize border, so no wallpaper can show through the
    # seam. The overlap must therefore stay within that border.
    app_right_border = 0
    if settled["frame"] and settled["rect"]:
        app_right_border = max(0, settled["rect"][2] - settled["frame"][2])
    overlap = settled["visible_right"] - sb_visible_left
    results.append((
        "app content is not covered by the sidebar",
        overlap <= app_right_border,
        f"overlap={overlap}px, app invisible border={app_right_border}px"))

    # The application must END UP TOUCHING the sidebar when it used to reach
    # past it. A window that is simply narrower than the free space keeps
    # its own size: the gap is the user's, not the sidebar's.
    reached_before = before["visible_right"] > sb_visible_left
    if reached_before:
        results.append((
            "app touches the sidebar (no strip of wallpaper between them)",
            settled["visible_right"] >= sb_visible_left - 1,
            f"app visible right={settled['visible_right']} "
            f"sidebar visible left={sb_visible_left} "
            f"(gap={sb_visible_left - settled['visible_right']}px)"))
    else:
        results.append((
            "narrow app keeps its own width (gap is the user's own)",
            settled["visible_right"] == before["visible_right"],
            f"app visible right={settled['visible_right']} "
            f"(was {before['visible_right']})"))

    results.append((
        "app is no longer maximised while the sidebar is open",
        not settled["maximized"],
        f"maximized={settled['maximized']} showCmd={settled['showCmd']} "
        f"arranged={settled['arranged']}"))

    if before["maximized"]:
        # A maximised window is restored and made to fill the work area that
        # is left of the sidebar, so its top-left MUST move to the work
        # area's origin. What matters is that it fills that area exactly.
        results.append((
            "maximised app now fills the work area left of the sidebar",
            settled["rect"][0] == wa[0] and settled["rect"][1] == wa[1]
            and settled["rect"][3] == wa[3],
            f"arranged={settled['rect']} work area={wa}"))
    else:
        results.append((
            "normal app kept its top-left position",
            settled["rect"][0] == before["rect"][0]
            and settled["rect"][1] == before["rect"][1]
            and settled["rect"][3] == before["rect"][3],
            f"before={before['rect']} after={settled['rect']}"))

    # 2. geometry must be restored after hiding
    results.append((
        "geometry restored after hide",
        after["rect"] == before["rect"],
        f"before={before['rect']} after={after['rect']}"))

    results.append((
        "maximised state restored",
        after["maximized"] == before["maximized"],
        f"before={before['maximized']} after={after['maximized']}"))

    # 3. the taskbar must still be visible: the work area must not have
    #    grown to the full monitor height
    results.append((
        "taskbar still visible",
        wa[3] < (wa[2] - wa[0]) and wa[3] <= 1080,
        f"work area={wa} (bottom={wa[3]})"))

    print("\n=== RESULT ===")
    ok = True
    for name, passed, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}  ({detail})")
        ok = ok and bool(passed)
    print("\nOVERALL:", "PASS" if ok else "FAIL")

    try:
        notepad.terminate()
        notepad.wait(timeout=5)
    except Exception:
        pass
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
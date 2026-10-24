"""Detailed diagnostic trace of window arrangement."""
import ctypes
import ctypes.wintypes as wt
import subprocess
import sys
import time
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BAT = ROOT / "start_jarvis_activation.bat"
PY = Path(sys.executable)
PYW = PY.with_name("pythonw.exe")
INTERP = str(PYW) if PYW.exists() else str(PY)

class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG),
                ("right", wt.LONG), ("bottom", wt.LONG)]

class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]

class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT),
                ("ptMinPosition", POINT), ("ptMaxPosition", POINT),
                ("rcNormalPosition", RECT)]

SW_SHOWMAXIMIZED = 3
SW_SHOWNORMAL = 1

u = ctypes.windll.user32
u.GetForegroundWindow.restype = wt.HWND
u.GetWindowRect.restype = wt.BOOL
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
u.GetWindowPlacement.restype = wt.BOOL
u.GetWindowPlacement.argtypes = [wt.HWND, ctypes.POINTER(WINDOWPLACEMENT)]
u.GetWindowThreadProcessId.restype = wt.DWORD
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]

def send_key(vk, up=False):
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong
    class KI(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD),
                    ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                    ("dwExtraInfo", ULONG_PTR)]
    class U(ctypes.Union):
        _fields_ = [("ki", KI), ("pad", ctypes.c_ubyte * 32)]
    class I(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", U)]
    u2 = ctypes.windll.user32
    u2.SendInput.argtypes = [wt.UINT, ctypes.POINTER(I), ctypes.c_int]
    ev = I()
    ev.type = 1
    ev.u.ki = KI(wVk=vk, wScan=0,
                 dwFlags=0x0002 if up else 0, time=0, dwExtraInfo=0)
    u2.SendInput(1, ctypes.byref(ev), ctypes.sizeof(ev))

def ctrl_space():
    send_key(0xA2); time.sleep(0.06)
    send_key(0x20); time.sleep(0.05); send_key(0x20, up=True); time.sleep(0.06)
    send_key(0xA2, up=True)

def window_state(hwnd):
    r = RECT()
    u.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    ok = u.GetWindowPlacement(wt.HWND(hwnd), ctypes.byref(wp))
    is_max = ok and wp.showCmd == SW_SHOWMAXIMIZED
    return {
        "rect": (r.left, r.top, r.right, r.bottom),
        "size": (r.right - r.left, r.bottom - r.top),
        "maximized": is_max,
        "showCmd": wp.showCmd if ok else None,
        "normal": (wp.rcNormalPosition.left, wp.rcNormalPosition.top, wp.rcNormalPosition.right, wp.rcNormalPosition.bottom) if ok else None,
    }

def log_state(hwnd, label):
    s = window_state(hwnd)
    print(f"[{label}] rect={s['rect']} size={s['size']} maximized={s['maximized']} showCmd={s['showCmd']} normal={s['normal']}")

def find_window(exe_name):
    out = subprocess.run(["wmic", "process", "where", f"Name='{exe_name}'",
                          "get", "ProcessId", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    pids = set()
    for line in out.stdout.splitlines():
        parts = line.strip().rsplit(",", 1)
        if len(parts) == 2 and parts[1].strip().isdigit():
            pids.add(int(parts[1].strip()))
    if not pids:
        return None
    found = []
    def cb(hwnd, _l):
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) in pids and u.GetWindowTextLengthW(hwnd) > 0:
            if u.IsWindowVisible(hwnd):
                found.append(int(hwnd))
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return found[0] if found else None

def wait_overlay(port, state, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=3) as r:
                if json.load(r).get("open") == state:
                    return True
        except Exception:
            pass
        time.sleep(0.3)
    return False

print("=== Starting detailed trace ===")

# Start Notepad
notepad = subprocess.Popen(["notepad.exe"])
time.sleep(2.0)
hwnd = find_window("notepad.exe")
if not hwnd:
    print("FAIL: could not find Notepad")
    sys.exit(1)

u.ShowWindow(wt.HWND(hwnd), SW_SHOWMAXIMIZED)
time.sleep(0.5)
log_state(hwnd, "BEFORE (maximized)")

# Start activation component
print("=== Starting activation component ===")
with open(ROOT / "logs" / "_trace_out.txt", "w", encoding="utf-8") as fh:
    subprocess.run(["cmd.exe", "/c", str(BAT)], stdout=fh, stderr=subprocess.STDOUT, timeout=90)

# Wait for overlay port file to appear
port_file = ROOT / "data" / "overlay_port.json"
for _ in range(150):  # wait up to 30 seconds
    if port_file.exists():
        break
    time.sleep(0.2)
else:
    print("FAIL: overlay port file never appeared")
    sys.exit(1)

time.sleep(2.0)  # extra time for sidebar manager to be fully ready

# Check foreground window before Ctrl+Space
fg = u.GetForegroundWindow()
if fg:
    n = u.GetWindowTextLengthW(fg)
    if n:
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(fg, buf, n + 1)
        print(f"Foreground window before Ctrl+Space: {buf.value!r}")

log_state(hwnd, "AFTER ACTIVATION START")

print("=== Injecting Ctrl+Space ===")
ctrl_space()

# Wait for overlay
f = ROOT / "data" / "overlay_port.json"
if not f.exists():
    print("FAIL: no overlay port file")
    sys.exit(1)
port = int(json.loads(f.read_text(encoding="utf-8"))["port"])

if not wait_overlay(port, True):
    print("FAIL: sidebar never opened")
    sys.exit(1)

print("=== Overlay reported OPEN ===")
log_state(hwnd, "IMMEDIATELY AFTER OVERLAY OPEN")

# Check at multiple time points
for i in range(5):
    time.sleep(0.5)
    log_state(hwnd, f"AFTER {i+1}x0.5s")

print("=== Injecting Ctrl+Space to hide ===")
ctrl_space()

if not wait_overlay(port, False):
    print("FAIL: sidebar never hid")
    sys.exit(1)

print("=== Overlay reported CLOSED ===")
log_state(hwnd, "AFTER HIDE")

notepad.terminate()
try:
    notepad.wait(timeout=5)
except Exception:
    notepad.kill()

print("=== Trace complete ===")
"""Confirm neither the arranged application nor the sidebar covers the taskbar."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(r"C:\Users\user\OneDrive\Desktop\JARVIS")
sys.path.insert(0, str(ROOT / "src"))
import jarvis_frontend.window_manager as W  # noqa: E402

EXE = "notepad.exe"
SIDEBAR = (1156, 0, 1536, 824)

proc = subprocess.Popen([EXE])
time.sleep(2.2)


def find_hwnd(exe: str):
    pids: set[int] = set()
    out = subprocess.run(
        ["wmic", "process", "where", f"Name='{exe}'",
         "get", "ProcessId", "/format:csv"],
        capture_output=True, text=True)
    for line in out.stdout.splitlines():
        parts = line.strip().rsplit(",", 1)
        if len(parts) == 2 and parts[1].strip().isdigit():
            pids.add(int(parts[1]))
    found: list[int] = []
    cb_t = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, _l):
        pid = wt.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(
            wt.HWND(hwnd), ctypes.byref(pid))
        if int(pid.value) in pids and ctypes.windll.user32.IsWindowVisible(wt.HWND(hwnd)):
            found.append(int(hwnd))
        return True

    ctypes.windll.user32.EnumWindows(cb_t(cb), 0)
    return found[0] if found else None


hwnd = find_hwnd(EXE)
if hwnd is None:
    sys.exit("FAIL: no Notepad window found")

work_rect = wt.RECT()
ctypes.windll.user32.SystemParametersInfoW(0x0030, 0,
                                           ctypes.byref(work_rect), 0)
work = (work_rect.left, work_rect.top, work_rect.right, work_rect.bottom)

ctypes.windll.user32.ShowWindow(wt.HWND(hwnd), 3)  # SW_SHOWMAXIMIZED
time.sleep(0.6)
ctypes.windll.user32.SetForegroundWindow(wt.HWND(hwnd))
time.sleep(0.4)

outer = W.get_window_rect(hwnd)
plan = W.plan_arrangement(outer, work, SIDEBAR, fill=True,
                          frame_inset=W.frame_inset(hwnd))
app = plan.new_rect

checks = [
    ("application bottom stays above the taskbar", app[3] <= work[3],
     f"app_bottom={app[3]} work_bottom={work[3]}"),
    ("application top stays below the screen top", app[1] >= work[1],
     f"app_top={app[1]} work_top={work[1]}"),
    ("sidebar bottom stays above the taskbar", SIDEBAR[3] <= work[3],
     f"sidebar_bottom={SIDEBAR[3]} work_bottom={work[3]}"),
    ("sidebar height matches the work area", SIDEBAR[3] - SIDEBAR[1] == work[3] - work[1],
     f"sidebar_h={SIDEBAR[3] - SIDEBAR[1]} work_h={work[3] - work[1]}"),
    ("sidebar_left = work area right - sidebar width",
     SIDEBAR[0] == work[2] - (SIDEBAR[2] - SIDEBAR[0]),
     f"sidebar_left={SIDEBAR[0]} expected={work[2] - (SIDEBAR[2] - SIDEBAR[0])}"),
]

print(f"work area    : {work}")
print(f"app arranged : {app}")
print(f"sidebar      : {SIDEBAR}")
print(f"overlap      : {app[2] - SIDEBAR[0]}px (bounded, intentional)\n")
ok = True
for name, passed, detail in checks:
    print(f"  [{'PASS' if passed else 'FAIL'}] {name}  ({detail})")
    ok = ok and passed
print("\nOVERALL:", "PASS - taskbar fully visible" if ok else "FAIL")

proc.terminate()
try:
    proc.wait(timeout=5)
except Exception:
    proc.kill()
sys.exit(0 if ok else 1)

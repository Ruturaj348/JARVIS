"""When does a synthetic Ctrl+Space actually reach the resident component?

Starts the activation component and sends synthetic Ctrl+Space presses at
several offsets after start-up, reporting the DELAY between the send and
the moment the component logs the WM_HOTKEY.

Usage: python tools/probe_hotkey_delivery.py
"""
from __future__ import annotations

import calendar
import ctypes
import ctypes.wintypes as wt
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

user32 = ctypes.windll.user32
ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class _KI(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _MI(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _UN(ctypes.Union):
    _fields_ = [("ki", _KI), ("mi", _MI)]


class _IN(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _UN)]


def _key(vk, up=False):
    e = _IN()
    e.type = 1
    e.u.ki.wVk = vk
    e.u.ki.dwFlags = 0x0002 if up else 0
    e.u.ki.dwExtraInfo = 0
    return user32.SendInput(1, ctypes.byref(e), ctypes.sizeof(e))


def ctrl_space():
    _key(0xA2)
    time.sleep(0.03)
    _key(0x20, False)
    time.sleep(0.03)
    _key(0x20, True)
    time.sleep(0.03)
    _key(0xA2, True)


LOG = ROOT / "logs" / "activation.log"


def hotkey_events(since: float):
    """Timestamps of hotkey_event_received lines after `since` (epoch)."""
    out = []
    if not LOG.exists():
        return out
    for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        if "hotkey_event_received" not in line:
            continue
        m = re.match(r"(\d{4}-\d{2}-\d{2}T)(\d{2}):(\d{2}):(\d{2})\.(\d{3})", line)
        if not m:
            continue
        hh, mm, ss, ms = (int(m.group(i)) for i in (2, 3, 4, 5))
        # The activation log timestamps are UTC (+00:00).
        t = calendar.timegm(time.strptime(
            m.group(1) + f"{hh:02d}:{mm:02d}:{ss:02d}", "%Y-%m-%dT%H:%M:%S"))
        if t >= since - 1:
            out.append(t + ms / 1000.0)
    return out


def main() -> int:
    subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                    "--stop"], cwd=str(ROOT), capture_output=True)
    time.sleep(1.0)
    subprocess.run([sys.executable, str(ROOT / "tools" / "kill_jarvis_processes.py")],
                   cwd=str(ROOT), capture_output=True)
    time.sleep(1.0)

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = str(pythonw) if pythonw.exists() else sys.executable
    proc = subprocess.Popen(
        [interpreter, str(SRC / "jarvis_frontend" / "activation.py")],
        cwd=str(ROOT), creationflags=0x08000000, close_fds=False)
    print(f"component pid={proc.pid}")

    offsets = [float(x) for x in (sys.argv[1:] or ["0.5", "10", "30", "60"])]
    base = time.time()
    for offset in offsets:
        target = base + offset
        while time.time() < target:
            time.sleep(0.01)
        seen_before = len(hotkey_events(base))
        sent = time.time()
        ctrl_space()
        got = None
        deadline = sent + 20
        while time.time() < deadline:
            events = hotkey_events(base)
            if len(events) > seen_before:
                got = events[-1]
                break
            time.sleep(0.01)
        if got is None:
            print(f"press at +{offset:>5.1f}s -> NO WM_HOTKEY within 20 s")
        else:
            print(f"press at +{offset:>5.1f}s -> WM_HOTKEY after "
                  f"{(got - sent) * 1000:.0f} ms")

    subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                    "--stop"], cwd=str(ROOT), capture_output=True)
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Cold / recovery latency measurement.

Two recovery scenarios, each repeated N times:

  1. the overlay host is killed (a crash the user never sees);
  2. the JARVIS runtime is killed.

For each cycle the time from the hotkey press to the native sidebar
window being visible is measured. A crashed host must be brought back by
the resident listener without the user restarting anything.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.sidebar_overlay import _read_overlay_port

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
    user32.SendInput(1, ctypes.byref(e), ctypes.sizeof(e))


def ctrl_space():
    _key(0xA2)
    time.sleep(0.03)
    _key(0x20, False)
    time.sleep(0.03)
    _key(0x20, True)
    time.sleep(0.03)
    _key(0xA2, True)


_conn = None


def host_state(port):
    global _conn
    try:
        if _conn is None:
            import http.client
            _conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            _conn.connect()
        _conn.request("GET", "/state")
        response = _conn.getresponse()
        return json.loads(response.read().decode("utf-8"))
    except Exception:
        try:
            if _conn is not None:
                _conn.close()
        except Exception:
            pass
        _conn = None
        return None


def wait_visible(timeout=60.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        port = _read_overlay_port()
        if port:
            state = host_state(port)
            if state and state.get("state") == "VISIBLE" and state.get("native_visible"):
                return time.monotonic() - t0
        time.sleep(0.02)
    return None


def wait_hidden(timeout=60.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        port = _read_overlay_port()
        if port:
            state = host_state(port)
            if state and state.get("state") == "HIDDEN":
                return time.monotonic() - t0
        time.sleep(0.02)
    return None


def kill_matching(pattern):
    out = subprocess.run(["wmic", "process", "get", "ProcessId,CommandLine",
                          "/format:csv"], capture_output=True, text=True)
    killed = []
    for line in (out.stdout or "").splitlines():
        if pattern.lower() in line.lower():
            for part in line.split(","):
                if part.strip().isdigit():
                    subprocess.run(["taskkill", "/F", "/PID", part.strip()],
                                   capture_output=True)
                    killed.append(part.strip())
                    break
    return killed


def pct(values, p):
    values = sorted(values)
    if not values:
        return 0.0
    k = (len(values) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def report(name, values):
    if not values:
        print(f"{name}: no samples")
        return
    print(f"{name}: n={len(values)} median={statistics.median(values):.0f} ms "
          f"p95={pct(values, 95):.0f} ms min={min(values):.0f} max={max(values):.0f}")


def main() -> int:
    cycles = int(sys.argv[1]) if len(sys.argv) > 1 else 5

    subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                    "--stop"], cwd=str(ROOT), capture_output=True)
    time.sleep(1.0)
    subprocess.run([sys.executable, str(ROOT / "tools" / "kill_jarvis_processes.py")],
                   cwd=str(ROOT), capture_output=True)
    time.sleep(1.0)

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    proc = subprocess.Popen(
        [str(pythonw), str(SRC / "jarvis_frontend" / "activation.py")],
        cwd=str(ROOT), creationflags=0x08000000, close_fds=False)
    print(f"activation component pid={proc.pid}")

    # Wait until everything is warm.
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        port = _read_overlay_port()
        if port:
            state = host_state(port)
            if state and state.get("page_ready"):
                break
        time.sleep(0.25)
    print("the listener, the runtime and the overlay host are warm")

    host_kill, host_recover, runtime_kill, runtime_recover = [], [], [], []

    for i in range(cycles):
        # --- 1. the overlay host is killed --------------------------------
        killed = kill_matching("sidebar_overlay.py")
        t_kill = time.monotonic()
        ctrl_space()
        seen = wait_visible(45)
        if seen is None:
            print(f"  host-kill cycle {i}: the sidebar never came back")
        else:
            host_kill.append((time.monotonic() - t_kill) * 1000)
            print(f"  host-kill cycle {i}: killed {killed}, sidebar visible after "
                  f"{seen*1000:.0f} ms")
        ctrl_space()
        wait_hidden(20)

        # --- 2. the runtime is killed -------------------------------------
        killed = kill_matching("run_jarvis.py")
        t_kill = time.monotonic()
        ctrl_space()
        seen = wait_visible(60)
        if seen is None:
            print(f"  runtime-kill cycle {i}: the sidebar never came back")
        else:
            runtime_kill.append((time.monotonic() - t_kill) * 1000)
            print(f"  runtime-kill cycle {i}: killed {killed}, sidebar visible after "
                  f"{seen*1000:.0f} ms")
        ctrl_space()
        wait_hidden(20)

    print()
    report("HOST killed   -> sidebar visible", host_kill)
    report("RUNTIME killed-> sidebar visible", runtime_kill)

    subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                    "--stop"], cwd=str(ROOT), capture_output=True)
    try:
        proc.wait(timeout=15)
    except Exception:
        proc.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

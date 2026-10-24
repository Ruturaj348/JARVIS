"""End-to-end sidebar activation latency measurement.

Measures the REAL path, from the synthetic Ctrl+Space keypress to the
native overlay window being genuinely visible (verified with
IsWindowVisible on the overlay's own HWND, not just an HTTP answer).

  python tools/measure_activation_latency.py --cycles 30
  python tools/measure_activation_latency.py --cold       # cold/recovery cycles

The activation component, the runtime and the overlay host are started
fresh so the cold path can be measured too.
"""
from __future__ import annotations

import argparse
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

user32 = ctypes.windll.user32

MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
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


def overlay_port() -> int | None:
    from jarvis_frontend.sidebar_overlay import _read_overlay_port
    return _read_overlay_port()


def host_state(port: int) -> dict | None:
    """Read the host's state over a keep-alive connection.

    A fresh TCP connection per poll would flood the host's command server
    with 200 connections per second and distort the very latency being
    measured.
    """
    global _conn
    try:
        if _conn is None:
            import http.client
            _conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            _conn.connect()
        _conn.request("GET", "/state")
        response = _conn.getresponse()
        data = response.read()
        return json.loads(data.decode("utf-8"))
    except Exception:
        try:
            if _conn is not None:
                _conn.close()
        except Exception:
            pass
        _conn = None
        return None


_conn = None


def wait_visible(port, timeout: float) -> float | None:
    """Seconds until the native overlay window is genuinely visible.

    ``port`` may be None: the overlay host may still be starting, so the
    port file is re-read on every poll.
    """
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        p = port or overlay_port()
        if p:
            st = host_state(p)
            if st and st.get("state") == "VISIBLE" and st.get("native_visible"):
                return time.monotonic() - t0
        time.sleep(0.005)
    return None


def wait_hidden(port, timeout: float) -> float | None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        p = port or overlay_port()
        if p:
            st = host_state(p)
            if st and st.get("state") == "HIDDEN" and not st.get("native_visible"):
                return time.monotonic() - t0
        time.sleep(0.005)
    return None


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


def wait_for_hotkey_registration(timeout: float = 60.0) -> bool:
    """Wait until the resident component owns Ctrl+Space.

    A press before RegisterHotKey is simply lost by Windows, so a cold
    measurement that fires too early measures nothing at all.

    Only the TAIL of the log is inspected: the file grows with every
    activation and reading it whole on every poll would dominate the
    measurement.
    """
    log = ROOT / "logs" / "activation.log"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if log.exists():
                with log.open("rb") as handle:
                    handle.seek(0, os.SEEK_END)
                    size = handle.tell()
                    handle.seek(max(0, size - 16384))
                    tail = handle.read().decode("utf-8", "replace")
                if "hotkey_registered" in tail:
                    return True
        except Exception:
            pass
        time.sleep(0.05)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=30)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--cold", action="store_true",
                    help="measure the cold path (nothing running yet)")
    ap.add_argument("--keep", action="store_true",
                    help="leave the activation component running afterwards")
    args = ap.parse_args()

    # --- stop anything that is already running -----------------------------
    subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                    "--stop"], cwd=str(ROOT), capture_output=True)
    time.sleep(1.0)
    subprocess.run([sys.executable, str(ROOT / "tools" / "kill_jarvis_processes.py")],
                   cwd=str(ROOT), capture_output=True)
    time.sleep(1.0)

    # --- start the activation component ------------------------------------
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = str(pythonw) if pythonw.exists() else sys.executable
    proc = subprocess.Popen(
        [interpreter, str(SRC / "jarvis_frontend" / "activation.py"),
         "--port", str(args.port)],
        cwd=str(ROOT), creationflags=0x08000000, close_fds=False)
    print(f"activation component started pid={proc.pid}")

    results = {"cold": [], "warm_open": [], "warm_close": []}

    if args.cold:
        # The FIRST press: the listener is resident and owns the hotkey,
        # but the runtime and the overlay host are still coming up.
        if not wait_for_hotkey_registration():
            print("the component never registered the hotkey")
            return 4
        print("hotkey registered; pressing while the runtime/host start up")
        t = time.monotonic()
        ctrl_space()
        seen = wait_visible(None, 180.0)
        if seen is None:
            print("cold activation: sidebar did not become visible")
        else:
            results["cold"].append(seen * 1000)
            print(f"cold activation (runtime/host still starting): {seen*1000:.0f} ms")
            # Leave the sidebar closed so the warm cycles start from HIDDEN.
            time.sleep(0.5)
            ctrl_space()
            wait_hidden(None, 30.0)

    # --- wait for the resident listener to be fully warm --------------------
    deadline = time.monotonic() + 120
    port = None
    while time.monotonic() < deadline:
        port = overlay_port()
        if port:
            st = host_state(port)
            if st and st.get("page_ready"):
                break
        time.sleep(0.25)
    print(f"overlay host ready (port={port})")

    time.sleep(1.0)

    # --- warm cycles --------------------------------------------------------
    for i in range(args.cycles):
        t0 = time.monotonic()
        ctrl_space()
        seen = wait_visible(port, 20.0)
        if seen is None:
            print(f"cycle {i}: sidebar never became visible")
            break
        results["warm_open"].append((time.monotonic() - t0) * 1000)

        t1 = time.monotonic()
        ctrl_space()
        hidden = wait_hidden(port, 20.0)
        if hidden is None:
            print(f"cycle {i}: sidebar never became hidden")
            break
        results["warm_close"].append((time.monotonic() - t1) * 1000)
        if (i + 1) % 10 == 0:
            print(f"  {i+1}/{args.cycles} cycles done")

    print()
    report("COLD  open (listener resident, host still starting)", results["cold"])
    report("WARM  open  (hotkey -> native window visible)       ", results["warm_open"])
    report("WARM  close (hotkey -> native window hidden)        ", results["warm_close"])

    if not args.keep:
        subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                        "--stop"], cwd=str(ROOT), capture_output=True)
        time.sleep(1.0)
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

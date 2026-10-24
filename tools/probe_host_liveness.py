"""Watch the overlay host while it starts up.

Starts the activation component and then polls the overlay host's command
API, recording whether the host answers, whether its process is alive and
whether the native window exists. This distinguishes a host that DIES
from a host that FREEZES.
"""
from __future__ import annotations

import json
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


def host_state(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=2) as r:
            return json.load(r)
    except Exception as exc:
        return {"error": repr(exc)}


def pids_for(pattern):
    out = subprocess.run(["wmic", "process", "get", "ProcessId,CommandLine",
                          "/format:csv"], capture_output=True, text=True)
    found = []
    for line in (out.stdout or "").splitlines():
        if pattern in line.lower():
            for part in line.split(","):
                if part.strip().isdigit():
                    found.append(int(part.strip()))
                    break
    return found


def main() -> int:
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
    print(f"component pid={proc.pid}")

    t0 = time.monotonic()
    port = None
    while time.monotonic() - t0 < 60:
        port = _read_overlay_port()
        if port:
            break
        time.sleep(0.05)
    if not port:
        print("no overlay port")
        return 1
    print(f"overlay port {port}")

    while time.monotonic() - t0 < 60:
        state = host_state(port)
        hosts = pids_for("sidebar_overlay.py")
        elapsed = time.monotonic() - t0
        if "error" in state:
            print(f"  {elapsed:6.2f}s  UNREACHABLE  host_pids={hosts}  {state['error']}")
        else:
            print(f"  {elapsed:6.2f}s  ok state={state.get('state')} "
                  f"hwnd={state.get('hwnd')} page_ready={state.get('page_ready')} "
                  f"host_pids={hosts}")
        if state.get("hwnd"):
            print("  the native window exists")
            break
        time.sleep(1.0)

    print()
    print("waiting 30 s to see whether the host survives ...")
    for i in range(30):
        time.sleep(1.0)
        state = host_state(port)
        hosts = pids_for("sidebar_overlay.py")
        if "error" in state or not hosts:
            print(f"  +{i+1}s  UNREACHABLE  host_pids={hosts}")
            break
    else:
        print("  the host is still alive and answering")

    subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                    "--stop"], cwd=str(ROOT), capture_output=True)
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Reproduce the overlay host's silent death.

Starts the overlay host N times (standalone, with and without pythonw)
and reports, for each attempt, whether the native form was created and
what the process exit code was.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.sidebar_overlay import SidebarOverlayManager


def attempt(index: int, use_pythonw: bool, kill_after: float = 25.0) -> None:
    import json
    import urllib.request

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = str(pythonw) if use_pythonw else sys.executable
    port = SidebarOverlayManager._free_port()
    log = ROOT / "logs" / "overlay_host.log"
    before = log.stat().st_size if log.exists() else 0

    proc = subprocess.Popen(
        [interpreter, str(SRC / "jarvis_frontend" / "sidebar_overlay.py"),
         "--host", "--url", "http://127.0.0.1:8765/sidebar-host.html",
         "--port", str(port), "--width", "380"],
        cwd=str(ROOT), creationflags=0x08000000)
    print(f"attempt {index} interpreter={Path(interpreter).name} pid={proc.pid} port={port}")

    deadline = time.monotonic() + kill_after
    created = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=1) as r:
                state = json.load(r)
            if state.get("hwnd"):
                created = True
                break
        except Exception:
            pass
        time.sleep(0.1)

    if created:
        print("   form created OK")
        time.sleep(1.0)
        proc.terminate()
    else:
        code = proc.poll()
        print(f"   FORM NEVER CREATED, exit code = {code}")
    try:
        proc.wait(timeout=8)
    except Exception:
        proc.kill()
    if log.exists():
        with log.open("rb") as handle:
            handle.seek(before)
            tail = handle.read().decode("utf-8", "replace")
        for line in tail.splitlines():
            print("   |", line)


def main() -> int:
    for i in range(1, 4):
        attempt(i, use_pythonw=False)
    for i in range(4, 6):
        attempt(i, use_pythonw=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

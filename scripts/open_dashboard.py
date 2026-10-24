#!/usr/bin/env python3
"""Open the full J.A.R.V.I.S. Neural Command Centre dashboard.

Used by the desktop shortcut. It is deliberately separate from the
Ctrl+Space activation path:

  * Ctrl+Space  -> the resident activation component -> the compact overlay
  * this script -> the FULL dashboard (maximised in the work area)

Behaviour:
  1. If the JARVIS runtime is not running, start it (backend only).
  2. Wait for actual runtime readiness (bounded).
  3. Open the dashboard window, maximised inside the work area.
  4. Never toggles the sidebar and never starts a second backend.

No VS Code or development terminal is required.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from jarvis_frontend.launcher import open_dashboard_window, DEFAULT_DASHBOARD_ROUTE


def runtime_healthy(base: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(base + "/api/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def wait_for_runtime(base: str, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if runtime_healthy(base, timeout=2.0):
            return True
        time.sleep(0.4)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Open the JARVIS dashboard")
    parser.add_argument("--port", type=int, default=None,
                        help="JARVIS runtime port (default: the project's server port)")
    args = parser.parse_args()

    if args.port is None:
        env_port = os.environ.get("JARVIS_ACTIVATION_PORT")
        args.port = int(env_port) if env_port and env_port.isdigit() else 8765

    base = f"http://127.0.0.1:{args.port}"

    if runtime_healthy(base):
        print(f"JARVIS runtime already running on {base}")
    else:
        # Start the backend only; the dashboard window is opened below.
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        interpreter = str(pythonw) if pythonw.exists() else sys.executable
        script = str(PROJECT_ROOT / "run_jarvis.py")
        print(f"Starting JARVIS runtime ({interpreter} {script} --serve-only) ...")
        subprocess.Popen(
            [interpreter, script, "--serve-only"],
            cwd=str(PROJECT_ROOT),
            creationflags=0x08000000,      # CREATE_NO_WINDOW
            close_fds=True,
        )
        if not wait_for_runtime(base):
            print("ERROR: the JARVIS runtime did not become ready in time.")
            return 1
        print("JARVIS runtime is ready.")

    # Open ONLY the dashboard window. The sidebar is untouched.
    open_dashboard_window(port=args.port)
    print(f"JARVIS dashboard opening at {base}{DEFAULT_DASHBOARD_ROUTE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

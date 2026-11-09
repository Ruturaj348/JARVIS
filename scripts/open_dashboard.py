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
import json
import os
import socket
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
from jarvis_frontend.server import UI_BUILD_ID


def runtime_healthy(base: str, timeout: float = 2.0) -> bool:
    """Validate both backend identity and that the actual latest UI assets serve."""
    try:
        with urllib.request.urlopen(base + "/api/health", timeout=timeout) as response:
            if response.status != 200:
                return False
        with urllib.request.urlopen(base + "/api/runtime", timeout=timeout) as response:
            info = json.load(response)
            if info.get("service") != "jarvis-frontend" or info.get("uiBuild") != UI_BUILD_ID:
                return False
        with urllib.request.urlopen(base + "/", timeout=timeout) as response:
            html = response.read(2_000_000).decode("utf-8", "replace")
            if f'name="jarvis-ui-build" content="{UI_BUILD_ID}"' not in html:
                return False
        for route in ("/css/base.css", "/js/core.js", "/js/host-adapter.js"):
            with urllib.request.urlopen(base + route, timeout=timeout) as response:
                if response.status != 200:
                    return False
        return True
    except Exception:
        return False


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _server_service(port: int) -> str | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/runtime", timeout=1.0) as response:
            value = json.load(response)
            return str(value.get("service", "")) or None
    except Exception:
        return None


def _port_argument(cmdline: list[str]) -> int:
    for index, arg in enumerate(cmdline):
        if arg == "--port" and index + 1 < len(cmdline):
            try:
                return int(cmdline[index + 1])
            except (TypeError, ValueError):
                return -1
    return 8765


def stop_stale_project_runtime(port: int) -> bool:
    """Stop only a stale backend whose owner is this exact project's run_jarvis.py.

    This migration path exists for processes imported before the new CSS/JS
    allowlist and build marker were installed. It never kills an arbitrary PID.
    """
    if not _port_in_use(port):
        return True
    if _server_service(port) != "jarvis-frontend":
        return False
    try:
        import psutil
    except Exception:
        return False

    owner_pid = None
    try:
        for conn in psutil.net_connections(kind="inet"):
            if not conn.laddr or conn.laddr.port != port or conn.status != psutil.CONN_LISTEN:
                continue
            if conn.pid is not None:
                owner_pid = conn.pid
                break
    except Exception:
        owner_pid = None
    if owner_pid is None:
        return False

    try:
        proc = psutil.Process(owner_pid)
        cmdline = proc.cmdline()
        normalized = [str(value).replace("/", "\\").casefold() for value in cmdline]
        expected = str(PROJECT_ROOT / "run_jarvis.py").replace("/", "\\").casefold()
        # The process must be executing the exact launcher within this project,
        # and its selected port must match the listener we intend to replace.
        if not any(value == expected for value in normalized) or _port_argument(cmdline) != port:
            return False
    except Exception:
        return False

    # Release the global shortcut owner cleanly before replacing its backend.
    activation_script = PROJECT_ROOT / "src" / "jarvis_frontend" / "activation.py"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = str(pythonw) if pythonw.exists() else sys.executable
    try:
        subprocess.run([interpreter, str(activation_script), "--stop"], cwd=str(PROJECT_ROOT),
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=5,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except psutil.TimeoutExpired:
        # This process was proven to own the port and run this project's script.
        try:
            proc.kill()
            proc.wait(timeout=3)
        except Exception:
            return False
    except Exception:
        return False
    deadline = time.monotonic() + 4.0
    while time.monotonic() < deadline and _port_in_use(port):
        time.sleep(0.1)
    return not _port_in_use(port)

def _show_error(message: str, title: str = "J.A.R.V.I.S. startup") -> None:
    print(f"ERROR: {message}")
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
        except Exception:
            pass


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
        if _port_in_use(args.port):
            if _server_service(args.port) == "jarvis-frontend":
                if not stop_stale_project_runtime(args.port):
                    _show_error("A stale JARVIS server occupies this port, but its process could not be safely identified. No process was terminated. Close the old JARVIS runtime and retry.")
                    return 1
            else:
                _show_error(f"Port {args.port} is occupied by a different service. JARVIS did not terminate it. Close that service or choose another port.")
                return 1
        subprocess.Popen(
            [interpreter, script, "--serve-only", "--port", str(args.port)],
            cwd=str(PROJECT_ROOT),
            creationflags=0x08000000,      # CREATE_NO_WINDOW
            close_fds=True,
        )
        if not wait_for_runtime(base):
            _show_error("The JARVIS runtime did not become ready with the current Normal Mode UI. Check logs/activation_bootstrap.log and logs/launcher.log.")
            return 1
        print("JARVIS runtime is ready.")

    # The same runtime also provides the authenticated API required by Ctrl+Space.
    # Start its resident global-hotkey component only after the runtime has created
    # the private activation token. This prevents fresh-extract cold-start failure.
    if os.name == "nt":
        try:
            from activation_bootstrap import ensure_activation_resident
            if not ensure_activation_resident(runtime_ready=True, port=args.port):
                _show_error("Normal Mode opened, but the global Ctrl+Space activation component did not become ready. Check logs/activation_bootstrap.log. The dashboard will remain available.", "J.A.R.V.I.S. activation warning")
        except Exception as exc:
            try:
                with (PROJECT_ROOT / "logs" / "activation_bootstrap.log").open("a", encoding="utf-8") as fh:
                    fh.write(f"open_dashboard activation bootstrap failed: {exc!r}\n")
            except Exception:
                pass
    # Open ONLY the dashboard window. The sidebar is untouched.
    open_dashboard_window(port=args.port)
    print(f"JARVIS dashboard opening at {base}{DEFAULT_DASHBOARD_ROUTE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

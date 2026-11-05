#!/usr/bin/env python3
"""Start the JARVIS runtime and its Windows-global Ctrl+Space component safely.

This is the single bootstrap target for the Desktop opener, explicit activation
launcher, and optional Windows logon registration. The HTTP server is started
first because the activation component intentionally requires the runtime's
private local activation token before it registers the hotkey.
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
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
RUN_SCRIPT = ROOT / "run_jarvis.py"
ACTIVATION_SCRIPT = SRC / "jarvis_frontend" / "activation.py"
UI_BUILD_ID = "2026.10.29-normal-mode-integrated-2"
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "activation_bootstrap.log"
DEFAULT_PORT = 8765
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0


def _log(event: str, **fields) -> None:
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        record = {"time": datetime.now().astimezone().isoformat(timespec="seconds"), "event": event, **fields}
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _python_exe() -> str:
    """Choose the project venv when present, otherwise this process' interpreter."""
    candidates = [ROOT / ".venv" / "Scripts" / "python.exe", ROOT / "venv" / "Scripts" / "python.exe"]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def _pythonw_exe() -> str:
    """Choose a windowless interpreter matching the selected Python installation."""
    selected = Path(_python_exe())
    for candidate in (selected.with_name("pythonw.exe"), Path(sys.executable).with_name("pythonw.exe")):
        if candidate.is_file():
            return str(candidate)
    return str(selected)


def runtime_healthy(port: int = DEFAULT_PORT, timeout: float = 1.5) -> bool:
    """Verify that this port serves the current backend build and Normal UI assets."""
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(base + "/api/health", timeout=timeout) as response:
            if response.status != 200:
                return False
        with urllib.request.urlopen(base + "/api/runtime", timeout=timeout) as response:
            runtime_info = json.load(response)
            if runtime_info.get("service") != "jarvis-frontend" or runtime_info.get("uiBuild") != UI_BUILD_ID:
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
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.25)
            return sock.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False


def _run_activation_check(port: int, timeout: float = 4.0) -> tuple[bool, bool]:
    """Return (resident, resident_and_using_the_requested_healthy_runtime)."""
    try:
        result = subprocess.run(
            [_python_exe(), str(ACTIVATION_SCRIPT), "--check", "--status-json", "--port", str(port)],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=timeout, creationflags=CREATE_NO_WINDOW,
        )
        output = result.stdout or ""
        # Parse structured JSON status
        import json
        try:
            status = json.loads(output.strip().split('\n')[-1])  # Last line should be JSON
            resident = status.get("activation_component", {}).get("running", False)
            runtime_matches = status.get("jarvis_runtime", {}).get("healthy", False)
        except (json.JSONDecodeError, IndexError, KeyError):
            # Fallback to old string matching for backward compatibility
            resident = "RUNNING (owns Ctrl+Shift+Space)" in output
            runtime_matches = f"healthy on 127.0.0.1:{port}" in output
        _log("activation_check", returncode=result.returncode, port=port,
             resident=resident, runtime_matches=runtime_matches, output=output[-1200:])
        return resident, bool(result.returncode == 0 and resident and runtime_matches)
    except Exception as exc:
        _log("activation_check_failed", port=port, error=repr(exc))
        return False, False


def _stop_resident_activation(port: int) -> bool:
    """Ask a stale resident hotkey process to release its global registration."""
    try:
        result = subprocess.run(
            [_python_exe(), str(ACTIVATION_SCRIPT), "--stop", "--port", str(port)],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=5.0, creationflags=CREATE_NO_WINDOW,
        )
        _log("activation_stop_requested", port=port, returncode=result.returncode,
             output=(result.stdout or "")[-1000:])
    except Exception as exc:
        _log("activation_stop_failed", port=port, error=repr(exc))
        return False
    deadline = time.monotonic() + 6.0
    while time.monotonic() < deadline:
        resident, ready = _run_activation_check(port, timeout=2.0)
        if not resident:
            return True
        time.sleep(0.25)
    _log("activation_stop_timeout", port=port)
    return False

def ensure_runtime_ready(port: int = DEFAULT_PORT, timeout: float = 45.0) -> bool:
    if runtime_healthy(port):
        _log("runtime_already_healthy", port=port)
        return True
    if not RUN_SCRIPT.is_file():
        _log("runtime_entry_missing", path=str(RUN_SCRIPT))
        return False
    if _port_in_use(port):
        # Reuse the desktop opener's conservative migration logic. It only stops
        # a stale server after proving its PID runs this project's run_jarvis.py.
        try:
            from open_dashboard import stop_stale_project_runtime
            if not stop_stale_project_runtime(port):
                _log("runtime_port_conflict_not_safe_to_stop", port=port)
                return False
        except Exception as exc:
            _log("runtime_stale_stop_failed", port=port, error=repr(exc))
            return False
    try:
        log_handle = LOG_FILE.open("a", encoding="utf-8")
        child = subprocess.Popen(
            [_pythonw_exe(), str(RUN_SCRIPT), "--serve-only", "--port", str(port)],
            cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=log_handle, stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW, close_fds=True,
        )
        log_handle.close()
        _log("runtime_start_requested", pid=child.pid, port=port)
    except Exception as exc:
        _log("runtime_start_failed", error=repr(exc))
        return False

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if runtime_healthy(port):
            _log("runtime_ready", port=port)
            return True
        if child.poll() is not None:
            # Another concurrent bootstrap may have won the port race. Recheck health before failing.
            if runtime_healthy(port):
                _log("runtime_race_won_by_other_instance", port=port)
                return True
            _log("runtime_process_exited_early", returncode=child.returncode)
            return False
        time.sleep(0.25)
    _log("runtime_ready_timeout", port=port, timeout=timeout)
    return False


def ensure_activation_resident(*, runtime_ready: bool = False, port: int = DEFAULT_PORT, timeout: float = 12.0) -> bool:
    """Ensure a resident process owns Ctrl+Space for this exact runtime port."""
    if os.name != "nt":
        _log("activation_unavailable_non_windows")
        return False
    if runtime_ready:
        if not runtime_healthy(port):
            _log("activation_requires_current_runtime", port=port)
            return False
    elif not ensure_runtime_ready(port=port):
        _log("activation_aborted_runtime_unavailable", port=port)
        return False

    resident, ready = _run_activation_check(port)
    if ready:
        _log("activation_already_resident", port=port)
        return True
    if resident:
        _log("stale_activation_resident_for_other_or_unhealthy_runtime", port=port)
        if not _stop_resident_activation(port):
            _log("stale_activation_could_not_be_stopped", port=port)
            return False
    if not ACTIVATION_SCRIPT.is_file():
        _log("activation_entry_missing", path=str(ACTIVATION_SCRIPT))
        return False

    try:
        log_handle = LOG_FILE.open("a", encoding="utf-8")
        child = subprocess.Popen(
            [_pythonw_exe(), str(ACTIVATION_SCRIPT), "--port", str(port)], cwd=str(ROOT),
            stdin=subprocess.DEVNULL, stdout=log_handle, stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW, close_fds=True,
        )
        log_handle.close()
        _log("activation_start_requested", pid=child.pid, port=port)
    except Exception as exc:
        _log("activation_start_failed", port=port, error=repr(exc))
        return False

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resident, ready = _run_activation_check(port, timeout=2.0)
        if ready:
            _log("activation_ready", pid=child.pid, port=port)
            return True
        if child.poll() is not None:
            _log("activation_process_exited_early", returncode=child.returncode, port=port)
            return False
        time.sleep(0.25)
    _log("activation_ready_timeout", timeout=timeout, port=port)
    return False

def _show_error(message: str) -> None:
    _log("bootstrap_error", message=message)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message + f"\n\nLog: {LOG_FILE}", "J.A.R.V.I.S. startup", 0x10)
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap JARVIS runtime and global Ctrl+Space activation")
    parser.add_argument("--check", action="store_true", help="check runtime and activation without starting them")
    parser.add_argument("--activation-only", action="store_true", help="start activation only after the runtime is healthy")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    if os.name != "nt":
        print("JARVIS global Ctrl+Space activation requires Windows.")
        return 2
    if args.check:
        resident, activation_ok = _run_activation_check(args.port)
        ok = runtime_healthy(args.port) and activation_ok
        print("JARVIS runtime + Ctrl+Shift+Space activation: " + ("READY" if ok else "NOT READY"))
        return 0 if ok else 1
    if args.activation_only:
        ready = runtime_healthy(args.port)
        ok = ready and ensure_activation_resident(runtime_ready=True, port=args.port)
    else:
        ok = ensure_runtime_ready(port=args.port) and ensure_activation_resident(runtime_ready=True, port=args.port)
    if not ok:
        message = "JARVIS could not start the global Ctrl+Shift+Space component. Check that Python and dependencies are installed and that another app is not using Ctrl+Shift+Space."
        _show_error(message)
        return 1
    print("JARVIS runtime is ready. Global Ctrl+Shift+Space activation is running.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

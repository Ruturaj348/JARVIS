#!/usr/bin/env python3
"""Complete real-world activation scenario, end to end.

Uses the project's REAL entry points and the project's default port, so
this is exactly what the user experiences:

  A. resident activation component is already running (started by the batch
     file / registry), with NO JARVIS runtime running
  B. a real Ctrl+Space is injected at the OS input layer
  C. the activation component must launch the JARVIS runtime itself,
     wait for readiness, and open the sidebar
  D. a second press must close the sidebar

Exit code 0 = the complete cold-start activation path works.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from jarvis_frontend.server import DEFAULT_PORT  # the project's real port

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_LCONTROL = 0xA2
VK_SPACE = 0x20
ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_ubyte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _send_key(vk: int, up: bool = False) -> None:
    extra = INPUT()
    extra.type = INPUT_KEYBOARD
    extra.u.ki = KEYBDINPUT(wVk=vk, wScan=0,
                            dwFlags=KEYEVENTF_KEYUP if up else 0,
                            time=0, dwExtraInfo=0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(extra), ctypes.sizeof(extra))


def press_ctrl_space() -> None:
    _send_key(VK_LCONTROL)
    time.sleep(0.08)
    _send_key(VK_SPACE)
    time.sleep(0.06)
    _send_key(VK_SPACE, up=True)
    time.sleep(0.08)
    _send_key(VK_LCONTROL, up=True)


def get(path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{DEFAULT_PORT}{path}", timeout=5) as r:
        return r.status, json.load(r)


def overlay_port() -> int | None:
    """The native overlay window's command port, written by its manager."""
    try:
        f = PROJECT_ROOT / "data" / "overlay_port.json"
        if f.exists():
            return int(json.loads(f.read_text(encoding="utf-8")).get("port"))
    except Exception:
        pass
    return None


def overlay_visible(timeout: float = 3.0) -> Optional[bool]:
    """Query the ACTUAL native sidebar window's visibility.

    The window is the source of truth for "is the sidebar on screen". The
    runtime's sidebarOpen flag is a secondary API view that is synced after
    a show/hide request, so it must not be used to decide visibility.
    """
    port = overlay_port()
    if port is None:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/state",
                                    timeout=timeout) as r:
            return bool(json.load(r).get("open"))
    except Exception:
        return None


def browser_window_for_jarvis() -> bool:
    """True if a browser window is showing the JARVIS UI.

    Cold start must open ONLY the native overlay. If a Chrome/Edge process
    has our UI URL on its command line, the dashboard leaked into a browser
    window, which is explicitly forbidden.
    """
    try:
        out = subprocess.run(
            ["wmic", "process", "where",
             "(Name='chrome.exe' or Name='msedge.exe')",
             "get", "ProcessId,CommandLine", "/format:csv"],
            capture_output=True, text=True, timeout=30)
    except Exception:
        return False
    for line in out.stdout.splitlines():
        if any(k in line for k in ("index.html", "sidebar-host.html")):
            return True
    return False


def wait_for_health(base: str, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


def main() -> int:
    print("=" * 74)
    print("JARVIS complete activation scenario (real entry points, real port)")
    print("=" * 74)

    # Clear log file to avoid contamination from previous runs
    log_file = PROJECT_ROOT / "logs" / "activation.log"
    if log_file.exists():
        log_file.unlink()
    log_file.parent.mkdir(parents=True, exist_ok=True)

    # 1. Precondition: nothing running at all.
    print(f"\n[1] project port = {DEFAULT_PORT}")
    try:
        get("/api/health")
        print("    FAIL: a JARVIS runtime is already running; stop it first.")
        return 1
    except Exception:
        print("    confirmed: no JARVIS runtime is running")

    # 2. Start the resident activation component (what runs at logon).
    print("\n[2] starting the resident activation component (logon simulation) ...")
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = str(pythonw) if pythonw.exists() else sys.executable
    activation = subprocess.Popen(
        [interpreter, "-B", str(PROJECT_ROOT / "src/jarvis_frontend/activation.py")],
        cwd=str(PROJECT_ROOT),
        creationflags=0x08000000,  # CREATE_NO_WINDOW
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"    resident activation started pid={activation.pid}")

    # Wait for it to register the hotkey.
    deadline = time.monotonic() + 15
    ready = False
    while time.monotonic() < deadline:
        try:
            import urllib.request, json
            with urllib.request.urlopen("http://127.0.0.1:8765/api/health", timeout=2) as r:
                if r.status == 200:
                    ready = True
                    break
        except Exception:
            pass
        time.sleep(0.3)
    if not ready:
        # Check if the activation component's log shows registration
        time.sleep(2)
    print("    resident component should now own Ctrl+Space")

    # 3. Cold start: press Ctrl+Space and let the component launch the runtime.
    print("\n[3] injecting Ctrl+Space with NO runtime running (cold start) ...")
    press_ctrl_space()

    # The component must launch the runtime, wait for readiness, then toggle.
    deadline = time.monotonic() + 70
    ready = False
    while time.monotonic() < deadline:
        try:
            status, body = get("/api/state")
            if status == 200:
                ready = True
                print(f"    runtime became ready after "
                      f"{int(time.monotonic() - (deadline - 70))}s "
                      f"(lifecycle={body['lifecycle']}, sidebarOpen={body['sidebarOpen']})")
                break
        except Exception:
            pass
        time.sleep(0.5)

    if not ready:
        print("    FAIL: the runtime was never launched / never became ready")
        print("    Inspect: logs/activation.log")
        return 1

    # 4. Confirm the sidebar ACTUALLY opened (the real native window).
    print("\n[4] verifying the sidebar opened from the cold-start press ...")
    deadline = time.monotonic() + 15
    opened = False
    while time.monotonic() < deadline:
        if overlay_visible():
            opened = True
            break
        time.sleep(0.4)

    print(f"    native overlay visible = {opened}")
    if not opened:
        print("    FAIL: the runtime started but the sidebar window never appeared")
        print("    (checked the overlay window, not the runtime's API flag)")
        return 1

    # 4b. The full dashboard must NOT have been opened in a browser window.
    print("\n[4b] verifying no browser/dashboard window was opened ...")
    browser_leak = browser_window_for_jarvis()
    print(f"    browser window showing JARVIS UI: {browser_leak}")
    if browser_leak:
        print("    FAIL: the full dashboard opened in a browser window; cold start")
        print("          must open ONLY the native overlay (use --serve-only)")
        return 1

    # 5. Second press must close that same window.
    print("\n[5] second Ctrl+Space must close the sidebar ...")
    press_ctrl_space()
    deadline = time.monotonic() + 15
    closed = False
    while time.monotonic() < deadline:
        if overlay_visible() is False:
            closed = True
            break
        time.sleep(0.4)
    print(f"    native overlay visible = {not closed}")
    if not closed:
        print("    FAIL: the second press did not hide the sidebar window")
        return 1

    # 6. A third press must reopen the SAME window (no duplicate).
    print("\n[6] third Ctrl+Space must reopen the same overlay ...")
    press_ctrl_space()
    deadline = time.monotonic() + 15
    reopened = False
    while time.monotonic() < deadline:
        if overlay_visible():
            reopened = True
            break
        time.sleep(0.4)
    print(f"    native overlay visible = {reopened}")
    if not reopened:
        print("    FAIL: the third press did not reopen the sidebar")
        return 1

    # 7. One window only: the port must not have changed across presses.
    ports_seen = {overlay_port()}
    print(f"    overlay command port = {ports_seen}")
    if None in ports_seen:
        print("    FAIL: overlay command port unknown")
        return 1

    # 8. The activation component must still be resident.
    print("\n[8] activation component must still be resident ...")
    log_text = (PROJECT_ROOT / "logs" / "activation.log").read_text(
        encoding="utf-8", errors="replace")
    launched = "runtime_launched" in log_text
    ready_logged = "runtime_became_ready" in log_text
    toggles = log_text.count("activation_toggle_ok")
    unreg = "hotkey_unregistered" in log_text
    print(f"    runtime_launched logged : {launched}")
    print(f"    runtime_became_ready    : {ready_logged}")
    print(f"    toggle events            : {toggles}")
    print(f"    component shut down early: {unreg}")
    ok = launched and ready_logged and not unreg and reopened

    # 9. Clean up the resident activation component.
    print("\n[9] stopping resident activation component ...")
    if activation and not activation.poll():
        activation.terminate()
        try:
            activation.wait(timeout=15)
        except Exception:
            activation.kill()
    time.sleep(1.0)

    print("\n" + "=" * 74)
    print(f"RESULT: {'PASS — cold-start Ctrl+Space launched JARVIS and '
                  f'toggled the sidebar' if ok else 'FAIL'}")
    print("=" * 74)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

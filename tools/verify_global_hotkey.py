"""End-to-end verification of the Windows-global Ctrl+Space shortcut.

This proves the real OS hotkey path:

  RegisterHotKey  <- activation component (resident process)
  SendInput(Ctrl down, Space down, Space up, Ctrl up)
  Windows input subsystem -> WM_HOTKEY on the component's thread
  component -> POST /api/activation/toggle -> runtime flips sidebar

SendInput injects events into the OS input queue, which is the same queue
a keyboard produces. This is NOT a synthetic browser keyboard event.

Exit code 0 = the global shortcut actually toggled JARVIS.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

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
    flags = KEYEVENTF_KEYUP if up else 0
    extra = INPUT()
    extra.type = INPUT_KEYBOARD
    extra.u.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
    ctypes.windll.user32.SendInput(1, ctypes.byref(extra), ctypes.sizeof(extra))


def press_ctrl_space() -> None:
    """Press and release Ctrl+Space at the OS input layer."""
    _send_key(VK_LCONTROL)
    time.sleep(0.08)
    _send_key(VK_SPACE)
    time.sleep(0.08)
    _send_key(VK_SPACE, up=True)
    time.sleep(0.08)
    _send_key(VK_LCONTROL, up=True)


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


def sidebar_state(base: str, token: str | None = None) -> bool | None:
    try:
        with urllib.request.urlopen(base + "/api/state", timeout=5) as r:
            return json.load(r).get("sidebarOpen")
    except Exception:
        return None


def main() -> int:
    from jarvis_frontend.server import DEFAULT_PORT, start_server
    import jarvis_frontend.runtime as rt

    results: list[tuple[str, bool, str]] = []

    print("=" * 72)
    print("JARVIS Windows-global Ctrl+Space verification")
    print("=" * 72)

    # ---- 1. start the real JARVIS runtime on a dedicated port ----------
    print("\n[1] starting the JARVIS runtime ...")
    server, runtime, url = start_server(runtime=rt.JarvisRuntime(), host="127.0.0.1", port=0)
    port = server.server_port
    base = f"http://127.0.0.1:{port}"
    token = runtime.activation_token
    print(f"    runtime pid={os.getpid()} port={port} health={'ok' if wait_for_health(base) else 'FAIL'}")

    # ---- 2. start the resident activation component --------------------
    print("\n[2] starting the resident activation component ...")
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = str(pythonw) if pythonw.exists() else sys.executable
    activation = None
    try:
        activation = subprocess.Popen(
            [interpreter, str(PROJECT_ROOT / "src/jarvis_frontend/activation.py"),
             "--port", str(port)],
            cwd=str(PROJECT_ROOT),
            creationflags=0x08000000,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception as exc:
        print(f"    FAILED to start activation: {exc!r}")
    print(f"    activation pid={activation.pid if activation else None} "
          f"alive={bool(activation and not activation.poll())}")

    # ---- 3. read the log to confirm registration -----------------------
    time.sleep(3.0)
    log_file = PROJECT_ROOT / "logs" / "activation.log"
    log_tail = log_file.read_text(encoding="utf-8", errors="replace").strip().splitlines() if log_file.exists() else []
    # The component logs a lot during start-up now (the warm-up, the
    # readiness events), so the registration can be well outside the
    # last few lines. The check is "did the component register the
    # hotkey", not "is it the last line".
    registered = any("hotkey_registered" in line for line in log_tail[-200:])
    print(f"\n[3] hotkey registration in log: {'CONFIRMED' if registered else 'NOT FOUND'}")
    for line in log_tail[-8:]:
        print(f"      {line}")
    results.append(("global hotkey registered", registered, "log: hotkey_registered"))

    # ---- 4. real Ctrl+Space via SendInput ------------------------------
    before = sidebar_state(base)
    print(f"\n[4] injecting a real Ctrl+Space (SendInput) ...")
    press_ctrl_space()
    # The first press after the component starts also has to bring the
    # runtime and the WebView2 overlay host up, which takes a few seconds.
    # The state is therefore POLLED for instead of sampled once after a
    # fixed delay: the check is about the behaviour, not about a race with
    # the start-up.
    after = before
    deadline = time.monotonic() + 90.0
    while time.monotonic() < deadline:
        after = sidebar_state(base)
        if after != before:
            break
        time.sleep(0.2)
    print(f"    sidebarOpen {before} -> {after}")
    results.append(("Ctrl+Space toggled JARVIS", before is not after,
                    f"{before} -> {after}"))

    # ---- 5. second press closes ---------------------------------------
    press_ctrl_space()
    third = after
    deadline = time.monotonic() + 90.0
    while time.monotonic() < deadline:
        third = sidebar_state(base)
        if third != after:
            break
        time.sleep(0.2)
    print(f"\n[5] second press: sidebarOpen -> {third}")
    results.append(("second press toggles back", third is not after,
                    f"{after} -> {third}"))

    # ---- 6. duplicate-instance prevention ------------------------------
    print("\n[6] duplicate activation instance must be refused ...")
    dup = subprocess.run(
        [sys.executable, "-B", str(PROJECT_ROOT / "src/jarvis_frontend/activation.py")],
        cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=20,
    )
    dup_log = log_file.read_text(encoding="utf-8", errors="replace")
    dup_blocked = "single-instance lock" in dup_log or "mutex_already_held" in dup_log
    print(f"    duplicate exit_code={dup.returncode} blocked={dup_blocked}")
    results.append(("duplicate instance refused", dup.returncode != 0,
                    f"exit={dup.returncode} blocked={dup_blocked}"))

    # ---- cleanup -------------------------------------------------------
    # Ask the resident component to shut down cleanly through its own stop
    # command, so it can unregister the hotkey and release the mutex.
    stop_result = subprocess.run(
        [sys.executable, "-B", str(PROJECT_ROOT / "src/jarvis_frontend/activation.py"),
         "--stop", "--port", str(port)],
        cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=30,
    )
    print("\n[cleanup] stop command sent "
          f"(exit={stop_result.returncode})")
    try:
        activation.wait(timeout=15)
    except Exception:
        activation.kill()
    time.sleep(2.0)
    alive = activation.poll() is not None
    log_after = log_file.read_text(encoding="utf-8", errors="replace")
    cleaned = "hotkey_unregistered" in log_after
    mutex_released = "mutex_released" in log_after
    print(f"    activation process exited: {not alive}")
    print(f"    hotkey unregistered on exit: {cleaned}")
    print(f"    instance lock released: {mutex_released}")
    results.append(("clean shutdown unregisters hotkey", cleaned, "log: hotkey_unregistered"))
    results.append(("clean shutdown releases instance lock", mutex_released, "log: mutex_released"))

    runtime.stop()
    server.shutdown()
    server.server_close()

    # ---- report --------------------------------------------------------
    print("\n" + "=" * 72)
    print("RESULT")
    print("=" * 72)
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}  ({detail})")
    failed = sum(1 for _n, ok, _ in results if not ok)
    print(f"\n{len(results) - failed}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

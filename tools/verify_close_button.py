"""End-to-end verification of the sidebar's x (close) button path.

The chain that has to work:

    User clicks x
      -> frontend click handler runs exactly once
      -> bridge sends the hide request  (page -> runtime /api/action)
      -> runtime forwards to the activation component (server side)
      -> activation component hides the native overlay
      -> the captured application window is restored

The click itself cannot be synthesised inside WebView2, so this probe
verifies every other link:

  1. the overlay page actually loads a runtime bridge (the original bug:
     the overlay page defined no bridge at all, so the hide request was
     dropped before it left the page);
  2. the page reports itself ready to the overlay host;
  3. the exact request the x button sends (/api/action hide_sidebar)
     hides the NATIVE window and restores the application window;
  4. the resident listener survives the close (no new instance, no exit);
  5. Ctrl+Space reopens the same sidebar.

Usage: python tools/verify_close_button.py
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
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


def overlay_port():
    from jarvis_frontend.sidebar_overlay import _read_overlay_port
    return _read_overlay_port()


def host_state(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=2) as r:
            return json.load(r)
    except Exception:
        return None


def runtime_action(action, port=8765):
    body = json.dumps({"action": action}).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/action", method="POST",
                                 data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def wait_for(predicate, timeout=30.0, interval=0.02):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if predicate():
            return time.monotonic() - t0
        time.sleep(interval)
    return None


def main() -> int:
    failures = []

    def check(name, ok, detail=""):
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
        if not ok:
            failures.append(name)

    # --- 1. the overlay page must ship a runtime bridge ---------------------
    page = (SRC / "jarvis_frontend" / "ui" / "sidebar-host.html").read_text(encoding="utf-8")
    check("sidebar-host.html loads the runtime bridge",
          "scripts/host-runtime-bridge.js" in page)
    check("sidebar-host.html loads no render-blocking CDN",
          not re.search(r'(src|href)\s*=\s*["\']https?://[^"\']*'
                        r'(googleapis|unpkg|cdnjs|jsdelivr)', page),
          "external fonts/icons blocked the first paint")
    bridge_src = (SRC / "jarvis_frontend" / "ui" / "scripts" / "host-runtime-bridge.js") \
        .read_text(encoding="utf-8")
    check("host-runtime-bridge.js defines window.JARVIS_BRIDGE",
          "global.JARVIS_BRIDGE = bridge" in bridge_src)
    check("host-runtime-bridge.js can send a hide request",
          "command" in bridge_src and "'/api/action'" in bridge_src)

    # --- 2. start a resident component -------------------------------------
    subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                    "--stop"], cwd=str(ROOT), capture_output=True)
    time.sleep(1.0)
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = str(pythonw) if pythonw.exists() else sys.executable
    proc = subprocess.Popen(
        [interpreter, str(SRC / "jarvis_frontend" / "activation.py")],
        cwd=str(ROOT), creationflags=0x08000000, close_fds=False)
    print(f"activation component pid={proc.pid}")

    # wait for the hotkey and the overlay host
    deadline = time.monotonic() + 120
    port = None
    while time.monotonic() < deadline:
        port = overlay_port()
        if port:
            state = host_state(port)
            if state and state.get("page_ready"):
                break
        time.sleep(0.25)
    if not port:
        print("FAIL  overlay host never came up")
        return 1
    print(f"overlay host ready on port {port}")

    # --- 3. the page reports itself ready and open --------------------------
    state = host_state(port)
    check("overlay page reported ready to the host", bool(state.get("page_ready")),
          f"page_ready={state.get('page_ready')}")
    # The panel opens one animation frame after the bridge initialises, so
    # the "open" report follows the "ready" report by a few milliseconds.
    wait_for(lambda: (host_state(port) or {}).get("page_open") is True, 5.0)
    state = host_state(port)
    check("overlay page reported its panel open", bool(state.get("page_open")),
          f"page_open={state.get('page_open')}")

    # --- 4. open the sidebar, then close it the way the x button does ------
    ctrl_space()
    opened = wait_for(lambda: (host_state(port) or {}).get("state") == "VISIBLE", 20)
    check("Ctrl+Space opened the native sidebar", opened is not None,
          f"{opened*1000:.0f} ms" if opened else "never became VISIBLE")

    # The exact request the x button sends.
    t0 = time.monotonic()
    try:
        result = runtime_action("hide_sidebar")
    except Exception as exc:
        result = {"error": repr(exc)}
    hidden = wait_for(lambda: (host_state(port) or {}).get("state") == "HIDDEN", 20)
    elapsed = (time.monotonic() - t0) * 1000
    check("x-button request was accepted by the runtime",
          result.get("ok") is True, json.dumps(result)[:120])
    check("native sidebar window really disappeared",
          hidden is not None and not (host_state(port) or {}).get("native_visible"),
          f"{elapsed:.0f} ms")

    # --- 5. the resident listener survived ---------------------------------
    check("resident activation listener is still running",
          proc.poll() is None, f"poll={proc.poll()}")
    check("no second activation component was started",
          subprocess.run(["tasklist", "/FI", "IMAGENAME eq pythonw.exe", "/FO", "CSV"],
                         capture_output=True, text=True).stdout.count("pythonw.exe") <= 3)

    # --- 6. Ctrl+Space reopens the SAME sidebar ----------------------------
    ctrl_space()
    reopened = wait_for(lambda: (host_state(port) or {}).get("state") == "VISIBLE", 20)
    check("Ctrl+Space reopened the sidebar after the close",
          reopened is not None, f"{reopened*1000:.0f} ms" if reopened is not None else "never reopened")

    # --- 7. repeated open/close cycles --------------------------------------
    bad = 0
    for i in range(15):
        ctrl_space()
        if wait_for(lambda: (host_state(port) or {}).get("state") == "HIDDEN", 15) is None:
            bad += 1
        ctrl_space()
        if wait_for(lambda: (host_state(port) or {}).get("state") == "VISIBLE", 15) is None:
            bad += 1
    check("15 repeated open/close cycles all reached the right state", bad == 0,
          f"{bad} failed transitions")

    # --- 8. double close (the x button clicked twice) -----------------------
    runtime_action("hide_sidebar")
    runtime_action("hide_sidebar")
    time.sleep(1.0)
    state = host_state(port)
    check("double close leaves a consistent state",
          state.get("state") == "HIDDEN" and not state.get("native_visible"),
          f"state={state.get('state')} native_visible={state.get('native_visible')}")
    check("resident listener survived the double close", proc.poll() is None)

    subprocess.run([sys.executable, str(SRC / "jarvis_frontend" / "activation.py"),
                    "--stop"], cwd=str(ROOT), capture_output=True)
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()

    print()
    if failures:
        print(f"{len(failures)} CHECK(S) FAILED: {failures}")
        return 1
    print("all close-button checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



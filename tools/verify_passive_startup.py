"""Run start_jarvis_activation.bat and report the REAL passive state.

Checks after the batch exits:
  - activation component resident?
  - Ctrl+Space registered?
  - overlay host running?
  - any VISIBLE JARVIS overlay window on screen?
  - any browser window showing the dashboard?
Any visible JARVIS window = the startup is NOT passive (bug).

Exit 0 = startup is passive (nothing visible).
       1 = a JARVIS window appeared at startup.
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BAT = ROOT / "start_jarvis_activation.bat"
LOG = ROOT / "logs" / "activation.log"
PORT_FILE = ROOT / "data" / "overlay_port.json"

user32 = ctypes.windll.user32
EnumWindows = user32.EnumWindows
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)


def _titles():
    got = []

    def cb(hwnd, _l):
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            got.append({"hwnd": int(hwnd), "title": buf.value,
                        "visible": bool(user32.IsWindowVisible(hwnd))})
        return True

    EnumWindows(EnumWindowsProc(cb), 0)
    return got


def overlay_port():
    try:
        if PORT_FILE.exists():
            return int(json.loads(PORT_FILE.read_text(encoding="utf-8"))["port"])
    except Exception:
        pass
    return None


def overlay_state():
    p = overlay_port()
    if p is None:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{p}/state", timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def main():
    out_file = ROOT / "logs" / "_passive_startup_out.txt"
    print("=== running start_jarvis_activation.bat ===")
    # Output goes to a FILE, not a pipe: a pipe would only see EOF after the
    # resident component (which inherits the handles) exits.
    with open(out_file, "w", encoding="utf-8", errors="replace") as fh:
        r = subprocess.run(["cmd.exe", "/c", str(BAT)], stdout=fh,
                           stderr=subprocess.STDOUT, timeout=90)
    text = out_file.read_text(encoding="utf-8", errors="replace")
    print(text.strip()[-1400:])
    print(f"(batch exit code: {r.returncode})")

    print("\n=== post-startup state (polling 15s) ===")
    samples = []
    first_visible = None
    for i in range(15):
        time.sleep(1.0)
        titles = _titles()
        jarvis_windows = [t for t in titles
                          if "j.a.r.v.i.s" in t["title"].lower()
                          or "jarvis" in t["title"].lower()
                          or "sidebar" in t["title"].lower()]
        vis = [w for w in jarvis_windows if w["visible"]]
        samples.append(len(vis))
        if vis and first_visible is None:
            first_visible = (i + 1, vis[0])
    print(f"visible-count samples (1/s for 15s): {samples}")

    titles = _titles()
    jarvis_windows = [t for t in titles
                      if "j.a.r.v.i.s" in t["title"].lower()
                      or "jarvis" in t["title"].lower()
                      or "sidebar" in t["title"].lower()]
    print(f"OS windows mentioning JARVIS/sidebar: {len(jarvis_windows)}")
    for w in jarvis_windows:
        print("   ", w)

    if first_visible:
        print(f"   first visible sample at t+{first_visible[0]}s: {first_visible[1]}")

    visible = [w for w in jarvis_windows if w["visible"]]

    browser_leak = []
    out = subprocess.run(["wmic", "process", "where",
                          "(Name='chrome.exe' or Name='msedge.exe')",
                          "get", "ProcessId,CommandLine", "/format:csv"],
                         capture_output=True, text=True, timeout=30)
    for line in out.stdout.splitlines():
        if "index.html" in line or "sidebar-host.html" in line:
            browser_leak.append(line.strip())
    print(f"browser windows showing JARVIS UI: {len(browser_leak)}")

    registered = False
    if LOG.exists():
        text = LOG.read_text(encoding="utf-8", errors="replace")
        registered = "hotkey_registered" in text

    print(f"Ctrl+Space registered (log): {registered}")
    print(f"overlay host state:          {overlay_state()}")

    # Full activation log: shows whether a hotkey ever arrived at startup.
    if LOG.exists():
        print("\n--- activation log ---")
        for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]:
            print("   ", line)

    print("\n=== verdict ===")
    problems = []
    if visible:
        problems.append(f"{len(visible)} visible JARVIS window(s) at startup")
    if browser_leak:
        problems.append(f"{len(browser_leak)} browser window(s) showing JARVIS UI")
    if not registered:
        problems.append("Ctrl+Space not registered")

    if problems:
        for p in problems:
            print("  FAIL:", p)
        print("\nRESULT: FAIL - startup is not passive")
        return 1
    print("  startup is passive: no JARVIS window shown, hotkey registered")
    print("\nRESULT: PASS - activation starts passively")
    return 0


if __name__ == "__main__":
    sys.exit(main())
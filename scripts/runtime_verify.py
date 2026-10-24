#!/usr/bin/env python3
"""Runtime verification for JARVIS feature integration.

Runs REAL operations against a live JARVIS runtime on this machine:

* launches Notepad (then terminates the spawned process),
* launches File Explorer (then closes only the new window),
* opens YouTube and performs a YouTube/web search in Chrome,
* rejects a javascript: URL,
* launches the JARVIS app window and checks it is maximized inside the
  Windows work area (taskbar visible).

This is a manual/physical Windows check helper — do NOT wire it into the
automated pytest suite.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import psutil

from jarvis_frontend.apps import find_browser
from jarvis_frontend.launcher import _browser_args, _maximize_jarvis_windows, PAGE_TITLE_MARKER
from jarvis_frontend.server import start_server

user32 = ctypes.windll.user32


def _visible_windows() -> list[tuple[str, str]]:
    out = []
    cb_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            t = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, t, n + 1)
            c = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, c, 256)
            out.append((t.value, c.value, hwnd))
        return True

    user32.EnumWindows(cb_type(cb), 0)
    return out


def work_area() -> wintypes.RECT:
    rect = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
    return rect


def find_jarvis_window():
    for title, _cls, hwnd in _visible_windows():
        if PAGE_TITLE_MARKER.lower() in title.lower():
            return hwnd, title
    return None, None


def post(base: str, payload: dict):
    req = Request(base + "/api/action", data=json.dumps(payload).encode(),
                  headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=15) as r:
            return r.status, json.load(r)
    except HTTPError as e:
        return e.code, json.load(e)


def main() -> int:
    report: list[tuple[str, bool, str]] = []
    server, runtime, url = start_server(port=0)
    base = url.replace("/?demo=0", "")
    try:
        # --- 1. Notepad: real launch, real verification, cleanup --------
        st, out = post(base, {"action": "launch_app", "app_id": "notepad"})
        r = out.get("result", {})
        report.append(("notepad launch", bool(r.get("ok")), f"HTTP {st}, verified_by={r.get('verified_by')}, pid={r.get('pid')}"))
        if r.get("ok") and r.get("pid"):
            time.sleep(1.0)
            try:
                psutil.Process(r["pid"]).terminate()
                report.append(("notepad cleanup", True, f"terminated pid {r['pid']}"))
            except psutil.Error as e:
                report.append(("notepad cleanup", False, f"failed: {e!r}"))

        # --- 2. File Explorer: launch + verify, close the new window ----
        pre = {(t, c) for t, c, _h in _visible_windows() if c == "CabinetWClass"}
        st, out = post(base, {"action": "launch_app", "app_id": "explorer"})
        r = out.get("result", {})
        report.append(("explorer launch", bool(r.get("ok")), f"HTTP {st}, verified_by={r.get('verified_by')}"))
        time.sleep(1.5)
        post_all = {(t, c, h) for t, c, h in _visible_windows() if c == "CabinetWClass"}
        for t, c, h in post_all:
            if (t, c) not in pre:
                user32.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE — only the new window
                report.append(("explorer cleanup", True, f"closed new window '{t}'"))

        # --- 3. YouTube open --------------------------------------------
        st, out = post(base, {"action": "open_url", "service": "youtube"})
        r = out.get("result", {})
        report.append(("youtube open", bool(r.get("ok")), f"HTTP {st}, verified_by={r.get('verified_by')}"))

        # --- 4. YouTube search ------------------------------------------
        st, out = post(base, {"action": "open_url", "service": "youtube_search", "query": "jarvis ai assistant"})
        r = out.get("result", {})
        report.append(("youtube search", bool(r.get("ok")), f"HTTP {st}, verified_by={r.get('verified_by')}"))

        # --- 5. Web search ----------------------------------------------
        st, out = post(base, {"action": "open_url", "service": "web_search", "query": "windows work area"})
        r = out.get("result", {})
        report.append(("web search", bool(r.get("ok")), f"HTTP {st}, verified_by={r.get('verified_by')}"))

        # --- 6. javascript: URL must be rejected -------------------------
        st, out = post(base, {"action": "open_url", "url": "javascript:alert(1)"})
        report.append(("javascript url rejected", st == 400, f"HTTP {st} (400 expected)"))

        # --- 7. JARVIS app window vs Windows work area -------------------
        browser = find_browser()
        proc = subprocess.Popen(_browser_args(browser, url), cwd=str(ROOT), close_fds=True)
        time.sleep(4.0)
        _maximize_jarvis_windows()
        time.sleep(1.5)
        hwnd, title = find_jarvis_window()
        if hwnd:
            user32.SetProcessDPIAware()  # physical pixels for all metrics below
            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            zoomed = bool(user32.IsZoomed(hwnd))
            # Visible (frameless) bounds: GetWindowRect includes the
            # invisible resize border that every maximized window keeps
            # off-screen, so DWM extended frame bounds are the honest metric.
            bounds = wintypes.RECT()
            if hasattr(ctypes.windll, "dwmapi"):
                ctypes.windll.dwmapi.DwmGetWindowAttribute(
                    hwnd, 9, ctypes.byref(bounds), ctypes.sizeof(bounds))  # DWMWA_EXTENDED_FRAME_BOUNDS
            else:
                user32.GetWindowRect(hwnd, ctypes.byref(bounds))
            # Compare against the work area of the monitor the window is
            # actually on (multi-monitor + mixed DPI safe).
            mi = MONITORINFO(); mi.cbSize = ctypes.sizeof(MONITORINFO)
            user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi))
            wa = mi.rcWork
            inside = (bounds.left >= wa.left - 2 and bounds.top >= wa.top - 2
                      and bounds.right <= wa.right + 2 and bounds.bottom <= wa.bottom + 2)
            passed = zoomed and inside
            report.append(("jarvis window", passed, f"title={title!r}, maximized={zoomed}, "
                           f"visible_bounds=({bounds.left},{bounds.top},{bounds.right},{bounds.bottom}), "
                           f"monitor_work_area=({wa.left},{wa.top},{wa.right},{wa.bottom}), "
                           f"inside_work_area={inside}, "
                           f"taskbar_visible={wa.bottom < mi.rcMonitor.bottom}"))
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # close the test window
            report.append(("jarvis window cleanup", True, "test window closed"))
        else:
            report.append(("jarvis window", False, "WINDOW NOT FOUND"))
    finally:
        runtime.stop()
        server.shutdown()
        server.server_close()

    print("\n=== JARVIS RUNTIME VERIFICATION ===")
    failures = 0
    for name, ok, detail in report:
        if not ok:
            failures += 1
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

from __future__ import annotations

import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from jarvis_frontend.apps import find_browser
from jarvis_frontend.server import start_server

# Marker used to recognise the JARVIS app window for the maximize belt.
PAGE_TITLE_MARKER = "Neural Command Centre"
SIDEBAR_TITLE_MARKER = "J.A.R.V.I.S. — Sidebar"


def _browser_args(browser: str, url: str) -> list[str]:
    """Chromium command line for the JARVIS app window.

    Normal maximize semantics only: the window fills the desktop *work
    area*, so the Windows taskbar stays visible. Exclusive fullscreen,
    kiosk mode and topmost behavior are never used.
    """
    args = [
        browser,
        f"--app={url}",
        "--start-maximized",
        "--no-first-run",
        "--disable-session-crashed-bubble",
    ]
    if os.name == "nt":
        args.append("--disable-features=Translate")
    return args


def _sidebar_browser_args(browser: str, url: str, width: int = 380) -> list[str]:
    """Chromium command line for the JARVIS sidebar window.

    The sidebar window is sized to the work area height with a fixed width,
    positioned at the right edge of the screen. No maximize, no kiosk mode.
    """
    args = [
        browser,
        f"--app={url}",
        f"--window-size={width},1080",  # Height will be adjusted to work area
        "--window-position=0,0",  # Will be positioned by Win32
        "--no-first-run",
        "--disable-session-crashed-bubble",
    ]
    if os.name == "nt":
        args.append("--disable-features=Translate")
    return args


def _maximize_jarvis_windows() -> int:
    """Maximize any visible JARVIS window with normal Win32 semantics.

    SW_MAXIMIZE sizes the window to the desktop *work area*, so the
    Windows taskbar stays visible. This never uses exclusive fullscreen,
    kiosk mode, or topmost behavior.
    """
    if os.name != "nt":
        return 0
    import ctypes

    user32 = ctypes.windll.user32
    cb_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    sw_maximize = 3
    count = 0

    def _cb(hwnd, _lparam):
        nonlocal count
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            if PAGE_TITLE_MARKER.lower() in title.value.lower() and not user32.IsZoomed(hwnd):
                user32.ShowWindow(hwnd, sw_maximize)
                count += 1
        return True

    user32.EnumWindows(cb_type(_cb), 0)
    return count


def _position_sidebar_window() -> int:
    """Position and size the sidebar window at the right edge of the work area."""
    if os.name != "nt":
        return 0
    import ctypes

    user32 = ctypes.windll.user32
    cb_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    sw_show = 5
    count = 0

    # Get work area (excludes taskbar)
    work_area = ctypes.wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work_area), 0)  # SPI_GETWORKAREA

    sidebar_width = 380
    sidebar_height = work_area.bottom - work_area.top
    sidebar_left = work_area.right - sidebar_width

    def _cb(hwnd, _lparam):
        nonlocal count
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            if SIDEBAR_TITLE_MARKER.lower() in title.value.lower():
                # Position at right edge of work area
                user32.SetWindowPos(
                    hwnd, 0,
                    sidebar_left, work_area.top,
                    sidebar_width, sidebar_height,
                    0x0040  # SWP_NOZORDER | SWP_NOACTIVATE
                )
                count += 1
        return True

    user32.EnumWindows(cb_type(_cb), 0)
    return count


def _ensure_maximized(attempts: int = 8, interval: float = 1.0) -> None:
    """Retry briefly; the window may take a moment to appear."""
    for _ in range(attempts):
        if _maximize_jarvis_windows():
            return
        time.sleep(interval)


def _ensure_sidebar_positioned(attempts: int = 8, interval: float = 1.0) -> None:
    """Retry briefly; the sidebar window may take a moment to appear."""
    for _ in range(attempts):
        if _position_sidebar_window():
            return
        time.sleep(interval)


# The dashboard route served by the JARVIS runtime. Keep in one place so the
# eyebrow shortcut and the dashboard opener cannot disagree.
DEFAULT_DASHBOARD_ROUTE = "/?demo=0"


def _dashboard_url(port: int) -> str:
    return f"http://127.0.0.1:{port}{DEFAULT_DASHBOARD_ROUTE}"


def open_dashboard_window(port: int = 8765, maximized: bool = True) -> bool:
    """Open ONLY the full Neural Command Centre window.

    Never touches the compact sidebar overlay. The window is maximised
    inside the Windows work area, so the taskbar stays visible (no exclusive
    fullscreen, no kiosk mode).
    """
    url = _dashboard_url(port)
    browser = find_browser()
    if browser:
        subprocess.Popen(_browser_args(browser, url),
                         cwd=str(Path(__file__).resolve().parents[2]), close_fds=True)
        if maximized:
            _ensure_maximized()
        return True
    webbrowser.open(url)
    return True


def launch(sidebar_only: bool = False, open_browser: bool = True) -> None:
    """Launch the JARVIS application.

    Args:
        sidebar_only: If True, open the compact sidebar page instead of the
                      full Neural Command Centre.
        open_browser: If False, start the backend server only and open no
                      browser window at all. Used by the activation
                      component's cold start, where the native overlay
                      window renders the sidebar via WebView2 and the full
                      dashboard must never be foregrounded.
    """
    server, runtime, url = start_server()
    if not open_browser:
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            runtime.stop()
            server.shutdown()
            server.server_close()
        return
    browser = find_browser()
    try:
        if browser:
            if sidebar_only:
                sidebar_url = f"http://127.0.0.1:{server.server_port}/sidebar-host.html"
                subprocess.Popen(_sidebar_browser_args(browser, sidebar_url),
                                 cwd=str(Path(__file__).resolve().parents[2]), close_fds=True)
                _ensure_sidebar_positioned()
            else:
                subprocess.Popen(_browser_args(browser, url),
                                 cwd=str(Path(__file__).resolve().parents[2]), close_fds=True)
                # Some Chromium builds ignore --start-maximized for --app windows;
                # belt-and-braces via normal Win32 maximize on the work area.
                _ensure_maximized()
        else:
            if sidebar_only:
                sidebar_url = f"http://127.0.0.1:{server.server_port}/sidebar-host.html"
                webbrowser.open(sidebar_url)
            else:
                webbrowser.open(url)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        runtime.stop()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Launch JARVIS")
    parser.add_argument("--sidebar-only", action="store_true",
                        help="Launch only the compact sidebar window")
    args = parser.parse_args()
    launch(sidebar_only=args.sidebar_only)

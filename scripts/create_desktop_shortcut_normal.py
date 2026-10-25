#!/usr/bin/env python3
"""Create the JARVIS "Normal Mode" desktop shortcut.

Creates (or updates) a shortcut named ``JARVIS — Normal Mode`` on the user's
Windows Desktop. Double-clicking it launches the full JARVIS Normal Mode UI:

    1. Starts the JARVIS runtime HTTP server (port 8765) if it is not already
       running.
    2. Opens the full Normal Mode dashboard in a browser window
       (``http://127.0.0.1:8765/?demo=0``).
    3. The resident activation component (Ctrl+Space hotkey) is separate —
       start it with ``start_jarvis_activation.bat`` if you want global
       hotkey activation.

The shortcut is idempotent: re-running this script updates the same .lnk
instead of creating duplicates.

Usage:
    python scripts/create_desktop_shortcut_normal.py

Icon
----
The shortcut uses ``src/jarvis_frontend/ui/assets/jarvis.ico`` which ships
with the project. No external download is required.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

try:
    import win32com.client  # type: ignore[import-untyped]
except ImportError as exc:  # pragma: no cover - pywin32 may be absent
    raise SystemExit(
        "pywin32 is required to create the shortcut: "
        "python -m pip install pywin32"
    ) from exc

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

SHORTCUT_NAME = "JARVIS — Normal Mode"
ICON_PATH = PROJECT_ROOT / "src" / "jarvis_frontend" / "ui" / "assets" / "jarvis.ico"
LAUNCHER = PROJECT_ROOT / "run_jarvis.py"


def _resolve_pythonw() -> str:
    """Return pythonw.exe if available, otherwise python.exe."""
    for candidate in (
        Path(sys.executable).with_name("pythonw.exe"),
        Path(sys.executable).with_name("python.exe"),
        Path(sys.executable),
    ):
        if c := candidate:
            if c.exists():
                return str(c)
    return sys.executable


def _desktop_dir() -> Path:
    """Return the user's Desktop directory, honouring OneDrive redirection."""
    if sys.platform != "win32":
        raise RuntimeError("this script targets Windows")
    try:
        from win32com.shell import shell, shellcon
        desktop = shell.SHGetKnownFolderPath(shellcon.FOLDERID_Desktop)
    except Exception as exc:
        # Fallback to the classic location
        desktop = os.path.expandvars(r"%USERPROFILE%\\Desktop")
    if not desktop:
        raise RuntimeError("could not resolve the Desktop folder")
    path = Path(desktop)
    if not path.exists():
        raise RuntimeError(f"Desktop folder does not exist: {path}")
    return path


def create_shortcut() -> Path:
    """Create (or update) the JARVIS — Normal Mode desktop shortcut."""
    if not LAUNCHER.exists():
        raise FileNotFoundError(f"launcher not found: {LAUNCHER}")
    if not ICON_PATH.exists():
        raise FileNotFoundError(f"icon not found: {ICON_PATH}")

    desktop = _desktop_dir()
    desktop.mkdir(parents=True, exist_ok=True)
    shortcut_path = desktop / f"{SHORTCUT_NAME}.lnk"

    pythonw = _resolve_pythonw()

    shell = win32com.client.Dispatch("WScript.Shell")
    shortcut = shell.CreateShortcut(str(shortcut_path))
    shortcut.Targetpath = pythonw
    shortcut.Arguments = f'"{LAUNCHER}"'
    shortcut.WorkingDirectory = str(PROJECT_ROOT)
    shortcut.IconLocation = str(ICON_PATH)
    shortcut.Description = "J.A.R.V.I.S. Normal Mode — full dashboard UI"
    shortcut.WindowStyle = 1  # SW_SHOWNORMAL
    shortcut.Save()

    return shortcut_path


def main() -> None:
    lnk = create_shortcut()
    print(f"Shortcut created: {lnk}")
    pythonw_path = Path(sys.executable).with_name("pythonw.exe")
    print(f"  Target: {pythonw_path}")
    print(f"  Args:   \"{LAUNCHER}\"")
    print(f"  Working directory: {PROJECT_ROOT}")
    print(f"  Icon: {ICON_PATH}")
    print()
    print("Double-click to launch the J.A.R.V.I.S. Normal Mode UI.")


if __name__ == "__main__":
    main()

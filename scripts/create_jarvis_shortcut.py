#!/usr/bin/env python3
"""Create the J.A.R.V.I.S. desktop shortcut.

Generates a Windows ``.lnk`` on the user's Desktop that:

* launches the real JARVIS launcher via ``pythonw.exe`` (no console)
* uses the supplied JARVIS icon
* works from any working directory
* does not depend on VS Code or an active terminal

Usage:
    python scripts/create_jarvis_shortcut.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Make the package importable when this script is run directly.
_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = PROJECT_ROOT / "src" / "jarvis_frontend" / "launcher.py"
ICON = PROJECT_ROOT / "assets" / "icons" / "Jarvis.ico"


def _resolve_pythonw() -> str:
    """Return the pythonw.exe path (no console) for the current interpreter."""
    candidates = [
        Path(sys.executable).with_name("pythonw.exe"),
        Path(sys.executable).with_name("python.exe"),
        sys.executable,
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return sys.executable


def _desktop_dir() -> Path:
    """Return the user's Desktop directory."""
    return Path(os.path.expandvars(r"%USERPROFILE%")) / "Desktop"


def create_shortcut() -> Path:
    """Create the J.A.R.V.I.S. desktop shortcut and return its path."""
    try:
        import win32com.client  # type: ignore[import-untyped]
    except ImportError as exc:
        print(f"ERROR: pywin32 is required: {exc}")
        sys.exit(1)

    if not LAUNCHER.exists():
        print(f"ERROR: launcher not found at {LAUNCHER}")
        sys.exit(1)
    if not ICON.exists():
        print(f"ERROR: icon not found at {ICON}")
        sys.exit(1)

    desktop = _desktop_dir()
    desktop.mkdir(parents=True, exist_ok=True)
    shortcut_path = desktop / "J.A.R.V.I.S..lnk"

    shell = win32com.client.Dispatch("WScript.Shell")
    shortcut = shell.CreateShortcut(str(shortcut_path))
    shortcut.Targetpath = _resolve_pythonw()
    shortcut.WorkingDirectory = str(PROJECT_ROOT)
    shortcut.Arguments = str(LAUNCHER)
    shortcut.IconLocation = str(ICON)
    # 7 = SW_SHOWMAXIMIZED (hidden console window)
    shortcut.WindowStyle = 7
    shortcut.Save()

    print(f"Shortcut created: {shortcut_path}")
    print(f"  Target: {shortcut.Targetpath}")
    print(f"  Args:   {shortcut.Arguments}")
    print(f"  Icon:   {shortcut.Iconlocation}")
    print(f"  Work:   {shortcut.WorkingDirectory}")

    # The Ctrl+Space hotkey is owned by the resident activation component,
    # not by this shortcut. Offer it so the global shortcut works after a
    # reboot without the user having to run JARVIS first.
    print()
    print("Global Ctrl+Space:")
    print("  The Windows-global shortcut is owned by the resident activation")
    print("  component, which is separate from this desktop shortcut.")
    print("  Enable it at logon with:  python scripts/register_activation.py")
    print("  Start it now with:        start_jarvis_activation.bat")
    return shortcut_path


if __name__ == "__main__":
    create_shortcut()
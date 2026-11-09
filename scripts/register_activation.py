#!/usr/bin/env python3
"""Register / unregister the JARVIS runtime + activation bootstrap at Windows logon.

The activation component registers the Windows-global Ctrl+Space hotkey and
launches the main JARVIS runtime on demand, so the shortcut must be started
for the current user at logon.

Uses the current user's Run key (HKCU) only — no elevated privileges are
required, and the component is scoped to this user's session.

Usage:
    python scripts/register_activation.py          # enable at logon
    python scripts/register_activation.py remove   # disable at logon
    python scripts/register_activation.py status    # show current state
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

if os.name != "nt":
    print("ERROR: this helper is only required on Windows.")
    sys.exit(1)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "JARVIS_Activation"
COMPONENT_SCRIPT = PROJECT_ROOT / "src" / "jarvis_frontend" / "activation.py"
BOOTSTRAP_SCRIPT = PROJECT_ROOT / "scripts" / "activation_bootstrap.py"


def _resolve_interpreter() -> tuple[str, bool]:
    """Return (executable, has_console) for the registration entry.

    pythonw.exe is preferred so no console window appears at logon. The
    fallback to python.exe is reported so the trade-off is visible.
    """
    import sys
    current = Path(sys.executable)
    for candidate in (current.with_name("pythonw.exe"), current):
        if candidate.exists():
            return str(candidate), candidate.name.lower() != "pythonw.exe"
    return sys.executable, True


def _command() -> str:
    executable, _console = _resolve_interpreter()
    return f'"{executable}" "{BOOTSTRAP_SCRIPT}"'


def _open_writable():
    import winreg
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_ALL_ACCESS)


def register() -> int:
    import win32api
    import win32con
    command = _command()
    try:
        key = _open_writable()
        with key:
            win32api.RegSetValueEx(key, VALUE_NAME, 0, win32con.REG_SZ, command)
    except OSError as exc:
        print(f"ERROR: could not write the Run key: {exc}")
        return 1

    executable, has_console = _resolve_interpreter()
    print("JARVIS runtime + global Ctrl+Space activation registered at logon:")
    print(f"  {VALUE_NAME} = {command}")
    print(f"  bootstrap  = {BOOTSTRAP_SCRIPT}")
    print(f"  component  = {COMPONENT_SCRIPT}")
    if has_console:
        print("  NOTE: pythonw.exe was not found, so a console window will "
              "appear at logon.")
    print("\nThe component starts the next time you sign in. To start it now,")
    print("run: start_jarvis_activation.bat")
    print("Then check: python scripts/register_activation.py verify")
    return 0


def unregister() -> int:
    import win32api
    from pywintypes import error as win_error
    try:
        key = _open_writable()
        with key:
            win32api.RegDeleteValue(key, VALUE_NAME)
    except win_error:
        print("JARVIS activation is not registered at logon.")
        return 0
    except OSError as exc:
        print(f"ERROR: could not remove the Run key value: {exc}")
        return 1
    print("JARVIS activation removed from logon.")
    return 0


def status() -> int:
    import win32api
    from pywintypes import error as win_error
    try:
        key = _open_writable()
        with key:
            value, _type = win32api.RegQueryValueEx(key, VALUE_NAME)
        print(f"JARVIS activation IS registered at logon:")
        print(f"  {VALUE_NAME} = {value}")
    except win_error:
        print("JARVIS activation is NOT registered at logon.")
    except OSError as exc:
        print(f"ERROR: {exc}")
        return 1
    return 0


def verify() -> int:
    """Report whether the registered entry can actually start the component.

    Writing the registry value is not proof that logon startup works, so
    this resolves the exact command line that Windows will execute and
    checks the two things that silently break logon startup: a missing
    interpreter and a missing component script.
    """
    import win32api
    from pywintypes import error as win_error

    try:
        key = _open_writable()
        with key:
            value, _type = win32api.RegQueryValueEx(key, VALUE_NAME)
    except win_error:
        print("VERIFY FAIL: nothing is registered at logon.")
        print("  Fix: python scripts/register_activation.py")
        return 1

    print(f"Registered command: {value}")
    problems = []
    parts = _split_command(value)
    if not parts:
        problems.append("the registered command could not be parsed")
    executable = parts[0] if parts else ""
    script = parts[1] if len(parts) > 1 else str(BOOTSTRAP_SCRIPT)

    if not Path(executable).exists():
        problems.append(f"interpreter does not exist: {executable}")
    else:
        print(f"  interpreter exists : {executable}")
    if not Path(script).exists():
        problems.append(f"component script does not exist: {script}")
    else:
        print(f"  component exists   : {script}")
    if Path(script).exists() and Path(script).resolve() != BOOTSTRAP_SCRIPT.resolve():
        problems.append(
            f"component script is not this project's:\n"
            f"    registered: {script}\n    expected:  {BOOTSTRAP_SCRIPT}"
        )

    if problems:
        print("\nVERIFY FAIL:")
        for p in problems:
            print(f"  - {p}")
        print("\n  Fix: re-run `python scripts/register_activation.py`")
        return 1
    print("\nVERIFY PASS: the registered command points at a real interpreter "
          "and this project's activation bootstrap/component.")
    print("  UNVERIFIED: whether Windows actually launches it at logon — "
          "sign out and back in, then run:")
    print("    python scripts/register_activation.py status")
    print("    python -B src/jarvis_frontend/activation.py --self-test")
    return 0


def _split_command(command: str) -> list[str]:
    """Split a quoted command line into executable and arguments."""
    out: list[str] = []
    token = ""
    in_quotes = False
    i = 0
    while i < len(command):
        ch = command[i]
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == " " and not in_quotes:
            if token:
                out.append(token)
            token = ""
        else:
            token += ch
        i += 1
    if token:
        out.append(token)
    return out


def main() -> int:
    action = (sys.argv[1] if len(sys.argv) > 1 else "").strip().lower()
    if action in ("", "enable", "install", "add"):
        return register()
    if action in ("remove", "uninstall", "delete", "disable"):
        return unregister()
    if action == "status":
        return status()
    if action == "verify":
        return verify()
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
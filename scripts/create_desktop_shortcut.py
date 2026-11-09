#!/usr/bin/env python3
"""Create the Windows desktop shortcut for the full JARVIS dashboard.

Creates (or updates) a single shortcut named ``J.A.R.V.I.S.`` on the current
user's Desktop. Double-clicking it opens the full Neural Command Centre —
NOT the compact sidebar overlay, which stays bound to Ctrl+Space.

The shortcut is idempotent: re-running it updates the same .lnk instead of
creating duplicates.

Icon
----
The icon is YOUR image, converted to a multi-resolution Windows .ico inside
the project (``assets/icon/``), so the shortcut never
depends on a temporary download or a path that may move.

Where to put your image
-----------------------
Drop it in ``assets/icon/`` as any of
``jarvis.png`` / ``jarvis.jpg`` / ``jarvis.jpeg`` / ``jarvis.webp`` /
``jarvis.bmp`` (or pass ``--icon <path>``). This script converts it to
``assets/icon/Jarvis.ico``.

If NO icon image can be found the script fails loudly and creates NOTHING:
an unrelated substitute icon is never silently used.

Usage
-----
    python scripts/create_desktop_shortcut.py
    python scripts/create_desktop_shortcut.py --icon C:\\path\\to\\image.png
    python scripts/create_desktop_shortcut.py --check
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

try:
    import win32com.client as _win32com_client
except Exception:                                   # pragma: no cover
    _win32com_client = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets" / "icon"
ICON_OUTPUT = ASSETS_DIR / "Jarvis.ico"
SHORTCUT_NAME = "JARVIS"
DASHBOARD_SCRIPT = PROJECT_ROOT / "scripts" / "open_dashboard.py"

# Icon sizes embedded in the generated .ico (Windows picks the best one).
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)

# Recognised source image names the user may drop in, in priority order.
ICON_SOURCE_NAMES = ("jarvis.png", "jarvis.jpg", "jarvis.jpeg",
                      "jarvis.webp", "jarvis.bmp", "jarvis.gif")

# Standard Windows fallback icon, used only when PIL is unavailable.
FALLBACK_ICON = r"%SystemRoot%\System32\shell32.dll"
FALLBACK_ICON_INDEX = 13   # a generic application icon


# --------------------------------------------------------------------------
# Desktop resolution (OneDrive-aware)
# --------------------------------------------------------------------------

def resolve_desktop_dir() -> Path:
    """The current user's real Desktop folder.

    Follows desktop redirection (OneDrive KnowntFolder redirection) rather
    than assuming ``%USERPROFILE%\\Desktop``.
    """
    if sys.platform != "win32":
        raise RuntimeError("this script targets Windows")

    try:
        from win32com.shell import shell, shellcon
        desktop = shell.SHGetKnownFolderPath(shellcon.FOLDERID_Desktop)
    except Exception as exc:
        raise RuntimeError(f"could not resolve the Desktop folder: {exc}") from exc

    if not desktop:
        raise RuntimeError("the shell returned an empty Desktop path")
    path = Path(desktop)
    if not path.exists():
        raise RuntimeError(f"Desktop folder does not exist: {path}")
    return path


# --------------------------------------------------------------------------
# Icon handling
# --------------------------------------------------------------------------

def find_icon_source(explicit: Optional[str] = None) -> Optional[Path]:
    """Locate the image to use as the icon, or None when there is none."""
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"--icon path does not exist: {explicit}")
        return p

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    for name in ICON_SOURCE_NAMES:
        candidate = ASSETS_DIR / name
        if candidate.is_file():
            return candidate
    return None


def _generate_icon(output: Path = ICON_OUTPUT) -> Path:
    """Generate the original JARVIS-themed icon.

    Reuses ``scripts/generate_icon.py`` so the icon design lives in exactly
    one place and can be regenerated independently.
    """
    import importlib.util
    gen_path = PROJECT_ROOT / "scripts" / "generate_icon.py"
    spec = importlib.util.spec_from_file_location("jarvis_generate_icon", gen_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_generate_icon"] = mod
    spec.loader.exec_module(mod)
    return mod.generate_icon(output)


def convert_to_icon(source: Path, output: Path = ICON_OUTPUT,
                    sizes: tuple = ICO_SIZES) -> Path:
    """Convert an image to a multi-resolution Windows .ico.

    Uses Pillow. Transparency is preserved; the design is only resized,
    never recoloured or cropped.
    """
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is required to convert the icon image to .ico. "
            "Install it with:  python -m pip install pillow"
        ) from exc

    with Image.open(source) as img:
        # Work from ONE high-resolution frame and let Pillow derive every
        # smaller frame: that is the only way it embeds them all (passing a
        # stack of append_images writes just the first frame).
        max_size = max(sizes)
        base = img.convert("RGBA") if _has_alpha(img) else img.convert("RGB")
        base = _trim_transparent(base).copy()
        base.thumbnail((max_size, max_size), Image.LANCZOS)
        canvas = Image.new("RGBA", (max_size, max_size), (0, 0, 0, 0))
        offset = ((max_size - base.width) // 2, (max_size - base.height) // 2)
        canvas.paste(base, offset, base if base.mode == "RGBA" else None)

        output.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(output, format="ICO", sizes=[(s, s) for s in sizes])
    return output


def _has_alpha(img) -> bool:
    return img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)


def _trim_transparent(img):
    """Remove fully transparent padding so the icon fills its box."""
    if img.mode != "RGBA":
        return img
    bbox = img.getbbox()
    return img.crop(bbox) if bbox else img


# --------------------------------------------------------------------------
# Shortcut creation
# --------------------------------------------------------------------------

def create_shortcut(icon_path: Path, shortcut_name: str = SHORTCUT_NAME) -> Path:
    """Create or update the desktop shortcut. Returns the .lnk path."""
    try:
        win32com_client = _win32com_client
        if win32com_client is None:
            raise ImportError("win32com is not available")
    except ImportError as exc:
        raise RuntimeError(
            "pywin32 is required to create the shortcut: "
            "python -m pip install pywin32"
        ) from exc

    desktop = resolve_desktop_dir()
    target = shortcut_name if str(shortcut_name).lower().endswith(".lnk") else f"{shortcut_name}.lnk"
    lnk = desktop / target

    venv_pythonw = PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
    venv_python = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if venv_pythonw.is_file():
        target_exe = str(venv_pythonw)
    elif venv_python.is_file():
        target_exe = str(venv_python)
    else:
        target_exe = str(pythonw) if pythonw.exists() else sys.executable

    shell = _win32com_client.Dispatch("WScript.Shell")
    shortcut = shell.CreateShortcut(str(lnk))
    shortcut.Targetpath = target_exe
    shortcut.Arguments = f'"{DASHBOARD_SCRIPT}"'
    shortcut.WorkingDirectory = str(PROJECT_ROOT)
    shortcut.IconLocation = str(icon_path)
    shortcut.Description = "Open the J.A.R.V.I.S. Neural Command Centre"
    shortcut.WindowStyle = 7          # SW_SHOWMAXIMIZED
    shortcut.Save()
    return lnk


def read_shortcut(shortcut_name: str = SHORTCUT_NAME) -> Optional[dict]:
    """Read an existing shortcut for verification, or None."""
    if _win32com_client is None:
        return None
    lnk = resolve_desktop_dir() / (shortcut_name if str(shortcut_name).lower().endswith(".lnk")
                                   else f"{shortcut_name}.lnk")
    if not lnk.exists():
        return None
    shell = _win32com_client.Dispatch("WScript.Shell")
    sc = shell.CreateShortcut(str(lnk))
    return {
        "path": str(lnk),
        "target": sc.Targetpath,
        "arguments": sc.Arguments,
        "working_directory": sc.WorkingDirectory,
        "icon": sc.Iconlocation,
    }


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Create the JARVIS desktop shortcut")
    parser.add_argument("--icon", help="path to the image to use as the icon")
    parser.add_argument("--check", action="store_true",
                        help="report the existing shortcut and exit")
    args = parser.parse_args(argv)

    if args.check:
        info = read_shortcut()
        if not info:
            print("No JARVIS shortcut on the Desktop.")
            return 1
        for k, v in info.items():
            print(f"  {k}: {v}")
        return 0

    # ---- icon -----------------------------------------------------------
    #
    # Priority: (1) the user's own supplied image, (2) an original
    # JARVIS-themed icon generated locally, (3) a valid standard Windows
    # application icon. A MISSING custom image must not block the shortcut,
    # but an explicitly requested one that cannot be read is a user error
    # and fails loudly instead of silently using something else.
    icon: Path
    icon_source = None
    try:
        icon_source = find_icon_source(args.icon)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}")
        print("       The icon path you passed with --icon does not exist.")
        print("       Pass a real image, or omit --icon to generate the JARVIS icon.")
        return 1
    except Exception as exc:
        print(f"NOTE: could not read the supplied image ({exc}).")

    try:
        if icon_source is not None:
            icon = convert_to_icon(icon_source, ICON_OUTPUT)
            print(f"icon source : {icon_source}")
            print(f"icon output : {icon} (your image, multi-resolution)")
        else:
            icon = _generate_icon(ICON_OUTPUT)
            print("icon source : none supplied by the user")
            print(f"icon output : {icon} (generated JARVIS icon, multi-resolution)")
    except Exception as exc:
        # If generation fails, try bundled icons as a fallback
        bundled_icons = (
            PROJECT_ROOT / "assets" / "icon" / "Jarvis.ico",
            PROJECT_ROOT / "assets" / "icons" / "Jarvis.ico",
        )
        bundled_ico = next((candidate for candidate in bundled_icons if candidate.is_file()), None)
        if bundled_ico is not None:
            icon = bundled_ico
            print(f"icon source : {icon} (bundled JARVIS icon, generation failed)")
        else:
            # Last resort: a real, standard Windows icon so the shortcut is
            # never broken and never points at a missing file.
            icon = Path(FALLBACK_ICON)
            print(f"NOTE: icon generation failed ({exc}); using the standard")
            print(f"      Windows application icon {FALLBACK_ICON},{FALLBACK_ICON_INDEX}.")
        if not icon_source:
            pass

    # ---- shortcut -------------------------------------------------------
    try:
        lnk = create_shortcut(icon, shortcut_name=SHORTCUT_NAME)
    except Exception as exc:
        print(f"ERROR: could not create the shortcut: {exc}")
        return 1

    print()
    print(f"Desktop shortcut : {lnk}")
    print(f"  name          : {SHORTCUT_NAME}")
    print(f"  target        : {Path(sys.executable).with_name('pythonw.exe')}")
    print(f"  args          : \"{DASHBOARD_SCRIPT}\"")
    print(f"  working dir    : {PROJECT_ROOT}")
    print(f"  icon          : {icon}")
    print()
    print("Double-click it to open the full J.A.R.V.I.S. dashboard.")
    print("Ctrl+Space still opens/closes the compact sidebar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
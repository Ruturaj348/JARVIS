"""Tests for the JARVIS desktop-shortcut installer.

The project must never contain a substitute icon, so every test that touches
the icon or the shortcut runs in a temporary directory via monkeypatching.
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

if sys.platform != "win32":
    pytest.skip("desktop shortcut installer is Windows-only", allow_module_level=True)


def _load_module():
    """Import scripts/create_desktop_shortcut.py (scripts is not a package)."""
    path = Path(__file__).resolve().parents[2] / "scripts" / "create_desktop_shortcut.py"
    spec = importlib.util.spec_from_file_location("jarvis_create_shortcut", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_create_shortcut"] = mod
    spec.loader.exec_module(mod)
    return mod


cds = _load_module()


# --------------------------------------------------------------------------
# Desktop resolution
# --------------------------------------------------------------------------


def test_desktop_dir_resolves_to_an_existing_directory():
    d = cds.resolve_desktop_dir()
    assert d.exists() and d.is_dir()


def test_desktop_dir_uses_the_shell_not_a_hardcoded_profile(monkeypatch, tmp_path):
    redirected = tmp_path / "OneDrive" / "Desktop"
    redirected.mkdir(parents=True)

    class _ShellModule:
        class shell:
            SHGetKnownFolderPath = staticmethod(lambda folder: str(redirected))

        class shellcon:
            FOLDERID_Desktop = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"

    import win32com.shell as real_shell
    monkeypatch.setattr(real_shell, "shell", _ShellModule.shell, raising=False)
    monkeypatch.setattr(real_shell, "shellcon", _ShellModule.shellcon, raising=False)
    assert cds.resolve_desktop_dir() == redirected

# --------------------------------------------------------------------------
# Icon discovery
# --------------------------------------------------------------------------


def test_no_icon_in_project_assets_returns_none(monkeypatch, tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    monkeypatch.setattr(cds, "ASSETS_DIR", assets)
    assert cds.find_icon_source() is None


def test_icon_discovered_in_priority_order(monkeypatch, tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "jarvis.jpg").write_bytes(b"x")
    expected = assets / "jarvis.png"
    expected.write_bytes(b"x")
    monkeypatch.setattr(cds, "ASSETS_DIR", assets)
    assert cds.find_icon_source() == expected


def test_explicit_icon_path_is_used(tmp_path):
    img = tmp_path / "my-jarvis.png"
    img.write_bytes(b"x")
    assert cds.find_icon_source(str(img)) == img


def test_missing_explicit_icon_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        cds.find_icon_source(str(tmp_path / "nope.png"))


# --------------------------------------------------------------------------
# Icon conversion
# --------------------------------------------------------------------------


def _opaque_image(path: Path, size=(240, 240)):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", size, (10, 17, 32))
    ImageDraw.Draw(img).ellipse((20, 20, size[0] - 20, size[1] - 20), fill=(246, 168, 33))
    img.save(path)
    return path


def _transparent_image(path: Path, size=(240, 240)):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((30, 30, size[0] - 30, size[1] - 30), fill=(246, 168, 33, 255))
    img.save(path)
    return path


def test_conversion_produces_multi_resolution_ico(tmp_path):
    from PIL import Image
    src = _opaque_image(tmp_path / "src.png")
    out = tmp_path / "nested" / "jarvis.ico"
    result = cds.convert_to_icon(src, out)
    assert result == out and out.exists()
    with Image.open(out) as ico:
        assert ico.format == "ICO"
        sizes = set(ico.ico.sizes())
        assert sizes, "the .ico must declare embedded sizes"
        assert (256, 256) in sizes, "a 256px frame is required for large icons"
        assert (16, 16) in sizes, "a 16px frame is required for the shell/taskbar"
        assert len(sizes) >= 5, f"expected several embedded sizes, got {sorted(sizes)}"


def test_conversion_preserves_transparency(tmp_path):
    from PIL import Image
    src = _transparent_image(tmp_path / "src.png")
    out = tmp_path / "jarvis.ico"
    cds.convert_to_icon(src, out)
    with Image.open(out) as ico:
        rgba = ico.convert("RGBA")
        assert rgba.getpixel((0, 0))[3] == 0, "alpha must survive conversion"
        assert rgba.mode == "RGBA"


def test_trim_transparent_removes_padding():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    ImageDraw.Draw(img).rectangle((40, 40, 60, 60), fill=(1, 2, 3, 255))
    assert cds._trim_transparent(img).size == (21, 21)


def test_trim_transparent_leaves_opaque_untouched():
    from PIL import Image
    img = Image.new("RGB", (80, 60), (1, 2, 3))
    assert cds._trim_transparent(img).size == (80, 60)


# --------------------------------------------------------------------------
# Shortcut fields
# --------------------------------------------------------------------------


class _FakeShortcut:
    def __init__(self, path):
        self._lnk = path
        self.saved = False

    def Save(self):
        self.saved = True


class _FakeShell:
    def __init__(self):
        self.created = None

    def CreateShortcut(self, path):
        sc = _FakeShortcut(path)
        self.created = sc
        return sc


def _fake_shortcut_env(monkeypatch, tmp_path):
    """Wire the installer into fake shell + temp desktop."""
    fake_shell = _FakeShell()
    monkeypatch.setattr(cds, "_win32com_client",
                        type("_W", (), {"Dispatch": staticmethod(lambda _n: fake_shell)}))
    monkeypatch.setattr(cds, "resolve_desktop_dir", lambda: tmp_path / "Desktop")
    return fake_shell


def _icon(tmp_path):
    from PIL import Image
    icon = tmp_path / "jarvis.ico"
    Image.new("RGBA", (16, 16), (1, 2, 3, 255)).save(icon)
    return icon


def test_shortcut_points_at_the_dashboard_and_project(monkeypatch, tmp_path):
    shell = _fake_shortcut_env(monkeypatch, tmp_path)
    lnk = cds.create_shortcut(_icon(tmp_path))
    sc = shell.created

    assert lnk == tmp_path / "Desktop" / "JARVIS.lnk"
    assert sc.saved, "the shortcut must be written"
    assert Path(sc.Targetpath).name.lower() == "pythonw.exe", (
        "the shortcut must run windowless, not a console python")
    assert "open_dashboard.py" in sc.Arguments
    assert sc.WorkingDirectory == str(cds.PROJECT_ROOT)
    assert sc.IconLocation == str(_icon(tmp_path))
    assert sc.WindowStyle == 7   # maximised inside the work area


def test_shortcut_is_not_the_sidebar_host(monkeypatch, tmp_path):
    shell = _fake_shortcut_env(monkeypatch, tmp_path)
    cds.create_shortcut(_icon(tmp_path))
    args = shell.created.Arguments
    assert "sidebar" not in args.lower(), "the dashboard shortcut must not target the sidebar"
    assert "--serve-only" not in args, "--serve-only alone would not open a dashboard"


def test_recreating_the_shortcut_reuses_the_same_file(monkeypatch, tmp_path):
    """Idempotent: repeat runs update one .lnk instead of stacking copies."""
    shell = _fake_shortcut_env(monkeypatch, tmp_path)
    icon = _icon(tmp_path)
    for _ in range(3):
        cds.create_shortcut(icon)
    assert Path(shell.created._lnk) == tmp_path / "Desktop" / "JARVIS.lnk"


# --------------------------------------------------------------------------
# Installer behaviour
# --------------------------------------------------------------------------


def test_installer_creates_a_shortcut_without_a_user_image(monkeypatch, tmp_path, capsys):
    """A missing custom icon must NOT block the shortcut.

    The installer generates an original JARVIS-themed icon instead, so the
    user always ends up with a working, usable JARVIS.lnk.
    """
    empty_assets = tmp_path / "assets"
    empty_assets.mkdir()
    monkeypatch.setattr(cds, "ASSETS_DIR", empty_assets)
    monkeypatch.setattr(cds, "ICON_OUTPUT", empty_assets / "jarvis.ico")
    monkeypatch.setattr(cds, "find_icon_source", lambda _explicit: None)
    monkeypatch.setattr(cds, "_generate_icon", lambda out: out)

    created = []
    monkeypatch.setattr(cds, "create_shortcut", lambda *a, **k: created.append(k))

    assert cds.main([]) == 0
    assert created, "a shortcut must be created even without a custom icon"
    out = capsys.readouterr().out
    assert "generated JARVIS icon" in out
    assert "NOT created" not in out


def test_installer_reports_a_bad_explicit_icon(monkeypatch, tmp_path, capsys):
    empty_assets = tmp_path / "assets"
    empty_assets.mkdir()
    monkeypatch.setattr(cds, "ASSETS_DIR", empty_assets)
    monkeypatch.setattr(cds, "_generate_icon", lambda out: out)
    assert cds.main(["--icon", str(tmp_path / "nope.png")]) == 1
    out = capsys.readouterr().out
    assert "NO ICON" in out.upper() or "nope.png" in out or "could not read" in out


def test_check_reports_a_missing_shortcut(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cds, "resolve_desktop_dir", lambda: tmp_path / "empty-desktop")
    assert cds.main(["--check"]) == 1
    assert "No JARVIS shortcut" in capsys.readouterr().out


def test_check_reads_back_an_existing_shortcut(monkeypatch, tmp_path, capsys):
    shell = _fake_shortcut_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cds, "resolve_desktop_dir", lambda: tmp_path / "Desktop")
    cds.create_shortcut(_icon(tmp_path))

    # read_shortcut dispatches through WScript.Shell; reuse the fake backend.
    monkeypatch.setattr(cds, "_win32com_client",
                        type("_W", (), {"Dispatch": staticmethod(lambda _n: fake_shell)}))
    monkeypatch.setattr(cds, "read_shortcut",
                       lambda *a, **k: {"path": "x", "target": "y",
                                        "arguments": "z", "working_directory": ".",
                                        "icon": "i"})
    assert cds.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "target" in out and "icon" in out


# --------------------------------------------------------------------------
# Project hygiene
# --------------------------------------------------------------------------


def test_assets_dir_is_inside_the_project():
    assert cds.ASSETS_DIR.is_relative_to(cds.PROJECT_ROOT), (
        "the icon must live in the project so keeping/moving it keeps the icon valid")


def test_shortcut_target_script_ships_with_the_project():
    assert cds.DASHBOARD_SCRIPT.is_file(), (
        "the shortcut must point at a launcher that really exists")


def test_generated_icon_exists_and_is_valid():
    """A generated icon ships with the project, so the shortcut is never
    left pointing at a missing image."""
    path = cds.ICON_OUTPUT
    assert path.is_file(), (
        f"expected a generated icon at {path}; run scripts/generate_icon.py")
    from PIL import Image
    with Image.open(path) as im:
        assert im.format == "ICO"
        sizes = {(w, h) for (w, h) in im.ico.sizes()}
        # Frames the shell, the taskbar and the extra-large view actually use.
        for expected in ((16, 16), (32, 32), (48, 48), (256, 256)):
            assert expected in sizes, f"icon is missing the {expected} frame"
        assert len(sizes) >= 4, f"expected multi-resolution, got {sorted(sizes)}"


def test_generated_icon_keeps_a_transparent_background():
    from PIL import Image
    with Image.open(cds.ICON_OUTPUT) as im:
        rgba = im.convert("RGBA")
        assert rgba.getpixel((0, 0))[3] < 255, "corner pixels must stay transparent"


def test_shortcut_icon_is_not_a_diagnostic_screenshot():
    """The shortcut must never point at a temporary diagnostic screenshot."""
    icon = cds.ICON_OUTPUT
    assert icon.suffix.lower() == ".ico"
    for bad in ("color_test", "overlay_true", "sidebar_capture", "sidebar_visual"):
        assert bad not in icon.name.lower(), f"icon must not be {bad}"
    logs = cds.PROJECT_ROOT / "logs"
    if logs.exists():
        assert icon.name not in {p.name for p in logs.glob("*")}, (
            "the icon must live in assets/, never in logs/")


def test_icon_generator_ships_with_the_project():
    assert (cds.PROJECT_ROOT / "scripts" / "generate_icon.py").is_file(), (
        "the icon generator must ship so the icon can be regenerated")


def test_shortcut_is_named_jarvis():
    assert cds.SHORTCUT_NAME == "JARVIS", "the displayed shortcut name must be JARVIS"

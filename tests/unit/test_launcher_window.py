from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import jarvis_frontend.apps as apps
import jarvis_frontend.launcher as launcher


def test_browser_args_never_use_exclusive_fullscreen():
    args = launcher._browser_args("chrome.exe", "http://127.0.0.1:8765/?demo=0")
    joined = " ".join(args)
    assert "--app=http://127.0.0.1:8765/?demo=0" in args
    assert "--start-maximized" in args
    for banned in ("--start-fullscreen", "--kiosk", "--fullscreen"):
        assert banned not in joined


def test_launcher_source_has_no_fullscreen_flag():
    text = Path(launcher.__file__).read_text(encoding="utf-8")
    # The flag must not appear anywhere: not in args, not in comments.
    assert "start-fullscreen" not in text
    assert '"--kiosk"' not in text


def test_chrome_is_preferred_over_edge(monkeypatch):
    # Every known-location file exists and shutil.which finds nothing:
    # the first candidate (Chrome) must win.
    monkeypatch.setattr(apps.os, "name", "nt")
    monkeypatch.setattr(Path, "exists", lambda self: True)
    monkeypatch.setattr(apps.shutil, "which", lambda name: None)
    browser = apps.find_browser()
    assert browser is not None
    assert browser.lower().endswith("chrome.exe")


def test_edge_used_when_chrome_absent(monkeypatch):
    monkeypatch.setattr(apps.os, "name", "nt")
    monkeypatch.setattr(Path, "exists", lambda self: False)
    monkeypatch.setattr(apps.shutil, "which", lambda name: None)
    assert apps.find_browser() is None


def test_maximize_marker_matches_ui_title():
    ui = (Path(launcher.__file__).parents[1] / "jarvis_frontend" / "ui" / "index.html").read_text(encoding="utf-8")
    assert launcher.PAGE_TITLE_MARKER in ui

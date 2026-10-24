from __future__ import annotations

from pathlib import Path


UI = Path(__file__).resolve().parents[2] / "src" / "jarvis_frontend" / "ui" / "index.html"


def test_supplied_ui_source_is_integrated():
    text = UI.read_text(encoding="utf-8")
    assert "J.A.R.V.I.S. — Neural Command Centre" in text
    for marker in ("window.JARVIS = window.JARVIS_UI", "JARVIS_BRIDGE", "settings-modal", "core-rings", "drawer"):
        assert marker in text


def test_production_boot_does_not_start_demo_mode_by_default():
    text = UI.read_text(encoding="utf-8")
    assert "params.get('demo') === '1'" in text
    assert "params.get('demo') !== '0'" not in text

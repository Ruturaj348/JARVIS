from __future__ import annotations

from pathlib import Path

UI_DIR = Path(__file__).resolve().parents[2] / "src" / "jarvis_frontend" / "ui"
UI = UI_DIR / "index.html"


def test_latest_normal_mode_ui_is_the_actual_served_entry_point():
    text = UI.read_text(encoding="utf-8")
    assert 'name="jarvis-ui-build" content="2026.11.09-version-0.2.3"' in text
    assert "Neural Command Centre &middot; Normal Mode" in text
    for marker in (
        'href="css/base.css"',
        'href="css/layout.css"',
        'href="css/panels.css"',
        'href="css/components.css"',
        'src="js/core.js"',
        'src="js/host-adapter.js"',
        'src="js/app.js"',
        'src="scripts/modes-host.js"',
        'id="jarvis-mode-overlay"',
        'id="jarvis-mode-frame"',
    ):
        assert marker in text
    assert "jarvis:message:submit" in (UI_DIR / "js" / "host-adapter.js").read_text(encoding="utf-8")


def test_production_ui_uses_runtime_host_not_standalone_demo_responder():
    bridge = (UI_DIR / "js" / "bridge.js").read_text(encoding="utf-8")
    adapter = (UI_DIR / "js" / "host-adapter.js").read_text(encoding="utf-8")
    text = UI.read_text(encoding="utf-8")
    assert "global.JarvisHost = global.JarvisHost || {}" in adapter
    assert "global.JarvisHost.send = handleEnvelope" in adapter
    assert text.index('src="js/host-adapter.js"') < text.index('src="js/app.js"')
    assert "custom-host" in bridge
    assert "if (J.Bridge.hostAvailable)" in (UI_DIR / "js" / "composer.js").read_text(encoding="utf-8")


def test_new_normal_mode_css_and_js_files_exist():
    for relative in (
        "css/base.css", "css/layout.css", "css/panels.css", "css/components.css",
        "css/mode-overlay.css", "js/core.js", "js/bridge.js", "js/host-adapter.js",
        "js/app.js", "scripts/modes-host.js", "assets/favicon.svg",
    ):
        assert (UI_DIR / relative).is_file(), relative


def test_voice_session_state_never_mutates_microphone_permission():
    adapter = (UI_DIR / "js" / "host-adapter.js").read_text(encoding="utf-8")
    start = adapter.index("if (type === 'jarvis:voice:state')")
    end = adapter.index("if (type === 'jarvis:screenshare:toggle')", start)
    voice_state_handler = adapter[start:end]
    assert "request('mic'" not in voice_state_handler
    assert "Voice-session lifecycle is NOT microphone permission" in voice_state_handler

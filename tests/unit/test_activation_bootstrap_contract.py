from __future__ import annotations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_native_hotkey_is_global_ctrl_space_with_repeat_suppression():
    source = (ROOT / "src/jarvis_frontend/activation.py").read_text(encoding="utf-8")
    assert "MOD_CONTROL = 0x0002" in source
    assert "MOD_NOREPEAT = 0x4000" in source
    assert "VK_SPACE = 0x20" in source
    assert "user32.RegisterHotKey(self._hwnd, hotkey_id, modifiers, VK_SPACE)" in source
    assert "modifiers = MOD_CONTROL | MOD_NOREPEAT" in source


def test_dashboard_starts_activation_only_after_current_runtime_is_ready():
    source = (ROOT / "scripts/open_dashboard.py").read_text(encoding="utf-8")
    assert "ensure_activation_resident(runtime_ready=True, port=args.port)" in source
    assert source.index("wait_for_runtime(base)") < source.index("ensure_activation_resident(runtime_ready=True, port=args.port)")


def test_logon_and_manual_activation_use_shared_bootstrap():
    register = (ROOT / "scripts/register_activation.py").read_text(encoding="utf-8")
    batch = (ROOT / "start_jarvis_activation.bat").read_text(encoding="utf-8")
    assert 'BOOTSTRAP_SCRIPT = PROJECT_ROOT / "scripts" / "activation_bootstrap.py"' in register
    assert 'BOOTSTRAP=%ROOT%\\scripts\\activation_bootstrap.py' in batch
    assert "activation.py\"'" not in register


def test_old_shortcut_script_delegates_to_canonical_creator():
    compatibility = (ROOT / "scripts/create_jarvis_shortcut.py").read_text(encoding="utf-8")
    canonical = (ROOT / "scripts/create_desktop_shortcut.py").read_text(encoding="utf-8")
    assert "from create_desktop_shortcut import main" in compatibility
    assert 'DASHBOARD_SCRIPT = PROJECT_ROOT / "scripts" / "open_dashboard.py"' in canonical


def test_host_adapter_does_not_expose_activation_token_to_javascript():
    adapter = (ROOT / "src/jarvis_frontend/ui/js/host-adapter.js").read_text(encoding="utf-8").lower()
    assert "activation_token" not in adapter
    assert "x-jarvis-activation-token" not in adapter
    assert "global.jarvishost.send = handleenvelope" in adapter


def test_user_requested_icon_path_and_shortcut_creator_are_present():
    assert (ROOT / "assets" / "icon" / "Jarvis.ico").is_file()
    creator = (ROOT / "scripts/create_desktop_shortcut.py").read_text(encoding="utf-8")
    assert 'PROJECT_ROOT / "assets" / "icon" / "Jarvis.ico"' in creator
    assert 'DASHBOARD_SCRIPT = PROJECT_ROOT / "scripts" / "open_dashboard.py"' in creator

"""Regression tests proving the audit script actually catches violations."""

import sys
import os
import subprocess
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'scripts'))

from jarvis_core.boundaries import is_forbidden, is_allowed, ALLOWED_IMPORTS, ALLOWED_CORE_MODULES


def test_unauthorized_import_is_rejected():
    assert not is_allowed("numpy")
    assert not is_allowed("pandas")
    assert not is_allowed("some_random_library")


def test_allowed_imports_pass():
    assert is_allowed("json")
    assert is_allowed("pydantic")
    assert is_allowed("structlog")
    assert is_allowed("yaml")
    assert is_allowed("jarvis_core")
    assert is_allowed("jarvis_core.config")


def test_forbidden_imports_rejected():
    assert is_forbidden("pyautogui") is not None
    assert is_forbidden("openai") is not None
    assert is_forbidden("cv2") is not None


def test_audit_script_runs_clean():
    script = Path(__file__).resolve().parent.parent.parent / "scripts" / "audit_boundaries.py"
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert result.returncode == 0, "Audit failed: " + result.stdout + " " + result.stderr
    assert "TOTAL ISSUES: 0" in result.stdout


def test_audit_detects_real_cycle(tmp_path, monkeypatch):
    import audit_boundaries
    fake_src = tmp_path / "jarvis_core"
    fake_src.mkdir()
    (fake_src / "__init__.py").write_text("", encoding="utf-8")
    (fake_src / "a.py").write_text("import jarvis_core.b" + chr(10), encoding="utf-8")
    (fake_src / "b.py").write_text("import jarvis_core.a" + chr(10), encoding="utf-8")
    monkeypatch.setattr(audit_boundaries, "SRC", fake_src)
    findings = audit_boundaries.audit()
    assert len(findings["circular_deps"]) > 0, "Audit failed to detect real cycle a -> b -> a"

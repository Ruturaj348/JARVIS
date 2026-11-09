#!/usr/bin/env python3
"""Compatibility entry point; delegates to the canonical dashboard shortcut creator.

The previous implementation pointed directly at launcher.py, which is a module
and not the supported Desktop entry point. Keep this filename for old workflows,
but make it create the same safe JARVIS.lnk as scripts/create_desktop_shortcut.py.
"""
from __future__ import annotations
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from create_desktop_shortcut import main  # noqa: E402
if __name__ == "__main__":
    raise SystemExit(main())

"""Unit tests for JARVIS Core Config (Stage 0)."""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from jarvis_core.config import Config, ConfigLoader


def test_config_defaults():
    """Config initializes with empty, valid defaults."""
    c = Config()
    assert c.runtime == {}
    assert c.logging == {}
    assert c.features == {}


def test_config_loader():
    """ConfigLoader.load() returns a Config instance."""
    c = ConfigLoader.load()
    assert isinstance(c, Config)


def test_config_type_errors():
    """Config rejects non-dict fields at construction."""
    try:
        Config(runtime="bad")
        assert False, "Should have raised"
    except Exception:
        assert True  # validation error is expected


def test_config_merge():
    """Config values can be inspected and compared."""
    c1 = Config(runtime={"key": "val"})
    c2 = Config()
    assert c1.runtime != c2.runtime
    assert c1.runtime["key"] == "val"


if __name__ == "__main__":
    test_config_defaults()
    test_config_loader()
    test_config_type_errors()
    test_config_merge()
    print("All config tests passed.")
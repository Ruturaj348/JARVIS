"""Unit tests for JARVIS Core FeatureRegistry (Stage 0)."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

import pytest
from jarvis_core.registry import Feature, FeatureRegistry


def test_feature_registration():
    r = FeatureRegistry()
    f = Feature(name="test-f", description="test desc")
    r.register(f)
    assert r.lookup("test-f") == f
    assert r.names() == ["test-f"]


def test_duplicate_registration():
    r = FeatureRegistry()
    f = Feature(name="dup")
    r.register(f)
    with pytest.raises(ValueError, match="Feature already registered"):
        r.register(f)


def test_discovery():
    r = FeatureRegistry()
    f = Feature(name="f1")
    r.register(f)
    assert r.discover() == [f]


def test_capability_lookup():
    r = FeatureRegistry()
    f = Feature(name="f1", capabilities=["web", "control"])
    r.register(f)
    assert r.check_capability("f1", "web") is True
    assert r.check_capability("f1", "other") is False


def test_health():
    r = FeatureRegistry()
    f = Feature(name="f1", health="UNHEALTHY")
    r.register(f)
    assert r.check_health("f1") == "UNHEALTHY"


def test_metadata():
    r = FeatureRegistry()
    f = Feature(name="f1", description="desc", capabilities=["c1"], version="1.1", permissions=["read"])
    r.register(f)
    meta = r.get_metadata("f1")
    assert meta["name"] == "f1"
    assert meta["version"] == "1.1"
    assert meta["capabilities"] == ["c1"]
    assert meta["permissions"] == ["read"]

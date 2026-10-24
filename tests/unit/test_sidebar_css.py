"""Regression tests for the sidebar stylesheet.

Guards the exact class of bug that produced the white band: a CSS custom
property used in a geometric declaration but never defined. An undefined
`var()` makes the declaration invalid-at-computed-value-time, so the panel
silently mis-positions and leaves an unpainted band.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CSS_PATH = Path(__file__).resolve().parents[2] / "src" / "jarvis_frontend" / "ui" / "styles" / "sidebar.css"


@pytest.fixture(scope="module")
def css() -> str:
    assert CSS_PATH.exists(), f"stylesheet not found: {CSS_PATH}"
    return CSS_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def defined_vars(css: str) -> set:
    """Custom properties defined with a declaration anywhere in the CSS."""
    return set(re.findall(r"(--[A-Za-z0-9_-]+)\s*:", css))


@pytest.fixture(scope="module")
def used_vars(css: str) -> set:
    """Custom properties consumed through var(--x).

    Variables used with an explicit fallback (``var(--x, red)``) are fine even
    when undefined, so they are excluded here and checked separately.
    """
    all_uses = set(re.findall(r"var\((--[A-Za-z0-9_-]+)", css))
    with_fallback = set(re.findall(r"var\((--[A-Za-z0-9_-]+)\s*,", css))
    return all_uses - with_fallback


def test_every_used_variable_is_defined_or_has_a_fallback(css, used_vars, defined_vars):
    missing = sorted(used_vars - defined_vars)
    assert not missing, (
        f"CSS uses undefined custom properties without a fallback: {missing}. "
        "An undefined var() makes the declaration invalid and the element "
        "silently mis-positions.")
    assert used_vars, "expected the stylesheet to use custom properties"


def test_inset_variable_is_defined_and_overridden_for_dock(css, defined_vars):
    """--jvs-inset drives every edge and the width calc; dock must zero it."""
    assert "--jvs-inset" in defined_vars, (
        "--jvs-inset must be defined: .jvs uses it for top/right/bottom and "
        "inside its width calc(). Without it the panel shrink-wraps away from "
        "the window edge and leaves an unpainted (white) band.")
    dock_rule = re.search(r"\.jvs--dock\s*\{[^}]*\}", css)
    assert dock_rule, "expected a .jvs--dock rule"
    assert re.search(r"--jvs-inset\s*:\s*0", dock_rule.group(0)), (
        ".jvs--dock must set --jvs-inset to 0 so the panel is flush")


def test_panel_edges_and_width_all_use_the_inset_variable(css):
    """The float inset and the dock inset can never disagree."""
    rule = re.search(r"\.jvs\s*\{[^}]*\}", css)
    assert rule, "expected a .jvs rule"
    body = rule.group(0)
    for decl in ("top", "right", "bottom"):
        assert re.search(rf"\b{decl}\s*:\s*var\(--jvs-inset\)", body), (
            f".jvs's {decl} must use var(--jvs-inset) so dock mode zeroes it")
    # The width must subtract the inset twice through the SAME variable,
    # never a hardcoded value.
    assert re.search(
        r"width\s*:\s*min\(var\(--jvs-width\),\s*calc\(100vw\s*-\s*var\(--jvs-inset\)\s*-\s*var\(--jvs-inset\)\)\)",
        body), (
        ".jvs width must be min(var(--jvs-width), calc(100vw - var(--jvs-inset) - "
        "var(--jvs-inset))) so a hardcoded 32px can never desync from the edges")
    assert "32px" not in re.search(r"width\s*:[^;]*;", body).group(0), (
        "the width must not hardcode a pixel subtraction that dock mode does not zero")


def test_no_hardcoded_inset_left_in_the_panel_rule(css):
    """A hardcoded 16px here is what desynced float and dock before."""
    rule = re.search(r"\.jvs\s*\{[^}]*\}", css).group(0)
    for decl in ("top", "right", "bottom"):
        found = re.search(rf"\b{decl}\s*:\s*(\d+)px", rule)
        assert found is None, (
            f".jvs's {decl} still hardcodes {found.group(1)}px; use var(--jvs-inset)")


def test_dock_host_layer_paints_so_no_background_shows_through(css):
    """When docked the panel fills the window, but the layer is painted too."""
    assert re.search(r"\.jvs-root:has\(\.jvs--dock\)", css), (
        "expected a .jvs-root:has(.jvs--dock) rule that paints the host layer")


def test_panel_has_an_opaque_dark_background(css, defined_vars):
    rule = re.search(r"\.jvs\s*\{[^}]*\}", css).group(0)
    assert re.search(r"background\s*:\s*var\(--jvs-bg\)", rule), (
        ".jvs must paint its own background so the panel is opaque")
    assert "--jvs-bg" in defined_vars


def test_float_mode_keeps_transparency_for_rounded_corners(css):
    """The fix must not break the float (transparent, rounded) design."""
    rule = re.search(r"\.jvs\s*\{[^}]*\}", css).group(0)
    assert "border-radius" in rule, "float mode must keep its rounded corners"
    assert re.search(r"box-shadow", rule), "float mode must keep its shadow"


def test_minimised_state_still_overrides_height(css):
    rule = re.search(r"\.jvs--minimized\s*\{[^}]*\}", css)
    assert rule and "height" in rule.group(0), (
        "the minimised state must still override the stretched height")

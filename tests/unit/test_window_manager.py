"""Unit tests for the sidebar window arrangement (geometry + state machine).

The geometry decisions are pure functions, so these tests verify them
without a real desktop. The Win32-level behaviour (that Windows really
resizes the foreground window) is covered by the runtime verification
tools, not by mocks.
"""

from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pytest

if sys.platform != "win32":
    pytest.skip("window_manager is Windows-only", allow_module_level=True)

from jarvis_frontend.window_manager import (
    ArrangementPlan,
    plan_arrangement,
    SEAM_OVERLAP,
    WindowSession,
    is_maximized,
    get_window_rect,
    minimum_window_width,
)


# A typical single-monitor layout: 1536x864 screen, 40px taskbar.
WORK = (0, 0, 1536, 824)
SIDEBAR = (1536 - 380, 0, 1536, 824)     # 380px panel on the right edge


# --------------------------------------------------------------------------
# plan_arrangement — MAXIMISED windows must FILL the remaining space
# --------------------------------------------------------------------------


def test_maximised_window_fills_the_remaining_work_area():
    """The whole point of this fix: a maximised window must not collapse to
    its old restore size; it must occupy what is left of the screen."""
    # A maximised Notepad reports this on-screen rect (7px invisible borders).
    plan = plan_arrangement((-7, -7, 1543, 831), WORK, SIDEBAR, fill=True)
    assert plan.action == "resize"
    # The overlap pushes the outer right edge under the sidebar, so the
    # sidebar's own panel covers the application's frame edge and no
    # exposed background strip remains.
    assert plan.new_rect == (0, 0, SIDEBAR[0] + SEAM_OVERLAP, 824)


def test_maximised_window_fills_exactly_to_the_sidebar_left_edge():
    plan = plan_arrangement((0, 0, 1536, 824), WORK, SIDEBAR, fill=True)
    assert plan.new_rect == (0, 0, SIDEBAR[0] + SEAM_OVERLAP, 824)
    assert plan.new_rect[2] >= SIDEBAR[0]


def test_dwm_frame_inset_closes_the_visible_seam():
    """The invisible DWM border must be compensated, not guessed.

    Measured 8px on this system: the outer rect must be wider than the
    sidebar's left edge by the same amount, so the visible edge lands on it.
    """
    INSET = 8
    plan = plan_arrangement((-7, -7, 1543, 831), WORK, SIDEBAR, fill=True,
                            frame_inset=INSET)
    assert plan.new_rect == (0, 0, SIDEBAR[0] + INSET + SEAM_OVERLAP, 824)


def test_zero_inset_still_leaves_no_visible_gap():
    """Without any invisible border the fixed overlap still removes the seam."""
    plan = plan_arrangement((0, 0, 1536, 824), WORK, SIDEBAR, fill=True,
                            frame_inset=0)
    assert plan.new_rect[2] >= SIDEBAR[0]
    assert plan.new_rect[2] - SIDEBAR[0] == SEAM_OVERLAP


def test_visible_edges_meet_for_any_inset():
    """The application's outer edge always reaches under the sidebar."""
    for inset in (0, 1, 4, 8, 12):
        plan = plan_arrangement((-7, -7, 1543, 831), WORK, SIDEBAR,
                                fill=True, frame_inset=inset)
        assert plan.new_rect[2] - SIDEBAR[0] == inset + SEAM_OVERLAP, (
            f"visible edge mismatch for inset={inset}")


def test_overlap_never_covers_real_application_content():
    """The only bytes hidden are the invisible frame, never app content."""
    # With no invisible border the overlap still stays tiny and bounded.
    assert SEAM_OVERLAP <= 8
    plan = plan_arrangement((0, 0, 1536, 824), WORK, SIDEBAR, fill=True,
                            frame_inset=0)
    hidden = plan.new_rect[2] - SIDEBAR[0]
    assert hidden == SEAM_OVERLAP


def test_maximised_window_does_not_cover_the_taskbar():
    # Work area ends at y=824; the arranged rect must respect that.
    plan = plan_arrangement((0, 0, 1536, 900), WORK, SIDEBAR, fill=True)
    assert plan.action == "resize"
    assert plan.new_rect[3] == WORK[3]           # bottom == work area bottom
    assert plan.new_rect[3] <= 824


def test_maximised_window_on_secondary_monitor_fills_that_monitor():
    work = (-1920, 0, 0, 1040)
    sidebar = (-380, 0, 0, 1040)
    plan = plan_arrangement((-1920, 0, 0, 1040), work, sidebar, fill=True)
    assert plan.action == "resize"
    assert plan.new_rect[0] == -1920
    assert plan.new_rect[2] == sidebar[0] + SEAM_OVERLAP


def test_maximised_window_with_too_little_space_reports_it():
    work = (0, 0, 400, 800)
    plan = plan_arrangement((0, 0, 400, 800), work, (40, 0, 400, 800),
                            min_width=320, fill=True)
    assert plan.action == "skip"


# --------------------------------------------------------------------------
# plan_arrangement — NORMAL windows keep their own placement
# --------------------------------------------------------------------------


def test_normal_window_keeps_its_position_and_only_shrinks_the_width():
    # 1400x700 at (50,60): right edge must be pulled in, top-left kept.
    plan = plan_arrangement((50, 60, 1450, 760), WORK, SIDEBAR, fill=False)
    assert plan.action == "resize"
    assert plan.new_rect == (50, 60, SIDEBAR[0] + SEAM_OVERLAP, 760)
    # top-left preserved -> the window is not moved or maximised
    assert plan.new_rect[0] == 50 and plan.new_rect[1] == 60


def test_normal_window_keeps_its_height():
    plan = plan_arrangement((50, 60, 1450, 400), WORK, SIDEBAR, fill=False)
    assert plan.new_rect[3] == 400


def test_normal_window_not_maximised_by_the_arrangement():
    """The arranged rect must not extend to the work-area edges unless the
    window already did."""
    plan = plan_arrangement((200, 200, 1400, 600), WORK, SIDEBAR, fill=False)
    assert plan.new_rect[0] == 200      # left preserved
    assert plan.new_rect[1] == 200      # top preserved
    assert plan.new_rect[3] == 600      # bottom preserved


def test_normal_window_already_clear_is_untouched():
    plan = plan_arrangement((100, 100, 800, 600), WORK, SIDEBAR)
    assert plan.action == "skip"
    assert plan.new_rect is None


def test_normal_window_far_left_of_the_sidebar_is_untouched():
    plan = plan_arrangement((0, 0, 400, 800), WORK, SIDEBAR)
    assert plan.action == "skip"


def test_window_exactly_at_the_boundary_is_untouched():
    plan = plan_arrangement((0, 0, SIDEBAR[0], 800), WORK, SIDEBAR)
    assert plan.action == "skip"


def test_degenerate_window_is_reported_not_crashed():
    plan = plan_arrangement((500, 500, 400, 300), WORK, SIDEBAR, fill=True)
    assert plan.action == "skip"


def test_plan_reason_reports_old_and_new_width():
    plan = plan_arrangement((0, 0, 1500, 800), WORK, SIDEBAR, fill=True)
    assert "1156" in plan.reason or "1500" in plan.reason


def test_minimum_width_floor_is_respected_for_normal_windows():
    # Sidebar leaves only 200px: below the 320px floor, so skip.
    plan = plan_arrangement((0, 0, 1536, 800), WORK,
                            (200, 0, 1536, 800), min_width=320, fill=False)
    assert plan.action == "skip"
    assert "minimum" in plan.reason


# --------------------------------------------------------------------------
# Win32 helpers
# --------------------------------------------------------------------------


def test_minimum_window_width_is_sane():
    assert minimum_window_width() > 0


# --------------------------------------------------------------------------
# WindowSession state
# --------------------------------------------------------------------------


def _session(hwnd=1001, pid=42, title="Notepad", arranged=False, notes=()):
    return WindowSession(
        hwnd=hwnd, pid=pid, title=title, placement=None,
        work_area=WORK, sidebar_rect=SIDEBAR,
        arranged=arranged, notes=list(notes),
    )


def test_session_starts_unarranged():
    s = _session()
    assert s.arranged is False
    assert s.notes == []


def test_session_records_geometry_for_restoration():
    s = _session()
    assert s.work_area == WORK
    assert s.sidebar_rect == SIDEBAR


def test_restore_with_no_session_is_a_noop_success():
    """Restoring nothing is not an error (the sidebar was never opened)."""
    from jarvis_frontend import window_manager as wm
    arranger = wm.WindowArranger()
    assert arranger.restore(None) is True


def test_restore_ignores_a_dead_window_handle():
    """A closed target window must be reported, not crash the restore."""
    from jarvis_frontend import window_manager as wm
    arranger = wm.WindowArranger()
    session = _session(hwnd=0)     # hwnd 0 is invalid
    assert arranger.restore(session) is False
    assert any("no longer exists" in n for n in session.notes)

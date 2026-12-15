"""Spreading a run's subruns along the run axis, and labelling it in runs.

Two faults in run mode: every subrun of run N was plotted at exactly N, so a
run's hundred-odd files stacked into one marker; and the axis was left to
d3's default format, which writes 125908 as "125.908k". A run number is
always a 6-digit integer and a subrun is what distinguishes the files within
it, so both had to change.

The transform is display-only. What it must never do is lose the real run and
subrun, or place two points of different runs on top of each other.
"""

from __future__ import annotations

import pandas as pd
import pytest

pytest.importorskip("dash")

try:
    from dqm.web.timeline import (RUN_SLOT, _run_ticks, _spread,
                                  _subrun_bounds)
except Exception as exc:  # a missing web extra
    pytest.skip(f"dqm.web cannot be imported here: {exc}", allow_module_level=True)


def frame(rows):
    """(run, subrun) pairs as a metrics frame."""
    return pd.DataFrame([{"start_run": r, "start_subrun": s} for r, s in rows],
                        columns=["start_run", "start_subrun"])


# The real shape, from sid 118: subruns are stored as <n>001 and are sparse.
REAL = [(125899, 1001), (125899, 6001), (125899, 351001), (125899, 806001),
        (125906, 6001),
        (125907, 6001), (125907, 21001), (125907, 41001)]


# -- bounds ------------------------------------------------------------------

def test_bounds_are_per_run():
    b = _subrun_bounds([frame(REAL)])
    assert b[125899] == (1001, 806001)
    assert b[125906] == (6001, 6001)
    assert b[125907] == (6001, 41001)


def test_bounds_are_taken_across_every_panel():
    """The panels share one x axis, so a vertical line through the stack has
    to mean one subrun. Normalising per panel would place the same
    (run, subrun) at different x in two panels that hold different subruns --
    which happens whenever a metric is missing from some files."""
    a = frame([(125899, 1001), (125899, 400001)])
    b = frame([(125899, 1001), (125899, 806001)])
    both = _subrun_bounds([a, b])
    assert both[125899] == (1001, 806001)
    # and the shared bounds put the common subrun at the same place
    assert _spread(125899, 1001, both) == _spread(125899, 1001, both)
    assert _spread(125899, 400001, both) < _spread(125899, 806001, both)


def test_empty_and_column_less_frames_are_skipped():
    assert _subrun_bounds([pd.DataFrame(), None, frame([])]) == {}
    assert _subrun_bounds([pd.DataFrame({"valuex": [1.0]})]) == {}


def test_missing_runs_and_subruns_are_ignored():
    b = _subrun_bounds([frame([(125899, 1001), (None, 2001), (125899, None)])])
    assert b == {125899: (1001, 1001)}


# -- placement ---------------------------------------------------------------

def test_the_first_subrun_of_a_run_sits_on_the_tick():
    """So a tick reads as "run N starts here" rather than as a label floating
    near some of its files."""
    b = _subrun_bounds([frame(REAL)])
    assert _spread(125899, 1001, b) == 125899.0
    assert _spread(125907, 6001, b) == 125907.0


def test_a_run_with_one_subrun_sits_on_its_tick():
    b = _subrun_bounds([frame(REAL)])
    assert _spread(125906, 6001, b) == 125906.0


def test_the_last_subrun_stays_inside_the_run_slot():
    """The failure the obvious formula has: subrun/max gives exactly 1.0, so
    the top of run N lands on run N+1's tick and reads as the next run."""
    b = _subrun_bounds([frame(REAL)])
    for run in (125899, 125907):
        hi = b[run][1]
        assert _spread(run, hi, b) == pytest.approx(run + RUN_SLOT)
        assert _spread(run, hi, b) < run + 1


def test_placement_is_proportional_to_subrun_not_to_rank():
    """A gap in the subruns should show as a gap: a file missing from the
    middle of a run is worth seeing on the plot."""
    b = _subrun_bounds([frame(REAL)])
    xs = [_spread(125899, s, b) for s in (1001, 6001, 351001, 806001)]
    # 351001 sits a little under half way, where rank would put it at 2/3
    assert xs[2] - 125899 == pytest.approx(RUN_SLOT * 350000 / 805000, rel=1e-6)
    assert xs == sorted(xs)


def test_ordering_within_a_run_follows_subrun():
    b = _subrun_bounds([frame(REAL)])
    subs = [1001, 6001, 351001, 806001]
    xs = [_spread(125899, s, b) for s in subs]
    assert xs == sorted(xs)


def test_no_two_points_of_different_runs_collide():
    b = _subrun_bounds([frame(REAL)])
    xs = [_spread(r, s, b) for r, s in REAL]
    assert len(set(xs)) == len(xs)
    for (r, _), x in zip(REAL, xs):
        assert r <= x < r + 1


def test_a_run_absent_from_the_bounds_falls_back_to_its_integer():
    """A frame can hold a run the bounds were not built from; placing it at
    the run itself is right, and inventing an offset would not be."""
    assert _spread(125999, 5001, {}) == 125999.0


def test_an_unplaceable_point_is_none_rather_than_a_guess():
    assert _spread(None, 1001, {}) is None


def test_a_point_with_no_subrun_sits_on_the_run():
    b = _subrun_bounds([frame(REAL)])
    assert _spread(125899, None, b) == 125899.0


# -- ticks -------------------------------------------------------------------

def test_ticks_are_the_runs_as_plain_integers():
    b = _subrun_bounds([frame(REAL)])
    vals, text = _run_ticks(b)
    assert vals == [125899.0, 125906.0, 125907.0]
    assert text == ["125899", "125906", "125907"]


def test_every_label_is_a_six_digit_integer_never_an_si_abbreviation():
    """The original complaint: "125.908k" for a run number."""
    b = _subrun_bounds([frame([(125900 + i, 1001) for i in range(8)])])
    _, text = _run_ticks(b)
    for label in text:
        assert label.isdigit() and len(label) == 6


def test_a_tick_position_is_always_the_run_itself():
    b = _subrun_bounds([frame(REAL)])
    vals, text = _run_ticks(b)
    assert [float(t) for t in text] == vals


def test_labels_are_thinned_when_there_are_many_runs():
    b = _subrun_bounds([frame([(125000 + i, 1001) for i in range(100)])])
    vals, text = _run_ticks(b, most=12)
    assert len(vals) <= 12
    assert text[0] == "125000"


def test_no_runs_means_no_tick_override():
    assert _run_ticks({}) is None

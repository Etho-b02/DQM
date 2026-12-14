"""Reading a big file a group at a time, and saying what could not be read.

A DQM file now runs to several hundred histograms, and drawing them all costs
about 11 ms and 9 kB a panel -- paid again on every redraw. The file is
organised by the module that filled it, so the top-level directory is a
subsystem or a stage and makes a page that means something. These check the
groups offered, that choosing one draws only that group, and that a histogram
which cannot be read is counted rather than silently absent.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("dash")
pytest.importorskip("hist")

try:
    from dqm.web import histogram as H
except Exception as exc:  # a missing web extra
    pytest.skip(f"dqm.web cannot be imported here: {exc}", allow_module_level=True)

import hist as hist_lib

# Shaped like the real 368-histogram file: a few flat groups and one deep one.
PATHS = (["crvDigiDQM/a", "crvDigiDQM/b"]
         + [f"crvRecoDQM/r{i}" for i in range(3)]
         + [f"Validation/KalSeeds/v{i}" for i in range(4)])
BAD = "crvRecoDQM/r1"          # stands in for a labelled-bin histogram


def a_hist():
    h = hist_lib.Hist.new.Reg(10, 0, 10).Double()
    for i in range(10):
        h[i] = float(i + 1)
    return h


class FakeFile:
    def __init__(self, paths=PATHS, bad=(BAD,)):
        self.paths = list(paths)
        self.bad = set(bad)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __contains__(self, path):
        return path in self.paths

    def histograms(self, ndim=1):
        return [SimpleNamespace(path=p, name=p.rsplit("/", 1)[-1])
                for p in self.paths]

    def read(self, path):
        if path in self.bad:
            # what uproot raises on a ROOT labelled-bin histogram
            raise ValueError("could not broadcast input array from shape (33,)")
        return a_hist()

    def read_raw(self, path):
        return None


@pytest.fixture
def tab(monkeypatch):
    monkeypatch.setattr(H, "open_file", lambda path: FakeFile())
    return H


def text_of(node) -> str:
    if node is None or isinstance(node, (str, int, float)):
        return str(node or "")
    children = getattr(node, "children", None)
    if isinstance(children, (list, tuple)):
        return " ".join(text_of(c) for c in children)
    return text_of(children)


def entries(paths=PATHS):
    return [SimpleNamespace(path=p, name=p) for p in paths]


# -- which groups are offered ------------------------------------------------

def test_the_top_level_directory_is_the_group():
    assert H._group_of("crvRecoDQM/r1") == "crvRecoDQM"
    assert H._group_of("Validation/KalSeeds/v0") == "Validation"
    assert H._group_of("bare_name") == ""


def test_one_entry_per_group_with_its_count():
    opts = H._group_options(entries())
    assert [o["label"] for o in opts] == [
        "all of crvDigiDQM (2)", "all of crvRecoDQM (3)", "all of Validation (4)"]
    assert opts[0]["value"] == H.GROUP_PREFIX + "crvDigiDQM"


def test_groups_come_in_file_order_not_alphabetical_or_by_size():
    """File order is the order the modules ran, which is the order someone
    reading the file expects."""
    opts = H._group_options(entries(["zeta/a", "alpha/b", "alpha/c", "mid/d"]))
    assert [o["value"][len(H.GROUP_PREFIX):] for o in opts] == ["zeta", "alpha", "mid"]


def test_a_file_with_one_group_offers_none():
    """It would only repeat "all"."""
    assert H._group_options(entries(["only/a", "only/b"])) == []


def test_histograms_at_the_top_of_the_file_are_not_a_group():
    opts = H._group_options(entries(["bare", "g/a", "g/b", "h/c"]))
    assert [o["value"][len(H.GROUP_PREFIX):] for o in opts] == ["g", "h"]


def test_the_dropdown_puts_groups_between_all_and_the_histograms(tab, monkeypatch):
    from dqm.web.app import create_app

    app = create_app()
    key = next(k for k in app.callback_map if "hist-path.options" in k)
    fn = app.callback_map[key]["callback"].__wrapped__
    options, value, _status = fn("/fake/a.root", None, None, None)
    values = [o["value"] for o in options]
    assert values[0] == H.ALL_HISTOGRAMS
    assert values[1:4] == [H.GROUP_PREFIX + g
                           for g in ("crvDigiDQM", "crvRecoDQM", "Validation")]
    assert values[4:] == list(PATHS)
    assert value == PATHS[0]


# -- drawing one group -------------------------------------------------------

def test_a_group_draws_only_its_own_histograms(tab):
    fig, detail = H._draw_all("/fake/a.root", None, [], "none",
                              group="crvDigiDQM")
    assert len(fig.data) == 2
    assert "2 histograms in crvDigiDQM" in text_of(detail)


def test_a_deep_group_is_matched_on_its_top_level(tab):
    fig, _ = H._draw_all("/fake/a.root", None, [], "none", group="Validation")
    assert len(fig.data) == 4


def test_no_group_still_draws_the_whole_file(tab):
    fig, detail = H._draw_all("/fake/a.root", None, [], "none")
    assert len(fig.data) == len(PATHS) - 1      # one is unreadable
    assert "in " not in text_of(detail).split("|")[0]


def test_a_group_the_file_does_not_have_says_so(tab):
    """The group came from this file's own contents, so this means the file
    changed underneath the selection."""
    _fig, detail = H._draw_all("/fake/a.root", None, [], "none", group="nope")
    assert "No histograms under 'nope'" in text_of(detail)


# -- what could not be read --------------------------------------------------

def test_an_unreadable_histogram_is_counted_not_hidden(tab):
    """Dropped silently, a panel is merely absent -- which reads as a
    histogram that is not in the file."""
    fig, detail = H._draw_all("/fake/a.root", None, [], "none",
                              group="crvRecoDQM")
    assert len(fig.data) == 2                   # of 3
    assert "1 could not be read" in text_of(detail)


def test_nothing_is_said_when_everything_read(tab):
    fig, detail = H._draw_all("/fake/a.root", None, [], "none",
                              group="crvDigiDQM")
    assert "could not be read" not in text_of(detail)


def test_one_unreadable_histogram_does_not_lose_the_others(tab, monkeypatch):
    monkeypatch.setattr(H, "open_file",
                        lambda path: FakeFile(bad=set(PATHS[:3])))
    fig, detail = H._draw_all("/fake/a.root", None, [], "none")
    assert len(fig.data) == len(PATHS) - 3
    assert "3 could not be read" in text_of(detail)


# -- the cap -----------------------------------------------------------------

def test_the_cap_draws_an_ordinary_file_whole():
    """121-histogram CRV files were truncated by the old cap of 120."""
    assert H.MAX_GRID_PANELS >= 121


def test_the_cap_still_applies_and_points_at_the_groups(tab, monkeypatch):
    monkeypatch.setattr(H, "MAX_GRID_PANELS", 4)
    _fig, detail = H._draw_all("/fake/a.root", None, [], "none")
    said = text_of(detail)
    assert "showing the first 4 of 9" in said
    assert "select a group" in said


def test_within_a_group_the_cap_points_at_single_histograms(tab, monkeypatch):
    monkeypatch.setattr(H, "MAX_GRID_PANELS", 2)
    _fig, detail = H._draw_all("/fake/a.root", None, [], "none",
                               group="Validation")
    said = text_of(detail)
    assert "showing the first 2 of 4" in said
    assert "select a group" not in said          # already in one

"""The extractor: what counts as new, what gets measured, what gets committed.

No database, no catalog, no files. The lazy imports inside the runner are
patched at their source modules, which is where they are looked up at call
time.

The property these exist to protect is that progress lives in dqm.files and
nowhere else: a file is done when, and only when, its commit recorded it. Get
that wrong in either direction and the extractor either loops for ever on one
file or silently skips data.
"""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("hist")
pytest.importorskip("yaml")

import hist as hist_lib

from dqm.errors import DqmConfigError
from dqm.extract import ExtractConfig, Metric, Runner, TableExtractor
from dqm.extract.base import STATISTICS
from dqm.extract.config import load_config
from dqm.schema import NumberCode

DATASET = "mu2e:dqm.mu2e.x.proc-000-000-file.root"
SOURCE = "proc,stream,file,000-000"


def a_hist(values=(1.0, 2.0, 3.0, 4.0)):
    h = hist_lib.Hist.new.Reg(len(values), 0, len(values)).Double()
    for i, v in enumerate(values):
        h[i] = float(v)
    return h


def name_for(run, subrun="000001-001"):
    return f"dqm.mu2e.x.proc-000-000-file.{run}_{subrun}.root"


class FakeHistFile:
    def __init__(self, paths=("g/h1", "g/h2"), bad=()):
        self.paths, self.bad = list(paths), set(bad)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __contains__(self, path):
        return path in self.paths

    def read(self, path):
        if path in self.bad:
            raise ValueError("could not broadcast")
        return a_hist()

    def read_raw(self, path):
        # No ROOT accumulators, so statistics() falls back to the Hist.
        return SimpleNamespace(member=lambda *a, **k: None, all_members={})


class Table(TableExtractor):
    name = "fake"
    #   group  subgroup  name       histogram  statistic
    table = (("grp", "sub", "nFill", "g/h1", "entries"),
             ("grp", "sub", "meanX", "g/h1", "mean"),
             ("grp", "sub", "total", "g/h2", "sum"))


def config(**kw):
    base = dict(extractor="fake", dataset=DATASET, source=SOURCE)
    base.update(kw)
    return ExtractConfig(**base)


def runner(tmp_path, done=(), names=(), monkeypatch=None, **kw):
    """A Runner with the catalog and the file reading faked."""
    cfg = config(workdir=tmp_path, log=None, **kw)

    class Reader:
        def sources(self, **_):
            return pd.DataFrame([{"sid": 7}])

        def files(self, **_):
            return pd.DataFrame({"filename": pd.Series(list(done),
                                                       dtype="string")})

    import dqm.catalog as catalog
    import dqm.hist as hist_mod
    if monkeypatch is not None:
        monkeypatch.setattr(catalog, "dataset_files",
                            lambda did, newest_first=True: list(names),
                            raising=False)
        monkeypatch.setattr(catalog, "file_url",
                            lambda n, **k: f"/fake/{n}", raising=False)
        monkeypatch.setattr(hist_mod, "open_file",
                            lambda p: FakeHistFile(), raising=False)
    return Runner(cfg, reader=Reader(), extractor=Table())


# -- Metric ------------------------------------------------------------------

def test_a_metric_renders_the_csv_dqmtool_reads():
    m = Metric("crv", "digi", "meanPeakADC", 105.2812, 0.436138)
    assert m.as_csv() == "crv,digi,meanPeakADC,105.281,0.436138,0"
    assert m.path == "crv/digi/meanPeakADC"


def test_a_comma_in_a_name_is_refused():
    """The whole commit path is comma separated; dqmTool would split it into
    the wrong fields."""
    with pytest.raises(DqmConfigError, match="comma"):
        Metric("crv", "a,b", "mean", 1.0)


def test_a_slash_in_a_name_is_refused():
    """A metric is spelled group/subgroup/name everywhere it is shown, so a
    slash inside one field makes a four-part name: a dashboard's metric spec
    splits on "/" and wants three parts, and every short label takes the last
    one. None of the names in dqm.values has a slash."""
    for bad in (("crv", "crvDigiDQM/ADC", "mean"),
                ("crv", "digi", "mean/ADC"),
                ("crv/x", "digi", "mean")):
        with pytest.raises(DqmConfigError, match="slash"):
            Metric(*bad, 1.0)


def test_an_empty_name_is_refused():
    with pytest.raises(DqmConfigError, match="non-empty"):
        Metric("crv", "", "mean", 1.0)


def test_a_non_finite_value_is_written_as_zero_and_flagged():
    """Postgres would take NaN in a numeric column, and a NaN on a timeline is
    a gap no evaluator can explain. The code is what says so."""
    for bad in (float("nan"), float("inf")):
        row = Metric("g", "h", "mean", bad).as_csv()
        assert row.endswith(f",{int(NumberCode.error)}")
        assert "nan" not in row and "inf" not in row


# -- statistics --------------------------------------------------------------

def test_the_statistics_are_registered_by_name():
    for want in ("entries", "mean", "rms", "sum", "underflow", "overflow"):
        assert want in STATISTICS


def test_sum_counts_the_contents():
    value, sigma = STATISTICS["sum"](a_hist((1.0, 2.0, 3.0, 4.0)),
                                    FakeHistFile().read_raw("x"))
    assert value == 10.0
    assert sigma == pytest.approx(math.sqrt(10.0))


def test_an_unknown_statistic_fails_at_construction_not_at_run_time():
    class Bad(TableExtractor):
        name = "bad"
        table = (("g", "s", "n", "h", "nosuchthing"),)

    with pytest.raises(DqmConfigError, match="unknown statistic"):
        Bad()


def test_an_empty_table_is_refused():
    class Empty(TableExtractor):
        name = "empty"

    with pytest.raises(DqmConfigError, match="table is empty"):
        Empty()


def test_a_name_with_a_slash_fails_when_the_table_is_built():
    """Not when the first file is opened, half way through a backlog."""
    class Slashed(TableExtractor):
        name = "slashed"
        table = (("crv", "crvDigiDQM/ADC", "mean", "crvDigiDQM/ADC", "mean"),)

    with pytest.raises(DqmConfigError, match="slash"):
        Slashed()


def test_one_name_claimed_twice_is_refused():
    """Two rows under one name would be two dqm.numbers rows on the same
    (sid, vid, iid), which the key does not allow. Possible only now that the
    name is not the histogram's path."""
    class Twice(TableExtractor):
        name = "twice"
        table = (("crv", "digi", "meanN", "g/h1", "mean"),
                 ("crv", "digi", "meanN", "g/h2", "mean"))

    with pytest.raises(DqmConfigError, match="named twice"):
        Twice()


# -- the extractor -----------------------------------------------------------

def test_every_table_row_yields_a_metric():
    assert len(Table().metrics(FakeHistFile())) == 3


def test_a_histogram_not_in_the_file_is_missing_not_absent():
    """The table says the metric is expected; an omitted row cannot be told
    apart from a file nobody extracted."""
    out = Table().metrics(FakeHistFile(paths=("g/h1",)))
    by_name = {m.name: m for m in out}
    assert by_name["total"].code == int(NumberCode.missing)   # g/h2
    assert by_name["meanX"].code == int(NumberCode.OK)


def test_a_histogram_that_will_not_convert_is_missing_too():
    """ROOT labelled-bin histograms; uproot refuses them and it is not an
    error in the file."""
    out = Table().metrics(FakeHistFile(bad=("g/h1",)))
    assert sum(1 for m in out if m.code == int(NumberCode.missing)) == 2


def test_the_name_is_not_the_histogram():
    """The whole point of the fourth column: a metric is named for what it
    means to a reader, and several histograms can land in one subgroup."""
    out = Table().metrics(FakeHistFile())
    assert [m.path for m in out] == ["grp/sub/nFill", "grp/sub/meanX",
                                     "grp/sub/total"]


def test_two_metrics_can_come_from_one_histogram():
    """Read once, not twice: g/h1 supplies both nFill and meanX."""
    seen = []

    class Counting(FakeHistFile):
        def read(self, path):
            seen.append(path)
            return super().read(path)

    Table().metrics(Counting())
    assert seen == ["g/h1", "g/h2"]


def test_the_directory_prefix_is_applied():
    class Prefixed(TableExtractor):
        name = "p"
        directory = "Collector"
        table = (("g", "s", "n", "h1", "entries"),)

    assert Prefixed().metrics(FakeHistFile(paths=("Collector/h1",)))[0].code == 0


# -- what is new -------------------------------------------------------------

def test_new_is_the_dataset_minus_what_dqm_files_records(tmp_path, monkeypatch):
    names = [name_for(126000), name_for(126001), name_for(126002)]
    r = runner(tmp_path, done=[names[0]], names=names, monkeypatch=monkeypatch)
    assert r.todo(7) == names[1:]


def test_oldest_first(tmp_path, monkeypatch):
    """A backlog drains in the order the data was taken, so a timeline fills
    from the left rather than in patches."""
    names = [name_for(126000), name_for(126001)]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch)
    assert r.todo(7)[0] == names[0]


def test_the_run_floor_skips_earlier_files(tmp_path, monkeypatch):
    names = [name_for(125000), name_for(126000), name_for(126001)]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch, min_run=126000)
    assert r.todo(7) == names[1:]


def test_a_file_with_no_readable_run_does_not_pass_a_run_floor(tmp_path,
                                                               monkeypatch):
    names = ["not-a-mu2e-name.root", name_for(126000)]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch, min_run=1)
    assert r.todo(7) == [name_for(126000)]


def test_the_lexical_floor_works_where_a_run_floor_cannot(tmp_path, monkeypatch):
    """Every valNightly file parses as run 1000, so only a name floor can
    separate 2022 from last week."""
    names = ["nts.mu2e.DQM_reco.valNightly_day_000.001000_220207.root",
             "nts.mu2e.DQM_reco.valNightly_day_000.001000_261201.root"]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch,
               skip_before="nts.mu2e.DQM_reco.valNightly_day_000.001000_261101.root")
    assert r.todo(7) == names[1:]


def test_a_source_with_no_row_yet_is_not_an_error(tmp_path, monkeypatch):
    """dqmTool creates the source on the first commit, so until then there is
    simply nothing recorded against it and the whole dataset is new."""
    class NoSource:
        def sources(self, **_):
            return pd.DataFrame([])

        def files(self, **_):
            raise AssertionError("dqm.files must not be asked about no source")

    names = [name_for(126000), name_for(126001)]
    import dqm.catalog as catalog
    monkeypatch.setattr(catalog, "dataset_files",
                        lambda did, newest_first=True: list(names),
                        raising=False)
    r = Runner(config(workdir=tmp_path, log=None), reader=NoSource(),
               extractor=Table())
    assert r.sid() is None
    assert r.todo(None) == names


def test_a_source_matching_several_rows_is_an_error(tmp_path):
    class TwoSources:
        def sources(self, **_):
            return pd.DataFrame([{"sid": 7}, {"sid": 8}])

    r = Runner(config(workdir=tmp_path, log=None), reader=TwoSources(),
               extractor=Table())
    with pytest.raises(DqmConfigError, match="matches 2 rows"):
        r.sid()


# -- the run -----------------------------------------------------------------

def test_a_report_run_writes_the_csv_and_commits_nothing(tmp_path, monkeypatch):
    names = [name_for(126000)]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch)
    called = []
    monkeypatch.setattr(r, "_commit", lambda *a: called.append(a) or True)

    res = r.run()
    assert (res.new, res.extracted, res.committed) == (1, 1, 0)
    assert res.ok
    assert called == []
    written = list(Path(tmp_path).glob("*.txt"))
    assert [p.name for p in written] == [names[0][:-5] + ".txt"]
    assert len(written[0].read_text().splitlines()) == 3


def test_the_batch_is_capped_and_says_there_is_more(tmp_path, monkeypatch):
    names = [name_for(126000 + i) for i in range(5)]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch, max_files=2)
    res = r.run()
    assert (res.new, res.extracted, res.caught_up) == (5, 2, False)


def test_nothing_new_is_not_a_failure(tmp_path, monkeypatch):
    r = runner(tmp_path, done=[name_for(126000)], names=[name_for(126000)],
               monkeypatch=monkeypatch)
    res = r.run()
    assert (res.new, res.extracted) == (0, 0)
    assert res.ok


def test_a_failed_listing_is_not_an_empty_dataset(tmp_path, monkeypatch):
    """Carrying on would report "nothing new" about files nobody looked at."""
    import dqm.catalog as catalog

    def boom(*a, **k):
        raise RuntimeError("metacat down")

    monkeypatch.setattr(catalog, "dataset_files", boom, raising=False)
    r = runner(tmp_path, monkeypatch=monkeypatch)
    monkeypatch.setattr(catalog, "dataset_files", boom, raising=False)
    res = r.run()
    assert not res.ok
    assert "metacat down" in res.errors[0]


def test_one_bad_file_does_not_lose_the_batch(tmp_path, monkeypatch):
    names = [name_for(126000), name_for(126001)]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch)
    import dqm.hist as hist_mod

    def open_file(path):
        if "126000" in path:
            raise RuntimeError("unreadable")
        return FakeHistFile()

    monkeypatch.setattr(hist_mod, "open_file", open_file, raising=False)
    res = r.run()
    assert (res.extracted, res.failed) == (1, 1)
    assert not res.ok          # so cron notices


def test_a_file_whose_every_metric_is_missing_is_refused(tmp_path, monkeypatch):
    """Pointing an extractor at the wrong dataset would otherwise commit a
    file's worth of zeroes that look like measurements."""
    names = [name_for(126000)]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch)
    import dqm.hist as hist_mod
    monkeypatch.setattr(hist_mod, "open_file",
                        lambda p: FakeHistFile(paths=()), raising=False)
    res = r.run()
    assert (res.extracted, res.failed) == (0, 1)
    assert "no usable metrics" in res.errors[0]
    assert list(Path(tmp_path).glob("*.txt")) == []


# -- the commit --------------------------------------------------------------

def test_the_commit_names_the_file_so_progress_is_recorded(tmp_path,
                                                           monkeypatch):
    """dqm.files is the only record of what is done, so a commit that did not
    record the file would re-extract it for ever."""
    r = runner(tmp_path, monkeypatch=monkeypatch, commit=True)
    seen = {}

    class Proc:
        returncode, stdout, stderr = 0, "", ""

    import dqm.extract.runner as mod
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda cmd, **k: seen.update(cmd=cmd) or Proc())
    monkeypatch.setattr(r, "_parent_time", lambda name: None)

    assert r._commit(name_for(126000), Path("/tmp/x.txt")) is True
    cmd = seen["cmd"]
    assert cmd[:2] == ["dqmTool", "commit-value"]
    assert "--file" in cmd and cmd[cmd.index("--file") + 1] == name_for(126000)
    assert cmd[cmd.index("--source") + 1] == SOURCE
    assert cmd[cmd.index("--runs") + 1] == "126000:1001"
    assert cmd[cmd.index("--value") + 1] == "/tmp/x.txt"


def test_a_time_is_passed_when_metacat_has_one(tmp_path, monkeypatch):
    import datetime as dt

    r = runner(tmp_path, monkeypatch=monkeypatch, commit=True)
    seen = {}

    class Proc:
        returncode, stdout, stderr = 0, "", ""

    import dqm.extract.runner as mod
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda cmd, **k: seen.update(cmd=cmd) or Proc())
    monkeypatch.setattr(r, "_parent_time",
                        lambda name: dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc))
    r._commit(name_for(126000), Path("/tmp/x.txt"))
    assert "--start" in seen["cmd"]


def test_a_missing_dqmtool_fails_rather_than_pretending(tmp_path, monkeypatch):
    r = runner(tmp_path, monkeypatch=monkeypatch, commit=True)
    import dqm.extract.runner as mod

    def missing(cmd, **k):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(mod.subprocess, "run", missing)
    monkeypatch.setattr(r, "_parent_time", lambda name: None)
    assert r._commit(name_for(126000), Path("/tmp/x.txt")) is False


def test_a_file_with_no_position_cannot_be_committed(tmp_path, monkeypatch):
    r = runner(tmp_path, monkeypatch=monkeypatch, commit=True)
    monkeypatch.setattr(r, "_parent_time", lambda name: None)
    with pytest.raises(DqmConfigError, match="no interval"):
        r._interval("not-a-mu2e-name.root")


# -- the config --------------------------------------------------------------

def write(tmp_path, text):
    p = tmp_path / "c.yaml"
    p.write_text(text)
    return p


def test_a_config_round_trips(tmp_path):
    cfg = load_config(write(tmp_path, (
        "extractor: cosmicp1\n"
        f"dataset: {DATASET}\n"
        "source: a,b,c,d\n"
        "max_files: 3\nmin_run: 126000\n")))
    assert (cfg.extractor, cfg.max_files, cfg.min_run) == ("cosmicp1", 3, 126000)
    assert cfg.commit is False            # the safe default
    assert cfg.workdir == tmp_path.resolve()


def test_an_unknown_extractor_is_refused_with_the_list(tmp_path):
    with pytest.raises(DqmConfigError, match="unknown extractor"):
        load_config(write(tmp_path,
                          f"extractor: nope\ndataset: {DATASET}\nsource: a,b,c,d\n"))


@pytest.mark.parametrize("source", ["a,b,c", "a,b,c,d,e", "a,,c,d", ""])
def test_a_malformed_source_is_refused(tmp_path, source):
    with pytest.raises(DqmConfigError):
        load_config(write(tmp_path,
                          f"extractor: cosmicp1\ndataset: {DATASET}\n"
                          f"source: '{source}'\n"))


def test_a_missing_key_is_named(tmp_path):
    with pytest.raises(DqmConfigError, match="missing required key"):
        load_config(write(tmp_path, "extractor: cosmicp1\n"))


# -- one file at a time ------------------------------------------------------

def test_a_single_file_skips_the_dataset_and_the_diff(tmp_path, monkeypatch):
    """The inner loop of writing a table: no listing, no dqm.files, and in
    report mode no database at all."""
    class NoReader:
        def sources(self, **_):
            raise AssertionError("report mode must not need the database")

        def files(self, **_):
            raise AssertionError("a single file must not consult dqm.files")

    import dqm.catalog as catalog
    import dqm.hist as hist_mod
    monkeypatch.setattr(catalog, "dataset_files",
                        lambda *a, **k: (_ for _ in ()).throw(
                            AssertionError("must not list the dataset")),
                        raising=False)
    monkeypatch.setattr(catalog, "file_url", lambda n, **k: f"/fake/{n}",
                        raising=False)
    monkeypatch.setattr(hist_mod, "open_file", lambda p: FakeHistFile(),
                        raising=False)

    r = Runner(config(workdir=tmp_path, log=None), reader=NoReader(),
               extractor=Table())
    res = r.run_one(name_for(126000))
    assert (res.extracted, res.committed, res.failed) == (1, 0, 0)
    assert res.ok
    assert [p.name for p in tmp_path.glob("*.txt")] == [name_for(126000)[:-5] + ".txt"]


def test_a_path_and_a_name_give_the_same_csv(tmp_path, monkeypatch):
    """A file given as a path commits identically to the same file found
    through the catalog: both reduce to the basename."""
    import dqm.hist as hist_mod
    import dqm.catalog as catalog
    monkeypatch.setattr(hist_mod, "open_file", lambda p: FakeHistFile(),
                        raising=False)
    monkeypatch.setattr(catalog, "file_url", lambda n, **k: f"/fake/{n}",
                        raising=False)

    class Reader:
        def sources(self, **_):
            return pd.DataFrame([{"sid": 7}])

    r = Runner(config(workdir=tmp_path, log=None), reader=Reader(),
               extractor=Table())
    r.run_one(f"/pnfs/mu2e/somewhere/{name_for(126000)}")
    assert [p.name for p in tmp_path.glob("*.txt")] == [name_for(126000)[:-5] + ".txt"]


def test_a_path_is_opened_where_it_was_given(tmp_path, monkeypatch):
    """Not re-resolved through the catalog: a file handed over by path may not
    be catalogued at all."""
    seen = []
    import dqm.hist as hist_mod
    import dqm.catalog as catalog
    monkeypatch.setattr(hist_mod, "open_file",
                        lambda p: seen.append(p) or FakeHistFile(),
                        raising=False)
    monkeypatch.setattr(catalog, "file_url",
                        lambda n, **k: (_ for _ in ()).throw(
                            AssertionError("a path must not be re-resolved")),
                        raising=False)

    class Reader:
        def sources(self, **_):
            return pd.DataFrame([{"sid": 7}])

    r = Runner(config(workdir=tmp_path, log=None), reader=Reader(),
               extractor=Table())
    r.run_one(f"/pnfs/x/{name_for(126000)}")
    assert seen == [f"/pnfs/x/{name_for(126000)}"]


def test_a_single_file_commit_reads_nothing_from_the_database(tmp_path,
                                                               monkeypatch):
    """dqmTool creates the source if it is new, so a one-file commit needs no
    read at all -- the commit is the only database contact."""
    class NoReader:
        def sources(self, **_):
            raise AssertionError("a single file must not look up the source")

        def files(self, **_):
            raise AssertionError("a single file must not consult dqm.files")

    import dqm.catalog as catalog
    import dqm.hist as hist_mod
    monkeypatch.setattr(catalog, "file_url", lambda n, **k: f"/fake/{n}",
                        raising=False)
    monkeypatch.setattr(hist_mod, "open_file", lambda p: FakeHistFile(),
                        raising=False)

    r = Runner(config(workdir=tmp_path, log=None, commit=True),
               reader=NoReader(), extractor=Table())
    committed = []
    monkeypatch.setattr(r, "_commit",
                        lambda *a: committed.append(a) or True)
    res = r.run_one(name_for(126000))
    assert (res.extracted, res.committed, res.failed) == (1, 1, 0)
    assert len(committed) == 1


# -- the dry run -------------------------------------------------------------

def test_the_dry_run_asks_dqmtool_to_print_rather_than_write(tmp_path,
                                                             monkeypatch):
    r = runner(tmp_path, monkeypatch=monkeypatch, commit=True)
    r.dryrun = True
    seen = {}

    class Proc:
        returncode, stdout, stderr = 0, "DRYRUN would execute: INSERT ...", ""

    import dqm.extract.runner as mod
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda cmd, **k: seen.update(cmd=cmd) or Proc())
    monkeypatch.setattr(r, "_parent_time", lambda name: None)

    assert r._commit(name_for(126000), Path("/tmp/x.txt")) is True
    # The global switch goes before the subcommand, as dqmTool wants it.
    assert seen["cmd"][:3] == ["dqmTool", "--dryrun", "commit-value"]


def test_without_the_dry_run_no_switch_is_passed(tmp_path, monkeypatch):
    r = runner(tmp_path, monkeypatch=monkeypatch, commit=True)
    seen = {}

    class Proc:
        returncode, stdout, stderr = 0, "", ""

    import dqm.extract.runner as mod
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda cmd, **k: seen.update(cmd=cmd) or Proc())
    monkeypatch.setattr(r, "_parent_time", lambda name: None)
    r._commit(name_for(126000), Path("/tmp/x.txt"))
    assert "--dryrun" not in seen["cmd"]


def test_a_dry_run_does_not_report_a_commit(tmp_path, monkeypatch, caplog):
    """A log saying "committed" when nothing was written is the kind of thing
    this codebase keeps having to fix."""
    import logging

    names = [name_for(126000)]
    r = runner(tmp_path, names=names, monkeypatch=monkeypatch, commit=True)
    r.dryrun = True
    monkeypatch.setattr(r, "_commit", lambda *a: True)
    with caplog.at_level(logging.INFO, logger="dqm.extract.runner"):
        r.run()
    said = " ".join(rec.getMessage() for rec in caplog.records)
    assert "would be committed" in said

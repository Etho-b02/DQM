"""Find the files nobody has extracted yet, extract them, commit them.

What the runner owns, because it is identical for every dataset:

  * deciding which files are new
  * reading each one and writing the csv dqmTool takes
  * running the commit, and recording the file against the interval
  * the log

What it does not own: which histograms matter and what to measure on them.
That is the extractor's, and the runner never looks inside a Metric.

## There is no state file

The record of what has been extracted is dqm.files -- the back pointer each
commit leaves behind. The work list is the dataset's membership minus the
names already recorded for this source, which makes the database the single
account of progress rather than a local JSON that can disagree with it.

That is not merely tidier. `commit-value` writes all of a file's numbers or
none of them, so a commit that fails leaves no dqm.files row and the file is
simply picked up again next time. A state file written after the commit would
have to get that right by hand, and a state file written before it would mark
a file done that is not.

The one requirement is that every commit passes `--file`, which is why this
runner always does, and why a config cannot turn it off.
"""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from dqm.errors import DqmConfigError
from dqm.extract.base import Metric
from dqm.extract.config import ExtractConfig, build_extractor
from dqm.golden import parse_name
from dqm.timeutil import sql_time

LOGGER = logging.getLogger("dqm.extract.runner")

__all__ = ["Runner", "ExtractResult", "setup_logging"]

# How long to let one commit run before giving up on it.
COMMIT_TIMEOUT = 300


def setup_logging(cfg: ExtractConfig) -> None:
    """Log to the config's file, and to the console when run by hand."""
    level = getattr(logging, cfg.log_level, logging.INFO)
    root = logging.getLogger("dqm")
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")
    path = cfg.log_path
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(path)
        fh.setFormatter(fmt)
        root.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(sh)


@dataclass
class ExtractResult:
    """What one invocation did."""

    new: int = 0            # files in the dataset with no metrics yet
    extracted: int = 0      # files read and written as csv
    committed: int = 0
    metrics: int = 0
    failed: int = 0
    caught_up: bool = True
    errors: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failed and not self.errors


class Runner:
    """Extracts whatever is new in one dataset for one source."""

    def __init__(self, cfg: ExtractConfig, reader=None, extractor=None,
                 dqmtool: str = "dqmTool", dryrun: bool = False):
        self.cfg = cfg
        self.extractor = extractor or build_extractor(cfg)
        self.dqmtool = dqmtool
        # Runs the commit through dqmTool's own dry run, which prints the
        # statements instead of executing them. Distinct from report mode:
        # that stops before dqmTool is reached at all, so it shows the metrics
        # but never the write.
        self.dryrun = dryrun
        self._reader = reader

    @property
    def reader(self):
        if self._reader is None:
            from dqm.reader import DqmReader

            self._reader = DqmReader()
        return self._reader

    # -- finding work -----------------------------------------------------

    def sid(self) -> Optional[int]:
        """The source this config names, or None if it has no row yet.

        A source that does not exist is not an error: `dqmTool commit-value`
        creates whatever sources it needs, when it needs them, so the first
        commit of a new dataset brings the row into being. Until then nothing
        is recorded against it and the whole dataset is new, which is what
        None means to todo().
        """
        process, stream, aggregation, version = self.cfg.source_fields()
        rows = self.reader.sources(process=process, stream=stream,
                                   aggregation=aggregation, version=version,
                                   limit=None)
        if len(rows) > 1:
            # (process, stream, aggregation, version) is the key, so this
            # should not happen -- but picking one of several rows to diff
            # dqm.files against would silently decide what counts as done.
            raise DqmConfigError(
                f"source {self.cfg.source!r} matches {len(rows)} rows in "
                f"dqm.sources; it must match at most one.")
        if rows.empty:
            LOGGER.info("source %s has no row in dqm.sources yet; the first "
                        "commit will create it", self.cfg.source)
            return None
        return int(rows.iloc[0]["sid"])

    def todo(self, sid: Optional[int]) -> List[str]:
        """Dataset files with no metrics recorded for this source.

        Oldest first, so a backlog drains in the order the data was taken and
        a timeline fills in from the left rather than in patches.
        """
        from dqm.catalog import dataset_files

        names = dataset_files(self.cfg.dataset, newest_first=False)
        # No sid means no source row, hence nothing recorded against it and
        # every file new. Asking dqm.files for sid None would be a query with
        # no source in it at all.
        done = (set() if sid is None else
                set(self.reader.files(sid=sid, limit=None)["filename"].dropna()))
        new = [n for n in names if n not in done]

        before = self.cfg.skip_before
        if before:
            # Lexical, which is chronological for a Mu2e sequencer, and the
            # only floor that works for a dataset whose file names carry a
            # date rather than a run.
            kept = [n for n in new if n >= before]
            if len(kept) != len(new):
                LOGGER.info("skipping %d file(s) sorting before %s",
                            len(new) - len(kept), before)
            new = kept

        floor = self.cfg.min_run
        if floor is not None:
            kept, skipped = [], 0
            for n in new:
                run = parse_name(n).run
                # A file whose run cannot be read does not qualify: asking to
                # start at a run is a statement about position, and a file
                # with no position is not something to start with.
                if run is not None and run >= floor:
                    kept.append(n)
                else:
                    skipped += 1
            if skipped:
                LOGGER.info("skipping %d file(s) from before run %d",
                            skipped, floor)
            new = kept
        return new

    # -- the loop ---------------------------------------------------------

    def run(self) -> ExtractResult:
        cfg = self.cfg
        result = ExtractResult()
        LOGGER.info("--- %s | max %d file(s) | %s", cfg, cfg.max_files,
                    cfg.dataset)

        try:
            sid = self.sid()
            pending = self.todo(sid)
        except Exception as exc:
            # A failed read is not an empty dataset: carrying on would report
            # "nothing new" about files nobody looked at.
            LOGGER.error("could not list work: %s: %s", type(exc).__name__, exc)
            result.errors.append(f"listing failed: {exc}")
            return result

        result.new = len(pending)
        if not pending:
            LOGGER.info("nothing new in %s -- up to date", cfg.dataset)
            return result

        batch = pending[: cfg.max_files]
        result.caught_up = len(batch) == len(pending)
        LOGGER.info("%d new file(s), doing %d: %s .. %s", len(pending),
                    len(batch), batch[0], batch[-1])

        for name in batch:
            try:
                self._one(name, result)
            except Exception as exc:
                # One bad file must not lose the rest of the batch; it stays
                # out of dqm.files and is retried next invocation.
                LOGGER.exception("%s: %s: %s", name, type(exc).__name__, exc)
                result.errors.append(f"{name}: {exc}")
                result.failed += 1

        LOGGER.info(
            "--- done: %d new, %d extracted, %d %s, %d metrics, "
            "%d failed%s", result.new, result.extracted, result.committed,
            "would be committed" if self.dryrun else "committed",
            result.metrics, result.failed,
            "" if result.caught_up else " | more to do, batch was full")
        if not cfg.commit and result.extracted:
            LOGGER.info("report mode: nothing was written to the database; "
                        "the csv files are in %s", cfg.workdir)
        return result

    def run_one(self, target: str) -> ExtractResult:
        """Extract exactly one file, named or by path.

        The inner loop of writing an extractor: no dataset listing, no
        dqm.files diff, and in report mode no database at all -- so a new
        table can be tried against a file before any of the deployment exists.

        The name recorded and the csv written are the basename either way, so
        a file given as a path commits identically to the same file found
        through the catalog.
        """
        result = ExtractResult()
        name = os.path.basename(target)
        LOGGER.info("--- %s | one file: %s", self.cfg, name)
        try:
            self._one(name, result, path=self._locate(target))
        except Exception as exc:
            LOGGER.exception("%s: %s: %s", name, type(exc).__name__, exc)
            result.errors.append(f"{name}: {exc}")
            result.failed += 1
        LOGGER.info("--- done: %d extracted, %d %s, %d metrics, %d failed",
                    result.extracted, result.committed,
                    "would be committed" if self.dryrun else "committed",
                    result.metrics, result.failed)
        return result

    @staticmethod
    def _locate(target: str) -> Optional[str]:
        """A path given as one, or None to let the catalog resolve a name."""
        return target if (target.startswith("/") or "://" in target) else None

    def _one(self, name: str, result: ExtractResult,
             path: Optional[str] = None) -> None:
        """Extract one file and, in commit mode, write it."""
        from dqm.catalog import file_url
        from dqm.hist import open_file

        # Disk only. file_url would otherwise fall back to the tape copy,
        # where a read is slow enough to matter in a cron job and may stage
        # the file; for an extractor working through new files, a tape-only
        # file is an old one and "not on disk" is the useful answer.
        if path is None:
            path = file_url(name, locations=("disk",))
        with open_file(path) as f:
            metrics = self.extractor.metrics(f)
        if not metrics:
            LOGGER.warning("%s: the extractor produced no metrics", name)
            result.errors.append(f"{name}: no metrics")
            result.failed += 1
            return

        if all(m.code for m in metrics):
            # Every metric flagged means the histograms this extractor names
            # are not in this file -- a config pointing an extractor at the
            # wrong dataset, not a run with no data. Committing it would
            # write a file's worth of zeroes that look like measurements.
            LOGGER.error("%s: every one of %d metrics is missing or in error; "
                         "is %r the right extractor for this dataset?",
                         name, len(metrics), self.extractor.name)
            result.errors.append(f"{name}: no usable metrics")
            result.failed += 1
            return

        csv = self._write(name, metrics)
        result.extracted += 1
        result.metrics += len(metrics)
        bad = sum(1 for m in metrics if m.code)
        LOGGER.info("%s: %d metric(s)%s -> %s", name, len(metrics),
                    f", {bad} flagged" if bad else "", csv.name)

        if not self.cfg.commit:
            return
        if self._commit(name, csv):
            result.committed += 1
        else:
            result.errors.append(f"{name}: commit failed")
            result.failed += 1

    def _write(self, name: str, metrics: Sequence[Metric]) -> Path:
        """The csv for one file, kept in the working directory.

        Kept rather than written to a temp file: when a commit fails this is
        the evidence of what it was trying to write, and it sits beside the
        log that says why. Named after the file it came from, so the pair can
        be matched up later.
        """
        self.cfg.workdir.mkdir(parents=True, exist_ok=True)
        stem = name[:-5] if name.endswith(".root") else name
        out = self.cfg.workdir / f"{stem}.txt"
        out.write_text("".join(m.as_csv() + "\n" for m in metrics))
        return out

    # -- writing ----------------------------------------------------------

    def _interval(self, name: str) -> List[str]:
        """The dqmTool arguments placing this file on the timeline.

        The run and subrun come from the file's own sequencer, and the time
        from its parent in metacat -- the raw file, whose creation is near
        when the data was taken, where the DQM file's own timestamp is when
        somebody got round to processing it. Both are given when both are
        known, which is what the existing CRV intervals carry.
        """
        parsed = parse_name(name)
        args: List[str] = []
        if parsed.run is not None:
            args += ["--runs", f"{parsed.run}:{parsed.subrun or 0}"]
        when = self._parent_time(name)
        if when is not None:
            args += ["--start", sql_time(when)]
        if not args:
            raise DqmConfigError(
                f"{name}: neither a run nor a time could be determined, so "
                f"there is no interval to commit against")
        return args

    def _parent_time(self, name: str):
        """The creation time of this file's parent, or its own, or None."""
        try:
            from dqm.catalog import _client

            client = _client()
            info = client.get_file(did=f"mu2e:{os.path.basename(name)}",
                                   with_metadata=False, with_provenance=True)
            stamp = info.get("created_timestamp")
            for parent in info.get("parents") or []:
                fid = parent.get("fid") if isinstance(parent, dict) else parent
                if not fid:
                    continue
                par = client.get_file(fid=fid, with_metadata=False)
                stamp = par.get("created_timestamp") or stamp
                break
            if stamp is None:
                return None
            import datetime as dt

            return dt.datetime.fromtimestamp(float(stamp), dt.timezone.utc)
        except Exception as exc:
            # Not fatal: a run/subrun interval is still a position. Said out
            # loud because a source that is positioned only by time would
            # then have nothing.
            LOGGER.warning("%s: no time from metacat (%s: %s)", name,
                           type(exc).__name__, exc)
            return None

    def _commit(self, name: str, csv: Path) -> bool:
        """Run dqmTool commit-value for one file's metrics."""
        # The global switch goes before the subcommand, as dqmTool wants it.
        cmd = [self.dqmtool]
        if self.dryrun:
            cmd.append("--dryrun")
        cmd += ["commit-value", "--source", self.cfg.source]
        cmd += self._interval(name)
        # --file always: dqm.files is this runner's record of what is done,
        # so a commit that did not record the file would be extracted again
        # every invocation, for ever.
        cmd += ["--value", str(csv), "--file", os.path.basename(name)]

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=COMMIT_TIMEOUT)
        except subprocess.TimeoutExpired:
            LOGGER.error("%s: commit timed out after %ds", name, COMMIT_TIMEOUT)
            return False
        except FileNotFoundError:
            LOGGER.error("%s is not on PATH -- cannot commit. The venv alone "
                         "is not enough; the cron wrapper has to set up Muse.",
                         self.dqmtool)
            return False

        if proc.returncode == 0:
            if self.dryrun:
                # The statements themselves are the point of a dry run.
                LOGGER.info("%s: dry run, would have written:\n%s", name,
                            (proc.stdout or "").strip())
            else:
                LOGGER.info("%s: committed", name)
            return True
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        LOGGER.error("%s: commit failed (exit %d): %s", name, proc.returncode,
                     detail[-1] if detail else "no output")
        return False

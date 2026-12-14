"""The extractor contract: what a metric is, and what an extractor does.

An extractor turns one DQM histogram file into the rows `dqmTool commit-value`
writes. Everything about *which* histograms and *which* statistics is the
extractor's; everything about finding new files, writing the csv and running
dqmTool is the runner's -- the same split the evaluator makes between an
Evaluator and its driver, for the same reason.

    class MyFiles(TableExtractor):
        name = "myfiles"
        directory = "MyDQMcollector"      # a prefix inside the file, if any
        table = (
            ("CRV", "crvDigisPerEvent", "entries"),
            ("CRV", "crvDigisPerEvent", "mean"),
        )

Each row of the table is (group, subgroup, statistic), and that triple is
exactly the (groupx, subgroup, namex) of dqm.values -- so a metric name in the
database reads as "CRV/crvDigisPerEvent/mean" and the subgroup is the
histogram it came from. Rows are named once and permanently: renaming one
starts a new metric rather than continuing the old one, and every limit and
alarm filed against the old name stays behind.

No ROOT. Histograms are read through dqm.hist, which uses uproot, so an
extractor runs in a plain venv -- a Muse environment is needed only for the
dqmTool commit at the end. That is the whole reason this is a rewrite of
crvkpp_extractor.py rather than a move of it.
"""

from __future__ import annotations

import logging
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from dqm.errors import DqmConfigError
from dqm.hist import statistics
from dqm.schema import NumberCode

LOGGER = logging.getLogger("dqm.extract")

__all__ = ["Metric", "Extractor", "TableExtractor", "STATISTICS", "statistic"]


@dataclass(frozen=True)
class Metric:
    """One measurement, as a dqm.numbers row will hold it.

    `code` is a NumberCode and is the extractor's own verdict on the number:
    OK, lowStats, missing or error. It is not a judgement about the data --
    that is the evaluator's job -- but about whether this number means
    anything. A histogram that was not in the file is `missing`, not zero,
    because zero is a value somebody will put a limit on.
    """

    group: str
    subgroup: str
    name: str
    value: float
    sigma: float = 0.0
    code: int = int(NumberCode.OK)

    def __post_init__(self) -> None:
        for field, text in (("group", self.group), ("subgroup", self.subgroup),
                            ("name", self.name)):
            if not text:
                raise DqmConfigError(f"a metric needs a non-empty {field}")
            if "," in text:
                # The whole commit path is comma separated; a name with one in
                # it would be split into the wrong fields by dqmTool.
                raise DqmConfigError(
                    f"metric {field} {text!r} contains a comma, which "
                    f"dqmTool would read as a field separator")

    @property
    def path(self) -> str:
        """The metric's name as the database and the display spell it."""
        return f"{self.group}/{self.subgroup}/{self.name}"

    def as_csv(self) -> str:
        """The line `dqmTool commit-value --value` reads.

        A non-finite value is written as zero and marked `error` rather than
        as "nan": Postgres would take NaN in a numeric column, and a NaN that
        reaches a timeline is a gap no evaluator can explain. The code is what
        says the number is not to be trusted.
        """
        value, code = self.value, self.code
        if not math.isfinite(value):
            value, code = 0.0, int(NumberCode.error)
        return (f"{self.group},{self.subgroup},{self.name},"
                f"{value:.6g},{self.sigma:.6g},{code}")


# Statistics an extractor can name in its table, by name. A registry rather
# than a chain of ifs so that a table naming one that does not exist fails at
# construction, listing what there is, instead of silently extracting nothing.
STATISTICS: Dict[str, Callable[..., Tuple[float, float]]] = {}


def statistic(name: str):
    """Register a statistic. It returns (value, sigma) for one histogram."""
    def register(fn):
        STATISTICS[name] = fn
        return fn
    return register


@statistic("entries")
def _entries(hist, raw) -> Tuple[float, float]:
    """How many times the histogram was filled.

    From ROOT's own counter, not the sum of bin contents: the two differ when
    anything was filled with a weight, and the count of fills is what "how
    much data is behind this" means.
    """
    st = statistics(raw, hist)
    return float(st.entries), math.sqrt(max(st.entries, 0.0))


@statistic("mean")
def _mean(hist, raw) -> Tuple[float, float]:
    """The x mean, with its error as the sigma.

    dqm.hist.statistics prefers ROOT's fill-time accumulators, so this is the
    number ROOT would have printed -- including the contribution of entries
    that fell outside the axis, which a mean recomputed from bin contents
    silently loses.
    """
    st = statistics(raw, hist)
    return float(st.mean), float(st.mean_error)


@statistic("rms")
def _rms(hist, raw) -> Tuple[float, float]:
    st = statistics(raw, hist)
    return float(st.std_dev), 0.0


@statistic("sum")
def _sum(hist, raw) -> Tuple[float, float]:
    """The sum of bin contents, flow bins included.

    Distinct from `entries` on purpose: for a weighted histogram this is the
    weight, and for an unweighted one it is the count inside the axis.
    """
    total = float(hist.values(flow=True).sum())
    return total, math.sqrt(max(total, 0.0))


@statistic("underflow")
def _underflow(hist, raw) -> Tuple[float, float]:
    return float(hist.values(flow=True)[0]), 0.0


@statistic("overflow")
def _overflow(hist, raw) -> Tuple[float, float]:
    return float(hist.values(flow=True)[-1]), 0.0


class Extractor(ABC):
    """One dataset's worth of metric definitions.

    `name` is the registry key a config names. `directory` is a prefix inside
    the file, for the common case of every histogram living under one
    collector directory.
    """

    name: str = ""
    directory: str = ""

    def __init__(self, pars: Optional[Dict[str, Any]] = None) -> None:
        self.pars = dict(pars or {})
        self.configure()

    def configure(self) -> None:
        """Validate `pars`. Called at construction, so a bad config fails in
        the cron job's first second rather than part way through a backlog."""

    def resolve(self, path: str) -> str:
        """The full path of a histogram within the file."""
        return f"{self.directory}/{path}" if self.directory else path

    @abstractmethod
    def metrics(self, histfile) -> List[Metric]:
        """Every metric for one open file. Implementations should return a
        `missing` metric rather than omitting one, so a histogram that stops
        being filled shows as a gap in the timeline instead of silence."""


class TableExtractor(Extractor):
    """An extractor defined by a table of (group, histogram, statistic).

    Which is what an extractor almost always is. The alternative -- a method
    per metric -- is what crvkpp_extractor.py does with thirteen hand-built
    DataFrames, and most of it is repetition rather than decision.
    """

    table: Sequence[Tuple[str, str, str]] = ()

    def configure(self) -> None:
        super().configure()
        if not self.table:
            raise DqmConfigError(f"{self.name}: the table is empty")
        for row in self.table:
            if len(row) != 3:
                raise DqmConfigError(
                    f"{self.name}: a table row is (group, histogram, "
                    f"statistic), got {row!r}")
            if row[2] not in STATISTICS:
                raise DqmConfigError(
                    f"{self.name}: unknown statistic {row[2]!r}; known are "
                    f"{sorted(STATISTICS)}")

    def metrics(self, histfile) -> List[Metric]:
        out: List[Metric] = []
        cache: Dict[str, Any] = {}
        for group, subgroup, stat in self.table:
            path = self.resolve(subgroup)
            if path not in cache:
                cache[path] = self._read(histfile, path)
            pair = cache[path]
            if pair is None:
                # Named in the table and not in the file. Reported as missing
                # rather than dropped: the table says this metric is expected,
                # and an absent row is indistinguishable from a file nobody
                # extracted.
                out.append(Metric(group, subgroup, stat, 0.0, 0.0,
                                  int(NumberCode.missing)))
                continue
            hist, raw = pair
            try:
                value, sigma = STATISTICS[stat](hist, raw)
            except Exception as exc:
                LOGGER.warning("%s/%s/%s: %s: %s", group, subgroup, stat,
                               type(exc).__name__, exc)
                out.append(Metric(group, subgroup, stat, 0.0, 0.0,
                                  int(NumberCode.error)))
                continue
            out.append(Metric(group, subgroup, stat, value, sigma))
        return out

    @staticmethod
    def _read(histfile, path):
        """(hist, raw) for one histogram, or None if it is not usable.

        Both forms: the statistics come from ROOT's accumulators on the raw
        uproot object, and the fallbacks need the converted Hist.
        """
        try:
            if path not in histfile:
                return None
            return histfile.read(path), histfile.read_raw(path)
        except Exception as exc:
            # A labelled-bin histogram is the known case: uproot will not
            # convert it, and it is not an error in the file.
            LOGGER.warning("could not read %s: %s: %s", path,
                           type(exc).__name__, exc)
            return None

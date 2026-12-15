"""The YAML one cron job hands its extractor, and the extractor registry.

One file, one dataset, one source. Mirrors dqm/evaluate/config.py, because
the two run the same way: a cron entry per config, a working directory per
config, nothing shared.

    # cosmicp1.yaml
    extractor: cosmicp1
    dataset:   mu2e:dqm.mu2e.cosmics.cosmicp1-000-000-file.root
    source:    cosmicp1,cosmics,file,000-000

    commit:     false        # false = write the csv, do not run dqmTool
    max_files:  50           # per invocation; a backlog drains over several
    min_run:     126000      # skip files from before this run, or
    skip_before: dqm.mu2e.cosmics.cosmicp1-000-000-file.126300_000001-001.root

    workdir:    /exp/mu2e/app/users/rlc/dqm-extract/cosmicp1
    log:        extract.log  # relative to workdir
    log_level:  INFO

    pars: {}                 # passed to the extractor, dataset-specific

Set a floor. Files are taken oldest first, so that a timeline fills in from
the left rather than in patches -- but without one that means a new config
starts at the beginning of the dataset, which for a long-lived one is years of
archived files. Those are on tape, where this reads slowly or not at all, and
a cron job would spend its first invocations failing on them. Same idea as the
evaluator's floor, and for the same reason.

Two forms, because one does not fit every dataset. `min_run` reads the run out
of the file name and is what a file-aggregation dataset wants, where each file
is one subrun of one run. It is useless for a dataset whose sequencer encodes
a date instead -- every valNightly file parses as run 1000 -- so `skip_before`
takes a file name and keeps only those sorting at or after it. Mu2e sequencers
sort chronologically, so that works whatever the convention. Give either, or
both, or neither.

`commit` defaults to false, so an extractor run before anyone has thought
about the switch writes nothing to the database. The csv files it leaves in
the working directory are the thing to read before turning it on.

The `source` is the csv dqmTool takes: process,stream,aggregation,version.
It is not derived from the dataset name -- the stream appears nowhere in a
file name, which is the same wall dqm.golden's name route runs into. A source
that does not exist yet is created by the first commit, so the four fields are
worth reading twice: the shape is checked here, but only a human can see that
the stream is the intended one.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from dqm.errors import DqmConfigError, DqmDependencyError

LOGGER = logging.getLogger("dqm.extract.config")

__all__ = ["ExtractConfig", "load_config", "REGISTRY", "build_extractor"]


def _registry() -> Dict[str, type]:
    """extractor name -> class.

    A plain dict for the same reason the evaluator's is: there will be a
    handful, all in this package, and a registry that can be read in one
    screen is worth more than a plug-in mechanism. Each is customised to the
    histograms of one dataset family; two datasets similar enough to share
    one simply name the same extractor.
    """
    from dqm.extract.cosmicp1 import CosmicP1Extractor

    return {CosmicP1Extractor.name: CosmicP1Extractor}


REGISTRY = _registry


@dataclass
class ExtractConfig:
    """Everything one extractor instance needs."""

    extractor: str
    dataset: str
    source: str

    commit: bool = False
    max_files: int = 50
    min_run: Optional[int] = None
    skip_before: Optional[str] = None

    workdir: Path = field(default_factory=Path.cwd)
    log: Optional[str] = "extract.log"
    log_level: str = "INFO"

    pars: Dict[str, Any] = field(default_factory=dict)
    source_path: Optional[Path] = None

    @property
    def mode(self) -> str:
        return "commit" if self.commit else "report"

    @property
    def log_path(self) -> Optional[Path]:
        if not self.log:
            return None
        p = Path(self.log)
        return p if p.is_absolute() else self.workdir / p

    def source_fields(self):
        """(process, stream, aggregation, version) from the source csv."""
        bits = [b.strip() for b in self.source.split(",")]
        if len(bits) != 4 or not all(bits):
            raise DqmConfigError(
                f"source must be process,stream,aggregation,version -- "
                f"four non-empty fields, got {self.source!r}")
        return tuple(bits)

    def __str__(self) -> str:
        return f"{self.extractor} -> {self.source} [{self.mode}]"


def load_config(path: str | Path) -> ExtractConfig:
    """Read and validate one extractor's YAML.

    Everything that can be wrong is reported here, at startup, rather than
    when the first file is opened.
    """
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - dependency error path
        raise DqmDependencyError(
            "reading an extractor config needs PyYAML. Install the extra: "
            "pip install 'mu2e-dqm[extract]'"
        ) from exc

    target = Path(path)
    if not target.exists():
        raise DqmConfigError(f"no such config file: {target}")

    try:
        raw = yaml.safe_load(target.read_text()) or {}
    except Exception as exc:
        raise DqmConfigError(
            f"{target} is not valid YAML ({type(exc).__name__}: {exc})") from exc

    if not isinstance(raw, Mapping):
        raise DqmConfigError(
            f"{target} should hold a mapping, got {type(raw).__name__}")

    missing = [k for k in ("extractor", "dataset", "source")
               if raw.get(k) in (None, "")]
    if missing:
        raise DqmConfigError(f"{target}: missing required key(s) {missing}")

    known = REGISTRY()
    name = str(raw["extractor"])
    if name not in known:
        raise DqmConfigError(
            f"{target}: unknown extractor {name!r}. Known: {sorted(known)}")

    try:
        max_files = int(raw.get("max_files", 50))
    except (TypeError, ValueError):
        raise DqmConfigError(
            f"{target}: max_files must be an integer, got "
            f"{raw.get('max_files')!r}")
    if max_files <= 0:
        raise DqmConfigError(f"{target}: max_files must be positive")

    min_run = raw.get("min_run")
    if min_run is not None:
        try:
            min_run = int(min_run)
        except (TypeError, ValueError):
            raise DqmConfigError(
                f"{target}: min_run must be an integer run number, got "
                f"{min_run!r}")

    skip_before = raw.get("skip_before")
    if skip_before is not None:
        skip_before = str(skip_before).strip() or None

    pars = raw.get("pars") or {}
    if not isinstance(pars, Mapping):
        raise DqmConfigError(f"{target}: pars should be a mapping")

    # Absolute, always: cron runs with whatever working directory it likes, so
    # a relative workdir would put the csv files and the log somewhere other
    # than beside the config.
    workdir = Path(raw.get("workdir") or target.parent).expanduser().resolve()

    cfg = ExtractConfig(
        extractor=name,
        dataset=str(raw["dataset"]),
        source=str(raw["source"]),
        commit=bool(raw.get("commit", False)),
        max_files=max_files,
        min_run=min_run,
        skip_before=skip_before,
        workdir=workdir,
        log=raw.get("log", "extract.log"),
        log_level=str(raw.get("log_level", "INFO")).upper(),
        pars=dict(pars),
        source_path=target,
    )
    cfg.source_fields()  # validate the shape now, not at commit time
    return cfg


def build_extractor(cfg: ExtractConfig):
    """Construct the extractor this config names."""
    known = REGISTRY()
    cls = known.get(cfg.extractor)
    if cls is None:
        raise DqmConfigError(
            f"unknown extractor {cfg.extractor!r}; known: {sorted(known)}")
    return cls(pars=cfg.pars)

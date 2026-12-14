"""Extract DQM metrics from histogram files and commit them.

    dqm-extract /path/to/config.yaml

One config names one dataset, one source and one extractor; cron runs one
invocation per config. The work list is the dataset's membership minus the
files already recorded in dqm.files for that source, so progress lives in the
database and there is no state file to lose or to disagree with it.

Reading needs only a pip install -- histograms come through dqm.hist, which
uses uproot, and the catalog through the metacat client. The commit shells out
to `dqmTool`, so the cron wrapper has to set up Muse; see
`python/extractors/INSTALL.md`.

Writing an extractor for a new dataset: see `base.py`, and `cosmicp1.py` for
a worked one.
"""

from dqm.extract.base import (  # noqa: F401
    Extractor,
    Metric,
    STATISTICS,
    TableExtractor,
)
from dqm.extract.config import (  # noqa: F401
    ExtractConfig,
    build_extractor,
    load_config,
)
from dqm.extract.runner import ExtractResult, Runner  # noqa: F401

__all__ = [
    "Extractor",
    "TableExtractor",
    "Metric",
    "STATISTICS",
    "ExtractConfig",
    "load_config",
    "build_extractor",
    "Runner",
    "ExtractResult",
]

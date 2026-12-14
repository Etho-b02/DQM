"""Metrics from the cosmicp1 DQM files.

The dataset is `dqm.mu2e.cosmics.cosmicp1-000-000-file`, one file per subrun,
holding about 370 one-dimensional histograms under four directories:
crvDigiDQM, crvRecoDQM, crvStatusDQM, and Validation (which is itself the
standard per-collection validation set, nested one level deeper).

**The table below is a starting point, not a considered selection.** It takes
the per-file summary histograms -- event counts, occupancies, rates, error
counts -- which are the ones whose entries and mean say something about
whether a subrun is like its neighbours. Choosing the physics-meaningful set
is the detector groups' call, and the point of the table is that extending it
is an edit here rather than a new program.

Two things to know before adding rows:

  * The names are permanent. `group/subgroup/statistic` becomes a dqm.values
    row, and limits and alarms are filed against it; renaming a row starts a
    new metric and orphans everything recorded under the old name.
  * Two of this file's histograms cannot be read at all --
    crvStatusDQM/daqErrorCode and Validation/KalSeeds_KKLine_noName/Traj are
    ROOT labelled-bin histograms that uproot will not convert. Naming one
    yields a `missing` metric rather than a failure, which is the honest
    answer, but it is not worth naming.
"""

from __future__ import annotations

from dqm.extract.base import TableExtractor

__all__ = ["CosmicP1Extractor"]

# (group, histogram, statistic). The group is the subsystem as the database
# spells it; the histogram is its path within the file, which doubles as the
# metric's subgroup.
_DIGI = [
    ("crv", f"crvDigiDQM/{h}", s)
    for h, stats in (
        ("h1_digisPerEvt", ("mean", "rms")),
        ("h1_peakAdc", ("mean",)),
        ("ADC", ("mean",)),
        ("crvDigisPerChannel", ("mean",)),
        ("layersPerGroup", ("mean",)),
        ("groupsPerEvent", ("mean",)),
    )
    for s in stats
]

_RECO = [
    ("crv", f"crvRecoDQM/{h}", s)
    for h, stats in (
        ("crvCoincidencesClusters", ("mean",)),
        ("NPulses", ("mean",)),
        ("PEr", ("mean",)),
        ("logchi2", ("mean",)),
        ("PEc", ("mean",)),
        ("crvCoincidenceDt_extracted_EX_T1", ("mean",)),
    )
    for s in stats
]

_STATUS = [
    ("crv", f"crvStatusDQM/{h}", s)
    for h, stats in (
        ("linkLatency", ("mean",)),
        ("errorBits", ("sum",)),
        ("eventHasError", ("mean",)),
        ("ewtMismatch", ("mean",)),
    )
    for s in stats
]

# The validation set is per collection, and its own group: these are not CRV
# detector quantities but the reconstruction's account of what it found, so
# they are kept separate from the crv rows above.
_VALIDATION = [
    ("val", f"Validation/{sub}/{h}", s)
    for sub, h, stats in (
        ("KalSeeds_KKLine_noName", "NSeed", ("entries", "mean")),
        ("KalSeeds_KKLine_noName", "Chi2N", ("mean", "rms")),
        ("KalSeeds_KKLine_noName", "NHit", ("mean",)),
        ("CaloClusters_CaloClusterMaker_noName", "NClus", ("mean",)),
        ("CaloClusters_CaloClusterMaker_noName", "E", ("mean",)),
        ("CrvCoincidenceClusters_SelectReco_noName", "NClus", ("mean",)),
        ("CrvCoincidenceClusters_SelectReco_noName", "PE", ("mean", "rms")),
        ("TimeClusters_SimpleTimeCluster_noName", "N", ("mean",)),
        ("TimeClusters_SimpleTimeCluster_noName", "NHit", ("mean",)),
    )
    for s in stats
]


class CosmicP1Extractor(TableExtractor):
    """Summary metrics from one cosmicp1 DQM file."""

    name = "cosmicp1"
    directory = ""          # the paths above already carry their directory
    table = tuple(_DIGI + _RECO + _STATUS + _VALIDATION)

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

## The names are for the reader, not for the file

A row's first three columns are the metric's name in dqm.values; the last two
say where the number comes from. They are deliberately different things. So
the subgroups here are the ones the rest of DQM already uses -- `digi`,
`pulse`, `clus` for the CRV, the collection for a reconstruction product --
rather than the DQM module that filled the histogram, and a quantity that an
existing source already reports is given that same name on purpose:
`crv/digi/meanN` is digis per event whether it came from valNightly's
simulation or from a cosmics subrun, and sharing the name is what lets the two
be put on one plot.

Two consequences worth knowing before adding rows:

  * The names are permanent. Renaming a row starts a new metric and orphans
    every limit and alarm filed under the old name.
  * Reusing an existing name claims the two are the same quantity. Where that
    is doubtful, say so with a different name -- `meanRawADC` here is exactly
    that: `crvDigiDQM/ADC` means about 2170 where valNightly's
    `crv/digi/meanADC` means about 170, which looks like pedestal included
    against pedestal subtracted, and a shared name would put two different
    things on one axis.

Two of this file's histograms cannot be read at all -- crvStatusDQM/daqErrorCode
and Validation/KalSeeds_KKLine_noName/Traj are ROOT labelled-bin histograms
that uproot will not convert. Naming one yields a `missing` metric rather than
a failure, which is the honest answer, but it is not worth naming.
"""

from __future__ import annotations

from dqm.extract.base import TableExtractor

__all__ = ["CosmicP1Extractor"]

# The CRV as the DQM modules see it, mapped onto the digi/pulse/clus stages
# the database already spells. crvRecoDQM covers two stages at once: a pulse
# is a reconstructed hit in one channel, a cluster is a coincidence of them.
#
#   group  subgroup  name               histogram                                     statistic
_CRV = (
    ("crv", "digi",   "meanN",          "crvDigiDQM/h1_digisPerEvt",                  "mean"),
    ("crv", "digi",   "rmsN",           "crvDigiDQM/h1_digisPerEvt",                  "rms"),
    ("crv", "digi",   "meanPeakADC",    "crvDigiDQM/h1_peakAdc",                      "mean"),
    ("crv", "digi",   "meanRawADC",     "crvDigiDQM/ADC",                             "mean"),
    ("crv", "digi",   "meanNPerChannel", "crvDigiDQM/crvDigisPerChannel",             "mean"),
    ("crv", "digi",   "meanLayers",     "crvDigiDQM/layersPerGroup",                  "mean"),
    ("crv", "digi",   "meanGroups",     "crvDigiDQM/groupsPerEvent",                  "mean"),
    ("crv", "pulse",  "meanN",          "crvRecoDQM/NPulses",                         "mean"),
    ("crv", "pulse",  "meanPE",         "crvRecoDQM/PEr",                             "mean"),
    # Not meanChi2: the histogram is log10(chi2), and a limit set on one is
    # nonsense against the other.
    ("crv", "pulse",  "meanLogChi2",    "crvRecoDQM/logchi2",                         "mean"),
    ("crv", "clus",   "meanN",          "crvRecoDQM/crvCoincidencesClusters",         "mean"),
    ("crv", "clus",   "meanPE",         "crvRecoDQM/PEc",                             "mean"),
    ("crv", "clus",   "meanDt",         "crvRecoDQM/crvCoincidenceDt_extracted_EX_T1", "mean"),
)

# The DAQ's own account of the readout, which has no counterpart in the
# existing metrics -- hence a subgroup of its own. An `f` prefix is a fraction
# of events, as in cal/digi/fZeroN.
_STATUS = (
    ("crv", "status", "meanLatency",    "crvStatusDQM/linkLatency",                   "mean"),
    ("crv", "status", "nErrorBits",     "crvStatusDQM/errorBits",                     "sum"),
    ("crv", "status", "fEventError",    "crvStatusDQM/eventHasError",                 "mean"),
    ("crv", "status", "fEwtMismatch",   "crvStatusDQM/ewtMismatch",                   "mean"),
)

# The validation set is per collection, so the collection is the subgroup and
# the subsystem it belongs to is the group -- "it came from the Validation
# directory" is a fact about the file, not something anybody looks for.
#
# Validation/CrvCoincidenceClusters_SelectReco_noName is deliberately absent.
# Its NClus and PE are the same quantities as crv/clus above, from a filtered
# collection that is empty in these files, so every one of them reads exactly
# zero -- three permanent zeroes on a timeline, under names that would have to
# be invented to avoid colliding with the real ones.
_VALIDATION = (
    ("trk", "KKLine", "nEvent",         "Validation/KalSeeds_KKLine_noName/NSeed",    "entries"),
    ("trk", "KKLine", "meanNSeed",      "Validation/KalSeeds_KKLine_noName/NSeed",    "mean"),
    ("trk", "KKLine", "meanChi2N",      "Validation/KalSeeds_KKLine_noName/Chi2N",    "mean"),
    ("trk", "KKLine", "rmsChi2N",       "Validation/KalSeeds_KKLine_noName/Chi2N",    "rms"),
    ("trk", "KKLine", "meanNHit",       "Validation/KalSeeds_KKLine_noName/NHit",     "mean"),
    ("trk", "tclus",  "meanN",          "Validation/TimeClusters_SimpleTimeCluster_noName/N",    "mean"),
    ("trk", "tclus",  "meanNHit",       "Validation/TimeClusters_SimpleTimeCluster_noName/NHit", "mean"),
    ("cal", "clus",   "meanN",          "Validation/CaloClusters_CaloClusterMaker_noName/NClus", "mean"),
    ("cal", "clus",   "meanE",          "Validation/CaloClusters_CaloClusterMaker_noName/E",     "mean"),
)


class CosmicP1Extractor(TableExtractor):
    """Summary metrics from one cosmicp1 DQM file."""

    name = "cosmicp1"
    directory = ""          # the paths above already carry their directory
    table = _CRV + _STATUS + _VALIDATION

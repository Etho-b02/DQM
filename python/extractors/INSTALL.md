# Installing the extractor

Instructions for installing `dqm-extract` into a venv on a production machine.
Substitute the release tag you are deploying for `<ref>`. This is the same
arrangement as the evaluator's — see [`../drivers/INSTALL.md`](../drivers/INSTALL.md)
— and the two can share a machine without sharing anything else.

## What it does

One invocation lists a metacat dataset, subtracts the files already recorded
in `dqm.files` for that source, and for each of the rest reads the histograms,
writes a csv of metrics and runs `dqmTool commit-value`.

**There is no state file.** Progress is `dqm.files`, the back pointer each
commit leaves behind. That matters beyond tidiness: `commit-value` writes all
of a file's numbers or none, so a commit that fails leaves no row and the file
is simply picked up again next time. Nothing needs resetting after a failure.
The corollary is that the commit must always pass `--file`, which the runner
does and a config cannot turn off.

## Install

```bash
EXT=/exp/mu2e/app/users/mu2eai/dqm-extract/<ref>
uv venv $EXT/venv
uv pip install --python $EXT/venv/bin/python \
  "mu2e-dqm[extract] @ git+https://github.com/Mu2e/DQM@<ref>#subdirectory=python"
```

The `extract` extra pulls `uproot` and `hist` for the files, `metacat` and
`mu2e-mdh` for the catalog, and `PyYAML` for the config. **No ROOT and no Muse
environment** — that is the point of the rewrite, and it is why the extractor
can live in a plain venv. Only the commit needs Muse, as a subprocess.

Use the symlink pattern, as for the web app and the evaluator:

```bash
ln -sfn $EXT /exp/mu2e/app/users/mu2eai/dqm-extract/current
```

## The source

The first commit creates it — `dqmTool commit-value` makes whatever sources it
needs, when it needs them — so a new dataset takes no preparation in
`dqm.sources`. Until that first commit the source simply has no row, nothing is
recorded against it, and every file in the dataset counts as new; the log says
so rather than failing.

What nothing can derive is the stream: **it appears nowhere in a file name**.
`dqm.mu2e.cosmics.cosmicp1-000-000-file` gives process `cosmicp1`, version
`000-000` and aggregation `file`, and the stream is yours to pick. So read the
four fields of `source:` twice before the first commit in commit mode — the
shape is checked when the config loads, but only you can see that the stream is
the intended one, and a typo creates a second source rather than being caught.
`--dry-run` prints the commit without running it, which is the cheap way to
look. As of this writing no `cosmicp1` source exists.

## Write a config

Copy [`cosmicp1.yaml`](cosmicp1.yaml) into the extractor's own working
directory and edit it. Left where it is, a run would write its csv files and
its log into a git checkout.

| key | | |
|---|---|---|
| `extractor` | required | registry key, e.g. `cosmicp1`. `--check` lists the known ones if it is wrong |
| `dataset` | required | the metacat did, e.g. `mu2e:dqm.mu2e.cosmics.cosmicp1-000-000-file.root` |
| `source` | required | `process,stream,aggregation,version` — the csv dqmTool takes. Created by the first commit; see above |
| `commit` | `false` | `false` writes the csv and stops before dqmTool |
| `max_files` | `50` | per invocation; a backlog drains over several |
| `min_run` | none | skip files from before this run — see "Set a floor" |
| `skip_before` | none | skip files sorting before this file name |
| `workdir` | the config's directory | where the csv files and the log go; resolved absolute at load |
| `log` | `extract.log` | relative to `workdir`, or absolute; empty for console only |
| `log_level` | `INFO` | |
| `pars` | `{}` | passed to the extractor, dataset-specific |

Everything that can be wrong about a config is reported when it loads, not
when the first file is opened — including a statistic name the table gets
wrong, since the table is built at construction.

## First run, in four steps

Each step needs less to be true than the next, so work down the list and stop
at whatever fails.

```bash
EXT=/exp/mu2e/app/users/mu2eai/dqm-extract/current/venv/bin/dqm-extract
CFG=/path/to/my-extractors/cosmicp1/config.yaml

# 1. the config and the table. No database, no catalog, no files.
$EXT $CFG --check
#    OK: cosmicp1 -> cosmicp1,cosmics,file,000-000 [report] ready
#        (26 metric(s) in the table, workdir=...)

# 2. one file, by path or by catalogued name. In report mode this needs no
#    database at all -- it is how to try a table against a file.
$EXT $CFG --file /pnfs/mu2e/persistent/datasets/.../dqm.mu2e....126304_000180-001.root

# 3. whatever is new in the dataset, still writing nothing to the database.
$EXT $CFG --max-files 3

# 4. the commit, printed rather than run. Needs Muse set up for dqmTool.
#    --dry-run implies --commit.
$EXT $CFG --file dqm.mu2e....126304_000180-001.root --dry-run
```

Step 2 writes `<file stem>.txt` in the workdir — read it. Each line is
`group,subgroup,name,value,sigma,code`; a `2` in the last column is a
histogram the table names that this file does not have.

Step 4 prints the `INSERT` statements dqmTool would run, including the
`dqm.sources` row if the source is new and the `dqm.values` rows for metric
names that do not exist yet. That is the last chance to see a name before it is
permanent:

```
DRYRUN would execute: INSERT INTO dqm.values (groupx,subgroup,namex)  VALUES ('crv','digi','meanPeakADC') RETURNING vid;
DRYRUN would execute: INSERT INTO dqm.numbers (sid,iid,vid,valuex,sigma,code)  VALUES (118,33404,900000001,'2441.22','0.371815',0) RETURNING nid;
```

The ids above 900000000 are not real. A dry run prints its writes instead of
executing them, so the `RETURNING sid` the next statement needs comes back
empty and dqmTool hands out a stand-in from `fakeIdBase` — well above the real
key range, so it stays recognisable. Reads still run for real, which is why a
name that already exists in `dqm.values` shows no `INSERT`: dqmTool looked and
found it. One consequence: run a whole batch dry and every file prints the
same `dqm.sources` and `dqm.values` inserts, because nothing was ever written
for the next file to find.

`--file` with `--dry-run` is also safe to repeat: nothing is written, so
nothing is recorded in `dqm.files` and the file stays "new".

## Set a floor

Files are taken **oldest first**, so a timeline fills in from the left rather
than in patches. Without a floor that means a new config starts at the
beginning of the dataset, and for a long-lived one that is years of archived
files. Those are on tape, and the extractor deliberately resolves **disk
only** — a tape read is slow enough to matter in a cron job and may stage the
file — so they fail with "was not found in any of ['disk']". Verified against
`valNightly`, whose oldest files are from 2022.

Two forms, because one does not fit every dataset:

| | use when |
|---|---|
| `min_run: 126000` | the file name carries a run — any `file` aggregation dataset |
| `skip_before: <a file name>` | it does not: every `valNightly` file parses as run 1000, and only a name floor separates 2022 from last week |

Mu2e sequencers sort chronologically, so the lexical floor works whatever the
convention. Give either, both, or neither.

## dqmTool is required for commit mode

The extractor writes by shelling out to `dqmTool`, so the **Muse/Offline
environment must be set up** in whatever runs the cron. The venv alone is not
enough. A wrapper is the tidy way, since cron gets no login shell:

```bash
#!/bin/bash
# run-extract.sh <config.yaml>
set -e
source /cvmfs/mu2e.opensciencegrid.org/setupmu2e-art.sh   # or your mu2einit
muse setup ops
exec env -u PYTHONPATH \
  /exp/mu2e/app/users/mu2eai/dqm-extract/current/venv/bin/dqm-extract "$1"
```

`muse setup` exports `PYTHONPATH`, which points the venv at spack's numpy and
breaks every `dqm` import. If you see `ImportError: Unable to import required
dependency numpy`, that is the cause — hence the `env -u PYTHONPATH`.

If `dqmTool` is missing the extractor says so and exits non-zero; the files
stay out of `dqm.files` and are retried.

## Cron

```
*/30 * * * * /path/to/run-extract.sh /path/to/my-extractors/cosmicp1/config.yaml
```

Absolute config path. `workdir` resolves to absolute at load time, so the csv
files and the log land beside the config regardless of cron's working
directory. `max_files` bounds one invocation; a backlog drains over several,
which is why a frequent schedule is better than a large `max_files`.

**Kerberos.** Reads go over Query Engine and metacat with no ticket, but
`dqmTool`'s writes use a direct Postgres connection that needs one. A cron in
commit mode therefore needs a valid ticket — a keytab, or a cron that renews.
In report mode nothing is needed.

## Going live

The example config is `commit: false`. In that mode the csv files are written
and nothing reaches the database, which is the state to inspect first:

1. Run once by hand and read a csv. Each line is
   `group,subgroup,name,value,sigma,code`, and the names become `dqm.values`
   rows **permanently** — renaming one later starts a new metric and orphans
   every limit and alarm filed under the old one. See "Naming the metrics"
   below; this is the moment the names are still free.
2. Check the `code` column. `0` is OK, `2` is missing — a histogram the table
   names that the file does not have. A few are expected; if *every* metric is
   flagged the runner refuses the file and asks whether this is the right
   extractor for this dataset, rather than committing a file of zeroes that
   look like measurements.
3. Check the `source:` csv, since the first commit creates it if it is new and
   `--dry-run` is what shows you the row before it exists.
4. Set `commit: true`, run once by hand, and read the log before letting cron
   have it.

## Writing an extractor for another dataset

Each is customised to the histograms of one dataset family, since the CRV, the
nightly and the cosmicp1 files hold different things. Two datasets similar
enough simply name the same extractor.

1. Add `dqm/extract/<name>.py` with one `TableExtractor` subclass: a `name`,
   an optional `directory` prefix, and a `table` of
   `(group, subgroup, name, histogram, statistic)` rows.
2. Register it in `_registry()` in [`../dqm/extract/config.py`](../dqm/extract/config.py).
3. Run `--check`, then report mode, and read a csv.

The statistics available are in `dqm/extract/base.py` (`entries`, `mean`,
`rms`, `sum`, `underflow`, `overflow`); add one there with the `@statistic`
decorator if a dataset needs something else. `cosmicp1.py` is a worked
example, and its table is explicitly a starting point rather than a considered
physics selection.

### Naming the metrics

The first three columns are the metric's name in `dqm.values`; the last two
say where the number comes from. They are separate on purpose — a metric is
named for what it means to somebody reading a timeline, not for the module
that happened to fill the histogram. So several histograms can land in one
subgroup, one histogram can supply several metrics, and the file being
rearranged does not rename anything.

**Each of the three is one word** — letters, digits, underscores. Not a path:
a metric is spelled `group/subgroup/name` everywhere it is shown, so a slash
inside one field makes a four-part name that `dqm/web/dashboards.py` cannot
parse and that every short label in `dqm/evaluate` truncates to the statistic
rather than the quantity. `Metric` refuses one, at table-construction time.

Reuse the vocabulary that is already there — `list_values` on the dqm MCP, or
`dqm-reader values`, shows all of it. The established shape is a lowercase
subsystem group (`cal`, `crv`, `str`, `trk`), a subgroup naming the stage
(`digi`, `pulse`, `clus`) or the collection (`KKLine`, `KFFDeM`), and a name
carrying the quantity with its statistic (`meanN`, `rmsChi2N`, `nEvent`, and
`f…` for a fraction of events).

**Reusing an existing name is a claim that the two are the same quantity.**
That is usually what you want: `dqm.values` is source-independent, so
`crv/digi/meanN` measured on a cosmics subrun and on the nightly simulation
are two timelines of one metric, which is what lets them be compared and what
lets a limit shape transfer. Where the claim is doubtful, say so with a
different name — `cosmicp1.py` keeps `crv/digi/meanRawADC` separate from the
nightly's `crv/digi/meanADC` for exactly that reason. Two rows in one table
cannot share a name at all: that would be two `dqm.numbers` rows on one
`(sid, vid, iid)`, and the table refuses it.

## Upgrading

Install the new tag beside the old and repoint `current` — no unit file to
edit, since cron goes through the wrapper.

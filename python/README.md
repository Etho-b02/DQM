# mu2e-dqm

The Python side of Mu2e Data Quality Monitoring: database access, metric
extraction, evaluation, and display.

One installable distribution, `mu2e-dqm`, with components as subpackages of
`dqm`. Install it from this directory (note `subdirectory=python`, since the
packaging metadata lives here rather than at the repository root):

```bash
uv pip install "mu2e-dqm @ git+https://github.com/Mu2e/DQM@<ref>#subdirectory=python"
uv pip install "mu2e-dqm[web] @ git+..."   # the full display application
```

Extras, kept deliberately coarse — an understandable stack is worth more here
than a minimal one:

| Extra | Adds | For |
|---|---|---|
| *(none)* | pandas, requests | `dqm.reader`, `dqm.schema` — the MCP host |
| `hist` | uproot, hist, xrootd, scipy | reading and comparing ROOT files |
| `fit` | lmfit | fitting histograms here rather than reading a stored fit |
| `plot` | plotly, matplotlib, mplhep | figures, interactive and static |
| `catalog` | metacat, mu2e-mdh | finding files by dataset, name → path |
| `evaluate` | PyYAML | the driver and the `limits`/`trends` evaluators |
| `tranad` | `evaluate` + mu2e-tranad, torch | the `tranad` evaluator as well |
| `web` | all the above + dash, gunicorn | the Dash application |
| `all` | everything but `tranad` | a development checkout |

The whole lot is about 500 MB and installs in seconds — all pip wheels, no
cvmfs, no spack, no compilation.

From a checkout: `uv pip install /path/to/DQM/python`, or `-e` for an editable
install while developing. The version comes from the nearest git tag via
`setuptools_scm`, so `dqm.__version__` names the revision running.

## Layout

```
dqm/
  schema.py     tables, columns, dtypes, enums -- the shared contract
  timeutil.py   time normalization and the DQM wire formats
  frames.py     DataFrame conventions: truncation flags, JSON conversion
  errors.py     the exception hierarchy, rooted at DqmError

  reader/       read the database over Query Engine HTTP
  hist/         read, fit and compare ROOT histograms -- no ROOT needed
                  read.py     uproot -> hist.Hist, file walking
                  stats.py    mean/RMS matching ROOT's fill-time accumulators
                  fit.py      a stored fit, or one computed with lmfit
                  compare.py  KolmogorovTest port, file-vs-file comparison
  plot/         build a figure once, render it twice
                  spec.py        PlotSpec -- renderer-independent
                  interactive.py -> plotly, for the app
                  static.py      -> matplotlib/mplhep, for reports
  catalog.py    find files via metacat; file name -> path via mdh
  web/          the single Dash application
                  app.py     the Dash/Flask app, one tab per activity
                  timeline/  histogram/  alarms/  reports/   (tab modules)
                  agentlog.py  read-only queries for the Reports tab
                  routes.py  Flask routes for static image export
  writer/       write the database, by driving dqmTool             [planned]
  extract/      histograms -> metrics -> writer                    [planned]
  evaluate/     driver, evaluators, and alarm findings
                  base.py     the driver-evaluator contract
                  driver.py   the loop, the commits, the log
                  limits.py   is each metric inside its band?
                  trends.py   has each metric moved, against its own past?
                  tranad.py   is a point anomalous to a trained model?
```

## Why one distribution

Because the components share a schema. The extractor writes metrics, the
evaluator reads them and compares against limits, the driver commits alarm
findings, and the web app displays all of it. They have to agree on table
shapes and on what `code=1` means. With one version, "mu2e-dqm 1.5.0" names a
coherent set; split across independently-versioned distributions, a stale
evaluator and a fresh extractor could disagree with nothing to catch it.

`dqm/schema.py` is where that agreement lives. Several of its definitions
mirror C++ headers in this repository, which remain the source of truth:

| Python | C++ |
|---|---|
| `NumberCode` | `DqmNumber::codeValues` — `DQM/inc/DqmNumber.hh` |
| `AlarmCode` | `DqmLimit::alarmValues` — `DQM/inc/DqmLimit.hh` |
| `ALARM_STATUSES`, `ALARM_GRACE_HOURS` | `DqmAlarm::statusValues`, `graceHours` — `DQM/inc/DqmAlarm.hh` |

Keeping a Python copy is deliberate duplication — the alternative is parsing
headers at runtime — so a header change has to be mirrored here.

## Why that does not force one environment

`dqm/__init__.py` imports **no** subpackage. That is load-bearing: a plain venv
installs the same distribution and gets `dqm.web` and `dqm.extract` as inert
files it never imports, while dash and ROOT are simply absent. So one
distribution serves two very different deployments:

| Environment | Components | Needs |
|---|---|---|
| Plain venv | `reader`, `hist`, `plot`, `web` | pip only |
| + `dqmTool` on PATH | `writer`, `extract`, `evaluate` | Muse build, Kerberos credential |

Reading ROOT files goes through **uproot**, not PyROOT, so none of the read,
fit, display or comparison code needs a Muse or Offline environment. That is
what makes the display application a plain pip install.

The one remaining precondition is `dqmTool`, the compiled executable every
write goes through — the lookup-or-create and alarm-episode logic lives there
(`DqmTool.hh` calls it "the primary expected use pattern"), and it already
accepts batch input from a file, so a subprocess per (source, interval) is not
a per-metric cost. No dependency declaration can express "this binary must be
on PATH", which is why nothing is imported eagerly.

## dqm.reader

The read path every consumer shares — the `dqm` MCP server, the display
applications, the evaluators, and bulk analysis.

```python
from dqm.reader import DqmReader

r = DqmReader()                       # production DB, QE nocache endpoint
src = r.sources(process="valNightly", stream="reco", aggregation="day")
val = r.values(groupx="cal", namex="meanE0")
df  = r.numbers(sid=int(src.sid.iloc[0]), vid=int(val.vid.iloc[0]))
```

`df` is a DataFrame: one row per interval, with the measurement and the
interval's run range and timestamps — a timeline ready to plot.

A CLI comes with it, installed as `dqm-reader` (also `python -m dqm`), for
looking at the database by hand:

```bash
dqm-reader --sources
dqm-reader --sid 5 --vid 15 --summary
dqm-reader --count
```

### Returning DataFrames

`dqm.numbers` holds ~480k rows and is expected to reach millions. As per-row
dicts that is roughly a kilobyte per row — near a gigabyte at a million rows;
as a DataFrame with numeric dtypes it is about 100 MB and a second or two,
because `read_csv` goes from the response stream straight into typed columns.
Measured on the full current table: 480,272 rows in ~5 s, a 30 MB frame.

Callers needing JSON convert at their own boundary with
`dqm.frames.to_records`, which handles the numpy scalars and `pd.NA`/`NaT` the
standard json encoder rejects.

### Three properties worth knowing

**Limits are explicit.** Query Engine returns the *entire* table when given no
limit, so every entry point defaults to `DEFAULT_LIMIT` (100,000). Pass
`limit=None` to ask for everything deliberately.

**Truncation is labeled.** Frames carry a truncation flag, set by fetching one
row past the limit and seeing whether it came back. A short result with
`is_truncated(df)` true means the query stopped early — a different claim from
"this is all the data there is". `count_metrics(...)` gives the exact total
when you need to report one.

**Filters are pushed into the database.** A multi-id filter becomes one query
per id, because QE has no `IN` operator; the fan-out is capped by
`max_pushdown_queries` (default 200), which raises rather than silently issuing
hundreds of round trips. The alternative — scanning the most recent N rows and
filtering afterwards — silently misses a low-rate source sharing a table with
high-rate ones, no matter how large the window, because the window needed
depends on every *other* source's insertion rate rather than on the query's own
selectivity.

Operators in where clauses are validated against the six QE supports, because
an unsupported one is absorbed into the value and returns zero rows under HTTP
200 on a text column — counterfeiting exactly the "no data" claim the
truncation flag exists to protect. See the aitools skill
`coding-with-query-engine`.

### Large results

Too large to hold — stream it:

```python
for chunk in r.iter_metrics(sid=5, limit=None, chunksize=100_000):
    ...
```

Too large to read — reduce it:

```python
r.summarize(df)            # count, mean/std/min/max/median, span, endpoints
r.downsample(df, n=200)    # ~200 time bins, each with mean, min and max
```

`downsample` keeps per-bin min and max rather than striding, so an excursion
between sample points survives.

### Files and golden files

Two tables tie a source's metrics to files, in opposite directions:

```python
r.files(sid=118)                  # which file each interval's metrics came from
r.golden(sid=118)                 # which file they are to be compared against
r.golden_in_force(118, run=125873)  # the one declaration applying there, or None
```

`files` is provenance: one row per file of one measurement interval, and an
interval may have several. `golden` is a declaration of validity, exactly like
a limit — "from here on, this is the reference" — so several rows for one
source are normal and only the newest covering one applies. Both join
`dqm.intervals` by default, since the run and time ranges are what make the
rows answer a question. The supersession rule itself is in `dqm.bands`, shared
with limits: `newest_first` then `in_force_one` to follow a timeline without a
query per point.

### Tables without a dedicated method

`dqm.alarms` and `dqm.alarm_causes` have no typed entry point yet; reach them
through `read_table`, which takes any table in `dqm.schema`:

```python
r.read_table("alarms", limit=50)
r.read_table("alarm_causes")
```

## dqm.hist

Reading ROOT histograms without ROOT. uproot parses the file format directly,
so this is a pip install, not a Muse environment.

```python
from dqm.hist import open_file, statistics, fit_histogram, compare_files

with open_file(path) as f:
    for entry in f.histograms(ndim=1):
        h = f.read(entry.path)              # a hist.Hist
```

`hist.Hist` is the internal representation throughout: it keeps bin edges,
axis metadata and per-bin variances together, so nothing downstream passes
parallel arrays around or has to guess whether flow bins are included.

### Statistics match ROOT exactly

`statistics()` reads ROOT's fill-time accumulators (`fTsumw`, `fTsumwx`,
`fTsumwx2`) rather than recomputing from bin centres. That is not pedantry:
on a real CRV histogram the two differ by 0.017, and since these numbers get
written to the database as metrics, the easy implementation would silently
shift every value away from the existing rows. Verified against ROOT 6.40 to
full double precision.

It takes the uproot object, not the Hist — converting drops the accumulators:

```python
st = statistics(f.read_raw(path), f.read(path))
st.mean, st.mean_error, st.std_dev        # exactly ROOT's GetMean() etc.
st.from_accumulators                      # False if it had to fall back
```

### Fits, from either source

A fit can already be attached to a histogram by whatever wrote the file, or it
can be computed here. Both produce the same `FitResult` with `source` saying
which, so everything downstream is written once:

```python
fit = stored_fit(raw)          # None if the histogram carries no fit
fit = fit_histogram(h)         # computed with lmfit
fit = get_fit(raw)             # stored if present, otherwise fitted
fit.value("center"), fit.error("center"), fit.redchi
```

Parameter names are canonical, not ROOT's: a Gaussian always has `center`,
`sigma` and `height` whichever way it was obtained. ROOT calls those Mean,
Sigma and Constant, and stores the values in `fFormula.fClingParameters` while
leaving the obvious-looking `fParams` empty.

**`stored_fit` returns `None` for "no fit attached" and raises for "a fit is
there but unreadable."** The code this replaced collapsed both into
`except: value = 0.0`, and since zero is also a legitimate measurement, a fit
that stopped being readable would have been indistinguishable from data.

Fits use lmfit rather than Minuit. On a real histogram it agrees with ROOT to
0.001 in centre and 0.000 in sigma with an identical reduced chi-square, so
the choice is about readability.

### Comparison

`compare_histograms` and `compare_files` port the ROOT implementation,
keeping both measures and the status vocabulary so existing judgements stay
comparable. The Kolmogorov test is reproduced in numpy and scipy —
`scipy.special.kolmogorov` *is* the series `TMath::KolmogorovProb` evaluates —
and agrees with ROOT to 1.5e-10 on real histograms.

Three bugs in the original are fixed rather than carried over, each marked
`FIXED` at the point it mattered. The serious one: histograms with **different
binning were reported as `perfect`**, the most misleading verdict available,
because the early return left the status at its initial value. They are now
`cantCompare`. The second: comparing against an empty histogram raised
`NameError`, since `math` was used but never imported.

## dqm.plot

DQM needs the same figure twice — interactive in the browser, and as a static
image for a note or an elog post. Writing each one twice is how the two
quietly stop agreeing, so a figure is built once as a `PlotSpec` that knows
nothing about either rendering library:

```python
from dqm.plot import PlotSpec, to_plotly, save_image

spec = PlotSpec(title="crvPEsMPV sector 0", xlabel="PEs")
spec.add_hist(h0, label="reference", style="step")
spec.add_hist(h1, label="candidate", style="errorbar")
spec.add_fit(fit)
spec.add_band(low, high, label="limits")

fig = to_plotly(spec)                  # for the Dash app
save_image(spec, "report.pdf")         # for the note
```

Each renderer is a thin translation, so content lives in exactly one place.
`save_image` takes the format from the extension — PDF and SVG are vector and
are what a document wants; `to_png_bytes` and `to_data_uri` serve a web
response without a temporary file.

The renderers are imported lazily, so a batch job writing PNGs does not need
plotly installed, and the app does not need matplotlib unless it exports.

A fit whose formula cannot be reconstructed still contributes its parameters
to the annotation box — only the curve is omitted, and the histograms still
draw.

## dqm.evaluate

The driver and the evaluators: one driver runs one evaluator over the points
that have appeared since it last looked, and commits whatever it finds. A cron
entry per evaluator, each with its own working directory, config file and log.

Startup and keepup are not modes. A driver with no state file starts at the
beginning and walks forward `max_points` at a time; once caught up, each
invocation finds the handful of points that arrived since. The flow from one to
the other needs no decision and no switch.

### Install

```bash
EVAL=/path/to/dqm-eval/<ref>
uv venv $EVAL/venv
uv pip install --python $EVAL/venv/bin/python \
  "mu2e-dqm[evaluate] @ git+https://github.com/Mu2e/DQM@<ref>#subdirectory=python"
```

About 2 seconds and 115 MB — roughly a fifth of the `web` extra, because
`evaluate` adds only PyYAML on top of the reader. Confirmed absent: plotly,
dash, uproot.

For the `tranad` evaluator as well, use that extra instead:

```bash
uv pip install --python $EVAL/venv/bin/python \
  "mu2e-dqm[tranad] @ git+https://github.com/Mu2e/DQM@<ref>#subdirectory=python"
```

`tranad` arrived after v2.1.8, so `<ref>` has to be a release containing it.
That extra pulls `mu2e-tranad` and, through it, torch — substantially larger than
the other extras, so check the size before putting it on a shared area. Without
it the other evaluators are unaffected: `tranad` is simply absent from the
registry and a tranad config is refused with `unknown algo 'tranad'`.

Verify before wiring anything up. `--check` validates the YAML, builds the
evaluator — loading the model, for tranad — and exits without touching the
database:

```bash
$EVAL/venv/bin/dqm-driver /path/to/config.yaml --check
# OK: limits/valnightly-reco-0 sid=5 [report] ready (lookback=0, workdir=...)
```

### dqmTool is needed only to commit

The driver writes alarms by shelling out to `dqmTool`, so **commit mode needs
the Muse environment**; the venv alone is not enough. Report mode needs
nothing beyond the venv, since reads go over Query Engine.

A wrapper is the tidy way, cron having no login shell:

```bash
#!/bin/bash
set -e
source /cvmfs/mu2e.opensciencegrid.org/setupmu2e-art.sh
muse setup DataJob
exec env -u PYTHONPATH $EVAL/venv/bin/dqm-driver "$1"
```

`env -u PYTHONPATH` is not optional: `muse setup` exports a `PYTHONPATH` that
points the venv at spack's numpy, and every `dqm` import then fails with
numpy's misleading "do not import from its source directory" message. It is an
ABI mismatch, not a directory problem.

If `dqmTool` is missing the driver fails safely — it logs
`dqmTool is not on PATH -- cannot commit`, leaves the watermark alone so the
unreported finding is re-examined next run, and exits non-zero.

Commit mode also needs a Kerberos ticket, because `dqmTool` writes over a
direct database connection rather than through Query Engine.

### Going live

Both the configs shipped under `drivers/` are `commit: false`. To enable
writing: **copy `driver-state.json` aside first** — the watermark advances in
report mode too, so without a backup the period a report run has already
consumed cannot be re-examined. Then set `commit: true` and run once by hand
before letting cron have it.

`drivers/INSTALL.md`, beside this file, has the cron lines, the upgrade
recipe and the per-driver working-directory rules, with two worked example
configs next to it. Those examples are not a deployment: copy one out before
running it, or a driver writes its state into the checkout.

## dqm.web

The application: one Dash app with a tab per activity -- timelines from the
database, histogram overlays from ROOT files, alarm episodes, and the reports
agents have filed in agentlog. Dash is
built on Flask, so `dqm.web.app.server` is a real Flask application; that is
what lets the static-image export routes live in the same process as the
interactive UI.

### Overlaying the golden file

On the Histograms tab, File B offers `golden` as its first entry — and the
path box accepts the word typed, for when a path was given rather than a
dataset chosen. Either way it overlays whichever reference `dqm.golden`
declares for **file A**, rather than a file picked by hand. It works for one
histogram and for the whole grid.

File A is what the lookup is about, since it supplies both the histogram list
and the run; `dqm.golden.golden_for_file` does the chain:

| | how |
|---|---|
| source and run | `dqm.files`, the back pointer a committed file leaves — gives the sid *and* the interval, so no name convention is involved |
| source, failing that | the file name's `<process>-<version>-<aggregation>`, accepted only if exactly one source matches: the stream is not in the name, so a family differing only by stream is refused rather than guessed |
| run, failing that | the sequencer, `<run>_<subrun>` |
| nothing covers it | the declaration left open ended — the reference in use now — reported as such |
| none of the above | "no golden file", with which step stopped |

The reference is drawn as a reference: a heavier gold outline with the data as
points over it, following ROOT's HIST-then-E1-P habit, and the comparison
verdict then grades the data against it. A line under the plot always names
the file, the source, the run and the declaration it came from. That matters
more than the overlay: a reference is not rigorously maintained, and the wrong
one drawn silently is worse than none.

### The Reports tab

A browser for agentlog (Mu2e/aitools, `mcp/agentlog`), the append-only log
agents file their investigations in. The newest reports are listed down the
left and the selected one is shown in full on the right: its body, what it is
about, and the trail of corrections and comments around it. The tab opens
filtered to reports tagged `dqm`, with the newest of them already open. Above
the list are a full-text search (websearch syntax: words, `"a phrase"`,
`-excluded`, `or`), a tags box (comma-separated, any of them matches; empty
for every report) and the severities to show.

A corrected report is not hidden -- agentlog never hides one -- but it is
marked `corrected` in the list and opens with a link to what corrected it.

It reads the agentlog Postgres tables directly (`dqm.web.agentlog`), with the
same queries as the MCP's `list_reports` and `get_report`, rather than going
through the MCP: that is an agent interface, with a bearer token and JSON
shaped for a model. The session is opened `default_transaction_read_only`, so
the database refuses a write whatever the role may do -- which matters, because
the obvious role to reuse is the MCP's, and that one holds INSERT. Better still
is a role granted SELECT alone on the agentlog schema.

Configuration is the environment of the service:

| Variable | Default | |
|---|---|---|
| `DQM_WEB_AGENTLOG_DB_HOST` | — | Postgres host. Required |
| `DQM_WEB_AGENTLOG_DB_PORT` | — | Postgres port. Required |
| `DQM_WEB_AGENTLOG_DB_NAME` | — | database. Required |
| `DQM_WEB_AGENTLOG_DB_SCHEMA` | `agentlog` | |
| `PGGSSENCMODE` | `require` | as for agentlog-mcp: the database offers GSSAPI encryption, so a plain-text fallback is never wanted |
| `KRB5CCNAME` | _(system default)_ | the Kerberos ticket the connection logs in with |

With the three required ones unset the tab says so and every other tab works
as before. Authentication is Kerberos: the account running the service needs a
ticket the database accepts, kept renewed. A `systemd --user` unit does not
inherit `KRB5CCNAME` from a login shell, so when a renewal job keeps a
non-default cache, pin it in the unit -- otherwise the service reads the
default cache, which expires, and the tab starts failing a day after a restart
with a GSSAPI error. The tab adds that advice to any error that looks like
Kerberos.

Mind who can see it. The rest of the app shows detector data; this tab shows
whatever agents wrote, to anyone who can reach the page -- every report, since
the tag filter is a default and not a restriction. agentlog's own README asks
for an authentication story before a browser-facing display; behind a proxy
with SSO, that story is the proxy's. Do not serve this app without one.

### Install and run

```bash
uv venv /path/to/dqm-web
uv pip install --python /path/to/dqm-web/bin/python \
  "mu2e-dqm[web] @ git+https://github.com/Mu2e/DQM@<tag>#subdirectory=python"

/path/to/dqm-web/bin/dqm-web --check          # build the app, bind nothing
/path/to/dqm-web/bin/dqm-web --port 8100      # development server
```

Then open `http://<host>:8100/`. `--check` is worth running first: it
constructs the app and exits, so a missing dependency or an unreachable
database surfaces without waiting for a browser.

For anything beyond trying it out, use a real WSGI server -- `dqm-web` runs
Dash's development server, which is single-threaded and says so on startup:

```bash
/path/to/dqm-web/bin/gunicorn --bind 127.0.0.1:8100 --workers 4 \
    --timeout 120 'dqm.web.app:server'
```

`--timeout 120` because a cold "all histograms" render over a large file can
take longer than gunicorn's 30-second default and would otherwise be killed
mid-request.

### Options

| Flag | Default | Notes |
|---|---|---|
| `--host` | `127.0.0.1` | `0.0.0.0` accepts connections from other machines |
| `--port` | `8100` | |
| `--prefix` | none | serve under a path, e.g. `/dqm/` |
| `--routes-prefix` | = `--prefix` | set separately when the proxy strips the prefix |
| `--check` | | construct and exit |
| `--debug` | | Dash debug mode with hot reload |

Two environment variables, both read by the application rather than the CLI,
so they apply equally under gunicorn: `DQM_WEB_ALLOW` restricts which
addresses are served (below), and `DQM_WEB_LOG_LEVEL` sets the level of the
`dqm` logger when nothing else has configured logging -- which is the case
under a WSGI server, where `INFO` is the default.

### Behind a reverse proxy

Running the app on a machine where the environment is easy and proxying to it
is the expected arrangement -- see the note on environments above. Two
prefixes exist because they are not the same thing: `routes_` is the path this
process serves on, `requests_` is the path the browser asks for. They differ
whenever the proxy strips the prefix before forwarding, which is the usual
case and the usual cause of a blank page with 404s on every asset.

Bind `127.0.0.1` when proxying. A port bound to `0.0.0.0` is reachable
directly across the org network, which goes around whatever authentication the
front-end web server enforces -- and the histogram tab will open any file path
the service account can read.

`/healthz` returns the running version, for the proxy and for systemd.

### Restricting who may connect: `DQM_WEB_ALLOW`

When the proxy runs on another host the app has to bind `0.0.0.0`, and the
advice above stops being available. `DQM_WEB_ALLOW` is the substitute: a
comma-separated list of addresses or CIDR networks, IPv4 or IPv6, and anything
outside it gets 403 before a callback is reached.

```ini
Environment=DQM_WEB_ALLOW=131.225.111.176,131.225.111.177,2620:6a:0:400:f0:0:111:176
```

- **Unset means no filtering**, and the app logs one line saying so at
  startup: `no DQM_WEB_ALLOW set -- every address that can reach the port is
  served`. That is information, not a warning. A control that switched itself
  on during an upgrade and cut off access would be worse than one that has to
  be asked for, so the default is open and the policy in force is always in
  the log. With the list set the same line reads `DQM_WEB_ALLOW active --
  serving ...` and names every network, so which it is never has to be
  guessed.
- **Bound to loopback, you do not need it.** Loopback is always allowed -- a
  typo in the list cannot lock the host out of its own service -- so with
  `--bind 127.0.0.1` the list adds nothing.
- **It is not authentication.** Anyone who can send packets from an allowed
  address is allowed, and everything on the app's own host is allowed via
  loopback. What it buys is that traffic has to arrive through the proxy,
  which is where SSO happens; without it the proxy's SSO is the polite way in
  rather than the only way in.
- `X-Forwarded-For` is deliberately ignored -- a client can put anything in a
  header -- so the address compared is the peer of the TCP connection, i.e.
  the proxy's, which is what you are allowing.
- A malformed entry is logged and skipped rather than refused, so one typo in
  a list of five does not stop the service; if *every* entry is unusable the
  log says so at ERROR and only loopback is served.

Set it where the service reads its environment, not in your shell:
`dqm-web --check` builds the app in whatever shell you are sitting in and
exits, so the line it prints says nothing about what the running service does.
Put it in the unit's `Environment=` or `EnvironmentFile=`, reload, restart,
and confirm from the service's own log:

```bash
systemctl --user daemon-reload && systemctl --user restart dqm-web
journalctl --user -u dqm-web | grep DQM_WEB_ALLOW
```

### Running it as a service

The same pattern the dqm MCP uses -- `systemd --user` with lingering enabled,
so it survives logout:

```ini
[Unit]
Description=Mu2e DQM web application
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Environment=MPLCONFIGDIR=/var/tmp/dqm-web-mpl
Environment=METACAT_SERVER_URL=https://metacat.fnal.gov:9443/mu2e_meta_prod/app
# Only needed when binding something other than loopback -- see above.
# Environment=DQM_WEB_ALLOW=131.225.111.176,131.225.111.177
# The Reports tab -- see "The Reports tab" above. Without these it says so.
# Environment=DQM_WEB_AGENTLOG_DB_HOST=...
# Environment=DQM_WEB_AGENTLOG_DB_PORT=...
# Environment=DQM_WEB_AGENTLOG_DB_NAME=...
# Environment=KRB5CCNAME=FILE:/tmp/krb5cc_<uid>_auto
ExecStart=/path/to/dqm-web/bin/gunicorn --bind 127.0.0.1:8100 --workers 4 \
    --timeout 120 dqm.web.app:server
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

```bash
loginctl enable-linger                 # once per account
systemctl --user daemon-reload
systemctl --user enable --now dqm-web
```

Both `Environment=` lines matter. **`MPLCONFIGDIR`** must point somewhere
writable: matplotlib caches its font list there, and a service account with an
unwritable or over-quota home rebuilds that cache on *every* static export --
slow, but never an outright failure, so it is easy to miss.
**`METACAT_SERVER_URL`** is what the dataset browser needs; without it (or
without a valid token) the dataset dropdown is disabled and typed file paths
still work.

Do not stop the service with `pkill -f dqm-web`. `pkill` matches full command
lines, including the command line doing the matching, so it kills its own
shell. systemd tracks the real process id and has no such problem.

### Static image export

Every figure on screen can be fetched as a report-quality image from the same
process, because both come from the same PlotSpec:

```
/report/timeline.png?series=5:15&mode=time&window=365
/report/timeline.pdf?series=5:15,115:98&mode=run&window=50
/report/timeline.svg?series=5:15
```

`series` is a comma-separated list of `source:metric` pairs, mirroring the
rows in the application; omit `window` for the entire history. PDF and SVG are
vector, which is what a note or a paper wants. The links under the timeline
plot produce exactly these URLs, so a figure can be dropped into an elog entry
as a link rather than a screenshot.

## Notes

- `sigma = 0.0` means not applicable or not computed, not literally zero error.
- `dqm.numbers` and `dqm.limits` are populated independently with no foreign
  key between them. An interval can carry limits and no measurements, so an
  empty `numbers` result does not mean the interval is unused.
- `version` is a string, not a number — real values include both `"0"` and
  `"005-001"`.
- Timestamps come back tz-aware in UTC. QE renders them with a local offset
  that shifts across DST, so they are parsed with `utc=True` to keep the column
  comparable. Resolution is `ns` under pandas 2 and `us` under pandas 3; both
  work, so code should not assume either.
- The QE cache endpoint (`:8444`) is rejected at construction — a monitoring
  database wants nocache (`:9443`).
- Only `dqm` is packaged. The standalone scripts beside it in `DQM/python`
  (`compare.py`, `timeline.py`, `dqmTimelineData.py`, …) remain checkout-only
  and are pending migration into these subpackages. `dqmFileData.py` is
  superseded by `dqm.hist`.
- matplotlib caches its font list under `MPLCONFIGDIR`, defaulting to the
  user's home. A service account with an unwritable or over-quota home gets a
  warning and a full font rescan on *every* render — slow, but never an
  outright failure, so it is easy to miss. `dqm.plot.static` redirects it when
  home is not writable; a systemd unit should set it explicitly.
- `TEfficiency` is listed among the histogram classes but uproot cannot
  convert it to a `Hist` — it is a pair of histograms plus a confidence model.
  `read()` raises rather than returning something subtly wrong; use
  `read_raw()`.

## Requirements

Python 3.9+, `pandas`, `requests`. Tested against pandas 2.3 (Python 3.9) and
pandas 3.0 (Python 3.11).

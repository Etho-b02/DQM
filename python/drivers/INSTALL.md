# Installing the evaluator

Instructions for installing `dqm-driver` (the evaluator driver) into a venv on
a production machine. Verified against a clean install from the working tree;
substitute the release tag you are deploying for `<ref>` below.

## Install

```bash
EVAL=/exp/mu2e/app/users/mu2eai/dqm-eval/<ref>
uv venv $EVAL/venv
uv pip install --python $EVAL/venv/bin/python \
  "mu2e-dqm[evaluate] @ git+https://github.com/Mu2e/DQM@<ref>#subdirectory=python"
```

That installs the driver and the `limits` and `trends` evaluators. For the
`tranad` evaluator as well, ask for that extra instead:

```bash
uv pip install --python $EVAL/venv/bin/python \
  "mu2e-dqm[tranad] @ git+https://github.com/Mu2e/DQM@<ref>#subdirectory=python"
```

`tranad` arrived after `v2.1.8`, so `<ref>` must be a release containing it. It
pulls `mu2e-tranad` and, through that, torch -- much larger than the other
extras, so check the size before committing it to a shared area. Without the
extra nothing else is affected: `tranad` is absent from the registry and a
tranad config is refused with `unknown algo 'tranad'`, while `limits` and
`trends` run normally.

**2 seconds, ~115 MB** — roughly a fifth of the web app's 500 MB. The `evaluate` extra
pulls only `pandas`, `requests` and `PyYAML`; `plotly` and `dash` are absent
(confirmed on a clean install).

No `cd` and no `activate` are needed: `--python $EVAL/venv/bin/python` is what
targets the venv, and the `git+https` source is location-independent.

Use the symlink pattern, as for the web app:

```bash
ln -sfn $EVAL /exp/mu2e/app/users/mu2eai/dqm-eval/current
```

## Verify

```bash
$EVAL/venv/bin/python -c "from dqm.schema import ALARM_LEVELS; print(ALARM_LEVELS)"
# {0: 'message', 1: 'warn', 2: 'alarm', 3: 'severe'}
```

That is the symbol the v2.0.0 MCP tripped over; if it prints, this is a release
new enough to carry the shared alarm-level vocabulary.

Then check each config. This validates the YAML, builds the evaluator and
resolves the working directory, without touching the database:

```bash
$EVAL/venv/bin/dqm-driver /path/to/my-drivers/valnightly-reco-limits.yaml --check
$EVAL/venv/bin/dqm-driver /path/to/my-drivers/valnightly-reco-trends.yaml --check
```

The `*.yaml` files beside this document are worked examples, not a
deployment: two for the always-available evaluators, and `crv-tranad.yaml`
for the model-based one, which needs the `tranad` extra. Copy one to the driver's own working directory and set `workdir`
(or let it default to that directory) before running it in earnest -- left
where they are, a driver would write its state file and log into a git
checkout.

Both pass against this install:

```
OK: limits/valnightly-reco-0 sid=5 [report] ready (lookback=0,  workdir=.../valnightly-reco-limits)
OK: trends/valnightly-reco-0 sid=5 [report] ready (lookback=20, workdir=.../valnightly-reco-trends)
```

For a tranad config, `--check` also loads the model, so it is the cheap way to
find a missing or unreadable bundle before cron does. Note that a `lookback:`
in a tranad config is ignored -- the window belongs to the trained model -- and
the driver says so rather than silently obeying a value that would starve the
evaluator of history.

## dqmTool is required for commit mode

This is the part specific to the evaluator: the driver writes alarms by
shelling out to `dqmTool`, so the **Muse/Offline environment must be set up**
in whatever runs the cron. The venv alone is not enough.

A wrapper is the tidy way, since cron gets no login shell:

```bash
#!/bin/bash
# run-driver.sh <config.yaml>
set -e
source /cvmfs/mu2e.opensciencegrid.org/setupmu2e-art.sh   # or your mu2einit
muse setup ops
exec env -u PYTHONPATH \
  /exp/mu2e/app/users/mu2eai/dqm-eval/current/venv/bin/dqm-driver "$1"
```

One caveat worth knowing: **`muse setup` exports `PYTHONPATH`**, which points
the venv at spack's numpy and breaks every `dqm` import. If you see
`ImportError: Unable to import required dependency numpy`, that is the cause.
Either `unset PYTHONPATH` after the muse setup, or use the `env -u PYTHONPATH`
form above.

If `dqmTool` is missing, the driver fails safely — verified:

```
ERROR  dqmTool is not on PATH -- cannot commit
--- done: 1 examined, 1 finding(s), 0 committed, 1 failed | nid now 0
exit: 1
```

The watermark stays at 0, so the unreported finding is re-examined on the next
run. A non-zero exit is what cron should alert on.

## Cron

```
17 7 * * * /path/to/run-driver.sh /path/to/my-drivers/valnightly-reco-limits/config.yaml
22 7 * * * /path/to/run-driver.sh /path/to/my-drivers/valnightly-reco-trends/config.yaml
```

Absolute config paths. `workdir` resolves to absolute at load time, so the
state file and the log land beside the config regardless of cron's working
directory. The five-minute stagger is not required; it keeps the two logs easy
to read against each other and avoids both hitting Query Engine at once.

valNightly points land at 05:01 UTC, so any time after that works.

## Two things to know

**Kerberos.** Reads go over Query Engine with no ticket, but `dqmTool`'s writes
use a direct Postgres connection that needs one. A cron job in commit mode
therefore needs a valid ticket — a keytab, or a cron that renews. In report
mode nothing is needed.

**Each driver needs its own working directory.** The state file is keyed to
`(algo, config, sid)` and the driver refuses to run against one belonging to a
different evaluator, so a shared directory fails loudly rather than silently
corrupting progress.

## Going live

Both example configs are `commit: false`. To enable writing, on your copy:

1. **Back up the state file first** — `cp driver-state.json driver-state.json.bak`.
   The watermark advances in either mode, so without a backup you cannot
   re-examine the period a report-mode run already consumed.
2. Change `commit: false` to `commit: true` in the config.
3. Run once by hand and read the log before letting cron have it.

## Upgrading

Same as the web app: install the new tag beside the old, repoint `current`,
done — no unit file to edit, since cron goes through the wrapper.

```bash
NEW=<new-ref>
BASE=/exp/mu2e/app/users/mu2eai/dqm-eval
uv venv $BASE/$NEW/venv
uv pip install --python $BASE/$NEW/venv/bin/python \
  "mu2e-dqm[evaluate] @ git+https://github.com/Mu2e/DQM@$NEW#subdirectory=python"
$BASE/$NEW/venv/bin/dqm-driver /path/to/config.yaml --check    # before switching
ln -sfn $BASE/$NEW $BASE/current
```

The configs and `driver-state.json` live outside the venv and survive
untouched. Run `--check` on each config afterwards: a config key that changed
meaning would otherwise surface on the next cron tick rather than now.

Rollback is `ln -sfn $BASE/<old> $BASE/current` — the old venv is untouched, so
it takes seconds. Delete old version directories once confident; ~115 MB each.

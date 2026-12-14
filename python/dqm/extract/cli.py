"""The `dqm-extract` script -- what cron runs.

    dqm-extract /path/to/cosmicp1.yaml
    dqm-extract /path/to/cosmicp1.yaml --file /pnfs/.../dqm.mu2e....root
    dqm-extract /path/to/cosmicp1.yaml --dry-run

Exit status is what a cron job needs in order to decide whether to shout: 0 if
the invocation did its work, 1 if anything failed. Everything else goes to the
log named in the config.

A file that failed is left out of dqm.files, so the next invocation picks it
up again; there is nothing to reset by hand after a failure.
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Optional, Sequence

from dqm.errors import DqmError
from dqm.extract.config import load_config
from dqm.extract.runner import Runner, setup_logging


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Extract DQM metrics from whatever is new in a dataset.")
    ap.add_argument("config", help="the extractor's YAML config file")
    ap.add_argument("--commit", action="store_true",
                    help="write to the database, overriding the config")
    ap.add_argument("--no-commit", action="store_true",
                    help="write only the csv files, overriding the config")
    ap.add_argument("--max-files", type=int, default=None,
                    help="override max_files for this invocation")
    ap.add_argument("--file", default=None, metavar="FILE",
                    help="extract one file -- a /pnfs path or a catalogued "
                         "name -- instead of whatever is new in the dataset. "
                         "In report mode this needs no database at all, so "
                         "it is the way to try a new table against a file")
    ap.add_argument("--dry-run", action="store_true",
                    help="run the commit through dqmTool's own dry run, "
                         "printing the statements instead of executing them. "
                         "Implies --commit, since there is nothing to show "
                         "otherwise")
    ap.add_argument("--check", action="store_true",
                    help="load the config and the extractor, then exit")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except DqmError as exc:
        print(f"ERROR - {exc}", file=sys.stderr)
        return 1

    if args.commit and args.no_commit:
        print("ERROR - --commit and --no-commit are contradictory",
              file=sys.stderr)
        return 1
    if args.dry_run and args.no_commit:
        print("ERROR - --dry-run and --no-commit are contradictory: a dry "
              "run is of the commit", file=sys.stderr)
        return 1
    if args.dry_run:
        # Nothing to show unless the commit is reached, and dqmTool is what
        # suppresses the writing.
        cfg.commit = True
    if args.commit:
        cfg.commit = True
    if args.no_commit:
        cfg.commit = False
    if args.max_files is not None:
        if args.max_files <= 0:
            print("ERROR - --max-files must be positive", file=sys.stderr)
            return 1
        cfg.max_files = args.max_files

    setup_logging(cfg)
    log = logging.getLogger("dqm.extract")

    try:
        runner = Runner(cfg, dryrun=args.dry_run)
    except DqmError as exc:
        log.error("%s", exc)
        return 1

    if args.check:
        # Report what was resolved, not what was typed: the table is built at
        # construction, so a bad statistic name has already failed by here.
        log.info("OK: %s ready (%d metric(s) in the table, workdir=%s)",
                 cfg, len(getattr(runner.extractor, "table", ())), cfg.workdir)
        return 0

    try:
        result = runner.run_one(args.file) if args.file else runner.run()
    except DqmError as exc:
        log.error("%s", exc)
        return 1
    except Exception as exc:
        log.exception("unexpected failure: %s", exc)
        return 1

    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

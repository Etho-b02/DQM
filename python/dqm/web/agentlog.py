"""Read-only access to the agentlog database, for the Reports tab.

agentlog is where agents file what they found when they chased an alarm or
checked a night's validation -- see Mu2e/aitools, mcp/agentlog. Its own MCP
server is the writer and the reader agents use; this is a second reader, for
people, that goes to the same Postgres tables directly.

Directly rather than through the MCP because the MCP is an agent interface:
it wants a mikey bearer token, speaks streamable HTTP, and returns JSON shaped
for a model to read. A page that lists reports and shows one needs two
queries, and the schema was designed for exactly this -- `report_index` is
there "so a display does not re-derive the joins". The queries here follow the
MCP's list_reports and get_report, so the two readers agree on what a report
is.

Nothing here writes. The connection runs as whatever role the Kerberos ticket
maps to, which may well hold INSERT -- agentlog grants its own MCP's role
INSERT and SELECT -- so the session is opened with
default_transaction_read_only. A stray INSERT is then refused by the database
rather than becoming a permanent entry in an append-only log, whatever the
role is allowed. A role holding SELECT alone is still the better deployment.

CONFIGURATION, all from the environment, because gunicorn imports the app and
never sees a command line:

    DQM_WEB_AGENTLOG_DB_HOST    Postgres host            (required)
    DQM_WEB_AGENTLOG_DB_PORT    Postgres port            (required)
    DQM_WEB_AGENTLOG_DB_NAME    database                 (required)
    DQM_WEB_AGENTLOG_DB_SCHEMA  schema, default agentlog
    PGGSSENCMODE                libpq's own, default require
    KRB5CCNAME                  Kerberos's own -- the ticket the service uses

No endpoint is baked in, for the same reason the MCP has none: it is a fact
about a deployment, not about the code. With any of the three unset the tab
says which, and the rest of the application is unaffected.

psycopg is imported on first use rather than at the top, so an install
without it still builds every other tab; the Reports tab then explains what
to install instead of the whole app failing to start.
"""

from __future__ import annotations

import contextlib
import logging
import os
import threading
from datetime import timezone
from typing import Any, Dict, Iterable, List, Optional

from dqm.errors import DqmConfigError, DqmDependencyError

LOGGER = logging.getLogger("dqm.web.agentlog")

__all__ = ["SEVERITIES", "configured", "describe", "list_reports",
           "get_report", "kerberos_hint"]

# agentlog's own vocabulary (canon.py there), least to most severe. Repeated
# rather than imported because agentlog-mcp is a server, not a library this
# package depends on; a value outside this list still displays, it just sorts
# and colours as unknown.
SEVERITIES = ("info", "warning", "error", "critical")

DEFAULT_SCHEMA = "agentlog"
DEFAULT_LIMIT = 200
MAX_LIMIT = 1000

# A body is rendered in the page, and the browser has to hold and lay out all
# of it. agentlog itself caps nothing, so a report with a multi-megabyte log
# pasted into it is possible; past this the panel says how large the body is
# instead of shipping it.
MAX_BODY_BYTES = 1_000_000

CONNECT_TIMEOUT_SECONDS = 10

# Per statement, server side. A listing over a few thousand reports is
# milliseconds; anything taking this long is a problem to report rather than
# wait on, and a page should not hang a gunicorn worker for gunicorn's whole
# timeout.
STATEMENT_TIMEOUT_MS = 20_000

_ENV = {
    "host": "DQM_WEB_AGENTLOG_DB_HOST",
    "port": "DQM_WEB_AGENTLOG_DB_PORT",
    "dbname": "DQM_WEB_AGENTLOG_DB_NAME",
}
_ENV_SCHEMA = "DQM_WEB_AGENTLOG_DB_SCHEMA"


def _settings() -> Dict[str, str]:
    return {key: (os.environ.get(var) or "").strip() for key, var in _ENV.items()}


def _schema() -> str:
    schema = (os.environ.get(_ENV_SCHEMA) or DEFAULT_SCHEMA).strip()
    # Interpolated into SQL as an identifier (through psycopg.sql, so it is
    # quoted), but a name that is not a plain identifier is still far more
    # likely a typo than a schema anyone created.
    if not schema.replace("_", "").isalnum():
        raise DqmConfigError(f"{_ENV_SCHEMA}={schema!r} is not a schema name")
    return schema


def configured() -> List[str]:
    """The environment variables that still need setting; empty when ready."""
    return [_ENV[k] for k, v in _settings().items() if not v]


def describe() -> str:
    """Where reports are read from, for a status line -- never a password,
    since there is none: authentication is the Kerberos ticket."""
    s = _settings()
    return f"{s['dbname']} on {s['host']}:{s['port']} (schema {_schema()})"


def kerberos_hint(exc: BaseException) -> str:
    """A sentence to add when a connection failure is really a ticket problem.

    The raw libpq error for an expired or missing ticket is several lines of
    connection-attempt detail and never mentions KRB5CCNAME -- which is
    usually the actual problem: a `systemd --user` service does not inherit
    it, so it reads the default cache while the renewal job keeps another one
    fresh. Empty when the error does not look like Kerberos.
    """
    text = str(exc).lower()
    if not any(w in text for w in ("gss", "kerberos", "ticket", "credential")):
        return ""
    cc = os.environ.get("KRB5CCNAME") or "(unset -- the default cache)"
    return (f"This looks like a Kerberos problem rather than a database one. "
            f"The service reads its ticket from KRB5CCNAME={cc}; check that "
            f"cache with klist, and pin KRB5CCNAME in the unit if a renewal "
            f"job keeps a different one.")


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------

_pool_lock = threading.Lock()
_pool = None


def _import_psycopg():
    try:
        import psycopg
        from psycopg import sql
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
    except ImportError as exc:
        raise DqmDependencyError(
            "the Reports tab needs psycopg and psycopg_pool. Install the web "
            "extra again: pip install 'mu2e-dqm[web]'"
        ) from exc
    return psycopg, sql, dict_row, ConnectionPool


def _get_pool():
    """One small pool per process, built on first use.

    Pooled because every new connection is a Kerberos handshake. Built lazily
    so importing this module touches nothing, and so that under gunicorn each
    worker builds its own after the fork -- a connection opened before a fork
    and shared by two processes corrupts both. `check` replaces a connection
    that died while idle, which is the normal state of affairs for a page
    nobody has looked at overnight.
    """
    global _pool
    missing = configured()
    if missing:
        raise DqmConfigError(
            "agentlog is not configured for this server: set "
            + ", ".join(missing)
            + " in the service's environment (see the dqm.web section of the "
              "README)."
        )
    with _pool_lock:
        if _pool is None:
            psycopg, _, _, ConnectionPool = _import_psycopg()
            s = _settings()
            conninfo = psycopg.conninfo.make_conninfo(
                host=s["host"],
                port=s["port"],
                dbname=s["dbname"],
                application_name="dqm-web",
                connect_timeout=CONNECT_TIMEOUT_SECONDS,
                # Same choice, and the same reasoning, as agentlog-mcp: the
                # database offers GSSAPI encryption, so a plain-text fallback
                # is never wanted, and psycopg's binary builds do not all
                # default to "prefer".
                gssencmode=os.environ.get("PGGSSENCMODE") or "require",
                options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS} "
                        f"-c default_transaction_read_only=on",
            )
            _pool = ConnectionPool(
                conninfo,
                min_size=1,
                max_size=2,
                check=ConnectionPool.check_connection,
                timeout=CONNECT_TIMEOUT_SECONDS,
                open=True,
            )
            LOGGER.info("agentlog: reading reports from %s", describe())
        return _pool


@contextlib.contextmanager
def _cursor():
    _, _, dict_row, _ = _import_psycopg()
    with _get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            yield cur


def _q(text: str):
    """A statement with {s} standing for the schema, quoted as an identifier."""
    _, sql, _, _ = _import_psycopg()
    return sql.SQL(text).format(s=sql.Identifier(_schema()))


def _utc(row: Dict[str, Any]) -> Dict[str, Any]:
    """Every timestamp in UTC, as the rest of the application shows them.

    psycopg returns timestamptz in the session's time zone, which is whatever
    the server or the account defaults to; normalising here means nothing
    downstream has to know.
    """
    out = dict(row)
    for key, value in out.items():
        if hasattr(value, "astimezone") and getattr(value, "tzinfo", None):
            out[key] = value.astimezone(timezone.utc)
    return out


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

def parse_tags(raw: Optional[str]) -> List[str]:
    """Comma-separated tags, lower-cased the way agentlog stores them.

    agentlog lower-cases tags on the way in, so lower-casing the filter is
    what makes "DQM" find reports tagged "dqm".
    """
    return [t.strip().lower() for t in (raw or "").split(",") if t.strip()]


def list_reports(
    text: str = "",
    severities: Optional[Iterable[str]] = None,
    tags: Optional[Iterable[str]] = None,
    limit: int = DEFAULT_LIMIT,
) -> List[Dict[str, Any]]:
    """Reports matching the filters, newest first, without their bodies.

    text        full-text search over title, summary and body, in
                websearch syntax: words, "a phrase", -excluded, or.
    severities  keep only these; None or empty keeps every severity.
    tags        keep reports carrying ANY of these; None or empty keeps all.

    Each row is a `report_index` row: report_id, create_time, author, agent,
    triggered_by, severity, title, summary, tags, body_size, n_refs,
    subjects, corrected_by, commented_by. A corrected report is listed like
    any other with corrected_by filled in -- agentlog never hides a report,
    and a display that did would be rewriting the history it exists to show.
    """
    limit = max(1, min(int(limit), MAX_LIMIT))
    clauses: List[str] = []
    params: Dict[str, Any] = {"limit": limit}

    if text and text.strip():
        clauses.append("r.search_vec @@ websearch_to_tsquery('english', %(text)s)")
        params["text"] = text.strip()
    sev = [s for s in (severities or []) if s]
    if sev:
        clauses.append("r.severity = ANY(%(sev)s)")
        params["sev"] = list(sev)
    tag_list = [t.strip().lower() for t in (tags or []) if t and t.strip()]
    if tag_list:
        clauses.append("r.tags && %(tags)s::text[]")
        params["tags"] = tag_list

    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    # Two steps, as in agentlog-mcp's list_reports: report_index computes
    # corrected_by and commented_by with a subquery per row, so it is not
    # scanned whole. The ids are picked off the plain table, which has the
    # indexes, and only those rows go through the view.
    query = _q(
        "WITH sel AS ("
        "  SELECT r.report_id FROM {s}.reports r" + where +
        "   ORDER BY r.create_time DESC, r.report_id DESC"
        "   LIMIT %(limit)s"
        ") "
        "SELECT i.* FROM sel JOIN {s}.report_index i USING (report_id)"
        " ORDER BY i.create_time DESC, i.report_id DESC"
    )
    with _cursor() as cur:
        rows = cur.execute(query, params).fetchall()
    return [_utc(r) for r in rows]


def get_report(report_id: int) -> Optional[Dict[str, Any]]:
    """One report in full: its columns, its references, and its trail.

    None when there is no such report. Adds:

      refs            what it is about -- ref_type, ref_key, label, role
      incoming_links  reports pointing AT this one; a 'supersedes' here means
                      a later report claims to correct it
      outgoing_links  reports this one points at

    The body is omitted, with body_omitted set, when it is larger than
    MAX_BODY_BYTES.
    """
    rid = int(report_id)
    with _cursor() as cur:
        row = cur.execute(
            _q(
                "SELECT report_id, create_time, author, agent, triggered_by, "
                "       severity, title, summary, body_format, tags, attrs, "
                "       octet_length(body) AS body_size, "
                "       CASE WHEN octet_length(body) <= %(cap)s THEN body END AS body "
                "  FROM {s}.reports WHERE report_id = %(rid)s"
            ),
            {"rid": rid, "cap": MAX_BODY_BYTES},
        ).fetchone()
        if row is None:
            return None

        refs = cur.execute(
            _q(
                "SELECT ref_type, ref_key, label, role "
                "  FROM {s}.report_refs_full WHERE report_id = %s "
                " ORDER BY role, ref_type, ref_key"
            ),
            (rid,),
        ).fetchall()

        def links(direction: str, other: str):
            return cur.execute(
                _q(
                    "SELECT l.role, l." + other + " AS report_id, r.title, "
                    "       r.author, r.agent, r.severity, r.create_time "
                    "  FROM {s}.report_links l "
                    "  JOIN {s}.reports r ON r.report_id = l." + other +
                    " WHERE l." + direction + " = %s ORDER BY r.create_time"
                ),
                (rid,),
            ).fetchall()

        incoming = links("to_report", "from_report")
        outgoing = links("from_report", "to_report")

    out = _utc(row)
    out["body_omitted"] = out.get("body") is None and (out.get("body_size") or 0) > 0
    out["refs"] = [dict(r) for r in refs]
    out["incoming_links"] = [_utc(r) for r in incoming]
    out["outgoing_links"] = [_utc(r) for r in outgoing]
    return out

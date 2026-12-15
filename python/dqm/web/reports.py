"""Reports tab: browse the agentlog, the reports agents file about what they found.

A list down the left, newest first, and the selected report in full on the
right. The list opens filtered to reports tagged "dqm" -- the ones about this
system -- and with the newest of those already open, so arriving at the tab
shows the latest thing an agent had to say without a click.

agentlog is append-only and never hides a report, including a wrong one. A
correction is a later report that points at the earlier one, so this tab
shows the trail rather than resolving it: a corrected report is marked in the
list and says what corrected it at the top of the panel, with a link through.

The database access is in dqm.web.agentlog, kept apart so that this module is
layout and callbacks only and the tests can replace the queries.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional

from dash import ALL, Input, Output, State, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

from dqm.errors import DqmConfigError, DqmDependencyError
from dqm.web import agentlog
from dqm.web.common import (ID, REFRESH_MS, card, drawn_stamp, error_box,
                            kv_table, row)

LOGGER = logging.getLogger("dqm.web.reports")

PREFIX = "report-"

# What the tab opens on. agentlog lower-cases tags as they are written, and
# the filter is lower-cased too, so "DQM" typed in the box finds these as well.
DEFAULT_TAGS = "dqm"

# Severity as text on white -- the same four hues the Alarms tab uses for
# alarm levels, so "critical" here and level 3 there read as the same thing.
_GREY = "#707B7C"
_AMBER = "#B7950B"
_ORANGE = "#AF601A"
_RED = "#C0392B"

SEVERITY_TEXT_COLORS = {"info": _GREY, "warning": _AMBER,
                        "error": _ORANGE, "critical": _RED}

# Pattern-matching ids: one per list entry, and one per link to another
# report in the trail. Both carry the report id they lead to.
_ITEM = ID(PREFIX, "item")
_JUMP = ID(PREFIX, "jump")

_ITEM_STYLE = {
    "padding": "0.5rem 0.6rem",
    "borderBottom": "1px solid #eee",
    "cursor": "pointer",
    "borderLeft": "4px solid transparent",
}
_ITEM_SELECTED = {"background": "#e8f0fe", "borderLeft": "4px solid #1f77b4"}


def _item_style(selected: bool) -> Dict[str, str]:
    return {**_ITEM_STYLE, **(_ITEM_SELECTED if selected else {})}


def layout() -> Any:
    def labelled(label, control, flex):
        return html.Div([html.Label(label, style={"fontWeight": 600}), control],
                        style={"flex": flex})

    return html.Div(
        [
            card(
                row(
                    [
                        labelled(
                            "Search",
                            # debounce: one query on Enter or leaving the box,
                            # not one per keystroke.
                            dcc.Input(
                                id=ID(PREFIX, "text"), type="text", value="",
                                debounce=True,
                                placeholder='words, "a phrase", -excluded',
                                style={"width": "100%"},
                            ),
                            "1 1 280px",
                        ),
                        labelled(
                            "Tags",
                            dcc.Input(
                                id=ID(PREFIX, "tags"), type="text",
                                value=DEFAULT_TAGS, debounce=True,
                                placeholder="any (comma-separated)",
                                style={"width": "100%"},
                            ),
                            "0 0 200px",
                        ),
                        labelled(
                            "Severity",
                            dcc.Checklist(
                                id=ID(PREFIX, "severity"),
                                options=[{"label": f" {s}", "value": s}
                                         for s in agentlog.SEVERITIES],
                                value=list(agentlog.SEVERITIES),
                                inline=True,
                                labelStyle={"marginRight": "0.6rem"},
                            ),
                            "0 0 auto",
                        ),
                        labelled(
                            "Refresh",
                            dcc.Checklist(
                                id=ID(PREFIX, "auto"),
                                options=[{"label": " auto (10 min)",
                                          "value": "auto"}],
                                value=[],
                                inline=True,
                            ),
                            "0 0 160px",
                        ),
                    ]
                )
            ),
            # Starts disabled; _arm_refresh arms it, as on the Alarms tab.
            dcc.Interval(id=ID(PREFIX, "tick"), interval=REFRESH_MS,
                         disabled=True, n_intervals=0),
            # The report id on show. Written by the list load (the top entry,
            # or whatever was already open if it is still listed) and by a
            # click; read by the panel and the highlight.
            dcc.Store(id=ID(PREFIX, "selected"), data=None),
            html.Div(id=ID(PREFIX, "status-line"), style={"margin": "0.5rem 0"}),
            html.Div(
                [
                    dcc.Loading(
                        html.Div(id=ID(PREFIX, "list")),
                        type="default",
                        overlay_style={"visibility": "visible", "opacity": 0.5},
                        delay_show=300,
                        parent_style={
                            "flex": "0 0 360px",
                            "maxHeight": "calc(100vh - 260px)",
                            "overflowY": "auto",
                            "border": "1px solid #ddd",
                            "borderRadius": "6px",
                            "background": "#fff",
                        },
                    ),
                    dcc.Loading(
                        html.Div(id=ID(PREFIX, "detail")),
                        type="default",
                        overlay_style={"visibility": "visible", "opacity": 0.5},
                        delay_show=300,
                        # minWidth 0, or a wide code block in a body pushes
                        # the panel past the window instead of scrolling.
                        parent_style={"flex": "1 1 auto", "minWidth": 0},
                    ),
                ],
                style={"display": "flex", "gap": "1rem",
                       "alignItems": "flex-start"},
            ),
        ]
    )


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _when(t) -> str:
    return t.strftime("%Y-%m-%d %H:%M") if t is not None else "?"


def _severity(sev: Optional[str]) -> Any:
    return html.Span(sev or "?", style={
        "color": SEVERITY_TEXT_COLORS.get(sev, _GREY), "fontWeight": 600})


def _who(r: Dict[str, Any]) -> str:
    """agent (the procedure) and author (the key it filed with)."""
    bits = [b for b in (r.get("agent"), r.get("author")) if b]
    return " / ".join(bits)


def _list_item(r: Dict[str, Any], selected: bool) -> Any:
    rid = int(r["report_id"])
    marks = []
    if r.get("corrected_by"):
        marks.append(html.Span(
            "corrected", title="a later report corrects this one",
            style={"color": _ORANGE, "fontWeight": 600, "marginLeft": "0.5rem"}))
    n_comments = len(r.get("commented_by") or [])
    if n_comments:
        marks.append(html.Span(
            f"{n_comments} comment{'s' if n_comments > 1 else ''}",
            style={"color": "#555", "marginLeft": "0.5rem"}))
    return html.Div(
        [
            html.Div([
                _severity(r.get("severity")),
                html.Span(f"  #{rid}  {_when(r.get('create_time'))}",
                          style={"color": "#888", "fontFamily": "monospace"}),
            ], style={"fontSize": "0.8rem"}),
            html.Div(r.get("title") or "(untitled)",
                     style={"fontWeight": 600, "margin": "0.15rem 0"}),
            html.Div([html.Span(_who(r))] + marks,
                     style={"fontSize": "0.8rem", "color": "#707B7C"}),
        ],
        id={"type": _ITEM, "rid": rid},
        n_clicks=0,
        className="dqm-report-item",
        style=_item_style(selected),
    )


def _jump(other: Dict[str, Any]) -> Any:
    """A link to another report, for the trail."""
    rid = int(other["report_id"])
    return html.Div([
        html.Span(f"{other.get('role')}: ", style={"color": "#555"}),
        html.A(f"#{rid} {other.get('title') or ''}",
               id={"type": _JUMP, "rid": rid}, n_clicks=0,
               style={"cursor": "pointer", "color": "#1f77b4"}),
        html.Span(f"  ({other.get('severity')}, {_who(other)}, "
                  f"{_when(other.get('create_time'))})",
                  style={"color": "#888", "fontSize": "0.85rem"}),
    ])


def _body(rep: Dict[str, Any]) -> Any:
    size = rep.get("body_size") or 0
    if rep.get("body_omitted"):
        return error_box(
            f"The body is {size:,} bytes, more than this page will display "
            f"({agentlog.MAX_BODY_BYTES:,}). Read it with agentlog's get_report.",
            kind="warn")
    body = rep.get("body") or ""
    if not body.strip():
        return html.Div("(no body)", style={"color": "#888"})

    fmt = rep.get("body_format") or "markdown"
    pre = {"whiteSpace": "pre-wrap", "fontSize": "0.85rem", "margin": 0}
    if fmt == "json":
        try:
            body = json.dumps(json.loads(body), indent=2)
        except ValueError:
            pass  # shown as stored; the format is the author's claim
        return html.Pre(body, style=pre)
    if fmt == "text":
        return html.Pre(body, style=pre)
    # Markdown, and anything not in agentlog's vocabulary. Raw HTML inside it
    # is not rendered (dcc.Markdown's dangerously_allow_html stays off): a
    # report is text an agent wrote, and the page should not run it.
    return dcc.Markdown(body, link_target="_blank",
                        className="dqm-report-body")


def _refs(refs: List[Dict[str, Any]]) -> Any:
    """What the report is about, grouped by role -- subjects first."""
    if not refs:
        return html.Div("none -- this report is not indexed under anything",
                        style={"color": "#888"})
    by_role = defaultdict(list)
    for ref in refs:
        by_role[ref.get("role") or "subject"].append(ref)
    order = ["subject"] + sorted(r for r in by_role if r != "subject")
    out = []
    for role in order:
        if role not in by_role:
            continue
        items = []
        for ref in by_role[role]:
            text = f"{ref.get('ref_type')}:{ref.get('ref_key')}"
            items.append(html.Li([
                html.Code(text),
                html.Span(f"  {ref['label']}", style={"color": "#555"})
                if ref.get("label") else None,
            ]))
        out.append(html.Div([
            html.Div(role, style={"color": "#555", "fontSize": "0.85rem"}),
            html.Ul(items, style={"margin": "0.1rem 0 0.4rem",
                                  "paddingLeft": "1.2rem"}),
        ]))
    return html.Div(out)


def _section(title: str, children: Any) -> Any:
    return html.Div([
        html.H4(title, style={"margin": "1rem 0 0.3rem"}),
        children,
    ])


def render_report(rep: Dict[str, Any]) -> Any:
    """The main panel for one report, as returned by agentlog.get_report."""
    rid = int(rep["report_id"])
    incoming = rep.get("incoming_links") or []
    outgoing = rep.get("outgoing_links") or []

    banner = None
    corrections = [l for l in incoming if l.get("role") == "supersedes"]
    if corrections:
        # Said first, before the reader takes in a conclusion someone has
        # since replaced. The report itself is still shown in full -- agentlog
        # keeps the wrong ones on purpose.
        banner = html.Div(
            [error_box("A later report corrects this one. Read it too:",
                       kind="warn")]
            + [_jump(l) for l in corrections],
            style={"marginBottom": "0.75rem"},
        )

    meta = [
        ("report", f"#{rid}"),
        ("filed", f"{_when(rep.get('create_time'))} UTC"),
        ("author", rep.get("author") or ""),
        ("agent", rep.get("agent") or ""),
        ("triggered by", rep.get("triggered_by") or ""),
        ("tags", ", ".join(rep.get("tags") or []) or "none"),
        ("body", f"{rep.get('body_format') or 'markdown'}, "
                 f"{rep.get('body_size') or 0:,} bytes"),
    ]

    trail = [_jump(l) for l in incoming if l not in corrections]
    trail += [_jump(l) for l in outgoing]

    parts = [
        banner,
        html.Div([_severity(rep.get("severity"))],
                 style={"fontSize": "0.9rem"}),
        html.H3(rep.get("title") or "(untitled)", style={"margin": "0.2rem 0 0.5rem"}),
        html.P(rep["summary"], style={"fontStyle": "italic", "color": "#444"})
        if rep.get("summary") else None,
        kv_table(meta),
        _section("Report", html.Div(_body(rep), style={
            "borderTop": "1px solid #eee", "paddingTop": "0.5rem"})),
        _section("About", _refs(rep.get("refs") or [])),
    ]
    if trail:
        parts.append(_section("Trail", html.Div(trail)))
    if rep.get("attrs"):
        parts.append(_section("Attributes", html.Pre(
            json.dumps(rep["attrs"], indent=2, default=str),
            style={"fontSize": "0.85rem", "margin": 0})))
    return card([p for p in parts if p is not None], marginBottom=0)


def _failure(exc: BaseException) -> Any:
    """An error box for a failed query, with the advice that fits it."""
    if isinstance(exc, (DqmConfigError, DqmDependencyError)):
        return error_box(str(exc), kind="warn")
    msg = f"{type(exc).__name__}: {exc}"
    hint = agentlog.kerberos_hint(exc)
    return error_box(f"{msg}  {hint}" if hint else msg)


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------

def register(app) -> None:
    @app.callback(
        Output(ID(PREFIX, "tick"), "disabled"),
        Input(ID(PREFIX, "auto"), "value"),
    )
    def _arm_refresh(auto):
        """Run the timer only while the box is ticked."""
        return "auto" not in (auto or [])

    @app.callback(
        Output(ID(PREFIX, "list"), "children"),
        Output(ID(PREFIX, "status-line"), "children"),
        Output(ID(PREFIX, "selected"), "data"),
        Input(ID(PREFIX, "text"), "value"),
        Input(ID(PREFIX, "severity"), "value"),
        Input(ID(PREFIX, "tags"), "value"),
        # Only to make the timer reload; its value is never read.
        Input(ID(PREFIX, "tick"), "n_intervals"),
        State(ID(PREFIX, "selected"), "data"),
    )
    def _load(text, severities, tags, _tick, selected):
        """The list, and which report it leaves open.

        What stays open: a refresh by the timer leaves the current report
        alone even if it has dropped out of the list (it may have been
        reached through a trail link, and a timer should not take it away
        from someone reading it). A change of filter keeps it if it is still
        listed and otherwise opens the top entry -- which on first load is
        the newest report tagged dqm.
        """
        severities = severities or []
        if not severities:
            # An empty checklist would mean "no filter" to the query, which
            # is the opposite of what unticking everything says.
            return ("", error_box("No severity selected.", kind="info"),
                    None)
        try:
            # Every severity ticked is the same as no filter, and leaving it
            # off keeps a severity outside the vocabulary from vanishing.
            sev = (None if set(agentlog.SEVERITIES) <= set(severities)
                   else severities)
            rows = agentlog.list_reports(
                text=text or "", severities=sev,
                tags=agentlog.parse_tags(tags), limit=agentlog.DEFAULT_LIMIT)
        except Exception as exc:
            if not isinstance(exc, (DqmConfigError, DqmDependencyError)):
                LOGGER.exception("agentlog list failed")
            return "", _failure(exc), None

        ids = [int(r["report_id"]) for r in rows]
        if ctx.triggered_id == ID(PREFIX, "tick") and selected is not None:
            pick = selected
        elif selected in ids:
            pick = selected
        else:
            pick = ids[0] if ids else None

        if not rows:
            items = html.Div("No reports match.",
                             style={"padding": "0.6rem", "color": "#888"})
        else:
            items = [_list_item(r, int(r["report_id"]) == pick) for r in rows]
        count = f"{len(rows)} report(s), newest first"
        if len(rows) >= agentlog.DEFAULT_LIMIT:
            count = (f"the newest {len(rows)} reports -- narrow the search "
                     f"to reach older ones")
        line = html.Div([
            html.Span(count, style={"color": "#555"}),
            html.Span("  |  " + drawn_stamp(), style={"color": "#888"}),
        ])
        # no_update when the pick is unchanged, so a refresh does not refetch
        # and redraw the report someone is reading.
        return items, line, (no_update if pick == selected else pick)

    @app.callback(
        Output(ID(PREFIX, "selected"), "data", allow_duplicate=True),
        Input({"type": _ITEM, "rid": ALL}, "n_clicks"),
        Input({"type": _JUMP, "rid": ALL}, "n_clicks"),
        prevent_initial_call=True,
    )
    def _pick(_items, _jumps):
        """A click on a list entry, or on a report named in the trail.

        Both lists are re-created whenever the list or the panel is redrawn,
        and new components announce themselves here with n_clicks 0. Only a
        real click (a non-zero count) changes what is open.
        """
        if not any(t.get("value") for t in ctx.triggered):
            raise PreventUpdate
        trig = ctx.triggered_id
        if not isinstance(trig, dict) or "rid" not in trig:
            raise PreventUpdate
        return int(trig["rid"])

    @app.callback(
        Output({"type": _ITEM, "rid": ALL}, "style"),
        Input(ID(PREFIX, "selected"), "data"),
        State({"type": _ITEM, "rid": ALL}, "id"),
    )
    def _highlight(selected, ids):
        """Mark the open report in the list, without redrawing the list."""
        return [_item_style(i["rid"] == selected) for i in ids or []]

    @app.callback(
        Output(ID(PREFIX, "detail"), "children"),
        Input(ID(PREFIX, "selected"), "data"),
    )
    def _detail(selected):
        if selected is None:
            return ""
        try:
            rep = agentlog.get_report(int(selected))
            if rep is None:
                return error_box(f"There is no report #{selected}.", kind="warn")
            return render_report(rep)
        except Exception as exc:
            if not isinstance(exc, (DqmConfigError, DqmDependencyError)):
                LOGGER.exception("agentlog get_report(%s) failed", selected)
            return _failure(exc)

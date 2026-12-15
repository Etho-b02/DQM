"""The Reports tab: which report the list leaves open, what a click does, and
how one report is drawn.

No browser and no database. The app is built as gunicorn would build it, the
two agentlog queries are replaced with fakes, and the callbacks are called
directly with the triggering input set the way Dash would set it.
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

dash = pytest.importorskip("dash")

try:
    from dqm.web import agentlog, reports
    from dqm.web.app import create_app
except Exception as exc:  # a missing web extra (plotly, uproot, ...)
    pytest.skip(f"dqm.web cannot be imported here: {exc}", allow_module_level=True)

from dash import dcc, html
from dash._callback_context import context_value
from dash._utils import AttributeDict
from dash.exceptions import PreventUpdate

UTC = dt.timezone.utc
NO_UPDATE = type(dash.no_update)

TEXT = "report-text.value"
TICK = "report-tick.n_intervals"


def _row(rid, hour, severity="info", **extra):
    out = {"report_id": rid, "severity": severity, "title": f"report {rid}",
           "create_time": dt.datetime(2026, 12, 4, hour, 0, tzinfo=UTC),
           "author": "rlc", "agent": "dqm-alarm-watch", "tags": ["dqm"],
           "corrected_by": None, "commented_by": None}
    out.update(extra)
    return out


# Newest first, as agentlog.list_reports returns them.
ROWS = [_row(30, 12, "error"), _row(20, 11, "warning"), _row(10, 10)]


def _report(rid=30, **extra):
    out = _row(rid, 12, "error")
    out.update({"triggered_by": "alarm", "summary": "", "attrs": None,
                "body_format": "markdown", "body": "# Found\n\nall *fine*",
                "body_size": 20, "body_omitted": False, "refs": [],
                "incoming_links": [], "outgoing_links": []})
    out.update(extra)
    return out


def _trigger(prop_id, value):
    context_value.set(AttributeDict(
        triggered_inputs=[{"prop_id": prop_id, "value": value}]))


def _texts(component):
    """Every string in a component tree, in order."""
    if component is None:
        return []
    if isinstance(component, str):
        return [component]
    if isinstance(component, (list, tuple)):
        return [s for c in component for s in _texts(c)]
    return _texts(getattr(component, "children", None))


def _text(component):
    return " ".join(_texts(component))


def _find(component, kind):
    """Every component of one type in a tree."""
    found = []
    if isinstance(component, (list, tuple)):
        for c in component:
            found += _find(c, kind)
        return found
    if isinstance(component, kind):
        found.append(component)
    children = getattr(component, "children", None)
    if children is not None and not isinstance(children, str):
        found += _find(children, kind)
    return found


_BOX_COLOURS = {"#b00020": "error", "#8a6d00": "warn", "#01579b": "info"}


def _box_kinds(component):
    """The kinds of every error_box in a tree."""
    colours = [(getattr(d, "style", None) or {}).get("color")
               for d in _find(component, html.Div)]
    return [_BOX_COLOURS[c] for c in colours if c in _BOX_COLOURS]


@pytest.fixture(scope="module")
def app():
    return create_app()


def _callback(app, fragment):
    key = next(k for k in app.callback_map if fragment in k)
    return app.callback_map[key]["callback"].__wrapped__


class FakeList:
    """Stands in for agentlog.list_reports, and records how it was called."""

    def __init__(self):
        self.rows = ROWS
        self.calls = []

    def __call__(self, text="", severities=None, tags=None, limit=0):
        self.calls.append({"text": text, "severities": severities, "tags": tags})
        return list(self.rows)


@pytest.fixture
def fake(monkeypatch):
    fake = FakeList()
    monkeypatch.setattr(agentlog, "list_reports", fake)
    return fake


@pytest.fixture
def calls(fake):
    """The arguments every list_reports call was made with."""
    return fake.calls


@pytest.fixture
def load(app, fake):
    fn = _callback(app, "report-list.children")

    def call(trigger=TEXT, text="", severity=None, tags="dqm", selected=None,
             rows=None):
        if rows is not None:
            fake.rows = rows
        _trigger(trigger, 0)
        sev = list(agentlog.SEVERITIES) if severity is None else severity
        return fn(text, sev, tags, 0, selected)

    return call


# -- the list ----------------------------------------------------------------

def test_layout_opens_on_dqm_with_every_severity(app):
    page = reports.layout()
    tags = next(c for c in _find(page, dcc.Input) if c.id == "report-tags")
    sev = next(c for c in _find(page, dcc.Checklist) if c.id == "report-severity")
    assert tags.value == "dqm"
    assert sev.value == list(agentlog.SEVERITIES)


def test_first_load_lists_newest_first_and_opens_the_top_entry(load, calls):
    items, _line, selected = load()
    assert [i.id["rid"] for i in items] == [30, 20, 10]
    assert selected == 30
    assert items[0].style["background"] == "#e8f0fe"
    assert "background" not in items[1].style
    # Every severity ticked is no filter at all; the tags are the default.
    assert calls[-1] == {"text": "", "severities": None, "tags": ["dqm"]}


def test_tags_are_lower_cased_and_split(load, calls):
    load(tags=" DQM, Trk ,,")
    assert calls[-1]["tags"] == ["dqm", "trk"]


def test_empty_tags_means_every_report(load, calls):
    load(tags="")
    assert calls[-1]["tags"] == []


def test_a_partial_severity_selection_is_passed_through(load, calls):
    load(severity=["error", "critical"])
    assert calls[-1]["severities"] == ["error", "critical"]


def test_no_severity_ticked_shows_nothing_rather_than_everything(load, calls):
    items, line, selected = load(severity=[])
    assert items == "" and selected is None
    assert _box_kinds(line) == ["info"]
    assert calls == []


def test_a_filter_change_keeps_the_open_report_if_still_listed(load):
    _items, _line, selected = load(selected=20)
    assert isinstance(selected, NO_UPDATE)


def test_a_filter_change_opens_the_top_entry_if_the_open_one_left(load):
    _items, _line, selected = load(selected=99)
    assert selected == 30


def test_the_timer_never_takes_away_the_open_report(load):
    _items, _line, selected = load(trigger=TICK, selected=99)
    assert isinstance(selected, NO_UPDATE)


def test_no_match_says_so_and_opens_nothing(load):
    items, line, selected = load(rows=[], selected=20)
    assert "No reports match." in _text(items)
    assert selected is None


def test_hitting_the_limit_says_older_reports_exist(load, monkeypatch):
    monkeypatch.setattr(agentlog, "DEFAULT_LIMIT", 3)
    _items, line, _sel = load()
    assert "narrow the search" in _text(line)


def test_corrected_and_commented_reports_are_marked(load):
    rows = [_row(30, 12, corrected_by=[31], commented_by=[32, 33])]
    items, _line, _sel = load(rows=rows)
    assert "corrected" in _text(items[0])
    assert "2 comments" in _text(items[0])


def test_unconfigured_is_a_warning_not_a_traceback(app, monkeypatch):
    # The real query, with no endpoint set: refused before any connection.
    for var in ("DQM_WEB_AGENTLOG_DB_HOST", "DQM_WEB_AGENTLOG_DB_PORT",
                "DQM_WEB_AGENTLOG_DB_NAME"):
        monkeypatch.delenv(var, raising=False)
    fn = _callback(app, "report-list.children")
    _trigger(TEXT, "")
    items, line, selected = fn("", list(agentlog.SEVERITIES), "dqm", 0, None)
    assert items == "" and selected is None
    assert _box_kinds(line) == ["warn"]
    # Either the missing variables or the missing package, whichever is first.
    assert ("DQM_WEB_AGENTLOG_DB_HOST" in _text(line)
            or "psycopg" in _text(line))


def test_a_kerberos_failure_gets_the_ticket_advice(load, monkeypatch):
    def broken(**_kw):
        raise RuntimeError("GSSAPI continuation error: No Kerberos credentials")

    monkeypatch.setattr(agentlog, "list_reports", broken)
    monkeypatch.setenv("KRB5CCNAME", "FILE:/tmp/krb5cc_test")
    _items, line, _sel = load()
    assert _box_kinds(line) == ["error"]
    assert "KRB5CCNAME=FILE:/tmp/krb5cc_test" in _text(line)


# -- picking a report ----------------------------------------------------------

@pytest.fixture
def pick(app):
    return _callback(app, "report-selected.data@")


def test_a_click_opens_that_report(pick):
    _trigger('{"rid":20,"type":"report-item"}.n_clicks', 1)
    assert pick([0, 1, 0], []) == 20


def test_a_trail_link_opens_that_report(pick):
    _trigger('{"rid":7,"type":"report-jump"}.n_clicks', 1)
    assert pick([0, 0, 0], [1]) == 7


def test_a_redrawn_list_is_not_a_click(pick):
    # New entries announce themselves with n_clicks 0.
    _trigger('{"rid":30,"type":"report-item"}.n_clicks', 0)
    with pytest.raises(PreventUpdate):
        pick([0, 0, 0], [])


def test_the_highlight_follows_the_selection(app):
    fn = _callback(app, '"report-item"}.style')
    ids = [{"type": "report-item", "rid": r} for r in (30, 20, 10)]
    styles = fn(20, ids)
    assert [s.get("background") for s in styles] == [None, "#e8f0fe", None]


# -- the panel ---------------------------------------------------------------

@pytest.fixture
def detail(app, monkeypatch):
    fn = _callback(app, "report-detail.children")

    def call(selected, rep):
        monkeypatch.setattr(agentlog, "get_report", lambda rid: rep)
        return fn(selected)

    return call


def test_nothing_selected_shows_nothing(detail):
    assert detail(None, None) == ""


def test_a_missing_report_says_so(detail):
    assert _box_kinds(detail(5, None)) == ["warn"]


def test_the_panel_shows_the_report(detail):
    panel = detail(30, _report())
    assert "report 30" in _text(panel)
    md = _find(panel, dcc.Markdown)
    assert len(md) == 1 and "all *fine*" in md[0].children
    assert not getattr(md[0], "dangerously_allow_html", False)


def test_a_corrected_report_says_so_first(detail):
    later = {"report_id": 31, "role": "supersedes", "title": "actually not",
             "severity": "info", "author": "rlc", "agent": "",
             "create_time": dt.datetime(2026, 12, 5, tzinfo=UTC)}
    panel = reports.render_report(_report(incoming_links=[later]))
    assert _box_kinds(panel)[0] == "warn"
    jumps = [a for a in _find(panel, html.A)
             if isinstance(a.id, dict) and a.id.get("type") == "report-jump"]
    assert [a.id["rid"] for a in jumps] == [31]
    # Shown once, in the banner, not again in the trail.
    assert _text(panel).count("#31 actually not") == 1


def test_comments_and_outgoing_links_go_in_the_trail():
    comment = {"report_id": 32, "role": "comments_on", "title": "seen",
               "severity": "info", "author": "x", "agent": "",
               "create_time": None}
    earlier = dict(comment, report_id=12, role="followup_of", title="before")
    panel = reports.render_report(_report(incoming_links=[comment],
                                          outgoing_links=[earlier]))
    assert _box_kinds(panel) == []
    assert "Trail" in _text(panel)
    assert "#32 seen" in _text(panel) and "#12 before" in _text(panel)


def test_a_json_body_is_pretty_printed():
    panel = reports.render_report(_report(body_format="json",
                                          body='{"a":1,"b":[2]}'))
    pre = _find(panel, html.Pre)
    assert pre[0].children == json.dumps({"a": 1, "b": [2]}, indent=2)


def test_a_text_body_is_shown_as_is():
    panel = reports.render_report(_report(body_format="text", body="# not md"))
    assert _find(panel, html.Pre)[0].children == "# not md"
    assert _find(panel, dcc.Markdown) == []


def test_an_oversized_body_is_withheld_with_a_warning():
    panel = reports.render_report(_report(body=None, body_omitted=True,
                                          body_size=5_000_000))
    assert _box_kinds(panel) == ["warn"]
    assert "5,000,000 bytes" in _text(panel)


def test_subjects_are_listed_before_mentions():
    refs = [{"ref_type": "system", "ref_key": "crv", "label": None,
             "role": "mentions"},
            {"ref_type": "run", "ref_key": "10542", "label": "the bad run",
             "role": "subject"}]
    text = _text(reports.render_report(_report(refs=refs)))
    assert text.index("run:10542") < text.index("system:crv")
    assert "the bad run" in text


# -- agentlog helpers ------------------------------------------------------------

def test_parse_tags():
    assert agentlog.parse_tags(None) == []
    assert agentlog.parse_tags(" DQM ,crv,, ") == ["dqm", "crv"]


def test_kerberos_hint_only_for_kerberos_errors():
    assert agentlog.kerberos_hint(RuntimeError("syntax error at or near")) == ""
    assert "klist" in agentlog.kerberos_hint(RuntimeError("GSSAPI failure"))


def test_configured_names_what_is_missing(monkeypatch):
    monkeypatch.setenv("DQM_WEB_AGENTLOG_DB_HOST", "db.example")
    monkeypatch.delenv("DQM_WEB_AGENTLOG_DB_PORT", raising=False)
    monkeypatch.setenv("DQM_WEB_AGENTLOG_DB_NAME", "x")
    assert agentlog.configured() == ["DQM_WEB_AGENTLOG_DB_PORT"]

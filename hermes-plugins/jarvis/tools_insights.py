"""On-demand visualization toolset — not part of build-spec.md, added per
user request: "have Jarvis create its own graphs/tables instead of
something that looks stagnant." Separate from the five spec modules on
purpose: this renders whatever Jarvis is asked to show (e.g. "chart last
week's ad spend", "table of my top 5 real estate deals by spread") as a
new item in the UI's Insights panel, layered on top of the fixed
Inbox/Ads/Website panels rather than replacing them — those stay backed by
real structured data (shared.state_store), this is explicitly the
freeform/exploratory surface.

Validation happens here, not in shared/models.py's DynamicView (which
keeps `data` as a loose dict) — every failure returns a specific JSON
error describing exactly what's wrong, since the model calling this tool
needs to be able to self-correct on the next attempt rather than just
seeing a generic "invalid" message. This matters more than usual here
because the default local model (see docs/credentials.md item #0) is
noticeably less reliable at getting structured output right on the first
try than a frontier model would be.
"""
from __future__ import annotations

import json
import subprocess

from shared import state_store, status_overview
from shared.clients import local_browser
from shared.models import DynamicView

SCHEMAS = {
    "render_view": {
        "name": "render_view",
        "description": (
            "Render a chart or table in the UI's Insights panel to show the user "
            "data they asked for. Pick the `kind` that best fits what you're "
            "showing, then supply `data` matching that kind's exact shape:\n\n"
            "kind='bar' or kind='line' — data: {\"x_labels\": [\"Mon\",\"Tue\",...], "
            "\"series\": [{\"label\": \"Spend\", \"values\": [120, 340, ...]}]}. "
            "Every series' values list must be the same length as x_labels. You "
            "can pass multiple series to compare things on one chart.\n\n"
            "kind='table' — data: {\"columns\": [\"Address\",\"ARV\",\"Spread\"], "
            "\"rows\": [[\"123 Main St\", 210000, 15000], ...]}. Every row must "
            "have exactly as many values as there are columns.\n\n"
            "kind='stat_grid' — data: {\"stats\": [{\"label\": \"Total Spend\", "
            "\"value\": \"$4,210\"}, ...]}. Use this for a handful of headline "
            "numbers, not a time series.\n\n"
            "kind='pie' — data: {\"slices\": [{\"label\": \"Instagram\", \"value\": "
            "40}, {\"label\": \"TikTok\", \"value\": 60}]}. Use this for "
            "part-of-a-whole breakdowns only."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short title shown above the chart."},
                "kind": {"type": "string", "enum": ["bar", "line", "table", "stat_grid", "pie"]},
                "data": {"type": "object", "description": "Shape depends on kind — see tool description."},
            },
            "required": ["title", "kind", "data"],
        },
    },
    "show_status_overview": {
        "name": "show_status_overview",
        "description": (
            "Call this whenever the user asks a broad status question — "
            "\"how's everything looking?\", \"give me an update\", \"how are "
            "things going?\". Deterministically pulls together the headline "
            "numbers already in shared state (unread/important email, ad "
            "spend on both accounts, real estate deal count) into one "
            "stat-grid overview in the Insights panel — reliable and instant "
            "since it doesn't depend on you orchestrating several separate "
            "tool calls correctly. After calling this, if the user seems to "
            "want more detail on any one thing, consider also calling "
            "open_dashboard to actually show them the real dashboard."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
    "open_dashboard": {
        "name": "open_dashboard",
        "description": (
            "Open a real dashboard in the user's browser so they can see "
            "more detail than a summary can show — use when they ask to "
            "\"see\", \"open\", \"pull up\", or \"show me\" something "
            "specific. Only a fixed set of known-safe destinations are "
            "allowed (not an arbitrary URL) — pick the one that matches "
            "what they're asking about."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "enum": ["google_ads", "gmail", "icloud_mail"]},
            },
            "required": ["name"],
        },
    },
}


def _validation_error(msg: str) -> str:
    return json.dumps({"error": msg})


def _validate_bar_line(data: dict) -> str | None:
    x_labels = data.get("x_labels")
    series = data.get("series")
    if not isinstance(x_labels, list) or not all(isinstance(x, str) for x in x_labels):
        return "data.x_labels must be a list of strings."
    if not isinstance(series, list) or not series:
        return "data.series must be a non-empty list."
    for i, s in enumerate(series):
        if not isinstance(s, dict) or "label" not in s or "values" not in s:
            return f"data.series[{i}] must be an object with 'label' and 'values'."
        values = s["values"]
        if not isinstance(values, list) or not all(isinstance(v, (int, float)) for v in values):
            return f"data.series[{i}].values must be a list of numbers."
        if len(values) != len(x_labels):
            return (
                f"data.series[{i}].values has {len(values)} entries but "
                f"x_labels has {len(x_labels)} — they must match."
            )
    return None


def _validate_table(data: dict) -> str | None:
    columns = data.get("columns")
    rows = data.get("rows")
    if not isinstance(columns, list) or not all(isinstance(c, str) for c in columns):
        return "data.columns must be a list of strings."
    if not isinstance(rows, list):
        return "data.rows must be a list of rows."
    for i, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != len(columns):
            return f"data.rows[{i}] must have exactly {len(columns)} values (one per column)."
    return None


def _validate_stat_grid(data: dict) -> str | None:
    stats = data.get("stats")
    if not isinstance(stats, list) or not stats:
        return "data.stats must be a non-empty list."
    for i, s in enumerate(stats):
        if not isinstance(s, dict) or "label" not in s or "value" not in s:
            return f"data.stats[{i}] must be an object with 'label' and 'value'."
    return None


def _validate_pie(data: dict) -> str | None:
    slices = data.get("slices")
    if not isinstance(slices, list) or not slices:
        return "data.slices must be a non-empty list."
    for i, s in enumerate(slices):
        if not isinstance(s, dict) or "label" not in s or "value" not in s:
            return f"data.slices[{i}] must be an object with 'label' and 'value'."
        if not isinstance(s["value"], (int, float)):
            return f"data.slices[{i}].value must be a number."
    return None


_VALIDATORS = {
    "bar": _validate_bar_line,
    "line": _validate_bar_line,
    "table": _validate_table,
    "stat_grid": _validate_stat_grid,
    "pie": _validate_pie,
}


def render_view(args: dict, **kwargs) -> str:
    kind = args.get("kind")
    title = args.get("title")
    data = args.get("data")

    if kind not in _VALIDATORS:
        return _validation_error(f"kind must be one of {list(_VALIDATORS)}, got {kind!r}.")
    if not isinstance(title, str) or not title.strip():
        return _validation_error("title must be a non-empty string.")
    if not isinstance(data, dict):
        return _validation_error("data must be an object.")

    error = _VALIDATORS[kind](data)
    if error:
        return _validation_error(error)

    view = DynamicView(kind=kind, title=title, data=data)
    state_store.upsert_dynamic_view(view)
    return json.dumps({"status": "rendered", "view_id": view.id})


def show_status_overview(args: dict, **kwargs) -> str:
    # Also regenerated on a timer by the bridge's own background
    # dashboard_refresh.py, using the same shared builder and the same
    # fixed view id — see shared/status_overview.py's docstring.
    view = status_overview.build_and_store()
    ads = state_store.get_ads_accounts()
    deals = state_store.list_deals()
    inbox = state_store.list_inbox_messages()
    return json.dumps({
        "status": "rendered",
        "view_id": view.id,
        "summary": {
            "unread_email": len(inbox),
            "important_email": sum(1 for m in inbox if m.important),
            "ads_main_spend": ads.main.spend,
            "ads_main_conversions": ads.main.conversions,
            "ads_brand_spend": ads.brand.spend,
            "ads_brand_conversions": ads.brand.conversions,
            "real_estate_deals": len(deals),
        },
    })


def open_dashboard(args: dict, **kwargs) -> str:
    try:
        local_browser.open_dashboard(args["name"])
    except (ValueError, subprocess.CalledProcessError) as e:
        return json.dumps({"error": str(e)})
    return json.dumps({"status": "opened", "dashboard": args["name"]})


HANDLERS = {
    "render_view": render_view,
    "show_status_overview": show_status_overview,
    "open_dashboard": open_dashboard,
}

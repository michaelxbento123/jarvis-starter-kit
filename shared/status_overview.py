"""Builds the "Status Overview" stat-grid — headline numbers (unread
email, ad spend, real estate deal count) pulled together from state
that's already tracked elsewhere, not anything freshly computed here.

Shared between hermes-plugins/jarvis/tools_insights.py's show_status_overview
tool (LLM-triggered, "how's everything looking?") and the bridge's own
background dashboard_refresh.py (which can't import hermes-plugins — see
shared/importance.py's docstring for why), so both write the exact same
view instead of two independent copies with two different DynamicView ids
drifting apart.

Uses a fixed DynamicView id (not the usual random one) specifically so
upsert_dynamic_view() updates this one tile in place — reported live
that this stat grid can go stale (shown as "95" unread for 62+ hours
after the real inbox had long since changed), and periodically
re-generating it with a fresh random id every cycle would have "fixed"
that by instead flooding the Insights panel with a new near-duplicate
tile every few minutes forever.
"""
from __future__ import annotations

from shared import state_store
from shared.models import DynamicView

VIEW_ID = "status-overview"


def build_and_store() -> DynamicView:
    ads = state_store.get_ads_accounts()
    inbox = state_store.list_inbox_messages()
    deals = state_store.list_deals()
    unread = len(inbox)
    important = sum(1 for m in inbox if m.important)

    stats = [
        {"label": "Unread Email", "value": str(unread)},
        {"label": "Flagged Important", "value": str(important)},
        {"label": "Ads Spend — Main", "value": f"${ads.main.spend:,.2f}"},
        {"label": "Ads Spend — Brand", "value": f"${ads.brand.spend:,.2f}"},
        {"label": "Real Estate Deals", "value": str(len(deals))},
    ]
    view = DynamicView(id=VIEW_ID, kind="stat_grid", title="Status Overview", data={"stats": stats})
    state_store.upsert_dynamic_view(view)
    return view

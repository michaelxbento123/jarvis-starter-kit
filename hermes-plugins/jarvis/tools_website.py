"""Website traffic + orders toolset — build-spec Section 6."""
from __future__ import annotations

import json

from shared import state_store
from shared.clients import NotConfigured, ga4, site_orders
from shared.models import WebsiteStats

SCHEMAS = {
    "website_pull_stats": {
        "name": "website_pull_stats",
        "description": "Pull visitor/conversion-rate/trend data from GA4 and today's order count/revenue from the site's orders API, and refresh the Website panel.",
        "parameters": {"type": "object", "properties": {}},
    },
}


def website_pull_stats(args: dict, **kwargs) -> str:
    result: dict = {}
    errors: dict = {}

    try:
        traffic = ga4.pull_traffic_stats()
        result.update(traffic)
    except NotConfigured as e:
        errors["ga4"] = str(e)

    try:
        orders = site_orders.pull_today_orders()
        result["orders"] = orders.get("orders", 0)
    except NotConfigured as e:
        errors["orders"] = str(e)

    if result:
        current = state_store.get_website_stats()
        state_store.set_website_stats(WebsiteStats(
            visitors=result.get("visitors", current.visitors),
            orders=result.get("orders", current.orders),
            conversion_rate=result.get("conversion_rate", current.conversion_rate),
            trend=result.get("trend", current.trend),
        ))

    return json.dumps({"updated": result, "errors": errors})


HANDLERS = {
    "website_pull_stats": website_pull_stats,
}

"""GA4 Data API client — build-spec Section 6 (traffic half of the website module).

If GA4 isn't installed on the site yet, calls here raise NotConfigured with
a clear message; the website panel should show "GA4 not connected" rather
than a blank/zero state so it's obviously a setup gap, not a real 0.
"""
from __future__ import annotations

import os

from shared.clients import require_env

_PROPERTY_ID = os.environ.get("GA4_PROPERTY_ID")
_CREDENTIALS_PATH = os.environ.get("GA4_CREDENTIALS_PATH")  # service account JSON


def _client():
    try:
        from google.analytics.data_v1beta import BetaAnalyticsDataClient
    except ImportError as e:
        raise RuntimeError("GA4 support needs google-analytics-data — see docs/credentials.md.") from e

    require_env("GA4", GA4_PROPERTY_ID=_PROPERTY_ID, GA4_CREDENTIALS_PATH=_CREDENTIALS_PATH)
    os.environ.setdefault("GOOGLE_APPLICATION_CREDENTIALS", _CREDENTIALS_PATH)
    return BetaAnalyticsDataClient()


def pull_traffic_stats(days: int = 7) -> dict:
    """Returns {visitors, conversion_rate, trend[]} shaped for
    shared.models.WebsiteStats (orders is filled in separately by
    shared.clients.site_orders, since GA4 doesn't know your order data)."""
    from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest

    client = _client()
    request = RunReportRequest(
        property=f"properties/{_PROPERTY_ID}",
        dimensions=[Dimension(name="date")],
        metrics=[Metric(name="activeUsers"), Metric(name="conversions")],
        date_ranges=[DateRange(start_date=f"{days}daysAgo", end_date="today")],
    )
    resp = client.run_report(request)

    trend, total_users, total_conversions = [], 0, 0.0
    for row in resp.rows:
        users = int(row.metric_values[0].value)
        conversions = float(row.metric_values[1].value)
        trend.append(users)
        total_users += users
        total_conversions += conversions

    return {
        "visitors": total_users,
        "conversion_rate": round(total_conversions / total_users, 4) if total_users else 0.0,
        "trend": trend,
    }

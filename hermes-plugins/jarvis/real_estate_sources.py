"""Per-county public-record sourcing — build-spec Section 7.

Unlike the other integrations in this project, none of Pinellas/Pasco/
Hernando's Property Appraiser or Clerk of Court sites expose a documented
public API — they're search portals meant for humans. Getting real data out
of them means either (a) each county's specific portal query/export format
(verify against the live site, don't guess at URLs), or (b) a paid
aggregator that already normalizes county records (e.g. many skip-tracing
providers in shared/clients/skiptrace.py bundle parcel/deed data too — worth
checking before building three bespoke scrapers).

This file is deliberately a stub with a real, useful interface rather than
a guessed-at scraper that would silently return wrong data. Fill in
`_fetch_<county>` once you've picked an approach.
"""
from __future__ import annotations

from typing import Literal

County = Literal["Hernando", "Pasco", "Pinellas"]

SIGNAL_TYPES = [
    "pre_foreclosure",       # Notice of Default / Trustee Sale
    "tax_delinquent",        # county Tax Collector
    "probate",                # Clerk of Court probate filings
    "absentee_owner",         # mailing != property address, Property Appraiser
    "code_violation",         # county/city vacant property registry
    "high_equity_long_tenure",  # Property Appraiser + deed history
]

COUNTY_PORTALS = {
    "Pinellas": "https://www.pcpao.gov",
    "Pasco": "https://www.pascopa.com",
    "Hernando": "https://www.hernandopa-fl.us",
}


class SourcingNotImplemented(NotImplementedError):
    def __init__(self, county: str):
        super().__init__(
            f"No live data feed wired up for {county} yet. Its Property "
            f"Appraiser / Clerk of Court sites ({COUNTY_PORTALS.get(county)}) "
            f"don't expose a public API — verify the county's actual export/"
            f"search format, or route through a skip-tracing aggregator that "
            f"bundles parcel data (see shared/clients/skiptrace.py), before "
            f"implementing this."
        )


def source_candidates(county: County, signal_types: list[str] | None = None) -> list[dict]:
    """Returns a list of {address, source, signal_type} dicts — raw leads,
    not yet ARV/MAO-calculated (that's shared.real_estate.calculate_deal,
    called separately once you have comps for a specific address)."""
    if county == "Pinellas":
        return _fetch_pinellas(signal_types or SIGNAL_TYPES)
    if county == "Pasco":
        return _fetch_pasco(signal_types or SIGNAL_TYPES)
    if county == "Hernando":
        return _fetch_hernando(signal_types or SIGNAL_TYPES)
    raise ValueError(f"unknown county {county!r}")


def _fetch_pinellas(signal_types: list[str]) -> list[dict]:
    raise SourcingNotImplemented("Pinellas")


def _fetch_pasco(signal_types: list[str]) -> list[dict]:
    raise SourcingNotImplemented("Pasco")


def _fetch_hernando(signal_types: list[str]) -> list[dict]:
    raise SourcingNotImplemented("Hernando")

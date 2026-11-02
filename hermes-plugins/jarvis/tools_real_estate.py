"""Florida wholesaling toolset — build-spec Section 7."""
from __future__ import annotations

import json
from dataclasses import asdict

from shared import state_store
from shared.clients import NotConfigured
from shared.clients.skiptrace import skip_trace_owner
from shared.models import LegalFlags, RealEstateDeal
from shared.real_estate import (
    Comp,
    calculate_deal,
    check_deal_ready_for_marketing,
    check_marketing_copy,
)

from . import real_estate_sources

SCHEMAS = {
    "real_estate_source_deals": {
        "name": "real_estate_source_deals",
        "description": "Pull candidate distressed/motivated-seller properties from a county's public records (pre-foreclosure, tax delinquency, probate, absentee owner, code violations, high equity + long tenure).",
        "parameters": {
            "type": "object",
            "properties": {
                "county": {"type": "string", "enum": ["Hernando", "Pasco", "Pinellas"]},
            },
            "required": ["county"],
        },
    },
    "real_estate_calculate_deal": {
        "name": "real_estate_calculate_deal",
        "description": "Calculate ARV, repair estimate, MAO, and spread for a property from comps, and save it as a tracked deal. Presents the 'why' reasoning, not just the numbers.",
        "parameters": {
            "type": "object",
            "properties": {
                "address": {"type": "string"},
                "county": {"type": "string", "enum": ["Hernando", "Pasco", "Pinellas"]},
                "subject_sqft": {"type": "number"},
                "condition_tier": {"type": "string", "enum": ["light", "moderate", "heavy", "gut"]},
                "wholesale_fee": {"type": "number", "description": "Defaults to 10000."},
                "likely_seller_accept_price": {"type": "number"},
                "comps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "address": {"type": "string"},
                            "sold_price": {"type": "number"},
                            "sqft": {"type": "number"},
                            "distance_miles": {"type": "number"},
                            "months_since_sale": {"type": "number"},
                        },
                        "required": ["address", "sold_price", "sqft", "distance_miles", "months_since_sale"],
                    },
                },
            },
            "required": ["address", "county", "subject_sqft", "condition_tier", "comps"],
        },
    },
    "real_estate_check_marketing_copy": {
        "name": "real_estate_check_marketing_copy",
        "description": "Check whether outward-facing marketing language describes the assignable contract (fine) vs. the underlying property (a felony risk under FL §475.42 without a license). Call this before publishing any marketing copy for a deal.",
        "parameters": {
            "type": "object",
            "properties": {"copy": {"type": "string"}},
            "required": ["copy"],
        },
    },
    "real_estate_check_compliance": {
        "name": "real_estate_check_compliance",
        "description": "Check whether a deal meets Florida's §475.011 principal-buyer exemption conditions (assignable contract + delivered earnest money + §475.278 disclosure) before treating it as ready to market.",
        "parameters": {
            "type": "object",
            "properties": {
                "deal_id": {"type": "string"},
                "contract_is_assignable": {"type": "boolean"},
                "earnest_money_delivered": {"type": "boolean"},
                "fair_dealing_disclosure_given": {"type": "boolean"},
            },
            "required": ["deal_id", "contract_is_assignable", "earnest_money_delivered", "fair_dealing_disclosure_given"],
        },
    },
    "real_estate_skip_trace": {
        "name": "real_estate_skip_trace",
        "description": "Look up an owner's phone/email/current mailing address via the skip-tracing provider. Costs money per lookup — only call for deals that already passed the numbers.",
        "parameters": {
            "type": "object",
            "properties": {
                "deal_id": {"type": "string"},
                "owner_name": {"type": "string"},
                "last_known_address": {"type": "string"},
            },
            "required": ["deal_id", "owner_name", "last_known_address"],
        },
    },
}


def real_estate_source_deals(args: dict, **kwargs) -> str:
    try:
        candidates = real_estate_sources.source_candidates(args["county"])
    except NotImplementedError as e:
        return json.dumps({"error": str(e)})
    return json.dumps({"candidates": candidates})


def real_estate_calculate_deal(args: dict, **kwargs) -> str:
    comps = [Comp(**c) for c in args["comps"]]
    try:
        math = calculate_deal(
            comps=comps,
            subject_sqft=args["subject_sqft"],
            condition_tier=args["condition_tier"],
            wholesale_fee=args.get("wholesale_fee", 10000.0),
            likely_seller_accept_price=args.get("likely_seller_accept_price"),
        )
    except ValueError as e:
        return json.dumps({"error": str(e)})

    deal = RealEstateDeal(
        address=args["address"],
        county=args["county"],
        source="manual_calculation",
        arv=math.arv,
        repair_estimate=math.repair_estimate,
        wholesale_fee=math.wholesale_fee,
        mao=math.mao,
        spread=math.spread,
        reasoning=math.reasoning,
        legal=LegalFlags(),
    )
    state_store.upsert_deal(deal)
    return json.dumps({"deal_id": deal.id, **asdict(math)})


def real_estate_check_marketing_copy(args: dict, **kwargs) -> str:
    result = check_marketing_copy(args["copy"])
    return json.dumps({"status": result.status, "notes": result.notes})


def real_estate_check_compliance(args: dict, **kwargs) -> str:
    deals = {d.id: d for d in state_store.list_deals()}
    deal = deals.get(args["deal_id"])
    if deal is None:
        return json.dumps({"error": f"no deal with id {args['deal_id']}"})

    result = check_deal_ready_for_marketing(
        contract_is_assignable=args["contract_is_assignable"],
        earnest_money_delivered=args["earnest_money_delivered"],
        fair_dealing_disclosure_given=args["fair_dealing_disclosure_given"],
    )
    deal.compliance_status = result.status
    deal.compliance_notes = result.notes
    state_store.upsert_deal(deal)
    return json.dumps({"status": result.status, "notes": result.notes})


def real_estate_skip_trace(args: dict, **kwargs) -> str:
    deals = {d.id: d for d in state_store.list_deals()}
    deal = deals.get(args["deal_id"])
    if deal is None:
        return json.dumps({"error": f"no deal with id {args['deal_id']}"})

    try:
        contact = skip_trace_owner(args["owner_name"], args["last_known_address"])
    except NotConfigured as e:
        return json.dumps({"error": str(e)})

    deal.owner_name = args["owner_name"]
    deal.owner_contact = contact
    state_store.upsert_deal(deal)
    return json.dumps(contact)


HANDLERS = {
    "real_estate_source_deals": real_estate_source_deals,
    "real_estate_calculate_deal": real_estate_calculate_deal,
    "real_estate_check_marketing_copy": real_estate_check_marketing_copy,
    "real_estate_check_compliance": real_estate_check_compliance,
    "real_estate_skip_trace": real_estate_skip_trace,
}

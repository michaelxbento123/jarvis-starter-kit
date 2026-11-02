"""Wholesaling math + Florida compliance checks — build-spec Section 7.

Pure logic, no external calls, so it's independently testable and doesn't
need any credentials. This is the part of the real estate module that's
fully "real" today; shared/clients/skiptrace.py and the county public-record
sourcing (hermes-plugins/jarvis/real_estate.py) are the parts that need
live data feeds.
"""
from __future__ import annotations

from dataclasses import dataclass, field

MAO_ARV_MULTIPLIER = 0.70

# $/sqft repair bands, refinable with photo/inspection notes per the spec.
REPAIR_COST_PER_SQFT = {
    "light": 15,      # cosmetic — paint, flooring, fixtures
    "moderate": 35,    # kitchen/bath, some systems
    "heavy": 60,       # major systems (roof, HVAC, electrical, plumbing)
    "gut": 90,         # full gut rehab
}


@dataclass
class Comp:
    address: str
    sold_price: float
    sqft: float
    distance_miles: float
    months_since_sale: float


@dataclass
class DealMath:
    arv: float
    repair_estimate: float
    wholesale_fee: float
    mao: float
    likely_seller_accept_price: float | None
    spread: float | None
    reasoning: str


def estimate_arv(comps: list[Comp], subject_sqft: float) -> tuple[float, str]:
    """$/sqft average across comps within ~0.5mi / last 6 months, applied to
    the subject property's sqft. Filters out-of-window comps rather than
    silently averaging everything handed in, so a caller that forgets to
    pre-filter doesn't get a quietly wrong ARV."""
    valid = [c for c in comps if c.distance_miles <= 0.5 and c.months_since_sale <= 6]
    if not valid:
        raise ValueError("no comps within 0.5mi / last 6 months — cannot estimate ARV")
    price_per_sqft = sum(c.sold_price / c.sqft for c in valid) / len(valid)
    arv = round(price_per_sqft * subject_sqft, 2)
    reasoning = (
        f"ARV ${arv:,.0f} from {len(valid)} comp(s) averaging ${price_per_sqft:,.0f}/sqft "
        f"(within 0.5mi, sold within 6 months), applied to {subject_sqft:,.0f} sqft subject."
    )
    return arv, reasoning


def estimate_repairs(sqft: float, condition_tier: str) -> float:
    if condition_tier not in REPAIR_COST_PER_SQFT:
        raise ValueError(f"unknown condition_tier {condition_tier!r}, expected one of {list(REPAIR_COST_PER_SQFT)}")
    return round(sqft * REPAIR_COST_PER_SQFT[condition_tier], 2)


def calculate_deal(
    comps: list[Comp],
    subject_sqft: float,
    condition_tier: str,
    wholesale_fee: float = 10000.0,
    likely_seller_accept_price: float | None = None,
) -> DealMath:
    arv, arv_reasoning = estimate_arv(comps, subject_sqft)
    repairs = estimate_repairs(subject_sqft, condition_tier)
    mao = round(arv * MAO_ARV_MULTIPLIER - repairs - wholesale_fee, 2)

    spread = None
    spread_reasoning = ""
    if likely_seller_accept_price is not None:
        spread = round(mao - likely_seller_accept_price, 2)
        spread_reasoning = (
            f" Likely seller-accept price ${likely_seller_accept_price:,.0f} vs MAO "
            f"${mao:,.0f} -> projected spread ${spread:,.0f}."
        )

    reasoning = (
        f"{arv_reasoning} Repair estimate ${repairs:,.0f} ({condition_tier} tier). "
        f"MAO = (ARV x {MAO_ARV_MULTIPLIER:.0%}) - repairs - ${wholesale_fee:,.0f} fee = ${mao:,.0f}."
        f"{spread_reasoning}"
    )
    return DealMath(
        arv=arv, repair_estimate=repairs, wholesale_fee=wholesale_fee,
        mao=mao, likely_seller_accept_price=likely_seller_accept_price,
        spread=spread, reasoning=reasoning,
    )


# -- Florida §475.011 principal-buyer exemption compliance --------------------

@dataclass
class ComplianceCheck:
    status: str  # "compliant" | "needs_review" | "blocked"
    notes: list[str] = field(default_factory=list)


PROPERTY_DESCRIPTIVE_TERMS = [
    "bedroom", "bathroom", "sqft", "square feet", "acre", "lot size",
    "built in", "pool", "garage", "roof", "hvac", "kitchen", "address",
]


def check_marketing_copy(copy: str) -> ComplianceCheck:
    """Flags whether outward-facing marketing language describes the
    *contract* (fine) vs. the *property* (not fine, per §475.42 — this is
    the felony-risk check the spec calls out, not a nice-to-have)."""
    lowered = copy.lower()
    hits = [term for term in PROPERTY_DESCRIPTIVE_TERMS if term in lowered]
    if hits:
        return ComplianceCheck(
            status="blocked",
            notes=[
                f"Marketing copy describes the property itself (terms: {', '.join(hits)}), "
                f"not your contractual interest. Advertising the underlying property/address/"
                f"condition without a license is a third-degree felony under FL §475.42.",
                "Rewrite to describe the assignable contract/interest you hold, not the property.",
            ],
        )
    return ComplianceCheck(status="compliant", notes=["No property-descriptive terms found in marketing copy."])


def check_deal_ready_for_marketing(
    *, contract_is_assignable: bool, earnest_money_delivered: bool,
    fair_dealing_disclosure_given: bool,
) -> ComplianceCheck:
    """The three conditions build-spec Section 7 requires before a deal can
    be treated as 'ready': assignable contract + delivered earnest money +
    §475.278 disclosure. All three, not any one of them."""
    missing = []
    if not contract_is_assignable:
        missing.append("contract is not confirmed assignable")
    if not earnest_money_delivered:
        missing.append("earnest money deposit not yet delivered")
    if not fair_dealing_disclosure_given:
        missing.append("§475.278 fair-dealing disclosure not yet delivered")

    if missing:
        return ComplianceCheck(
            status="needs_review",
            notes=[f"Not ready for marketing: {m}." for m in missing],
        )
    return ComplianceCheck(
        status="compliant",
        notes=["Assignable contract + earnest money + §475.278 disclosure all confirmed."],
    )

"""Commercial / rental property math for the Real Estate Analyst — the
standard "is this a good buy" numbers: NOI, cap rate, cash-on-cash return,
DSCR, and the max price that hits a target cap rate. Pure math, no API.
"""
from __future__ import annotations

import json

SCHEMAS = {
    "real_estate_property_metrics": {
        "name": "real_estate_property_metrics",
        "description": (
            "Investment metrics for an income property: NOI, cap rate, annual debt service, "
            "cash flow, cash-on-cash return, DSCR, and the price that would hit a target cap rate. "
            "All money in dollars per YEAR unless noted."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "purchase_price": {"type": "number"},
                "gross_annual_rent": {"type": "number", "description": "Scheduled rent at 100% occupancy, per year."},
                "vacancy_rate": {"type": "number", "description": "e.g. 0.05 for 5%. Default 0.05."},
                "other_income": {"type": "number", "description": "Parking, laundry, etc. per year. Default 0."},
                "operating_expenses": {"type": "number", "description": "Taxes, insurance, maintenance, management, utilities, reserves — per year. Excludes mortgage."},
                "down_payment_pct": {"type": "number", "description": "e.g. 0.25. Default 0.25."},
                "interest_rate": {"type": "number", "description": "Annual, e.g. 0.07. Default 0.07."},
                "loan_years": {"type": "integer", "description": "Amortization years. Default 30."},
                "closing_costs": {"type": "number", "description": "Cash at closing beyond the down payment. Default 3% of price."},
                "target_cap_rate": {"type": "number", "description": "Optional, e.g. 0.08 — returns the max price for that cap rate."},
            },
            "required": ["purchase_price", "gross_annual_rent", "operating_expenses"],
        },
    },
}


def real_estate_property_metrics(args: dict, **kwargs) -> str:
    try:
        price = float(args["purchase_price"])
        gpr = float(args["gross_annual_rent"])
        vac = float(args.get("vacancy_rate", 0.05))
        other = float(args.get("other_income", 0))
        opex = float(args["operating_expenses"])
        down = float(args.get("down_payment_pct", 0.25))
        rate = float(args.get("interest_rate", 0.07))
        years = int(args.get("loan_years", 30))
        closing = float(args.get("closing_costs", price * 0.03))

        egi = gpr * (1 - vac) + other
        noi = egi - opex
        loan = price * (1 - down)
        r, n = rate / 12, years * 12
        monthly = loan * r / (1 - (1 + r) ** -n) if r > 0 else loan / n
        debt = monthly * 12
        cash_in = price * down + closing
        cash_flow = noi - debt
        out = {
            "effective_gross_income": round(egi, 2),
            "noi": round(noi, 2),
            "cap_rate_pct": round(noi / price * 100, 2),
            "expense_ratio_pct": round(opex / egi * 100, 1) if egi else None,
            "loan_amount": round(loan, 2),
            "monthly_payment": round(monthly, 2),
            "annual_debt_service": round(debt, 2),
            "annual_cash_flow": round(cash_flow, 2),
            "cash_invested": round(cash_in, 2),
            "cash_on_cash_pct": round(cash_flow / cash_in * 100, 2) if cash_in else None,
            "dscr": round(noi / debt, 2) if debt else None,
            "notes": "Lenders usually want DSCR >= 1.25.",
        }
        if args.get("target_cap_rate"):
            out["max_price_at_target_cap"] = round(noi / float(args["target_cap_rate"]), 0)
        return json.dumps(out)
    except Exception as e:
        return json.dumps({"error": f"Couldn't calculate: {e}"})


HANDLERS = {"real_estate_property_metrics": real_estate_property_metrics}

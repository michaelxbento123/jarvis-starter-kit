"""The ONE write the Ads Strategist may make on its own, by __OWNER__'s explicit
instruction (2026-10-14): fix the wording of an ad that Google has flagged for
a policy problem, then tell him what it did.

Guardrails, all enforced here in code (not left to the AI):
- Only responsive search ads whose approval status is DISAPPROVED or
  APPROVED_LIMITED right now (re-checked live before changing anything).
- Only replaces existing headline/description text, one-for-one. It cannot
  add/remove assets, change URLs, pins, status, budgets, bids, keywords or
  anything else.
- New text must fit Google's limits (30 chars headline, 90 description).
- Google validates the change first (validate_only); only then is it applied.
- At most MAX_FIXES_PER_DAY fixes per day across all accounts.
- Every change is logged with before/after in logs/ads_changes.jsonl, which the
  Documenter and the daily journal read.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from shared.clients.google_ads import _client
from shared.clients.google_ads_insights import account_name

LOG = Path(__file__).resolve().parents[2] / "logs" / "ads_changes.jsonl"
MAX_FIXES_PER_DAY = 5
FIXABLE = {"DISAPPROVED", "APPROVED_LIMITED"}


class PolicyFixRefused(Exception):
    pass


def fixes_today() -> int:
    if not LOG.exists():
        return 0
    today = time.strftime("%Y-%m-%d")
    return sum(1 for l in LOG.read_text().splitlines() if f'"ts": "{today}' in l and '"applied": true' in l)


def plan_replacements(headlines: list[str], descriptions: list[str], replacements: dict[str, str]):
    """Pure function: returns new headline/description lists, or raises."""
    if not replacements:
        raise PolicyFixRefused("No replacements given.")
    new_h, new_d, used = list(headlines), list(descriptions), set()
    for old, new in replacements.items():
        new = (new or "").strip()
        hit = False
        for lst, limit in ((new_h, 30), (new_d, 90)):
            for i, t in enumerate(lst):
                if t == old:
                    if not new:
                        raise PolicyFixRefused(f"Replacement for '{old}' is empty.")
                    if len(new) > limit:
                        raise PolicyFixRefused(f"'{new}' is {len(new)} characters; the limit is {limit}.")
                    lst[i] = new
                    hit = True
        if not hit:
            raise PolicyFixRefused(f"'{old}' isn't a headline or description on this ad.")
        used.add(old)
    if len(set(new_h)) != len(new_h) or len(set(new_d)) != len(new_d):
        raise PolicyFixRefused("The fix would create duplicate headlines or descriptions.")
    return new_h, new_d


def fix_ad_text(customer_id: str, ad_id: int, replacements: dict[str, str], reason: str) -> dict:
    if fixes_today() >= MAX_FIXES_PER_DAY:
        raise PolicyFixRefused(f"Daily limit of {MAX_FIXES_PER_DAY} automatic policy fixes reached.")
    client = _client()
    gas = client.get_service("GoogleAdsService")
    q = f"""SELECT ad_group_ad.ad.id, ad_group_ad.ad.type, ad_group_ad.policy_summary.approval_status,
                 ad_group_ad.ad.responsive_search_ad.headlines, ad_group_ad.ad.responsive_search_ad.descriptions,
                 campaign.name, ad_group.name
            FROM ad_group_ad WHERE ad_group_ad.ad.id = {int(ad_id)} LIMIT 1"""
    row = next((r for b in gas.search_stream(customer_id=customer_id, query=q) for r in b.results), None)
    if row is None:
        raise PolicyFixRefused(f"Ad {ad_id} not found.")
    aga = row.ad_group_ad
    status = aga.policy_summary.approval_status.name
    if status not in FIXABLE:
        raise PolicyFixRefused(f"Ad {ad_id} is {status}, not flagged for policy — not changing it.")
    if aga.ad.type_.name != "RESPONSIVE_SEARCH_AD":
        raise PolicyFixRefused("Only responsive search ads can be auto-fixed; recommend a manual fix instead.")
    rsa = aga.ad.responsive_search_ad
    old_h, old_d = list(rsa.headlines), list(rsa.descriptions)
    new_h_text, new_d_text = plan_replacements([h.text for h in old_h], [d.text for d in old_d], replacements)

    ad_service = client.get_service("AdService")
    op = client.get_type("AdOperation")
    ad = op.update
    ad.resource_name = ad_service.ad_path(customer_id, ad_id)
    for src, text in zip(old_h, new_h_text):
        a = client.get_type("AdTextAsset"); a.text = text
        if src.pinned_field:
            a.pinned_field = src.pinned_field
        ad.responsive_search_ad.headlines.append(a)
    for src, text in zip(old_d, new_d_text):
        a = client.get_type("AdTextAsset"); a.text = text
        if src.pinned_field:
            a.pinned_field = src.pinned_field
        ad.responsive_search_ad.descriptions.append(a)
    from google.api_core import protobuf_helpers
    client.copy_from(op.update_mask, protobuf_helpers.field_mask(None, ad._pb))

    entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "account": account_name(customer_id),
             "customer_id": customer_id, "campaign": row.campaign.name, "ad_group": row.ad_group.name,
             "ad_id": ad_id, "policy_status_before": status, "reason": reason,
             "changes": [{"from": o, "to": n} for o, n in replacements.items()], "applied": False}
    try:
        for validate in (True, False):
            req = client.get_type("MutateAdsRequest")
            req.customer_id = customer_id
            req.operations.append(op)
            req.validate_only = validate
            ad_service.mutate_ads(request=req)
        entry["applied"] = True
        entry["note"] = "Updated; Google re-reviews the ad, usually within a business day."
    except Exception as e:
        entry["error"] = str(e)[:500]
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")
    return entry


def read_changes(since: float = 0, until: float | None = None) -> list[dict]:
    if not LOG.exists():
        return []
    out = []
    for l in LOG.read_text().splitlines():
        try:
            e = json.loads(l)
            t = time.mktime(time.strptime(e["ts"], "%Y-%m-%d %H:%M:%S"))
        except Exception:
            continue
        if t >= since and (until is None or t < until):
            out.append(e)
    return out

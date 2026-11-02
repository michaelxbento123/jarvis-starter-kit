"""Executive Assistant brain for email — __OWNER__'s priorities, bill amounts,
his flights, and safe tidying. Shared by the Executive Assistant's tools
(hermes-plugins/jarvis/tools_email_triage.py) and the bridge's urgent-email
watcher (bridge/jarvis_bridge/email_watch.py).

The owner's rules:
- Top priority: their bills (with the amount), the "priority people" from setup
  (kit/settings.json -> executive_assistant -> personal -> priority_people),
  and airline emails about THEIR flights (not fare sales).
- Tidy on its own: archive promotions and label by category. Archive only —
  never delete; everything stays findable (Gmail label "Jarvis/Archived
  promos"; iCloud "Archive" folder).
Override the VIP list with JARVIS_VIP_SENDERS="a@b.com,First Last,...".
"""
from __future__ import annotations

import email
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACTION_LOG = ROOT / "logs" / "email_actions.jsonl"

def _default_vips() -> list[str]:
    """Priority people from setup (names or email addresses)."""
    from shared import kit
    v = kit.personal("executive_assistant", "priority_people", [])
    if isinstance(v, str):
        v = [x.strip() for x in v.split(",")]
    return [x for x in v if x]

AIRLINE_DOMAINS = [
    "delta.com", "aa.com", "united.com", "southwest.com", "luv.southwest.com", "jetblue.com",
    "spirit.com", "flyfrontier.com", "alaskaair.com", "allegiantair.com", "hawaiianairlines.com",
    "suncountry.com", "breezeairways.com", "aircanada.com", "westjet.com", "britishairways.com",
    "ba.com", "lufthansa.com", "airfrance.fr", "klm.com", "emirates.com", "qatarairways.com",
    "tap.pt", "flytap.com", "iberia.com", "aerlingus.com", "virginatlantic.com", "copaair.com",
    "aeromexico.com", "latam.com", "avianca.com", "turkishairlines.com",
    "expedia.com", "priceline.com", "kayak.com", "orbitz.com", "travelocity.com", "hopper.com",
]
FLIGHT_TERMS = re.compile(r"itinerary|confirmation|boarding pass|check[- ]?in|flight (status|update|change|delay|cancel)|"
                          r"your flight|cancell?ed|delayed|rebook|new departure|"
                          r"gate|departure|depart|your trip|reservation|e-?ticket|seat|schedule change|receipt for your (trip|flight)", re.I)
FLIGHT_URGENT = re.compile(r"delay|cancel|gate change|schedule change|time change|check[- ]?in (now|is open)|boarding|missed connection|rebook", re.I)
TRAVEL_PROMO = re.compile(r"sale|deal|% off|fares? (from|as low)|miles offer|earn [\d,]+ (bonus )?miles|credit card|"
                          r"sweepstakes|newsletter|getaway|vacation packages|limited time|book now and", re.I)
BILL_TERMS = re.compile(r"\b(your (new )?bill|bill is (ready|available)|statement (is )?(ready|available)|e-?statement|amount due|"
                        r"payment due|balance due|invoice|autopay|payment reminder|due date|minimum payment|past due|"
                        r"upcoming payment|payment is due)\b", re.I)
RECEIPT_TERMS = re.compile(r"payment (received|confirmation|successful|posted)|thank you for your payment|we received your payment", re.I)
PROMO_HINTS = re.compile(r"newsletter|deals?|offers?|% off|sale|promo|coupon|discount|limited time|exclusive|"
                         r"new arrivals|shop now|webinar|digest|weekly|no-?reply@.*(marketing|news|promo)", re.I)


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()


def vips() -> list[str]:
    raw = os.environ.get("JARVIS_VIP_SENDERS")
    return [v.strip() for v in raw.split(",") if v.strip()] if raw else _default_vips()


def _domain(sender: str) -> str:
    m = re.search(r"@([\w.-]+)", sender or "")
    return m.group(1).lower() if m else ""


# ---- __OWNER__'s priority types (2026-10-14) ------------------------------------------------
# 1 events in his area (with cost)   2 bills to pay   3 people he has a
# history with   4 the social page stats/info -> handed to the Social Media Manager   5 replies
# to his job applications   6 your website: urgent site issues or sales   7 a real person
# reaching out (rules shortlist "maybe_person"; the Coordinator decides if it's worth showing)
# 8 his booked flights: check-in, updates, delays, cancellations (never fare sales).

SOCIAL_ACCOUNT = os.environ.get("JARVIS_SOCIAL_EMAIL_ACCOUNT", "social")       # the email account used for the social page (optional)


class _LocalArea:
    """Matches the owner's area from setup (executive_assistant -> personal -> home_area, e.g. "Austin, Texas")."""
    def search(self, text: str):
        from shared import kit
        area = kit.personal("executive_assistant", "home_area", "")
        words = [w.strip().lower() for w in re.split(r"[,;/]", area or "") if len(w.strip()) > 2]
        t = (text or "").lower()
        return next((w for w in words if w in t), None)


LOCAL_AREA = _LocalArea()
EVENT_TERMS = re.compile(r"\b(events?|festival|fair|concert|live music|tickets?|expo|meetup|parade|fireworks|"
                         r"tournament|5k|car show|market|show|workshop|grand opening|night out|comedy|open house)\b", re.I)
_COST = re.compile(r"\$\s?\d[\d,]*(?:\.\d{2})?|\bfree\b", re.I)
HERNANDO = re.compile(r"(?!x)x")   # Starter Kit: no built-in local utility; bills are found by BILL_TERMS
JOB_DOMAINS = ("greenhouse.io", "lever.co", "myworkday.com", "workday.com", "icims.com", "smartrecruiters.com",
               "ashbyhq.com", "jobvite.com", "bamboohr.com", "taleo.net", "successfactors.com", "indeed.com",
               "indeedemail.com", "linkedin.com", "ziprecruiter.com", "dice.com", "usajobs.gov", "governmentjobs.com",
               "neogov.com", "paylocity.com", "adp.com", "ultipro.com", "rippling.com", "breezy.hr", "workable.com")
JOB_REPLY = re.compile(r"thank you for (applying|your application|your interest in)|your application (for|to|has|was|is)|"
                       r"application (received|status|update)|\binterview\b|next steps|move forward|"
                       r"not (be )?moving forward|other candidates|your candidacy|offer letter|job offer|assessment|"
                       r"background check|we reviewed your", re.I)
JOB_URGENT = re.compile(r"\binterview\b|next steps|move forward|offer|assessment|background check|schedule a (call|time)", re.I)
JOB_ALERTS = re.compile(r"job alert|jobs you may|recommended jobs|new jobs for you|jobs (near|matching)|is hiring|apply now", re.I)
SITE_DOMAINS = ("stripe.com", "paypal.com", "squareup.com", "shopify.com", "cloudflare.com",
                "pinestatesites.com", "affirm.com", "klarna.com", "shippo.com", "shipstation.com", "ups.com", "fedex.com", "usps.com")
SALE = re.compile(r"new order|order #|order number|you('ve| have)? (got|received) (a |an )?(new )?(order|payment|sale)|"
                  r"payment (from|received)|you received|sold|purchase(d)?|checkout completed|payout", re.I)
SITE_URGENT = re.compile(r"dispute|chargeback|refund request|payment failed|failed payment|suspend|expir|ssl|"
                         r"domain|security alert|action required|account (on hold|restricted|limited)|outage|down\b|"
                         r"verify your|compliance|tax form", re.I)
BULK_SENDER = re.compile(r"no-?reply|do-?not-?reply|notifications?@|newsletter|marketing|mailer|news@|info@|hello@|"
                         r"support@|team@|updates?@|alerts?@|digest|bounce", re.I)


def _addr(sender: str) -> str:
    m = re.search(r"[\w.+'-]+@[\w.-]+", sender or "")
    return m.group(0).lower() if m else ""


_CORR: dict = {}


def correspondents() -> set[str]:
    """Email addresses __OWNER__ has actually written to in the past year (from his Sent mail),
    cached for a day in data/correspondents.json. "People I have a history of interacting with"."""
    p = ROOT / "data" / "correspondents.json"
    if _CORR.get("at", 0) > time.time() - 3600:
        return _CORR["set"]
    try:
        d = json.loads(p.read_text())
        if d.get("at", 0) > time.time() - 86400:
            _CORR.update(at=time.time(), set=set(d["addresses"]))
            return _CORR["set"]
    except Exception:
        pass
    addrs: set[str] = set()
    try:
        from shared import state_store
        from shared.clients import gmail
        mine = set()
        for a in state_store.list_gmail_accounts():
            mine.add(a.email_address.lower())
            try:
                svc = gmail._service_for_account(a.account_id)
                r = svc.users().messages().list(userId="me", q="in:sent newer_than:365d", maxResults=150).execute()
                for m in r.get("messages", []):
                    msg = svc.users().messages().get(userId="me", id=m["id"], format="metadata",
                                                      metadataHeaders=["To", "Cc"]).execute()
                    for h in msg["payload"].get("headers", []):
                        addrs.update(x.lower() for x in re.findall(r"[\w.+'-]+@[\w.-]+", h.get("value", "")))
            except Exception:
                continue
        addrs -= mine
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps({"at": time.time(), "addresses": sorted(addrs)}))
    except Exception:
        pass
    _CORR.update(at=time.time(), set=addrs)
    return addrs


NEWSLETTER = re.compile(r"newsletter|insider|digest|weekly|monthly|round-?up|this week|this weekend|this month|upcoming|"
                        r"what'?s (happening|on|new)|calendar of events|don'?t miss|happening (at|in|this)|events? (calendar|guide)|catch the", re.I)
MY_TICKETS = re.compile(r"your (order|tickets?|reservation|booking|registration)|order (confirm|#|number)|confirmation|"
                        r"you'?re (registered|going|confirmed)|thanks? for (your (order|purchase|registration)|registering)|receipt|e-?tickets?", re.I)


def is_newsletter(msg: dict) -> bool:
    """A mass mailing (aquarium/venue/TV newsletters listing events) — not __OWNER__'s own tickets or bookings."""
    sender, subject, snippet = msg.get("sender", ""), msg.get("subject", ""), msg.get("snippet", "")
    if MY_TICKETS.search(f"{subject} {snippet}"):
        return False
    bulk = bool(msg.get("list_unsubscribe")) or bool(BULK_SENDER.search(sender)) or "CATEGORY_PROMOTIONS" in (msg.get("labels") or [])
    return bulk and (bool(NEWSLETTER.search(f"{sender} {subject}")) or "CATEGORY_PROMOTIONS" in (msg.get("labels") or [])
                     or bool(re.search(r"@(e?mail|news|newsletter|marketing|info|em|e)\.", sender, re.I)))


def _event_cost(text: str) -> str | None:
    costs = _COST.findall(text or "")
    if not costs:
        return None
    amounts = list(dict.fromkeys(c.replace(" ", "") for c in costs if c.lower() != "free"))[:3]
    has_free = any(c.lower() == "free" for c in costs)
    if amounts:
        return ", ".join(amounts) + (" (some free)" if has_free else "")
    return "free"


def classify(msg: dict) -> dict:
    """msg: account, sender, subject, snippet, labels (Gmail, optional), list_unsubscribe (bool).
    Returns {category, urgent, why}. Categories, in priority order:
      social (the social page's inbox -> Social Media Manager), website, job, bill, receipt,
      person, flight, event, maybe_person, promo, other."""
    sender, subject, snippet = msg.get("sender", ""), msg.get("subject", ""), msg.get("snippet", "")
    text = f"{subject} {snippet}"
    dom, addr = _domain(sender), _addr(sender)
    labels = msg.get("labels") or []
    if msg.get("account") == SOCIAL_ACCOUNT:
        return {"category": "social", "urgent": False, "why": "social page inbox — for the Social Media Manager"}
    # marketing mail from payment companies (news.paypal.com etc.) isn't a website order or problem
    site_sender = any(dom == d or dom.endswith("." + d) for d in SITE_DOMAINS) and \
        not re.match(r"(news|email|e|mail|mailer|promo|promotions|marketing|offers|info|hello|go)\.", dom or "")
    from shared import kit as _kit
    _site = (_kit.personal("executive_assistant", "my_website", "") or "").lower().replace("https://", "").replace("http://", "").strip("/ ")
    if _site and (site_sender or _site in f"{sender} {text}".lower()) and (SALE.search(text) or SITE_URGENT.search(text)):
        urgent = bool(SITE_URGENT.search(text))
        return {"category": "website", "urgent": urgent,
                "why": f"{_site} — needs attention" if urgent else f"{_site} sale"}
    # Oct 22: a reply from a company __OWNER__ applied to (Career Agent's tracker) is always priority
    try:
        from shared import job_hunt as _jh
        _m = _jh.match_reply(sender, subject, snippet)
    except Exception:
        _m = None
    if _m and not JOB_ALERTS.search(text):
        try:
            _jh.note_reply(_m, sender, subject)
        except Exception:
            pass
        return {"category": "job", "urgent": _m["status"] in ("interview", "offer"),
                "why": f"reply from {_m['company']} about your {_m['title']} application (applied {_m['applied']}) — {_m['status']}"}
    job_sender = any(dom == d or dom.endswith("." + d) for d in JOB_DOMAINS)
    if JOB_REPLY.search(text) and not JOB_ALERTS.search(text) and (job_sender or not msg.get("list_unsubscribe")):
        return {"category": "job", "urgent": bool(JOB_URGENT.search(text)), "why": "reply about a job application"}
    if RECEIPT_TERMS.search(text):
        return {"category": "receipt", "urgent": False, "why": "payment receipt"}
    if HERNANDO.search(f"{sender} {text}") or (BILL_TERMS.search(text) and not PROMO_HINTS.search(subject)):
        return {"category": "bill", "urgent": False, "why": "bill or invoice to pay"}
    fs = _fold(sender)
    if any(_fold(v) in fs for v in vips()) or (addr and addr in correspondents()):
        return {"category": "person", "urgent": True, "why": "someone you've emailed with before"}
    # 8: a flight he has already booked (check-in, updates, delays, cancellations) — never fare sales
    if any(dom == d or dom.endswith("." + d) for d in AIRLINE_DOMAINS) and FLIGHT_TERMS.search(text) \
            and not TRAVEL_PROMO.search(f"{subject} {snippet}"):
        return {"category": "flight", "urgent": bool(FLIGHT_URGENT.search(text)), "why": f"your flight ({dom})"}
    if EVENT_TERMS.search(text) and LOCAL_AREA.search(f"{text} {sender}") and is_newsletter(msg):
        # __OWNER__, Oct 22: newsletters that list events (e.g. the Florida Aquarium's "Aquarium Insider") are NOT priority
        # local events and don't become calendar suggestions.
        return {"category": "promo", "urgent": False, "why": "newsletter listing events (not priority)"}
    if EVENT_TERMS.search(text) and LOCAL_AREA.search(f"{text} {sender}"):
        cost = _event_cost(text)
        return {"category": "event", "urgent": False, "why": "event near you" + (f" — {cost}" if cost else ""),
                "cost": cost}
    if not msg.get("list_unsubscribe") and not BULK_SENDER.search(sender) and "CATEGORY_PROMOTIONS" not in labels \
            and "CATEGORY_SOCIAL" not in labels and "CATEGORY_UPDATES" not in labels:
        return {"category": "maybe_person", "urgent": False, "why": "looks like a real person (check)"}
    if "CATEGORY_PROMOTIONS" in labels or (msg.get("list_unsubscribe") and PROMO_HINTS.search(f"{sender} {subject}")):
        return {"category": "promo", "urgent": False, "why": "promotion/newsletter"}
    return {"category": "other", "urgent": False, "why": ""}


PRIORITY_CATEGORIES = ("event", "bill", "person", "social", "job", "website", "maybe_person", "flight")

# the social page inbox: likes, comments, follows and profile views are NOT priority (__OWNER__, Oct 22) — they're
# for the Social Media Manager. Only these are worth __OWNER__'s attention:
SOCIAL_IMPORTANT = re.compile(r"partner|collab|sponsor|brand deal|business inquir|creator (rewards|fund|program|marketplace)|"
                              r"payout|payment|monetiz|earning|violat|copyright|removed|restrict|banned|suspend|appeal|"
                              r"security|password|verif|log-?in|sign-?in attempt|account (is )?(at risk|locked|disabled)", re.I)


def is_priority(c: dict, msg: dict) -> bool:
    """Should this email count as priority on the Coordinator card?"""
    cat = c.get("category")
    if cat == "social":
        return bool(SOCIAL_IMPORTANT.search(f"{msg.get('subject', '')} {msg.get('snippet', '')}"))
    return cat in PRIORITY_CATEGORIES and cat != "maybe_person"


_AMOUNT_NEAR = re.compile(r"(amount due|total (amount )?due|balance due|new balance|statement balance|payment amount|"
                          r"minimum payment( due)?|amount of|total)[^$\n]{0,40}\$\s?([\d,]+\.\d{2})", re.I)
_ANY_AMOUNT = re.compile(r"\$\s?([\d,]+\.\d{2})")
_DUE = re.compile(r"(due(?: date)?(?: on| by)?:?\s*)((?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{1,2}(?:,? \d{4})?|\d{1,2}/\d{1,2}(?:/\d{2,4})?)", re.I)


def bill_details(body: str) -> dict:
    m = _AMOUNT_NEAR.search(body or "")
    amount = m.group(3) if m else None
    if not amount:
        m2 = _ANY_AMOUNT.search(body or "")
        amount = m2.group(1) if m2 else None
    d = _DUE.search(body or "")
    return {"amount": f"${amount}" if amount else "amount not found in email",
            "due": d.group(2) if d else None}


def _parse_due(due: str | None):
    if not due:
        return None
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y", "%m/%d/%Y", "%m/%d/%y", "%b. %d, %Y"):
        try:
            return datetime.strptime(due.replace("Sept", "Sep"), fmt)
        except ValueError:
            continue
    for fmt in ("%b %d", "%B %d", "%m/%d"):
        try:
            d = datetime.strptime(due, fmt).replace(year=datetime.now().year)
            return d
        except ValueError:
            continue
    return None


def due_soon(due: str | None, days: int = 3) -> bool:
    d = _parse_due(due)
    return bool(d and datetime.now() - timedelta(days=1) <= d <= datetime.now() + timedelta(days=days))


# ---- fetching across accounts -------------------------------------------

def _gmail_recent(account_id: str, days: int, limit: int) -> list[dict]:
    from shared.clients import gmail
    svc = gmail._service_for_account(account_id)
    resp = svc.users().messages().list(userId="me", q=f"in:inbox newer_than:{days}d", maxResults=limit).execute()
    out = []
    for m in resp.get("messages", []):
        msg = svc.users().messages().get(userId="me", id=m["id"], format="metadata",
                                          metadataHeaders=["From", "Subject", "Date", "List-Unsubscribe"]).execute()
        h = {x["name"].lower(): x["value"] for x in msg["payload"]["headers"]}
        out.append({"provider": "gmail", "account": account_id, "id": msg["id"], "sender": h.get("from", ""),
                    "subject": h.get("subject", ""), "date": h.get("date", ""), "snippet": msg.get("snippet", ""),
                    "labels": msg.get("labelIds", []), "unread": "UNREAD" in msg.get("labelIds", []),
                    "list_unsubscribe": "list-unsubscribe" in h})
    return out


def _imap_recent(account_id: str, days: int, limit: int) -> list[dict]:
    from shared.clients import mailbox
    acct = mailbox._get_account(account_id)
    conn = mailbox._imap_connect(acct)
    try:
        conn.select("INBOX", readonly=True)
        since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
        st, data = conn.uid("search", None, f'(SINCE "{since}")')
        uids = data[0].split()[-limit:] if st == "OK" and data and data[0] else []
        out = []
        for uid in reversed(uids):
            st, md = conn.uid("fetch", uid, "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE LIST-UNSUBSCRIBE)] BODY.PEEK[TEXT]<0.400>)")
            if st != "OK" or not md or md[0] is None:
                continue
            hdr, snippet, flags = None, "", ""
            for part in md:
                if isinstance(part, tuple):
                    if b"HEADER" in part[0]:
                        hdr = email.message_from_bytes(part[1])
                        flags = part[0].decode(errors="ignore")
                    elif b"TEXT" in part[0]:
                        snippet = re.sub(r"\s+", " ", part[1].decode("utf-8", errors="replace"))[:200]
            if hdr is None:
                continue
            out.append({"provider": "mailbox", "account": account_id, "id": uid.decode(),
                        "sender": mailbox._decode(hdr.get("From")), "subject": mailbox._decode(hdr.get("Subject")),
                        "date": mailbox._decode(hdr.get("Date")), "snippet": snippet,
                        "unread": "\\Seen" not in flags, "list_unsubscribe": hdr.get("List-Unsubscribe") is not None})
        return out
    finally:
        conn.logout()


def _body(m: dict) -> str:
    if m["provider"] == "gmail":
        from shared.clients import gmail
        return gmail.get_message(m["account"], m["id"]).get("body", "")
    from shared.clients import mailbox
    return mailbox.get_message(m["account"], m["id"]).get("body", "")


def fetch_recent(days: int = 1, limit_per_account: int = 40) -> tuple[list[dict], list[str]]:
    from shared import state_store
    msgs, errors = [], []
    for a in state_store.list_gmail_accounts():
        try:
            msgs += _gmail_recent(a.account_id, days, limit_per_account)
        except Exception as e:
            errors.append(f"Gmail {a.account_id}: {e}"[:200])
    for a in state_store.list_mailbox_accounts():
        try:
            msgs += _imap_recent(a.account_id, days, limit_per_account)
        except Exception as e:
            errors.append(f"{a.account_id}: {e}"[:200])
    return msgs, errors


def triage(days: int = 1, limit_per_account: int = 40, with_bill_amounts: bool = True) -> dict:
    msgs, errors = fetch_recent(days, limit_per_account)
    groups: dict = {}
    for m in msgs:
        c = classify(m)
        item = {"account": m["account"], "id": m["id"], "from": m["sender"], "subject": m["subject"],
                "date": m["date"], "unread": m.get("unread"), "snippet": m["snippet"][:200], "why": c["why"],
                "urgent": c["urgent"]}
        if c.get("cost"):
            item["cost"] = c["cost"]
        if c["category"] == "bill" and with_bill_amounts:
            try:
                item.update(bill_details(_body(m)))
                item["due_within_3_days"] = due_soon(item.get("due"))
            except Exception as e:
                item["amount"] = f"couldn't open email ({e.__class__.__name__})"
        groups.setdefault(c["category"], []).append(item)
    g = lambda k: groups.get(k, [])
    return {"window_days": days, "checked": len(msgs),
            "1_events_near_you": g("event"),
            "2_bills_to_pay": g("bill"),
            "3_people_you_know": g("person"),
            "4_for_social_media_manager": {"count": len(g("social")), "subjects": [x["subject"][:90] for x in g("social")][:10],
                                           "note": "Don't report these yourself — the Social Media Manager reads them (social_inbox)."},
            "5_job_replies": g("job"),
            "6_website": g("website"),
            "7_maybe_real_people": g("maybe_person")[:15],
            "8_your_flights": g("flight"),
            "low_priority": {"payment_receipts": len(g("receipt")),
                             "other": len(g("other")), "promotions": len(g("promo"))},
            "errors": errors}


def social_inbox(days: int = 2, limit: int = 30) -> dict:
    """Emails in the social page inbox (TikTok, YouTube, Zernio...) with full text, for the Social Media Manager."""
    from shared import state_store
    out, errors = [], []
    for a in state_store.list_gmail_accounts():
        if a.account_id != SOCIAL_ACCOUNT:
            continue
        try:
            for m in _gmail_recent(a.account_id, days, limit):
                try:
                    body = _body(m)[:2500]
                except Exception:
                    body = m["snippet"]
                out.append({"from": m["sender"], "subject": m["subject"], "date": m["date"], "text": body})
        except Exception as e:
            errors.append(str(e)[:200])
    return {"emails": out, "errors": errors}


# ---- tidying (archive promos + labels) ------------------------------------

LABELS = {"person": "Jarvis/Priority", "job": "Jarvis/Priority", "website": "Jarvis/Priority",
          "bill": "Jarvis/Bills", "event": "Jarvis/Events", "flight": "Jarvis/Flights",
          "promo": "Jarvis/Archived promos"}


def _gmail_label_ids(svc) -> dict:
    existing = {l["name"]: l["id"] for l in svc.users().labels().list(userId="me").execute().get("labels", [])}
    for name in LABELS.values():
        if name not in existing:
            existing[name] = svc.users().labels().create(userId="me", body={
                "name": name, "labelListVisibility": "labelShow", "messageListVisibility": "show"}).execute()["id"]
    return existing


def _log(entry: dict) -> None:
    ACTION_LOG.parent.mkdir(exist_ok=True)
    with open(ACTION_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def tidy(days: int = 2, max_actions: int = 100) -> dict:
    """Label priority/bill/event/flight emails and archive promotions. Archive only, never deletes.
    The social page inbox is left alone (the Social Media Manager reads it)."""
    from shared.clients import gmail, mailbox
    msgs, errors = fetch_recent(days, 60)
    done = {"labeled": 0, "archived": 0}
    by_acct: dict = {}
    for m in msgs:
        by_acct.setdefault((m["provider"], m["account"]), []).append(m)
    for (prov, acct), items in by_acct.items():
        if acct == SOCIAL_ACCOUNT:
            continue
        try:
            if prov == "gmail":
                svc = gmail._service_for_account(acct)
                ids = _gmail_label_ids(svc)
                for m in items:
                    if sum(done.values()) >= max_actions:
                        break
                    c = classify(m)["category"]
                    if c not in LABELS or ids[LABELS[c]] in (m.get("labels") or []):
                        continue
                    body = {"addLabelIds": [ids[LABELS[c]]]}
                    if c == "promo":
                        body["removeLabelIds"] = ["INBOX"]
                    svc.users().messages().modify(userId="me", id=m["id"], body=body).execute()
                    done["archived" if c == "promo" else "labeled"] += 1
                    _log({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "account": acct, "action": "archive" if c == "promo" else "label",
                          "label": LABELS[c], "from": m["sender"][:80], "subject": m["subject"][:120]})
            else:
                acc = mailbox._get_account(acct)
                promos = [m for m in items if classify(m)["category"] == "promo"]
                if not promos:
                    continue
                conn = mailbox._imap_connect(acc)
                try:
                    conn.select("INBOX")
                    for m in promos:
                        if sum(done.values()) >= max_actions:
                            break
                        st, _ = conn.uid("MOVE", m["id"], "Archive")
                        if st != "OK":
                            st, _ = conn.uid("COPY", m["id"], "Archive")
                            if st == "OK":
                                conn.uid("STORE", m["id"], "+FLAGS", "(\\Deleted)")
                                conn.expunge()
                        if st == "OK":
                            done["archived"] += 1
                            _log({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "account": acct, "action": "archive",
                                  "label": "Archive folder", "from": m["sender"][:80], "subject": m["subject"][:120]})
                finally:
                    conn.logout()
        except Exception as e:
            errors.append(f"{acct}: {e}"[:200])
    return {**done, "errors": errors,
            "where_to_find": "Gmail: label 'Jarvis/Archived promos'. iCloud: Archive folder. Nothing was deleted."}


def read_actions(since: float = 0, until: float | None = None) -> list[dict]:
    if not ACTION_LOG.exists():
        return []
    out = []
    for l in ACTION_LOG.read_text().splitlines():
        try:
            e = json.loads(l)
            t = time.mktime(time.strptime(e["ts"], "%Y-%m-%d %H:%M:%S"))
        except Exception:
            continue
        if t >= since and (until is None or t < until):
            out.append(e)
    return out


# ---- delete on request: find, then move to Trash (recoverable ~30 days). Only when __OWNER__ asks. ----

def find(sender: str = "", subject: str = "", days: int = 90, limit: int = 50) -> dict:
    """Search every connected inbox by sender and/or subject words. Read-only."""
    from shared import state_store
    from shared.clients import gmail, mailbox
    if not (sender or subject):
        raise ValueError("Give a sender or subject to search for.")
    out, errors = [], []
    q = f"in:inbox newer_than:{int(days)}d" + (f' from:("{sender}")' if sender else "") + (f' subject:("{subject}")' if subject else "")
    for a in state_store.list_gmail_accounts():
        try:
            svc = gmail._service_for_account(a.account_id)
            resp = svc.users().messages().list(userId="me", q=q, maxResults=limit).execute()
            for m in resp.get("messages", []):
                msg = svc.users().messages().get(userId="me", id=m["id"], format="metadata",
                                                  metadataHeaders=["From", "Subject", "Date"]).execute()
                h = {x["name"].lower(): x["value"] for x in msg["payload"]["headers"]}
                out.append({"account": a.account_id, "provider": "gmail", "id": msg["id"], "from": h.get("from", ""),
                            "subject": h.get("subject", ""), "date": h.get("date", ""), "snippet": msg.get("snippet", "")[:200]})
        except Exception as e:
            errors.append(f"Gmail {a.account_id}: {e}"[:200])
    since = (datetime.now() - timedelta(days=int(days))).strftime("%d-%b-%Y")
    for a in state_store.list_mailbox_accounts():
        try:
            acc = mailbox._get_account(a.account_id)
            conn = mailbox._imap_connect(acc)
            try:
                conn.select("INBOX", readonly=True)
                crit = f'(SINCE "{since}"' + (f' FROM "{sender}"' if sender else "") + (f' SUBJECT "{subject}"' if subject else "") + ")"
                st, data = conn.uid("search", None, crit)
                uids = data[0].split()[-limit:] if st == "OK" and data and data[0] else []
                for u in uids:
                    st, md = conn.uid("fetch", u, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                    import email as _em
                    hm = _em.message_from_bytes(md[0][1]) if st == "OK" and md and md[0] else {}
                    out.append({"account": a.account_id, "provider": "imap", "id": u.decode(),
                                "from": mailbox._decode(hm.get("From")), "subject": mailbox._decode(hm.get("Subject")),
                                "date": hm.get("Date", ""), "snippet": ""})
            finally:
                conn.logout()
        except Exception as e:
            errors.append(f"{a.account_id}: {e}"[:200])
    return {"found": len(out), "emails": out, "errors": errors}


def trash(items: list[dict], reason: str = "") -> dict:
    """Move the given emails (from find) to Trash. Recoverable for about 30 days. Max 100 per call."""
    from shared.clients import gmail, mailbox
    from shared import state_store
    gmail_ids = {a.account_id for a in state_store.list_gmail_accounts()}
    done, errors = [], []
    for it in (items or [])[:100]:
        acct, mid = it.get("account"), str(it.get("id") or "")
        if not acct or not mid:
            continue
        try:
            if acct in gmail_ids:
                svc = gmail._service_for_account(acct)
                h = {x["name"].lower(): x["value"] for x in svc.users().messages().get(
                    userId="me", id=mid, format="metadata", metadataHeaders=["From", "Subject"]).execute()["payload"]["headers"]}
                gmail.trash_message(acct, mid)
            else:
                h = {"from": it.get("from", ""), "subject": it.get("subject", "")}
                mailbox.delete_message(acct, mid)
            done.append({"account": acct, "from": h.get("from", "")[:80], "subject": h.get("subject", "")[:120]})
            _log({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "account": acct, "action": "trash", "label": "Trash",
                  "from": h.get("from", "")[:80], "subject": h.get("subject", "")[:120], "reason": reason[:200]})
        except Exception as e:
            errors.append(f"{acct} {mid}: {e}"[:200])
    return {"moved_to_trash": len(done), "emails": done, "errors": errors,
            "where_to_find": "Trash in each inbox — recoverable for about 30 days, then the provider empties it."}

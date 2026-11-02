"""Executive Assistant's inbox tools: priority triage across every connected
inbox (with bill amounts and __OWNER__'s flights) and safe tidying (archive
promotions + category labels, never delete). Logic lives in
shared/email_triage.py so the bridge's urgent-email watcher uses the same rules.
"""
from __future__ import annotations

import json

from shared import email_triage as et

SCHEMAS = {
    "email_triage": {
        "name": "email_triage",
        "description": ("Check every connected inbox (Gmail and iCloud) and sort recent mail into __OWNER__'s 8 priority "
                        "types: 1 events near him (with cost), 2 bills to pay (amount + due date), "
                        "3 people he has emailed with before, 4 the social page inbox (count only — the Social Media "
                        "Manager handles those), 5 replies to his job applications, 6 your website sales or urgent "
                        "site issues, 7 possible real people reaching out (you judge which are worth his time), 8 his "
                        "booked flights (check-in, updates, delays, cancellations). Plus low-priority counts."),
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "How many days back. Default 1."}}},
    },
    "email_tidy": {
        "name": "email_tidy",
        "description": ("Tidy the inboxes: label priority emails (Gmail labels Jarvis/Priority, Jarvis/Bills, "
                        "Jarvis/Events, Jarvis/Flights) and archive promotions (Gmail label 'Jarvis/Archived promos'; iCloud Archive folder). "
                        "Never deletes. Allowed without asking."),
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "How many days back. Default 2."}}},
    },
    "email_find": {
        "name": "email_find",
        "description": ("Search every connected inbox (Gmail and iCloud) by sender and/or subject words, e.g. sender "
                        "'zernio'. Read-only. Returns each email's account, id, from, subject, date and a snippet."),
        "parameters": {"type": "object", "properties": {
            "sender": {"type": "string", "description": "Name, address or domain of the sender, e.g. 'zernio'."},
            "subject": {"type": "string", "description": "Words in the subject."},
            "days": {"type": "integer", "description": "How far back. Default 90."}}},
    },
    "email_trash": {
        "name": "email_trash",
        "description": ("Move emails to Trash (recoverable for about 30 days — not a permanent delete). ONLY use when "
                        "__OWNER__'s request explicitly asks to delete those emails. First use email_find, apply any "
                        "conditions he gave (e.g. 'unless they're about account issues'), and pass only the ones to delete."),
        "parameters": {"type": "object", "properties": {
            "emails": {"type": "array", "items": {"type": "object", "properties": {
                "account": {"type": "string"}, "id": {"type": "string"},
                "from": {"type": "string"}, "subject": {"type": "string"}}, "required": ["account", "id"]},
                "description": "The emails to delete, copied from email_find (account and id)."},
            "reason": {"type": "string", "description": "__OWNER__'s instruction, in a few words."}},
            "required": ["emails", "reason"]},
    },
    "social_inbox": {
        "name": "social_inbox",
        "description": ("Emails in the social page's inbox (if one is set up) from the last few days with "
                        "their full text — TikTok, YouTube, Zernio notices, stats, payout and account info."),
        "parameters": {"type": "object", "properties": {
            "days": {"type": "integer", "description": "How many days back. Default 2."}}},
    },
}


def social_inbox(args: dict, **kwargs) -> str:
    try:
        return json.dumps(et.social_inbox(int(args.get("days") or 2)), default=str)
    except Exception as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})


def email_triage(args: dict, **kwargs) -> str:
    try:
        return json.dumps(et.triage(int(args.get("days") or 1)), default=str)
    except Exception as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})


def email_tidy(args: dict, **kwargs) -> str:
    try:
        return json.dumps(et.tidy(int(args.get("days") or 2)))
    except Exception as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})


def email_find(args: dict, **kwargs) -> str:
    try:
        return json.dumps(et.find(args.get("sender") or "", args.get("subject") or "", int(args.get("days") or 90)), default=str)
    except Exception as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})


def email_trash(args: dict, **kwargs) -> str:
    try:
        return json.dumps(et.trash(args.get("emails") or [], args.get("reason") or ""), default=str)
    except Exception as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})


HANDLERS = {"email_triage": email_triage, "email_tidy": email_tidy, "social_inbox": social_inbox,
            "email_find": email_find, "email_trash": email_trash}

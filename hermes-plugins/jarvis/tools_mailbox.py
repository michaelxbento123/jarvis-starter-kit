"""Mailbox toolset — non-Gmail email (iCloud, personal Outlook, or any
IMAP/SMTP provider), added alongside the Gmail toolset rather than merged
into it since the underlying protocols/capabilities genuinely differ (no
Gmail-style search syntax, drafts are a folder APPEND). When asked to
check "all my email," call both gmail_list_important and
mailbox_list_important — they write into the same Inbox panel either way.

Same known-senders/keywords importance heuristic as Gmail, shared here by
importing it rather than duplicating — see tools_gmail.py.
"""
from __future__ import annotations

import json
import time

from shared import state_store
from shared.clients import mailbox
from shared.models import InboxMessage, PendingApproval

from .tools_gmail import _importance

SCHEMAS = {
    "mailbox_list_accounts": {
        "name": "mailbox_list_accounts",
        "description": "List which non-Gmail mailboxes (iCloud, Outlook, etc.) are connected. Call this if unsure which account to use, or if asked what's connected.",
        "parameters": {"type": "object", "properties": {}},
    },
    "mailbox_list_important": {
        "name": "mailbox_list_important",
        "description": (
            "List recent messages from a non-Gmail mailbox (iCloud/Outlook/etc.), "
            "flagging which look important based on known senders and keywords. "
            "Refreshes the Inbox panel in the UI. Omit `account` to check every "
            "connected non-Gmail mailbox at once."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {
                    "type": "string",
                    "description": "A connected mailbox account id (see mailbox_list_accounts). Omit to check all.",
                },
                "unseen_only": {
                    "type": "boolean",
                    "description": "Defaults to true (only unread messages).",
                },
            },
        },
    },
    "mailbox_draft_reply": {
        "name": "mailbox_draft_reply",
        "description": (
            "Save a reply as a draft in the mailbox's Drafts folder (does NOT "
            "send it). Read the draft body back to the user and ask for "
            "confirmation before calling mailbox_request_send."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string", "description": "Which connected mailbox to draft from."},
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["account", "to", "subject", "body"],
        },
    },
    "mailbox_request_send": {
        "name": "mailbox_request_send",
        "description": (
            "Queue a drafted email for sending. This does NOT send it — it "
            "records a pending approval the user must confirm (UI or verbal, "
            "routed through the bridge). Only call after the user has heard "
            "the draft read back and confirmed."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string"},
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string", "description": "The exact body that was drafted."},
                "draft_uid": {
                    "type": "string",
                    "description": "The draft_uid field from mailbox_draft_reply's response, if it returned one — lets the Drafts-folder copy get cleaned up once this actually sends. Omit if it wasn't returned.",
                },
            },
            "required": ["account", "to", "subject", "body"],
        },
    },
    "mailbox_read_message": {
        "name": "mailbox_read_message",
        "description": (
            "Read the full body of one specific message (not just its "
            "snippet) so you can tell the user what it actually says. Use "
            "the message id from mailbox_list_important. Summarize/read it "
            "back conversationally — don't recite it verbatim unless asked."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string", "description": "Which connected mailbox the message is in."},
                "uid": {"type": "string"},
            },
            "required": ["account", "uid"],
        },
    },
    "mailbox_request_delete": {
        "name": "mailbox_request_delete",
        "description": (
            "Queue a message for deletion (moves it to the mailbox's Trash "
            "folder — recoverable, not permanent). Does NOT delete it "
            "immediately — records a pending approval the user must "
            "confirm, same as sending an email. Only call this after the "
            "user has clearly asked to delete a specific message, e.g. "
            "after you've read it to them."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string"},
                "uid": {"type": "string"},
                "subject": {"type": "string", "description": "The message's subject, for the confirmation prompt."},
            },
            "required": ["account", "uid", "subject"],
        },
    },
}


def mailbox_list_accounts(args: dict, **kwargs) -> str:
    accounts = mailbox.list_accounts()
    return json.dumps({
        "accounts": [{"account": a.account_id, "provider": a.provider, "email": a.email_address, "status": a.status} for a in accounts],
    })


def _fetch_and_store(account_id: str, unseen_only: bool) -> list[dict]:
    messages = mailbox.list_important(account_id, unseen_only=unseen_only)
    for m in messages:
        important, reason = _importance(m["sender"], m["subject"], m["snippet"])
        state_store.upsert_inbox_message(InboxMessage(
            id=f"{account_id}:{m['id']}",
            account_id=account_id,
            sender=m["sender"], subject=m["subject"], snippet=m["snippet"],
            received_at=time.time(), important=important, flag_reason=reason,
            thread_id=m["thread_id"],
        ))
    return messages


def mailbox_list_important(args: dict, **kwargs) -> str:
    account = args.get("account")
    unseen_only = args.get("unseen_only", True)

    accounts = [account] if account else [a.account_id for a in mailbox.list_accounts()]
    if not accounts:
        return json.dumps({"error": "No mailbox accounts connected yet — run scripts/connect_mailbox_account.py <name> <provider>."})

    results: dict[str, object] = {}
    total = 0
    important_total = 0
    for acct in accounts:
        try:
            messages = _fetch_and_store(acct, unseen_only)
        except (ValueError, OSError) as e:
            results[acct] = {"error": str(e)}
            continue
        important_count = sum(1 for m in messages if _importance(m["sender"], m["subject"], m["snippet"])[0])
        total += len(messages)
        important_total += important_count
        results[acct] = {"total": len(messages), "important": important_count, "messages": messages}

    return json.dumps({"total": total, "important": important_total, "by_account": results})


def mailbox_draft_reply(args: dict, **kwargs) -> str:
    try:
        draft = mailbox.create_draft(args["account"], args["to"], args["subject"], args["body"])
    except (ValueError, OSError) as e:
        return json.dumps({"error": str(e)})
    return json.dumps({**draft, "account": args["account"], "body_for_readback": args["body"]})


def mailbox_request_send(args: dict, **kwargs) -> str:
    approval = PendingApproval(
        kind="mailbox_send",
        summary=f"Send email from {args['account']} to {args['to']}: \"{args['subject']}\"",
        payload={
            "account": args["account"], "to": args["to"], "subject": args["subject"], "body": args["body"],
            "draft_uid": args.get("draft_uid"),
        },
    )
    state_store.create_pending_approval(approval)
    return json.dumps({
        "status": "pending_approval",
        "approval_id": approval.id,
        "note": "The email has NOT been sent. It will send once approved in the UI or by voice confirmation.",
    })


def mailbox_read_message(args: dict, **kwargs) -> str:
    try:
        message = mailbox.get_message(args["account"], args["uid"])
    except (ValueError, OSError) as e:
        return json.dumps({"error": str(e)})
    return json.dumps(message)


def mailbox_request_delete(args: dict, **kwargs) -> str:
    approval = PendingApproval(
        kind="mailbox_delete",
        summary=f"Delete message in {args['account']}: \"{args['subject']}\" (moves to Trash, recoverable)",
        payload={"account": args["account"], "uid": args["uid"]},
    )
    state_store.create_pending_approval(approval)
    return json.dumps({
        "status": "pending_approval",
        "approval_id": approval.id,
        "note": "The message has NOT been deleted yet. It will move to Trash once approved in the UI or by voice confirmation.",
    })


HANDLERS = {
    "mailbox_list_accounts": mailbox_list_accounts,
    "mailbox_list_important": mailbox_list_important,
    "mailbox_draft_reply": mailbox_draft_reply,
    "mailbox_request_send": mailbox_request_send,
    "mailbox_read_message": mailbox_read_message,
    "mailbox_request_delete": mailbox_request_delete,
}

"""Gmail toolset — build-spec Section 3, extended to multiple accounts.

Flag logic (known senders / keywords) is env-configured rather than
hardcoded so it doesn't need a code change to tune:
  GMAIL_IMPORTANT_SENDERS="boss@x.com,partner@y.com"
  GMAIL_IMPORTANT_KEYWORDS="urgent,contract,invoice"

Multiple Gmail accounts can be connected (see scripts/connect_gmail_account.py);
each is addressed by a short `account` id chosen at connect time (e.g.
"personal", "work"). Tools that read across accounts default to "all
connected accounts" when no specific `account` is given; tools that write
(draft, send) require you to say which one.
"""
from __future__ import annotations

import json
import time

from shared import state_store
from shared.clients import NotConfigured, gmail
# Also used directly by the bridge's own background dashboard refresh
# (bridge/jarvis_bridge/dashboard_refresh.py), which can't import this
# hermes-plugins module — see shared/importance.py's docstring.
from shared.importance import classify as _importance
from shared.models import InboxMessage, PendingApproval

SCHEMAS = {
    "gmail_list_accounts": {
        "name": "gmail_list_accounts",
        "description": "List which Gmail accounts are connected (their account id and email address). Call this if you're not sure which account to use for a draft/send, or if the user asks what's connected.",
        "parameters": {"type": "object", "properties": {}},
    },
    "gmail_list_important": {
        "name": "gmail_list_important",
        "description": (
            "List recent Gmail messages, flagging which ones look important "
            "based on known senders and keywords. Also refreshes the Inbox "
            "panel in the UI. Use this when asked 'anything important?' or "
            "to check the inbox in general. Omit `account` to check every "
            "connected account at once."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {
                    "type": "string",
                    "description": "A connected account id (see gmail_list_accounts). Omit to check all connected accounts.",
                },
                "query": {
                    "type": "string",
                    "description": "Gmail search query, defaults to 'is:unread'.",
                },
            },
        },
    },
    "gmail_draft_reply": {
        "name": "gmail_draft_reply",
        "description": (
            "Compose a reply as a Gmail draft (does NOT send it). Read the "
            "draft body back to the user and ask for confirmation before "
            "calling gmail_request_send. If more than one account is "
            "connected, confirm which one to send from first (call "
            "gmail_list_accounts if unsure)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string", "description": "Which connected account to draft from."},
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "thread_id": {"type": "string", "description": "Optional, to reply in-thread."},
            },
            "required": ["account", "to", "subject", "body"],
        },
    },
    "gmail_request_send": {
        "name": "gmail_request_send",
        "description": (
            "Queue a previously-drafted email for sending. This does NOT "
            "send the email itself — it only records a pending approval "
            "that the user must confirm (in the UI or verbally, which the "
            "bridge routes back to an approval). Only call this after the "
            "user has heard the draft read back and confirmed they want it "
            "sent."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string", "description": "Same account gmail_draft_reply used."},
                "draft_id": {"type": "string"},
                "to": {"type": "string"},
                "subject": {"type": "string"},
            },
            "required": ["account", "draft_id", "to", "subject"],
        },
    },
    "gmail_read_message": {
        "name": "gmail_read_message",
        "description": (
            "Read the full body of one specific email (not just its "
            "snippet) so you can tell the user what it actually says. Use "
            "the message id from gmail_list_important. Summarize/read it "
            "back conversationally — don't recite it verbatim unless asked."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string", "description": "Which connected account the message is in."},
                "message_id": {"type": "string"},
            },
            "required": ["account", "message_id"],
        },
    },
    "gmail_request_delete": {
        "name": "gmail_request_delete",
        "description": (
            "Queue an email for deletion (moves it to Trash — recoverable, "
            "not permanent). Does NOT delete it immediately — records a "
            "pending approval the user must confirm, same as sending an "
            "email. Only call this after the user has clearly asked to "
            "delete a specific message, e.g. after you've read it to them."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {"type": "string"},
                "message_id": {"type": "string"},
                "subject": {"type": "string", "description": "The message's subject, for the confirmation prompt."},
            },
            "required": ["account", "message_id", "subject"],
        },
    },
}


def gmail_list_accounts(args: dict, **kwargs) -> str:
    accounts = gmail.list_accounts()
    return json.dumps({
        "accounts": [{"account": a.account_id, "email": a.email_address, "status": a.status} for a in accounts],
    })


def _fetch_and_store(account_id: str, query: str) -> list[dict]:
    messages = gmail.list_important(account_id, query=query)
    for m in messages:
        important, reason = _importance(m["sender"], m["subject"], m["snippet"])
        state_store.upsert_inbox_message(InboxMessage(
            # Prefixed so message ids can't collide across accounts —
            # Gmail's own ids are only unique within a single mailbox.
            id=f"{account_id}:{m['id']}",
            account_id=account_id,
            sender=m["sender"], subject=m["subject"], snippet=m["snippet"],
            received_at=time.time(), important=important, flag_reason=reason,
            thread_id=m["thread_id"],
        ))
    return messages


def gmail_list_important(args: dict, **kwargs) -> str:
    query = args.get("query", "is:unread")
    account = args.get("account")

    accounts = [account] if account else [a.account_id for a in gmail.list_accounts()]
    if not accounts:
        return json.dumps({"error": "No Gmail accounts connected yet — run scripts/connect_gmail_account.py <name>."})

    results: dict[str, object] = {}
    total = 0
    important_total = 0
    for acct in accounts:
        try:
            messages = _fetch_and_store(acct, query)
        except (NotConfigured, ValueError) as e:
            results[acct] = {"error": str(e)}
            continue
        important_count = sum(1 for m in messages if _importance(m["sender"], m["subject"], m["snippet"])[0])
        total += len(messages)
        important_total += important_count
        results[acct] = {"total": len(messages), "important": important_count, "messages": messages}

    return json.dumps({"total": total, "important": important_total, "by_account": results})


def gmail_draft_reply(args: dict, **kwargs) -> str:
    try:
        draft = gmail.create_draft(args["account"], args["to"], args["subject"], args["body"], args.get("thread_id"))
    except (NotConfigured, ValueError) as e:
        return json.dumps({"error": str(e)})
    return json.dumps({**draft, "account": args["account"], "body_for_readback": args["body"]})


def gmail_request_send(args: dict, **kwargs) -> str:
    approval = PendingApproval(
        kind="gmail_send",
        summary=f"Send email from {args['account']} to {args['to']}: \"{args['subject']}\"",
        payload={"account": args["account"], "draft_id": args["draft_id"]},
    )
    state_store.create_pending_approval(approval)
    return json.dumps({
        "status": "pending_approval",
        "approval_id": approval.id,
        "note": "The email has NOT been sent. It will send once approved in the UI or by voice confirmation.",
    })


def gmail_read_message(args: dict, **kwargs) -> str:
    try:
        message = gmail.get_message(args["account"], args["message_id"])
    except (NotConfigured, ValueError) as e:
        return json.dumps({"error": str(e)})
    return json.dumps(message)


def gmail_request_delete(args: dict, **kwargs) -> str:
    approval = PendingApproval(
        kind="gmail_delete",
        summary=f"Delete email in {args['account']}: \"{args['subject']}\" (moves to Trash, recoverable)",
        payload={"account": args["account"], "message_id": args["message_id"]},
    )
    state_store.create_pending_approval(approval)
    return json.dumps({
        "status": "pending_approval",
        "approval_id": approval.id,
        "note": "The email has NOT been deleted yet. It will move to Trash once approved in the UI or by voice confirmation.",
    })


HANDLERS = {
    "gmail_list_accounts": gmail_list_accounts,
    "gmail_list_important": gmail_list_important,
    "gmail_draft_reply": gmail_draft_reply,
    "gmail_request_send": gmail_request_send,
    "gmail_read_message": gmail_read_message,
    "gmail_request_delete": gmail_request_delete,
}

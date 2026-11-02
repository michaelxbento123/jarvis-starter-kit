"""The only place side-effecting actions actually execute.

Hermes tool handlers (hermes-plugins/jarvis/) never call shared.clients
write functions directly for anything gated by build-spec Sections 3/4 —
they call shared.state_store.create_pending_approval() and stop. This module
is invoked from exactly one place: bridge/jarvis_bridge/routes_approvals.py,
after a human has approved via the UI (or a voice confirmation the bridge
has routed back to an approval id). See docs/architecture.md.
"""
from __future__ import annotations

import time

from shared import state_store
from shared.clients import gmail, mailbox, meta, tiktok
from shared.models import PendingApproval, SocialPost


class ActionError(RuntimeError):
    pass


def execute_approval(approval: PendingApproval) -> dict:
    if approval.status != "pending":
        raise ActionError(f"approval {approval.id} is already {approval.status}")

    handler = _HANDLERS.get(approval.kind)
    if handler is None:
        raise ActionError(f"no action handler registered for kind={approval.kind!r}")

    result = handler(approval.payload)
    state_store.resolve_approval(approval.id, "approved", time.time())
    return result


def reject_approval(approval: PendingApproval) -> None:
    if approval.status != "pending":
        raise ActionError(f"approval {approval.id} is already {approval.status}")
    state_store.resolve_approval(approval.id, "rejected", time.time())


def _do_gmail_send(payload: dict) -> dict:
    return gmail.send_draft(payload["account"], payload["draft_id"])


def _do_mailbox_send(payload: dict) -> dict:
    return mailbox.send_message(payload["account"], payload["to"], payload["subject"], payload["body"], payload.get("draft_uid"))


def _do_gmail_delete(payload: dict) -> dict:
    gmail.trash_message(payload["account"], payload["message_id"])
    return {"status": "trashed", "message_id": payload["message_id"]}


def _do_mailbox_delete(payload: dict) -> dict:
    mailbox.delete_message(payload["account"], payload["uid"])
    return {"status": "trashed", "uid": payload["uid"]}


def _do_ads_mutate(payload: dict) -> dict:
    # Deliberately not wired to a real Google Ads mutate call yet: the spec
    # (Section 4) says Jarvis proposes changes, a human approves, and only
    # then does "a separate, explicitly-scoped tool call" make the change.
    # That tool call is a deliberate decision to add once you've decided
    # exactly which mutate operations (pause keyword, adjust budget, ...)
    # you actually want Jarvis authorized to perform — don't wire a generic
    # "run this mutate" pathway, it defeats the point of scoping it.
    raise ActionError(
        "Google Ads mutate is not implemented — build-spec Section 4 requires "
        "each mutate action to be its own explicitly-scoped tool call. Add one "
        "in shared/clients/google_ads.py plus a matching branch here when "
        "you've decided which specific actions Jarvis may perform."
    )


_HANDLERS = {
    "gmail_send": _do_gmail_send,
    "mailbox_send": _do_mailbox_send,
    "gmail_delete": _do_gmail_delete,
    "mailbox_delete": _do_mailbox_delete,
    "ads_mutate": _do_ads_mutate,
}


def publish_social_post(post: SocialPost) -> dict:
    """Social posting is deliberately autonomous (build-spec Section 5 — the
    one module explicitly authorized to act without per-post approval), so
    this is called directly from the social Hermes toolset, not gated
    through pending_approvals like gmail_send/ads_mutate above. The
    rolling social_queue log (state_store.upsert_social_post) is the
    guardrail here, not a pre-post approval."""
    if post.platform == "instagram":
        result = meta.publish_instagram_post(post.account_id, post.media_ref, post.caption)
    elif post.platform == "facebook":
        result = meta.publish_facebook_post(post.account_id, post.caption, post.media_ref)
    elif post.platform == "tiktok":
        result = tiktok.publish_video(post.account_id, post.media_ref, post.caption)
    else:
        raise ActionError(f"unknown platform {post.platform!r}")

    post.status = "posted" if result.get("status") == "posted" else "failed"
    post.error = result.get("error")
    post.posted_at = time.time() if post.status == "posted" else None
    state_store.upsert_social_post(post)
    return result

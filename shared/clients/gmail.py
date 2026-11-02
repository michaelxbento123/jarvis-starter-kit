"""Gmail client — build-spec Section 3, extended to multiple accounts.

Scoped to gmail.readonly + gmail.compose only. gmail.send is intentionally
never requested here: sending happens through send_draft(), which is only
ever called from shared/actions.py after a human approval, never from a
Hermes tool handler directly. That split is the actual enforcement
mechanism for "approval required before send" — not a prompt-level
convention.

Credentials for each connected account live in shared.state_store (as a
GmailAccount row), not in a token file on disk — one source of truth,
consistent with the rest of this project. GMAIL_CREDENTIALS_PATH is the
one thing that stays a file: it's the OAuth app's own client secret,
shared across every account that authorizes against it, not per-account
state.
"""
from __future__ import annotations

import base64
import json
import os
from email.mime.text import MIMEText

from shared import state_store
from shared.clients import require_env
from shared.models import GmailAccount

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    # Needed for trash_message() — readonly alone can't move a message to
    # Trash. Added when read-full/delete tools were built; every
    # already-connected account's stored token predates this and needs to
    # re-run scripts/connect_gmail_account.py <name> to actually get it —
    # Google OAuth tokens are locked to the scopes granted at consent time,
    # adding a scope here doesn't retroactively grant it to existing tokens.
    "https://www.googleapis.com/auth/gmail.modify",
]

_CREDS_PATH = os.environ.get("GMAIL_CREDENTIALS_PATH")


def _oauth_app_credentials_path() -> str:
    require_env("Gmail", GMAIL_CREDENTIALS_PATH=_CREDS_PATH)
    return _CREDS_PATH


def connect_account(account_id: str) -> str:
    """Runs the interactive browser OAuth flow for a NEW Gmail account and
    registers it. Meant to be run from scripts/connect_gmail_account.py on
    your own machine, never from a Hermes tool handler — it blocks on
    browser interaction, which has no place inside a chat turn. Returns
    the authorized email address.
    """
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    flow = InstalledAppFlow.from_client_secrets_file(_oauth_app_credentials_path(), SCOPES)
    creds = flow.run_local_server(port=0)
    svc = build("gmail", "v1", credentials=creds)
    email_address = svc.users().getProfile(userId="me").execute()["emailAddress"]

    state_store.upsert_gmail_account(GmailAccount(
        account_id=account_id,
        email_address=email_address,
        credentials_json=creds.to_json(),
    ))
    return email_address


def list_accounts() -> list[GmailAccount]:
    return state_store.list_gmail_accounts()


def _service_for_account(account_id: str):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    account = state_store.get_gmail_account(account_id)
    if account is None:
        connected = [a.account_id for a in list_accounts()]
        raise ValueError(
            f"no Gmail account connected with id {account_id!r}. "
            f"Connected accounts: {connected or 'none'}. "
            f"Run scripts/connect_gmail_account.py {account_id} to add it."
        )

    creds = Credentials.from_authorized_user_info(json.loads(account.credentials_json), SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            from google.auth.exceptions import RefreshError
            try:
                creds.refresh(Request())
            except RefreshError:
                # Google revoked/expired the sign-in (in Testing mode this happens every 7 days).
                # Mark it so the dashboard shows "reconnect" instead of failing silently.
                account.status = "expired"
                state_store.upsert_gmail_account(account)
                raise ValueError(
                    f"Gmail account {account_id!r} ({account.email_address}) needs reconnecting — run "
                    f"scripts/connect_gmail_account.py {account_id}")
            account.credentials_json = creds.to_json()
            account.status = "active"
            state_store.upsert_gmail_account(account)
        else:
            account.status = "expired"
            state_store.upsert_gmail_account(account)
            raise ValueError(
                f"Gmail account {account_id!r} ({account.email_address}) needs "
                f"re-authorization — run scripts/connect_gmail_account.py {account_id}"
            )
    return build("gmail", "v1", credentials=creds)


def inbox_counts(account_id: str) -> dict:
    """Exact unread counts: the whole inbox (what mail apps like Outlook show), the Primary
    tab only, and all unread mail anywhere (archived, promotions...)."""
    svc = _service_for_account(account_id)
    inbox = svc.users().labels().get(userId="me", id="INBOX").execute()
    unread = svc.users().labels().get(userId="me", id="UNREAD").execute()
    primary, token = 0, None
    for _ in range(10):
        r = svc.users().messages().list(userId="me", q="in:inbox is:unread category:primary", maxResults=500,
                                        pageToken=token).execute()
        primary += len(r.get("messages", []))
        token = r.get("nextPageToken")
        if not token:
            break
    return {"inbox_unread": inbox.get("messagesUnread", 0), "primary_unread": primary,
            "all_unread": unread.get("messagesTotal", 0)}


def list_important(account_id: str, query: str = "is:unread", max_results: int = 15) -> list[dict]:
    """Read-only. `query` follows Gmail search syntax so callers (the Hermes
    tool) can implement 'known senders / keywords' flagging by composing a
    query string, e.g. 'is:unread (from:boss@x.com OR subject:urgent)'."""
    svc = _service_for_account(account_id)
    resp = svc.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
    out = []
    for m in resp.get("messages", []):
        msg = svc.users().messages().get(userId="me", id=m["id"], format="metadata",
                                          metadataHeaders=["From", "Subject"]).execute()
        headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
        out.append({
            "id": msg["id"],
            "thread_id": msg["threadId"],
            "sender": headers.get("From", ""),
            "subject": headers.get("Subject", ""),
            "snippet": msg.get("snippet", ""),
        })
    return out


def _extract_body(payload: dict) -> str:
    """Walks a Gmail message payload for the first text/plain part,
    falling back to text/html (tags stripped) if that's all there is —
    some senders only provide an HTML body."""
    def _decode_part(data: str) -> str:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")

    def _walk(part: dict) -> tuple[str | None, str | None]:
        mime_type = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if mime_type == "text/plain" and data:
            return _decode_part(data), None
        if mime_type == "text/html" and data:
            return None, _decode_part(data)
        plain = html = None
        for sub in part.get("parts", []) or []:
            p, h = _walk(sub)
            plain = plain or p
            html = html or h
        return plain, html

    plain, html = _walk(payload)
    if plain and plain.strip():
        return plain.strip()
    if html:
        import html as _html
        import re
        text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
        text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6])>", "\n", text)   # keep line breaks
        text = re.sub(r"<[^>]+>", " ", text)
        text = _html.unescape(text)
        text = re.sub(r"[ \t\xa0]+", " ", text)
        text = re.sub(r"\n\s*\n+", "\n\n", text)
        return text.strip()
    return ""


def _attachments(payload: dict) -> list[dict]:
    """Every attached or inline file: name, type, size and a ref to download it."""
    out = []
    def walk(part, path="0"):
        body = part.get("body", {}) or {}
        name = part.get("filename") or ""
        mime = part.get("mimeType", "")
        is_file = bool(name) or (mime.startswith("image/") and (body.get("attachmentId") or body.get("data")))
        if is_file and (body.get("attachmentId") or body.get("data")):
            out.append({"name": name or f"image.{mime.split('/')[-1]}", "type": mime, "size": body.get("size", 0),
                        "ref": body.get("attachmentId") or f"part:{path}"})
        for i, sub in enumerate(part.get("parts", []) or []):
            walk(sub, f"{path}.{i}")
    walk(payload)
    return out


def get_attachment(account_id: str, message_id: str, ref: str) -> tuple[bytes, str]:
    """Download one attachment (by attachmentId, or part:<path> for small inline ones)."""
    svc = _service_for_account(account_id)
    msg = svc.users().messages().get(userId="me", id=message_id, format="full").execute()
    atts = {a["ref"]: a for a in _attachments(msg["payload"])}
    if ref not in atts:
        raise ValueError("attachment not found")
    if ref.startswith("part:"):
        part = msg["payload"]
        for i in ref[5:].split(".")[1:]:
            part = part["parts"][int(i)]
        data = part["body"]["data"]
    else:
        data = svc.users().messages().attachments().get(userId="me", messageId=message_id, id=ref).execute()["data"]
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)), atts[ref]["type"]


def get_message(account_id: str, message_id: str) -> dict:
    """Full body, for when the user wants Jarvis to actually read a
    specific email aloud rather than just its snippet from list_important."""
    svc = _service_for_account(account_id)
    msg = svc.users().messages().get(userId="me", id=message_id, format="full").execute()
    headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
    return {
        "id": msg["id"],
        "thread_id": msg["threadId"],
        "sender": headers.get("From", ""),
        "subject": headers.get("Subject", ""),
        "date": headers.get("Date", ""),
        "body": _extract_body(msg["payload"]),
        "attachments": _attachments(msg["payload"]),
        "snippet": msg.get("snippet", ""),
    }


def trash_message(account_id: str, message_id: str) -> None:
    """Moves to Trash (recoverable for ~30 days, same as clicking delete in
    Gmail normally) rather than permanently deleting — deliberately not
    offering a permanent-delete path from a voice command."""
    svc = _service_for_account(account_id)
    svc.users().messages().trash(userId="me", id=message_id).execute()


def create_draft(account_id: str, to: str, subject: str, body: str, thread_id: str | None = None) -> dict:
    """gmail.compose scope — creating a draft is not a send, no approval needed."""
    svc = _service_for_account(account_id)
    mime = MIMEText(body)
    mime["to"] = to
    mime["subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
    body_payload = {"message": {"raw": raw}}
    if thread_id:
        body_payload["message"]["threadId"] = thread_id
    draft = svc.users().drafts().create(userId="me", body=body_payload).execute()
    return {"draft_id": draft["id"], "message_id": draft["message"]["id"]}


def create_draft_with_attachment(account_id: str, to: str, subject: str, body: str, file_path, mime_type: str) -> dict:
    """A draft (never sent) with one file attached — e.g. the JARVIS Build Overview."""
    from email.mime.multipart import MIMEMultipart
    from email.mime.base import MIMEBase
    from email import encoders
    from pathlib import Path as _P
    svc = _service_for_account(account_id)
    msg = MIMEMultipart()
    if to:
        msg["to"] = to
    msg["subject"] = subject
    msg.attach(MIMEText(body))
    main, sub = mime_type.split("/", 1)
    part = MIMEBase(main, sub)
    part.set_payload(_P(file_path).read_bytes())
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", "attachment", filename=_P(file_path).name)
    msg.attach(part)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    draft = svc.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
    return {"draft_id": draft["id"], "message_id": draft["message"]["id"]}


def update_draft(account_id: str, draft_id: str, to: str, subject: str, body: str, thread_id: str | None = None) -> dict:
    """Replace the text of a draft Jarvis created (still a draft — nothing is sent)."""
    svc = _service_for_account(account_id)
    mime = MIMEText(body)
    mime["to"] = to
    mime["subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
    payload = {"id": draft_id, "message": {"raw": raw}}
    if thread_id:
        payload["message"]["threadId"] = thread_id
    d = svc.users().drafts().update(userId="me", id=draft_id, body=payload).execute()
    return {"draft_id": d["id"], "message_id": d["message"]["id"]}


def send_draft(account_id: str, draft_id: str) -> dict:
    """The only function in this module that actually sends mail. Only call
    this from shared/actions.py after a PendingApproval has been approved —
    see docs/architecture.md."""
    svc = _service_for_account(account_id)
    sent = svc.users().drafts().send(userId="me", body={"id": draft_id}).execute()
    return {"message_id": sent["id"]}

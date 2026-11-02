"""Generic IMAP/SMTP mailbox client — for accounts that aren't Gmail
(build-spec Section 3 only covered Gmail; this extends the same
draft-then-approve pattern to iCloud, personal Outlook, or any other
IMAP/SMTP provider via an app-specific password).

Deliberately stdlib-only (imaplib/smtplib/email) — no new dependency, and
these protocols are simple enough not to need one. Less capable than the
Gmail API client: no server-side search syntax (just UNSEEN/ALL), and a
"draft" is a raw IMAP APPEND to a Drafts folder rather than a first-class
API object. Messages fetched here are stored as the same InboxMessage type
Gmail uses (see shared/state_store.py), so the UI's Inbox panel shows
everything together with no changes needed.

Send is gated the same way as Gmail: send_message() is only ever called
from shared/actions.py after a human approval, never directly from a
Hermes tool handler.
"""
from __future__ import annotations

import email
import imaplib
import logging
import re
import smtplib
import time
from email.header import decode_header
from email.mime.text import MIMEText

from shared import state_store
from shared.models import MailboxAccount

logger = logging.getLogger(__name__)

_APPENDUID_RE = re.compile(rb"APPENDUID (\d+) (\d+)")

# Known-provider host defaults so connect_account only needs email+password
# for the common cases; pass explicit hosts for anything else (provider="imap").
PROVIDER_DEFAULTS = {
    "icloud": {"imap_host": "imap.mail.me.com", "imap_port": 993, "smtp_host": "smtp.mail.me.com", "smtp_port": 587},
    "outlook": {"imap_host": "outlook.office365.com", "imap_port": 993, "smtp_host": "smtp.office365.com", "smtp_port": 587},
}

# Trash folder names for delete_message() — IMAP has no standard name for
# this (unlike Drafts, which providers mostly agree on), so it has to be
# looked up per provider. No entry for generic "imap" — see delete_message.
TRASH_FOLDER_BY_PROVIDER = {
    "icloud": "Deleted Messages",
    "outlook": "Deleted Items",
}


def connect_account(
    account_id: str,
    provider: str,
    email_address: str,
    password: str,
    imap_host: str | None = None,
    imap_port: int | None = None,
    smtp_host: str | None = None,
    smtp_port: int | None = None,
    drafts_folder: str = "Drafts",
) -> None:
    """Verifies the login actually works before storing anything — a typo'd
    app password should fail loudly here, not silently on the first real
    use. Run from scripts/connect_mailbox_account.py, not a Hermes tool."""
    defaults = PROVIDER_DEFAULTS.get(provider, {})
    imap_host = imap_host or defaults.get("imap_host")
    imap_port = imap_port or defaults.get("imap_port", 993)
    smtp_host = smtp_host or defaults.get("smtp_host")
    smtp_port = smtp_port or defaults.get("smtp_port", 587)
    if not imap_host or not smtp_host:
        raise ValueError(f"no known host defaults for provider {provider!r} — pass imap_host/smtp_host explicitly.")

    # Fail fast on a bad password/host rather than storing broken creds.
    conn = imaplib.IMAP4_SSL(imap_host, imap_port)
    try:
        conn.login(email_address, password)
    finally:
        conn.logout()

    state_store.upsert_mailbox_account(MailboxAccount(
        account_id=account_id,
        provider=provider,
        email_address=email_address,
        imap_host=imap_host,
        imap_port=imap_port,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        password=password,
        drafts_folder=drafts_folder,
    ))


def list_accounts() -> list[MailboxAccount]:
    return state_store.list_mailbox_accounts()


def _get_account(account_id: str) -> MailboxAccount:
    account = state_store.get_mailbox_account(account_id)
    if account is None:
        connected = [a.account_id for a in list_accounts()]
        raise ValueError(
            f"no mailbox account connected with id {account_id!r}. "
            f"Connected: {connected or 'none'}. "
            f"Run scripts/connect_mailbox_account.py {account_id} <provider> to add it."
        )
    return account


def _imap_connect(account: MailboxAccount) -> imaplib.IMAP4_SSL:
    conn = imaplib.IMAP4_SSL(account.imap_host, account.imap_port)
    conn.login(account.email_address, account.password)
    return conn


def _decode(raw: str | None) -> str:
    if not raw:
        return ""
    parts = decode_header(raw)
    out = []
    for text, charset in parts:
        if isinstance(text, bytes):
            out.append(text.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(text)
    return "".join(out)


def list_important(account_id: str, unseen_only: bool = True, max_results: int = 15) -> list[dict]:
    account = _get_account(account_id)
    conn = _imap_connect(account)
    try:
        conn.select("INBOX", readonly=True)
        status, data = conn.uid("search", None, "UNSEEN" if unseen_only else "ALL")
        if status != "OK":
            raise ValueError(f"IMAP search failed for {account_id}: {status}")
        uids = data[0].split()[-max_results:]

        out = []
        for uid in reversed(uids):
            status, msg_data = conn.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)] BODY.PEEK[TEXT])")
            if status != "OK" or not msg_data or msg_data[0] is None:
                continue
            header_bytes = msg_data[0][1]
            msg = email.message_from_bytes(header_bytes)
            snippet = ""
            for part in msg_data:
                if isinstance(part, tuple) and b"TEXT" in part[0]:
                    try:
                        snippet = part[1].decode("utf-8", errors="replace")[:200].strip()
                    except Exception:
                        snippet = ""
            out.append({
                "id": uid.decode(),
                "thread_id": None,
                "sender": _decode(msg.get("From")),
                "subject": _decode(msg.get("Subject")),
                "snippet": snippet,
            })
        return out
    finally:
        conn.logout()


def unseen_count(account_id: str) -> int:
    account = _get_account(account_id)
    conn = _imap_connect(account)
    try:
        conn.select("INBOX", readonly=True)
        status, data = conn.uid("search", None, "UNSEEN")
        return len(data[0].split()) if status == "OK" and data and data[0] else 0
    finally:
        conn.logout()


def _fetch_full(account_id: str, uid: str):
    account = _get_account(account_id)
    conn = _imap_connect(account)
    try:
        conn.select("INBOX", readonly=True)
        status, msg_data = conn.uid("fetch", uid, "(BODY.PEEK[])")
        if status != "OK" or not msg_data or msg_data[0] is None:
            raise ValueError(f"message {uid!r} not found in {account_id}'s inbox")
        raw = next(p[1] for p in msg_data if isinstance(p, tuple))
        return email.message_from_bytes(raw)
    finally:
        conn.logout()


def _parts(msg):
    """(text_plain, text_html, attachments[(index, name, type, part)]) from a parsed message."""
    plain = html = None
    atts = []
    for i, part in enumerate(msg.walk()):
        if part.is_multipart():
            continue
        ctype = part.get_content_type()
        disp = (part.get("Content-Disposition") or "").lower()
        name = part.get_filename()
        if name or "attachment" in disp or (ctype.startswith("image/") and part.get("Content-ID")):
            atts.append((i, _decode(name) if name else f"image.{ctype.split('/')[-1]}", ctype, part))
            continue
        try:
            text = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", errors="replace")
        except Exception:
            continue
        if ctype == "text/plain" and plain is None:
            plain = text
        elif ctype == "text/html" and html is None:
            html = text
    return plain, html, atts


def get_message(account_id: str, uid: str) -> dict:
    """Full message: readable text (HTML converted if that's all there is) plus attachments."""
    import html as _html
    msg = _fetch_full(account_id, uid)
    plain, html_body, atts = _parts(msg)
    body = (plain or "").strip()
    if not body and html_body:
        t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html_body)
        t = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6])>", "\n", t)
        t = _html.unescape(re.sub(r"<[^>]+>", " ", t))
        body = re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t\xa0]+", " ", t)).strip()
    return {
        "id": uid, "thread_id": None,
        "sender": _decode(msg.get("From")), "subject": _decode(msg.get("Subject")), "date": _decode(msg.get("Date")),
        "body": body,
        "attachments": [{"name": n, "type": t, "size": len(p.get_payload(decode=True) or b""), "ref": f"part:{i}"}
                        for i, n, t, p in atts],
    }


def get_attachment(account_id: str, uid: str, ref: str) -> tuple[bytes, str]:
    msg = _fetch_full(account_id, uid)
    _, _, atts = _parts(msg)
    for i, _n, t, p in atts:
        if ref == f"part:{i}":
            return p.get_payload(decode=True) or b"", t
    raise ValueError("attachment not found")


def delete_message(account_id: str, uid: str) -> None:
    """Moves to the provider's Trash folder (recoverable, same as clicking
    delete in a normal mail client) rather than permanently deleting —
    deliberately not offering a permanent-delete path from a voice command.
    Raises for providers with no known Trash folder name rather than
    guessing wrong (see TRASH_FOLDER_BY_PROVIDER) — better than silently
    doing something unrecoverable."""
    account = _get_account(account_id)
    trash_folder = TRASH_FOLDER_BY_PROVIDER.get(account.provider)
    if trash_folder is None:
        raise ValueError(
            f"no known Trash folder for provider {account.provider!r} — "
            f"add it to TRASH_FOLDER_BY_PROVIDER in shared/clients/mailbox.py"
        )
    conn = _imap_connect(account)
    try:
        conn.select("INBOX")
        status, resp = conn.uid("copy", uid, trash_folder)
        if status != "OK":
            raise ValueError(f"failed to copy message {uid!r} to {trash_folder!r}: {resp}")
        conn.uid("store", uid, "+FLAGS", "(\\Deleted)")
        conn.expunge()
    finally:
        conn.logout()


def create_draft(account_id: str, to: str, subject: str, body: str) -> dict:
    account = _get_account(account_id)
    mime = MIMEText(body)
    mime["To"] = to
    mime["Subject"] = subject
    mime["From"] = account.email_address

    conn = _imap_connect(account)
    try:
        status, resp = conn.append(account.drafts_folder, "\\Draft", imaplib.Time2Internaldate(time.time()), mime.as_bytes())
        if status != "OK":
            raise ValueError(f"failed to save draft to {account.drafts_folder!r}: {resp}")
        # Only populated if the server supports the UIDPLUS extension
        # (most do — Gmail, iCloud, Outlook all support it, but this isn't
        # guaranteed for every IMAP server). When present, it's what lets
        # send_message() clean up this exact draft afterward instead of
        # leaving an orphaned copy sitting in the Drafts folder forever.
        draft_uid = None
        match = _APPENDUID_RE.search(resp[0]) if resp and resp[0] else None
        if match:
            draft_uid = match.group(2).decode()
        return {"draft_folder": account.drafts_folder, "draft_uid": draft_uid, "to": to, "subject": subject}
    finally:
        conn.logout()


def delete_draft(account_id: str, draft_uid: str) -> None:
    """Best-effort cleanup — called after a draft's contents have actually
    been sent, so the Drafts folder doesn't accumulate copies that look
    unsent forever. Never raises: a failure here shouldn't undo the fact
    that the email already went out."""
    account = _get_account(account_id)
    try:
        conn = _imap_connect(account)
        try:
            conn.select(account.drafts_folder)
            conn.uid("store", draft_uid, "+FLAGS", "(\\Deleted)")
            conn.expunge()
        finally:
            conn.logout()
    except Exception:
        logger.warning("failed to clean up draft %s in %s for account %s", draft_uid, account.drafts_folder, account_id, exc_info=True)


def send_message(account_id: str, to: str, subject: str, body: str, draft_uid: str | None = None) -> dict:
    """The only function in this module that actually sends mail. Only
    call this from shared/actions.py after a PendingApproval has been
    approved — see docs/architecture.md. If draft_uid is given (from a
    prior create_draft call that captured one), the matching Drafts-folder
    copy is deleted after a successful send."""
    account = _get_account(account_id)
    mime = MIMEText(body)
    mime["To"] = to
    mime["Subject"] = subject
    mime["From"] = account.email_address

    with smtplib.SMTP(account.smtp_host, account.smtp_port) as smtp:
        smtp.starttls()
        smtp.login(account.email_address, account.password)
        smtp.sendmail(account.email_address, [to], mime.as_string())

    if draft_uid:
        delete_draft(account_id, draft_uid)

    return {"to": to, "subject": subject}

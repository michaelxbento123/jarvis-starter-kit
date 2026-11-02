"""Emails waiting for __OWNER__'s reply.

An email lands here when it is from someone he has emailed before (his Sent mail
over the past year, plus his priority people), he has already READ it, and he
hasn't replied since — the newest message in the conversation is theirs. He
previews each one on the dashboard and decides: reply (Jarvis writes a draft in
the sender's tone, saved in his mail app's Drafts in the same conversation — never
sent), no reply needed, or remind me later. Decisions are kept in
data/reply_decisions.json, keyed by the newest message, so a new message in the
same conversation comes back for review.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

from shared import email_triage as et

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "awaiting_reply.json"
DECISIONS = ROOT / "data" / "reply_decisions.json"
LOOKBACK_DAYS = 14


def _load(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _save(p: Path, data) -> None:
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(data, indent=1))


def _known(sender: str, known: set[str]) -> bool:
    addr = et._addr(sender)
    if addr and addr in known:
        return True
    fs = et._fold(sender)
    return any(et._fold(v) in fs for v in et.vips())


def _gmail_waiting(account_id: str, mine: set[str], known: set[str]) -> list[dict]:
    from shared.clients import gmail
    svc = gmail._service_for_account(account_id)
    r = svc.users().messages().list(userId="me", maxResults=100,
                                    q=f"in:inbox newer_than:{LOOKBACK_DAYS}d -is:unread -category:promotions -category:social").execute()
    threads, out = [], []
    for m in r.get("messages", []):
        if m["threadId"] not in threads:
            threads.append(m["threadId"])
    for tid in threads[:60]:
        t = svc.users().threads().get(userId="me", id=tid, format="metadata",
                                      metadataHeaders=["From", "Subject", "Date", "List-Unsubscribe"]).execute()
        msgs = t.get("messages", [])
        if not msgs:
            continue
        last = msgs[-1]
        h = {x["name"].lower(): x["value"] for x in last["payload"].get("headers", [])}
        sender = h.get("from", "")
        if et._addr(sender) in mine:          # he replied last
            continue
        if "UNREAD" in last.get("labelIds", []) or "list-unsubscribe" in h:
            continue
        if not _known(sender, known):
            continue
        out.append({"key": f"{account_id}:{last['id']}", "provider": "gmail", "account": account_id,
                    "id": last["id"], "thread_id": tid, "from": sender, "subject": h.get("subject", ""),
                    "date": h.get("date", ""), "snippet": last.get("snippet", ""),
                    "received": int(last.get("internalDate", 0)) / 1000})
    return out


def _imap_waiting(account_id: str, known: set[str]) -> list[dict]:
    """iCloud/IMAP: read (\\Seen) but not answered (\\Answered) mail from known people."""
    import email as _email
    from shared.clients import mailbox
    acct = mailbox._get_account(account_id)
    conn = mailbox._imap_connect(acct)
    out = []
    try:
        conn.select("INBOX", readonly=True)
        since = (datetime.now() - timedelta(days=LOOKBACK_DAYS)).strftime("%d-%b-%Y")
        st, data = conn.uid("search", None, f'(SEEN UNANSWERED SINCE "{since}")')
        uids = data[0].split()[-80:] if st == "OK" and data and data[0] else []
        for uid in reversed(uids):
            st, md = conn.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE LIST-UNSUBSCRIBE)] BODY.PEEK[TEXT]<0.300>)")
            if st != "OK" or not md or md[0] is None:
                continue
            hdr, snippet = None, ""
            for part in md:
                if isinstance(part, tuple):
                    if b"HEADER" in part[0]:
                        hdr = _email.message_from_bytes(part[1])
                    elif b"TEXT" in part[0]:
                        snippet = re.sub(r"\s+", " ", part[1].decode("utf-8", errors="replace"))[:200]
            if hdr is None or hdr.get("List-Unsubscribe"):
                continue
            sender = mailbox._decode(hdr.get("From"))
            if not _known(sender, known):
                continue
            out.append({"key": f"{account_id}:{uid.decode()}", "provider": "mailbox", "account": account_id,
                        "id": uid.decode(), "thread_id": None, "from": sender,
                        "subject": mailbox._decode(hdr.get("Subject")), "date": mailbox._decode(hdr.get("Date")),
                        "snippet": snippet, "received": 0})
    finally:
        conn.logout()
    return out


def refresh() -> dict:
    from shared import state_store
    known = et.correspondents()
    mine = {a.email_address.lower() for a in state_store.list_gmail_accounts()}
    items, errors = [], []
    for a in state_store.list_gmail_accounts():
        if a.account_id == et.SOCIAL_ACCOUNT:
            continue
        try:
            items += _gmail_waiting(a.account_id, mine, known)
        except Exception as e:
            errors.append(f"{a.email_address}: {str(e)[:150]}")
    for a in state_store.list_mailbox_accounts():
        try:
            items += _imap_waiting(a.account_id, known)
        except Exception as e:
            errors.append(f"{a.account_id}: {str(e)[:150]}")
    for it in items[:15]:   # self-check: make sure every waiting email actually opens with text
        try:
            mm = message(it["provider"], it["account"], it["id"])
            it["preview_chars"] = len(mm["body"])
            it["attachments"] = [a["name"] for a in (mm.get("attachments") or [])][:5]
        except Exception as e:
            it["preview_error"] = str(e)[:150]
    data = {"updated": time.strftime("%Y-%m-%d %H:%M"), "items": items, "errors": errors}
    _save(CACHE, data)
    return data


def pending() -> list[dict]:
    """Waiting items minus the ones __OWNER__ already decided (later = hidden for a day)."""
    items = _load(CACHE, {}).get("items", [])
    dec = _load(DECISIONS, {})
    out = []
    for it in items:
        d = dec.get(it["key"])
        if d and d.get("decision") in ("skip", "drafted"):
            continue
        if d and d.get("decision") == "later" and time.time() - d.get("at", 0) < 86400:
            continue
        out.append({**it, "draft": (d or {}).get("draft")})
    return out


def decide(key: str, decision: str, extra: dict | None = None) -> None:
    dec = _load(DECISIONS, {})
    dec[key] = {"decision": decision, "at": time.time(), **(extra or {})}
    _save(DECISIONS, dec)
    try:
        from shared import decisions as _d
        it = next((x for x in _load(CACHE, {}).get("items", []) if x.get("key") == key), {})
        _d.record("email", decision, f"Reply to {it.get('from', 'an email')}: {it.get('subject', key)}",
                  (extra or {}).get("note", "") if isinstance(extra, dict) else "", key=f"email|{key}")
    except Exception:
        pass


def message(provider: str, account: str, msg_id: str) -> dict:
    if provider == "gmail":
        from shared.clients import gmail
        m = gmail.get_message(account, msg_id)
    else:
        from shared.clients import mailbox
        m = mailbox.get_message(account, msg_id)
    full = (m.get("body", "") or "").strip()
    body = full
    # Hide the quoted conversation underneath — but only if real text is left above it.
    cut = re.search(r"\n(On .{5,160} wrote:|-{2,} ?Original Message ?-{2,}|From: .+\n(Sent|Date): )", full)
    if cut and len(full[:cut.start()].strip()) >= 25:
        body = full[:cut.start()]
    body = "\n".join(l for l in body.splitlines() if not l.lstrip().startswith(">")).strip() or full
    if not body:
        body = m.get("snippet", "") or ""
    atts = m.get("attachments") or []
    body = re.sub(r"\[image: [^\]]*\]", "", body).strip()      # the images themselves are shown instead
    if not body:
        body = "(No text — see the attachments below.)" if atts else "(This email has no text.)"
    return {**m, "body": body[:8000], "attachments": atts[:20]}


def attachment(provider: str, account: str, msg_id: str, ref: str) -> tuple[bytes, str]:
    if provider == "gmail":
        from shared.clients import gmail
        return gmail.get_attachment(account, msg_id, ref)
    from shared.clients import mailbox
    return mailbox.get_attachment(account, msg_id, ref)


def write_reply(provider: str, account: str, msg_id: str, thread_id: str | None, note: str = "",
                existing_draft_id: str | None = None) -> dict:
    """__OWNER__ chose to reply: write it in his voice, matched to the sender's tone, and save it as a
    DRAFT in that same conversation. Never sends."""
    from dotenv import load_dotenv
    load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
    from openai import OpenAI
    m = message(provider, account, msg_id)
    resp = OpenAI(timeout=60).chat.completions.create(
        model="gpt-4o-mini", temperature=0.4,
        messages=[{"role": "system", "content": (
            f"Write {__import__('shared.kit', fromlist=['x']).owner_full()}'s email reply. Match the sender's tone: casual and friendly with friends and "
            "family, polished and professional with businesses and customers, mirroring how formal their own "
            "email was. Short, natural, in __OWNER__'s voice, no filler, no subject line, sign off as '__OWNER__'. "
            "Don't invent facts, commitments, dates or prices — if something needs __OWNER__'s input, leave a "
            "short [bracketed] placeholder. Follow __OWNER__'s notes exactly if he gave any.")},
            {"role": "user", "content": f"FROM: {m['sender']}\nSUBJECT: {m['subject']}\n\n{m['body'][:4000]}\n\n"
                                         f"THE OWNER'S NOTES: {note or '(none — just reply sensibly)'}"}])
    text = (resp.choices[0].message.content or "").strip()
    to = et._addr(m["sender"]) or m["sender"]
    subject = m["subject"] if m["subject"].lower().startswith("re:") else f"Re: {m['subject']}"
    if provider == "gmail":
        from shared.clients import gmail
        if existing_draft_id:
            d = gmail.update_draft(account, existing_draft_id, to, subject, text, thread_id)
        else:
            d = gmail.create_draft(account, to, subject, text, thread_id)
        draft_id = d["draft_id"]
    else:
        from shared.clients import mailbox
        d = mailbox.create_draft(account, to, subject, text)
        draft_id = d.get("draft_uid")
    return {"text": text, "to": to, "subject": subject, "draft_id": draft_id}

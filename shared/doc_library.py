"""The Documenter's library (Oct 22): important documents __OWNER__ keeps — first the JARVIS Build Overview.

Each document lives in your Jarvis folder → documents → library → <id>/ as overview.html (shown in the dashboard
window on the Mac and the phone), plus .pdf, .docx and .md copies. The master copy is the Claude Doc __OWNER__ edits
("JARVIS — Complete Build Overview"); whenever Claude works on Jarvis it updates that doc and re-saves these copies,
and `updated` shows when. Jarvis can open a document on screen or put it in a Gmail DRAFT as an attachment
(never sends — __OWNER__ sends it himself).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "documents" / "library"
INDEX = LIB / "index.json"
FORMATS = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
           "md": "text/markdown", "html": "text/html"}


def items() -> list[dict]:
    try:
        rows = json.loads(INDEX.read_text())
    except Exception:
        rows = []
    for r in rows:
        r["formats"] = [f for f in FORMATS if (LIB / r["id"] / f"{r['file']}.{f}").exists()]
    return rows


def get(key: str) -> dict:
    k = (key or "").lower().strip()
    rows = items()
    for r in rows:
        if k in (r["id"].lower(), r["title"].lower()) or any(k == a.lower() for a in r.get("aliases", [])):
            return r
    for r in rows:   # loose match: "build overview", "jarvis overview"…
        words = [w for w in k.replace("-", " ").split() if len(w) > 2]
        hay = (r["title"] + " " + " ".join(r.get("aliases", []))).lower()
        if words and all(w in hay for w in words):
            return r
    if len(rows) == 1 and not k:
        return rows[0]
    raise KeyError(f"No document called “{key}” in the library. It has: " + ", ".join(r["title"] for r in rows))


def path(key: str, fmt: str) -> Path:
    r = get(key)
    p = LIB / r["id"] / f"{r['file']}.{fmt}"
    if not p.exists():
        raise FileNotFoundError(f"No {fmt} copy of {r['title']}.")
    return p


def email_draft(key: str, to: str = "", note: str = "", fmt: str = "pdf", account: str = "primary") -> dict:
    """Make a Gmail DRAFT with the document attached. Never sends."""
    from shared.clients import gmail
    r = get(key)
    fmt = (fmt or "pdf").lower().replace("word", "docx").replace("markdown", "md")
    p = path(r["id"], fmt)
    subject = r["title"]
    body = (note.strip() + "\n\n" if note.strip() else "") + f"Attached: {r['title']} (updated {r.get('updated', '')})."
    gmail.create_draft_with_attachment(account, to or "", subject, body, p, FORMATS[fmt])
    return {"draft_created": True, "account": account, "to": to or "(blank — add the recipient)", "subject": subject,
            "attachment": p.name, "note": "It's a draft in Gmail's Drafts folder — nothing was sent."}


def register(doc_id: str, title: str, file: str, source_url: str, aliases: list[str] | None = None) -> None:
    rows = [r for r in items() if r["id"] != doc_id]
    rows.append({"id": doc_id, "title": title, "file": file, "source": source_url, "aliases": aliases or [],
                 "updated": time.strftime("%Y-%m-%d %H:%M")})
    LIB.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps([{k: v for k, v in r.items() if k != "formats"} for r in rows], indent=1))

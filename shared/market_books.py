"""The Market Analyst reads __OWNER__'s books cover to cover (Oct 21).

Each book in your Jarvis folder/market_library is read section by section (~10,000 characters at a time). From each
section the analyst writes down the practical lessons IN ITS OWN WORDS (no quoting), then distills the whole book
into its 15-25 core principles. Everything is kept permanently in data/market_books.json:
  - which books it has read (title, author, progress, when finished)
  - the lessons per section and the book's core principles
The principles are shown to the analyst every time it reads its playbook (before every decision) and appear in the
dashboard under Market Analyst -> What it's learned -> Books. Resumable: stops and picks up where it left off.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "market_books.json"
SECTION_CHARS = 10000

KNOWN = [  # filename keywords -> (title, author, year)
    (("intelligent", "investor"), ("The Intelligent Investor", "Benjamin Graham", 1949)),
    (("one", "up", "wall", "street"), ("One Up on Wall Street", "Peter Lynch", 1989)),
    (("uncommon", "profits"), ("Common Stocks and Uncommon Profits", "Philip Fisher", 1958)),
    (("trading", "zone"), ("Trading in the Zone", "Mark Douglas", 2000)),
    (("make", "money", "stocks"), ("How to Make Money in Stocks", "William J. O'Neil", 1988)),
    (("stock", "market", "wizard"), ("Trade Like a Stock Market Wizard", "Mark Minervini", 2013)),
    (("think", "trade", "champion"), ("Think & Trade Like a Champion", "Mark Minervini", 2017)),
    (("trade", "your", "way", "freedom"), ("Trade Your Way to Financial Freedom", "Van K. Tharp", 1998)),
    (("schwager", "wizards"), ("Stock Market Wizards", "Jack D. Schwager", 2001)),
]
# Which trader each book is for (Oct 22). Books not listed here go to BOTH traders.
FOR = {"The Intelligent Investor": ["long"], "One Up on Wall Street": ["long"], "Common Stocks and Uncommon Profits": ["long"],
       "Trading in the Zone": ["swing"], "How to Make Money in Stocks": ["swing"],
       "Trade Like a Stock Market Wizard": ["swing"], "Think & Trade Like a Champion": ["swing"]}


def for_trader(title: str) -> list[str]:
    return FOR.get(title, ["swing"])


def _meta(fname: str) -> dict:
    low = re.sub(r"[^a-z]+", " ", fname.lower())
    for keys, (t, a, y) in KNOWN:
        if all(k in low.split() for k in keys):
            return {"title": t, "author": a, "year": y}
    clean = re.sub(r"(pdfcoffee\.com_|[-_]pdf[-_]free|\.pdf$|\.docx$|\.txt$|\.md$)", " ", fname, flags=re.I)
    return {"title": re.sub(r"[-_]+", " ", clean).strip().title(), "author": "", "year": None}


def _load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def _save(d: dict) -> None:
    STATE.parent.mkdir(exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1))
    tmp.replace(STATE)


def _sections(chunks: list[str]) -> list[str]:
    out, cur = [], ""
    for c in chunks:
        if len(cur) + len(c) > SECTION_CHARS and cur:
            out.append(cur)
            cur = ""
        cur += ("\n" if cur else "") + c
    if cur:
        out.append(cur)
    return out


def sync() -> dict:
    """Pick up new/changed books from the library folder."""
    from shared import market_library as ml
    idx = ml.build()
    st = _load()
    for rel, v in idx["files"].items():
        if v.get("error") or not v.get("chunks"):
            continue
        b = st.get(rel)
        if b and b.get("mtime") == v["mtime"]:
            continue
        secs = _sections(v["chunks"])
        chars = sum(len(c) for c in v["chunks"])
        st[rel] = {**_meta(rel), "file": rel, "mtime": v["mtime"], "sections_total": len(secs), "sections_done": 0,
                   "chars": chars, "lessons": [], "principles": [], "status": "waiting", "started": None, "finished": None,
                   "note": ("This file looks like a short preview/excerpt, not the whole book." if chars < 120000 else "")}
    for rel in [k for k in st if k not in idx["files"]]:
        st[rel]["status"] = "file removed"
    _save(st)
    return st


def pending() -> bool:
    return any(b["status"] in ("waiting", "reading", "distilling") for b in _load().values())


def _ask(client, model: str, prompt: str) -> dict:
    r = client.chat.completions.create(model=model, temperature=0.2, response_format={"type": "json_object"},
                                       messages=[{"role": "user", "content": prompt}])
    try:
        return json.loads(r.choices[0].message.content or "{}")
    except Exception:
        return {}


def run_pending(max_seconds: float = 1500) -> dict:
    """Read waiting books (resumable). Returns a short report."""
    from openai import OpenAI
    try:
        from dotenv import load_dotenv
        load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
    except Exception:
        pass
    st = sync()
    client = OpenAI(timeout=90)
    model = os.environ.get("JARVIS_BOOK_MODEL") or os.environ.get("JARVIS_SPECIALIST_MODEL", "gpt-4o-mini")
    from shared import market_library as ml
    idx = ml.build()
    t0 = time.time()
    done_now = []
    for rel, b in st.items():
        if b["status"] not in ("waiting", "reading", "distilling"):
            continue
        secs = _sections(idx["files"].get(rel, {}).get("chunks", []))
        who = f"“{b['title']}”" + (f" by {b['author']}" if b.get("author") else "")
        if b["status"] == "waiting":
            b.update(status="reading", started=time.strftime("%Y-%m-%d %H:%M"))
        while b["sections_done"] < len(secs):
            if time.time() - t0 > max_seconds:
                _save(st)
                return {"paused": True, "book": b["title"], "progress": f"{b['sections_done']}/{len(secs)}"}
            i = b["sections_done"]
            out = _ask(client, model, (
                f"You are a professional stock trader and investor studying {who}. Below is part {i + 1} of {len(secs)}.\n"
                "Write the practical lessons from THIS part that a trader/investor should apply: rules, checklists, warning "
                "signs, how to judge a company, risk and position management, trading psychology. 0-6 lessons, each 1-2 "
                "sentences, specific and actionable, IN YOUR OWN WORDS (never quote the book). Skip table of contents, "
                "index, copyright, acknowledgements and story-only passages (return none for them). "
                'Return JSON: {"lessons": ["..."]}\n\n---\n' + secs[i][:SECTION_CHARS + 500]))
            for l in (out.get("lessons") or [])[:6]:
                l = re.sub(r"\s+", " ", str(l)).strip()
                if 20 < len(l) < 400:
                    b["lessons"].append({"part": i + 1, "text": l})
            b["sections_done"] = i + 1
            if i % 5 == 4:
                _save(st)
        if b["status"] in ("reading", "distilling"):
            b["status"] = "distilling"
            _save(st)
            allp = "\n".join(f"- {l['text']}" for l in b["lessons"])[:60000]
            out = _ask(client, model, (
                f"These are your study notes from {who}. Distill them into the book's 15-25 most important principles for "
                "a trader/investor — deduplicated, each one sentence plus a short 'how to apply it' clause, in your own "
                "words. Order from most to least important. "
                'Return JSON: {"principles": ["..."], "one_line_summary": "..."}\n\n' + allp))
            b["principles"] = [re.sub(r"\s+", " ", str(p)).strip() for p in (out.get("principles") or [])][:25]
            b["summary"] = str(out.get("one_line_summary") or "")[:400]
            b.update(status="finished", finished=time.strftime("%Y-%m-%d %H:%M"))
            done_now.append(b["title"])
            _save(st)
    _save(st)
    return {"finished": done_now}


def books() -> list[dict]:
    rows = []
    for b in _load().values():
        if b.get("status") == "file removed":
            continue
        rows.append({k: b.get(k) for k in ("title", "author", "year", "file", "status", "sections_done", "sections_total",
                                           "started", "finished", "principles", "summary", "note")} | {"lessons_count": len(b.get("lessons", []))})
    order = {"finished": 0, "distilling": 1, "reading": 1, "waiting": 2}
    return sorted(rows, key=lambda r: (order.get(r["status"], 3), r["title"]))


def for_analyst() -> dict:
    """What the analyst sees before every decision: the books it has read and their core principles."""
    from shared import trading_accounts as TA
    acct = TA.current()
    out = {"books_read": [], "still_reading": [], "trader": TA.ACCOUNTS[acct]["name"]}
    for b in books():
        if acct not in for_trader(b["title"]):
            continue
        name = f"{b['title']}" + (f" — {b['author']}" if b.get("author") else "") + (f" ({b['year']})" if b.get("year") else "")
        if b["status"] == "finished":
            out["books_read"].append({"book": name, "finished": b["finished"], "summary": b.get("summary"),
                                      "core_principles": b.get("principles") or []})
        else:
            out["still_reading"].append(f"{name}: part {b['sections_done']} of {b['sections_total']}")
    return out

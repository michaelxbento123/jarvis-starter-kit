"""Two practice-money traders (__OWNER__, Oct 22):

  long   — Long-Term Investor (the original Market Analyst, key market_analyst): buys great companies to hold
           for months/years (Graham, Fisher, Lynch).
  swing  — Stockbroker (key swing_trader): holds days to weeks, buys strong growing stocks as they break
           out (O'Neil, Minervini), manages risk tightly (Douglas).

Each starts with $100 and gets +$100 on the 1st of every month (exactly like the real plan), compounding. Profit is
always measured against the money deposited. Each has its own book, account history, playbook and watchlist; the
money rules and the book library folder are shared (books are tagged to the trader they're for).
The tools pick the account of whichever trader is running (set in run_specialist via use()).
"""
from __future__ import annotations

import contextlib
import json
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MONTHLY_DEPOSIT = 100.0
START = 100.0

# Oct 22 (later): __OWNER__ dropped the Long-Term Investor — the Stockbroker is the only trader now.
ACCOUNTS = {
    "swing": {"agent": "swing_trader", "name": "Stockbroker", "dir": DATA / "swing",
              "files": {"paper": "paper_trading.json", "equity": "paper_equity.jsonl", "playbook": "playbook.md",
                        "watch": "watchlist.json"}},
}
AGENT_ACCOUNT = {v["agent"]: k for k, v in ACCOUNTS.items()}
_local = threading.local()


def current() -> str:
    return getattr(_local, "acct", None) or "swing"


@contextlib.contextmanager
def use(acct_or_agent: str | None):
    a = AGENT_ACCOUNT.get(acct_or_agent or "", acct_or_agent)
    prev = getattr(_local, "acct", None)
    _local.acct = a if a in ACCOUNTS else prev
    try:
        yield
    finally:
        _local.acct = prev


def path(kind: str, acct: str | None = None) -> Path:
    a = ACCOUNTS[acct or current()]
    a["dir"].mkdir(parents=True, exist_ok=True)
    return a["dir"] / a["files"][kind]


def new_book() -> dict:
    m = time.strftime("%Y-%m")
    return {"start_cash": START, "cash": START, "started": time.strftime("%Y-%m-%d"), "open": [], "closed": [],
            "deposits": [{"date": time.strftime("%Y-%m-%d"), "amount": START, "note": "starting money"}], "last_deposit_month": m}


def deposited(book: dict) -> float:
    return float(sum(d.get("amount", 0) for d in book.get("deposits") or [])) or float(book.get("start_cash") or START)


def monthly_deposit(acct: str) -> float:
    """On the 1st (or the first check after it) of each month, add $100 of practice money — like the real plan."""
    p = path("paper", acct)
    try:
        book = json.loads(p.read_text())
    except Exception:
        return 0.0
    m = time.strftime("%Y-%m")
    if book.get("last_deposit_month") == m:
        return 0.0
    book["cash"] = round(float(book.get("cash", 0)) + MONTHLY_DEPOSIT, 2)
    book.setdefault("deposits", []).append({"date": time.strftime("%Y-%m-%d"), "amount": MONTHLY_DEPOSIT, "note": "monthly $100"})
    book["last_deposit_month"] = m
    p.write_text(json.dumps(book, indent=1))
    return MONTHLY_DEPOSIT

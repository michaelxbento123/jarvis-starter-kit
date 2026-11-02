"""Market Analyst weekends (__OWNER__, Oct 22): no stock market, so it learns and prepares instead.

See SESSIONS below (split between the Long-Term Investor and the Stockbroker, Oct 22). Crypto practice at
noon both days is the swing trader's.

Write-ups are saved in data/market_weekend/ and shown in the Market window ("Weekend" tab). Rule changes are only
PROPOSED (data/market_rule_proposals.json) — nothing changes until __OWNER__ approves on the dashboard.
"""
from __future__ import annotations

import json
import math
import re
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "market_weekend"
PROPOSALS = ROOT / "data" / "market_rule_proposals.json"

# Weekdays outside market hours (__OWNER__, Oct 22: "while it's not actively trading it should be reading the news and
# the material I provided"). Plus the 4:30pm study session (Hermes cron, scripts/hermes/market_study.py).
WEEKDAY_OFFHOURS = [
    (7, 0, "premarket", "Pre-market: overnight news, futures, earnings today, plan + standing orders"),
    (18, 30, "readbooks", "Evening study: a section of your trading books, applied to its trades"),
    (21, 0, "evening", "Night: evening news + set standing orders for tomorrow"),
]

# (weekday 5=Sat 6=Sun, hour, minute, kind, calendar title, trader) — Oct 22: split between the two traders
SESSIONS = [
    (5, 9, 0, "review", "Stockbroker: weekly trade review + mistake log", "swing_trader"),
    (5, 11, 30, "rules", "Stockbroker: money-rules check-up (suggestions for you)", "swing_trader"),
    (5, 14, 0, "backtest", "Stockbroker: backtesting its strategies on past prices", "swing_trader"),
    (5, 16, 0, "experiment", "Stockbroker: strategy experiment from your books", "swing_trader"),
    (6, 11, 0, "books", "Stockbroker: book study + self-test", "swing_trader"),
    (6, 13, 0, "bigpicture", "Stockbroker: big-picture market check (trend, sectors, rates)", "swing_trader"),
    (6, 16, 0, "calendar", "Stockbroker: week-ahead calendar (earnings, Fed, reports)", "swing_trader"),
    (6, 18, 0, "gameplan", "Stockbroker: Monday game plan (watchlist + levels)", "swing_trader"),
]

_SAVE = (" Finish by saving your write-up with market_weekend_save (kind={kind}, a clear title, and the full content in plain "
         "language __OWNER__ can read: numbers, tickers, dates, sources). Facts and real data only — never invent numbers or sources.")

PROMPTS = {
    "review": ("WEEKEND SESSION — WEEKLY TRADE REVIEW + MISTAKE LOG. 1) paper_portfolio: list every trade opened or closed this week. "
               "2) Grade each one: why it won or lost, was the thesis right, did you follow your own rules (size by risk, stop, "
               "reward-to-risk, real relevant sources)? 3) Mistake log: look across ALL your trades so far for repeat mistakes "
               "(stops too tight, chasing, weak or irrelevant news, oversized/undersized, holding losers) and write a concrete rule "
               "to stop each one. 4) Save 2-5 lessons with market_playbook_save (kind=hands_on)."),
    "rules": ("WEEKEND SESSION — MONEY-RULES CHECK-UP. Read trading_rules and paper_portfolio. Based on your actual results, would "
              "any money rule work better changed (e.g. max_risk_per_trade_pct, max_stop_loss_pct, min_reward_to_risk, "
              "max_open_positions, daily_loss_limit_pct)? If yes, call market_rules_propose with each change, the new value and "
              "the evidence (your trades/numbers). These are only SUGGESTIONS — __OWNER__ approves or declines them on the dashboard. "
              "If nothing should change, say why."),
    "backtest": ("WEEKEND SESSION — BACKTESTING. Use market_backtest to test the strategies you actually trade (trend following, "
                 "mean reversion, breakouts, trend pullbacks) on the tickers you trade most (SPY, QQQ, DIA, IWM and your watchlist), "
                 "over 2 and 5 years, with and without a stop. Compare each against buy-and-hold. Conclude: which strategy/ticker "
                 "combinations actually made money, which didn't, and how you'll change your trading. Save the conclusions as "
                 "lessons too (market_playbook_save kind=strategy)."),
    "experiment": ("WEEKEND SESSION — STRATEGY EXPERIMENT FROM THE OWNER'S BOOKS. Pick ONE idea from his library (market_playbook shows "
                   "the books' principles; market_library_search for details) — e.g. Lynch's growth-at-a-reasonable-price, Graham's "
                   "margin of safety, Douglas's process discipline, Fisher's quality growth. Turn it into a concrete, testable rule. "
                   "Test what can be tested with market_backtest (price rules) and market_fundamentals (valuation screens on real "
                   "companies today), and say honestly what can't be backtested. Decide whether to add it to your playbook."),
    "books": ("WEEKEND SESSION — BOOK STUDY. Re-read a section of one of __OWNER__'s books (market_library_search / market_library_study), "
              "then test yourself: for 3-5 of its principles, show how each applied (or should have) to a real trade you made. "
              "Save 2-5 lessons with market_playbook_save (kind=library), naming the book."),
    "bigpicture": ("WEEKEND SESSION — BIG-PICTURE MARKET CHECK. With market_snapshot, market_technicals (daily) on SPY, QQQ, IWM, DIA and "
                   "the sector ETFs (XLK, XLF, XLE, XLV, XLI, XLY, XLP, XLU, XLRE, XLB, XLC), yields and the dollar, plus market_news: "
                   "is the market trending up, down or sideways? Which sectors lead and lag? What are rates doing? Decide what style "
                   "fits next week (trend following vs mean reversion, long vs short bias, position size)."),
    "research": ("WEEKEND SESSION — LONG-TERM STOCK RESEARCH. Pick 2-3 real companies worth owning for months or years (from your "
                 "watchlist, strong sectors, or your books' criteria). For each, market_fundamentals (growth, margins, debt, "
                 "valuation), market_history (multi-year trend), and real recent news you read. Verdict per company: buy zone, "
                 "what would make you wrong, and fair value reasoning. No trades today — this is research."),
    "calendar": ("WEEKEND SESSION — WEEK-AHEAD CALENDAR. Use market_earnings_calendar for the tickers you hold and watch, and news_search / "
                 "web_read for this week's economic calendar (Fed meetings/speakers, CPI/PPI, jobs reports, GDP, retail sales) with "
                 "dates and times (Eastern). List each event, the date/time, which of your stocks it can move, and how you'll handle "
                 "it (avoid holding through it, smaller size, or trade the reaction)."),
    "gameplan": ("WEEKEND SESSION — MONDAY GAME PLAN. Read the weekend news (market_news, news_search), today's big-picture and "
                 "calendar write-ups (market_weekend_notes), and your playbook. Build Monday's watchlist: 3-8 tickers, each with "
                 "direction, entry level, stop, target, size by risk (about 1% of the account), the catalyst, and what would cancel "
                 "the idea. Add them with watchlist. No trades now (the stock market is closed)."),
}


PROMPTS.update({
    "premarket": ("PRE-MARKET SESSION (before the open). 1) market_snapshot: futures, VIX, yields, dollar, oil, bitcoin. 2) market_news, "
                  "news_search and web_read the actual articles: what happened overnight that moves stocks today (earnings, economic data "
                  "due today, Fed, company news on your watchlist and open trades). 3) market_earnings_calendar for your holdings and "
                  "watchlist. 4) Write today's plan: market trend, which setups you'll act on, entry/stop/target and size by risk, and "
                  "place or update STANDING ORDERS (paper_order_place / paper_order_cancel) at the breakout prices so they fill the "
                  "moment the market moves. Save 1-2 news lessons with market_playbook_save (kind=news, real article + link)."),
    "readbooks": ("EVENING STUDY — THE OWNER'S TRADING BOOKS. Read a section of one of your books (market_library_study for the next part, "
                  "or market_library_search for a topic you need — rotate through O'Neil, Minervini, Douglas, Tharp, Schwager). Then: "
                  "how does it apply to your open trades, today's closed trades and your watchlist? Change anything it tells you to "
                  "(cancel/adjust a standing order, tighten a stop, drop a weak setup). Save 2-4 lessons with market_playbook_save "
                  "(kind=library), naming the book."),
    "evening": ("NIGHT SESSION. 1) Evening news that will move tomorrow (market_news, news_search, web_read the articles): after-hours "
                "earnings, guidance, economic news, anything on your open trades and watchlist. 2) market_technicals (daily) on your "
                "watchlist and today's strongest stocks: which are setting up for a breakout tomorrow? 3) Update STANDING ORDERS for "
                "tomorrow (paper_order_place at the pivot, paper_order_cancel for broken setups). 4) Save 1-2 lessons (kind=news or "
                "hands_on). No buying now — the market is closed; orders fill automatically tomorrow."),
})


def prompt(kind: str) -> str:
    if kind in ("premarket", "readbooks", "evening"):
        return PROMPTS[kind] + " Facts and real data only — never invent numbers, headlines or sources. Reply with what you learned and did."
    return PROMPTS[kind] + _SAVE.format(kind=kind)


# ---------------- write-ups ----------------
def _dir(acct: str | None = None) -> Path:
    from shared import trading_accounts as TA
    a = acct or TA.current()
    return DIR / a


def save_note(kind: str, title: str, content: str) -> dict:
    d = _dir()
    d.mkdir(parents=True, exist_ok=True)
    day = time.strftime("%Y-%m-%d")
    safe = re.sub(r"[^a-z0-9]+", "-", kind.lower()).strip("-") or "note"
    p = d / f"{day}-{safe}.md"
    p.write_text(f"# {title.strip()[:150]}\n\n_{time.strftime('%A %B %d, %Y %I:%M %p')} · Market Analyst · {kind}_\n\n{content.strip()}\n")
    return {"saved": p.name}


def notes(limit: int = 30, acct: str | None = None) -> list[dict]:
    d = _dir(acct)
    if not d.exists():
        return []
    out = []
    for p in sorted(d.glob("*.md"), reverse=True)[:limit]:
        txt = p.read_text()
        title = txt.splitlines()[0].lstrip("# ").strip() if txt else p.stem
        out.append({"file": p.name, "date": p.name[:10], "kind": p.stem[11:], "title": title, "content": txt})
    return out


# ---------------- money-rule proposals (__OWNER__ approves) ----------------
def _props() -> list[dict]:
    try:
        return json.loads(PROPOSALS.read_text())
    except Exception:
        return []


def propose(changes: list[dict]) -> dict:
    from shared import trading_rules as tr
    cur = tr.rules()
    rows, bad = _props(), []
    for c in changes or []:
        k = str(c.get("rule", "")).strip()
        if k not in tr.DEFAULTS or k in ("approved_by_owner", "mode", "suggested", "graduation", "real_money_approval",
                                         "real_money_amount", "allowed_assets", "style_mix"):
            bad.append(k)
            continue
        old = cur.get(k)
        new = c.get("new_value")
        try:
            if isinstance(old, bool):
                new = str(new).lower() in ("true", "yes", "1")
            elif isinstance(old, (int, float)):
                new = float(new)
                new = int(new) if new.is_integer() else new
        except Exception:
            bad.append(k)
            continue
        from shared import trading_accounts as _TA
        rows.append({"id": uuid.uuid4().hex[:8], "trader": _TA.ACCOUNTS[_TA.current()]["name"], "rule": k, "label": tr.PLAIN.get(k, k), "old": old, "new": new,
                     "why": str(c.get("why", ""))[:600], "status": "pending", "proposed": time.strftime("%Y-%m-%d %H:%M")})
    PROPOSALS.write_text(json.dumps(rows, indent=1))
    return {"proposed": len(changes or []) - len(bad), "not_allowed": bad,
            "note": "Waiting for __OWNER__'s approval on the dashboard — nothing changed yet."}


def pending() -> list[dict]:
    return [p for p in _props() if p["status"] == "pending"]


def decide(pid: str, approve: bool) -> dict:
    from shared import trading_rules as tr
    rows = _props()
    for p in rows:
        if p["id"] == pid and p["status"] == "pending":
            if approve:
                r = tr.rules()
                r[p["rule"]] = p["new"]
                tr.save(r)
            p["status"] = "approved" if approve else "declined"
            p["decided"] = time.strftime("%Y-%m-%d %H:%M")
            PROPOSALS.write_text(json.dumps(rows, indent=1))
            return {"ok": True, "message": (f"Changed: {p['label']} {p['old']} → {p['new']}." if approve else f"Kept: {p['label']} stays {p['old']}.")}
    return {"ok": False, "message": "That suggestion is gone or was already decided."}


# ---------------- backtesting (daily prices, Yahoo Finance) ----------------
STRATEGIES = {
    "buy_hold": "Buy on day one, hold to the end.",
    "sma_cross": "Long when the fast SMA (default 20) is above the slow SMA (default 50); out when below.",
    "trend_pullback": "Only when price is above the 200-day SMA: buy when RSI(14) drops below 40, sell when RSI rises above 65.",
    "rsi_reversion": "Buy when RSI(14) < 30, sell when RSI > 55 (mean reversion).",
    "breakout": "Buy when price closes above the highest close of the last N days (default 20); sell below the lowest close of the last N/2 days.",
}


def _rsi(closes: list[float], n: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    ag, al = gains / n, losses / n
    out[n] = 100 - 100 / (1 + ag / al) if al else 100.0
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
        out[i] = 100 - 100 / (1 + ag / al) if al else 100.0
    return out


def _sma(closes: list[float], n: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    s = 0.0
    for i, c in enumerate(closes):
        s += c
        if i >= n:
            s -= closes[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def backtest(ticker: str, strategy: str, years: float = 2, stop_pct: float | None = None, fast: int = 20, slow: int = 50,
             lookback: int = 20) -> dict:
    """Simulates the strategy on daily closes (long only, all-in when in a trade, no fees). Returns honest stats."""
    import yfinance as yf
    if strategy not in STRATEGIES:
        return {"error": f"Unknown strategy. Choose one of: {', '.join(STRATEGIES)}."}
    years = max(0.5, min(float(years or 2), 15))
    hist = yf.Ticker(ticker.upper()).history(period=f"{int(math.ceil(years + 1))}y", interval="1d", auto_adjust=True)
    if hist is None or len(hist) < 260:
        return {"error": f"Not enough price history for {ticker}."}
    closes = [float(x) for x in hist["Close"].tolist()]
    dates = [d.strftime("%Y-%m-%d") for d in hist.index]
    start = max(210, len(closes) - int(years * 252))
    rsi, sf, ss, s200 = _rsi(closes), _sma(closes, fast), _sma(closes, slow), _sma(closes, 200)
    equity, pos, entry, trades, curve, entry_date = 1.0, False, 0.0, [], [], ""
    peak, maxdd, days_in = 1.0, 0.0, 0
    for i in range(start, len(closes)):
        c = closes[i]
        if pos:
            days_in += 1
            exit_ = False
            if stop_pct and c <= entry * (1 - stop_pct / 100):
                exit_ = True
            elif strategy == "sma_cross" and sf[i] is not None and ss[i] is not None and sf[i] < ss[i]:
                exit_ = True
            elif strategy == "trend_pullback" and rsi[i] is not None and rsi[i] > 65:
                exit_ = True
            elif strategy == "rsi_reversion" and rsi[i] is not None and rsi[i] > 55:
                exit_ = True
            elif strategy == "breakout" and c < min(closes[i - max(2, lookback // 2):i]):
                exit_ = True
            if exit_ or i == len(closes) - 1:
                r = c / entry - 1
                equity *= 1 + r
                trades.append({"in": entry_date, "out": dates[i], "return_pct": round(r * 100, 2)})
                pos = False
        else:
            go = False
            if strategy == "buy_hold" and i == start:
                go = True
            elif strategy == "sma_cross" and sf[i] is not None and ss[i] is not None and sf[i] > ss[i]:
                go = True
            elif strategy == "trend_pullback" and s200[i] is not None and c > s200[i] and rsi[i] is not None and rsi[i] < 40:
                go = True
            elif strategy == "rsi_reversion" and rsi[i] is not None and rsi[i] < 30:
                go = True
            elif strategy == "breakout" and c > max(closes[i - lookback:i]):
                go = True
            if go and i < len(closes) - 1:
                pos, entry, entry_date = True, c, dates[i]
        cur = equity * (closes[i] / entry if pos else 1)
        peak = max(peak, cur)
        maxdd = max(maxdd, (peak - cur) / peak)
        curve.append(cur)
    bh = closes[-1] / closes[start] - 1
    wins = [t for t in trades if t["return_pct"] > 0]
    total = curve[-1] - 1 if curve else 0
    return {"ticker": ticker.upper(), "strategy": strategy, "rules": STRATEGIES[strategy], "from": dates[start], "to": dates[-1],
            "stop_pct": stop_pct, "trades": len(trades), "win_rate_pct": round(100 * len(wins) / len(trades), 1) if trades else None,
            "total_return_pct": round(total * 100, 2), "buy_and_hold_return_pct": round(bh * 100, 2),
            "beat_buy_and_hold": total > bh, "max_drawdown_pct": round(maxdd * 100, 2),
            "time_in_market_pct": round(100 * days_in / max(1, len(closes) - start), 1),
            "avg_trade_pct": round(sum(t["return_pct"] for t in trades) / len(trades), 2) if trades else None,
            "last_trades": trades[-5:],
            "caveats": "Daily closes, long only, no fees/slippage, all-in per trade. Past results don't guarantee future ones."}


def earnings_calendar(tickers: list[str]) -> list[dict]:
    import yfinance as yf
    out = []
    for t in [x.upper().strip() for x in tickers if x.strip()][:25]:
        try:
            cal = yf.Ticker(t).calendar or {}
            d = cal.get("Earnings Date") if isinstance(cal, dict) else None
            out.append({"ticker": t, "next_earnings": [str(x) for x in d] if isinstance(d, (list, tuple)) else (str(d) if d else None)})
        except Exception as e:
            out.append({"ticker": t, "error": str(e)[:80]})
    return out

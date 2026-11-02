"""__OWNER__'s money rules for the Market Analyst — HARD limits enforced in code before any trade is placed.
A trade that breaks a rule is refused, whatever the agent thinks. Practice (paper) money only until the
graduation test is passed AND __OWNER__ switches real money on himself (there is no real-money trading code
at all yet). Rules live in data/trading_rules.json; values marked "suggested" are cautious defaults
waiting for __OWNER__'s OK.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "data" / "trading_rules.json"
EQUITY = ROOT / "data" / "paper_equity.jsonl"
ET = ZoneInfo("America/New_York")

DEFAULTS = {
    # __OWNER__'s answers, Oct 16 2026: "whatever makes the most money" — the analyst chooses its own strategy,
    # sizes and stops from research and the library. Only wide safety nets and broker realities stay hard.
    "approved_by_owner": True,
    "mode": "practice",                      # practice only; "real" needs graduation + __OWNER__ switching it on
    "practice_start_cash": 100,              # Oct 22: $100 + $100 every month, like the real plan
    "real_money_amount": "$100 added each month",
    "allowed_assets": ["stock", "etf", "crypto", "option"],
    "allow_short_selling": True,             # __OWNER__, Oct 16: allowed (practice). Real money: shorting needs a margin account.
    "allow_options": True,                   # __OWNER__, Oct 16: allowed — BUYING calls/puts only (most you can lose = what you paid)
    "allow_margin": False,
    "min_stock_price": 1,                    # no penny stocks / OTC (often can't be bought or sold at a normal broker)
    "max_position_pct": 100,                 # __OWNER__: can be split or all in one
    "max_open_positions": 25,
    "max_stop_loss_pct": 25,                 # the analyst picks its own stop on every trade; safety net only
    "max_risk_per_trade_pct": 10,            # safety net: most one trade can lose if its stop is hit
    "min_reward_to_risk": 1.5,
    "daily_loss_limit_pct": 10,              # safety net: no new trades for the day after a 10% drop
    "day_trades_only_in_market_hours": True,
    "blocked_tickers": [],
    "blocked_sectors": [],
    "style_mix": {"day": None, "swing": None, "long": None},   # __OWNER__: whatever makes the most money
    "graduation": {"profitable_months_in_a_row": 3, "min_closed_trades": 20, "lessons_on_every_trade": True,
                   "max_drawdown_pct": 20},
    "real_money_approval": {"start": "every trade", "no_approval_after_profitable_real_months": 2},
    "suggested": [],
}

PLAIN = {
    "practice_start_cash": "Practice money to start with ($)",
    "real_money_amount": "Real money (later)",
    "allowed_assets": "What it can buy",
    "allow_short_selling": "Betting on stocks going down (shorting)",
    "allow_options": "Options (buying calls and puts)",
    "allow_margin": "Borrowing money (margin)",
    "min_stock_price": "Cheapest stock it may buy ($, no penny stocks)",
    "max_position_pct": "Most in any one stock (% of account)",
    "max_open_positions": "Most holdings at once",
    "max_stop_loss_pct": "Safety net: stop-loss can be at most (% below entry)",
    "max_risk_per_trade_pct": "Safety net: most one trade can lose (% of account)",
    "min_reward_to_risk": "Minimum reward-to-risk",
    "daily_loss_limit_pct": "Safety net: stop for the day if the account is down (%)",
    "day_trades_only_in_market_hours": "Stock day trades only while the market is open",
    "blocked_tickers": "Never buy these",
    "blocked_sectors": "Never buy these industries",
    "graduation": "Before real money, practice must show",
    "real_money_approval": "With real money, ask __OWNER__ before",
}


def rules() -> dict:
    try:
        r = json.loads(RULES.read_text())
    except Exception:
        r = {}
    if r.get("rules_version") == 2:          # Oct 16 evening: __OWNER__ allowed shorting and options
        r.update({"rules_version": 3, "allow_short_selling": True, "allow_options": True,
                  "allowed_assets": sorted(set((r.get("allowed_assets") or []) + ["option"]))})
        RULES.write_text(json.dumps({**DEFAULTS, **r}, indent=1))
    if r.get("rules_version") != 3:          # Oct 16: replace the old cautious defaults with __OWNER__'s answers
        r = {"rules_version": 3}
    merged = {**DEFAULTS, **r}
    merged["graduation"] = {**DEFAULTS["graduation"], **(r.get("graduation") or {})}
    if not RULES.exists() or r == {"rules_version": 3}:
        RULES.parent.mkdir(exist_ok=True)
        RULES.write_text(json.dumps(merged, indent=1))
    return merged


def save(r: dict) -> None:
    RULES.write_text(json.dumps(r, indent=1))


# Official NYSE calendar (NYSE Group announcement, Dec 2025): full-day closures and 1:00pm early closes.
NYSE_HOLIDAYS = {"2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
                 "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"}
NYSE_EARLY_CLOSE = {"2026-11-27", "2026-12-24", "2027-11-26"}


def market_open(now: datetime | None = None) -> bool:
    """US stock market regular hours: 9:30am-4:00pm Eastern, Mon-Fri, except NYSE holidays (1:00pm on early-close days)."""
    n = (now or datetime.now(ET)).astimezone(ET)
    day = n.strftime("%Y-%m-%d")
    if n.weekday() >= 5 or day in NYSE_HOLIDAYS:
        return False
    close = (13, 0) if day in NYSE_EARLY_CLOSE else (16, 0)
    return (9, 30) <= (n.hour, n.minute) < close


_OPT = __import__("re").compile(r"^([A-Z.^]{1,6})(\d{6})([CP])(\d{8})$")


def option_expiry(symbol: str):
    """Expiry date of an option contract symbol like AAPL261120C00200000 (None if it isn't one)."""
    m = _OPT.match((symbol or "").upper())
    if not m:
        return None
    from datetime import date
    y, mo, d = int(m.group(2)[:2]), int(m.group(2)[2:4]), int(m.group(2)[4:])
    return date(2000 + y, mo, d)


def asset_type(ticker: str) -> str:
    t = ticker.upper()
    if t.endswith("-USD"):
        return "crypto"
    if _OPT.match(t):
        return "option"
    try:
        import yfinance as yf
        q = (yf.Ticker(t).info or {}).get("quoteType", "")
    except Exception:
        q = ""
    return {"EQUITY": "stock", "ETF": "etf", "CRYPTOCURRENCY": "crypto", "OPTION": "option",
            "MUTUALFUND": "fund", "FUTURE": "future"}.get(q, "stock" if q == "" else q.lower())


def _eq_file(acct: str | None = None):
    from shared import trading_accounts as TA
    return TA.path("equity", acct)


def equity_history(acct: str | None = None) -> list[dict]:
    f = _eq_file(acct)
    if not f.exists():
        return []
    out = []
    for line in f.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def check(trade: dict, book: dict, price: float, equity: float) -> list[str]:
    """Every rule the trade would break (empty list = allowed)."""
    r, bad = rules(), []
    t = trade["ticker"].upper()
    side, size = trade.get("side", "long"), float(trade["size_usd"])
    stop, target = float(trade["stop"]), float(trade["target"])
    if r["mode"] != "practice":
        bad.append("Real-money mode isn't available — practice only.")
    if t in [x.upper() for x in r["blocked_tickers"]]:
        bad.append(f"{t} is on __OWNER__'s never-buy list.")
    kind = asset_type(t)
    if kind not in r["allowed_assets"]:
        bad.append(f"{t} is a {kind}; allowed: {', '.join(r['allowed_assets'])}.")
    if kind in ("stock", "etf") and price < float(r.get("min_stock_price") or 0):
        bad.append(f"{t} is ${price:.2f}; the rule is no stocks under ${r['min_stock_price']}.")
    if side == "short" and not r["allow_short_selling"]:
        bad.append("Short selling isn't allowed.")
    if kind == "option":
        if not r.get("allow_options"):
            bad.append("Options aren't allowed.")
        if side != "long":
            bad.append("Options can only be BOUGHT (calls or puts) — selling/writing options isn't allowed (the loss has no limit).")
        exp = option_expiry(t)
        if exp is not None:
            days = (exp - datetime.now(ET).date()).days
            if days < 3:
                bad.append(f"That option expires in {days} day(s); buy contracts with at least 3 days left.")
    if r["blocked_sectors"]:
        try:
            import yfinance as yf
            info = yf.Ticker(t).info or {}
            sec = f"{info.get('sector', '')} {info.get('industry', '')}".lower()
            hit = [s for s in r["blocked_sectors"] if s.lower() in sec]
            if hit:
                bad.append(f"{t} is in a blocked industry ({', '.join(hit)}).")
        except Exception:
            pass
    if len(book.get("open", [])) >= r["max_open_positions"]:
        bad.append(f"Already holding the maximum {r['max_open_positions']} positions.")
    if size > equity * r["max_position_pct"] / 100:
        bad.append(f"Too big: max {r['max_position_pct']}% of the ${equity:,.0f} account (${equity * r['max_position_pct'] / 100:,.0f}).")
    stop_pct = abs(price - stop) / price * 100
    if stop_pct > r["max_stop_loss_pct"] and kind != "option":     # option premiums swing a lot; the risk check below still applies
        bad.append(f"Stop-loss is {stop_pct:.1f}% away; the rule is within {r['max_stop_loss_pct']}%.")
    risk_usd = size * stop_pct / 100
    if risk_usd > equity * r["max_risk_per_trade_pct"] / 100:
        bad.append(f"Risks ${risk_usd:,.0f} if the stop hits; max is {r['max_risk_per_trade_pct']}% of the account "
                   f"(${equity * r['max_risk_per_trade_pct'] / 100:,.0f}).")
    rr = abs(target - price) / abs(price - stop) if price != stop else 0
    if rr < r["min_reward_to_risk"]:
        bad.append(f"Reward-to-risk is {rr:.1f}; the rule is at least {r['min_reward_to_risk']}.")
    if trade.get("horizon") == "day" and r["day_trades_only_in_market_hours"] and kind != "crypto" and not market_open():
        bad.append("Day trades only while the stock market is open (9:30am–4pm ET, weekdays).")
    today = datetime.now(ET).strftime("%Y-%m-%d")
    start = next((e["equity"] for e in equity_history() if e.get("ts", "").startswith(today)), None)   # current trader's account
    if start and equity <= start * (1 - r["daily_loss_limit_pct"] / 100):
        bad.append(f"Daily loss limit reached (down {((start - equity) / start * 100):.1f}% today) — no new trades until tomorrow.")
    if not trade.get("sources"):
        bad.append("Name at least one source (title, link, date) for why you're taking this trade.")
    return bad


def snapshot(equity: float, cash: float, positions: list[dict], spy: float | None, acct: str | None = None,
             deposited: float | None = None) -> None:
    f_ = _eq_file(acct)
    f_.parent.mkdir(parents=True, exist_ok=True)
    with open(f_, "a") as f:
        f.write(json.dumps({"ts": datetime.now(ET).strftime("%Y-%m-%d %H:%M"), "equity": round(equity, 2), "cash": round(cash, 2),
                            "positions": positions, "spy": spy, "deposited": deposited}) + "\n")


def monthly_results(acct: str | None = None) -> list[dict]:
    """Profit or loss for each COMPLETED calendar month, from the account snapshots — the monthly $100 deposit is
    NOT counted as profit (gain = end − start − money added that month)."""
    months: dict[str, list[dict]] = {}
    for e in equity_history(acct):
        months.setdefault(e.get("ts", "")[:7], []).append(e)
    this_month = datetime.now(ET).strftime("%Y-%m")
    out, prev = [], None
    for m in sorted(k for k in months if k):
        rows = months[m]
        begin = prev if prev is not None else rows[0]
        added = (rows[-1].get("deposited") or 0) - (begin.get("deposited") or 0) if rows[-1].get("deposited") is not None and begin.get("deposited") is not None else 0
        gain = rows[-1]["equity"] - begin["equity"] - added
        if m != this_month:
            out.append({"month": m, "start": begin["equity"], "end": rows[-1]["equity"], "added": added, "gain": round(gain, 2),
                        "pct": round(gain / (begin["equity"] + added) * 100, 2) if begin["equity"] + added else 0})
        prev = rows[-1]
    return out


def graduation(book: dict, equity: float, spy_return: float | None, acct: str | None = None) -> dict:
    from shared import trading_accounts as TA
    g = rules()["graduation"]
    closed = book.get("closed", [])
    put_in = TA.deposited(book)
    ret = (equity / put_in - 1) * 100 if put_in else 0
    peak, dd = None, 0.0
    for e in equity_history(acct):
        peak = e["equity"] if peak is None else max(peak, e["equity"])
        if peak:
            dd = max(dd, (peak - e["equity"]) / peak * 100)
    streak = 0
    for m in reversed(monthly_results(acct)):
        if m["pct"] > 0:
            streak += 1
        else:
            break
    need = g["profitable_months_in_a_row"]
    missing = [c for c in closed if not c.get("lesson")]
    checks = [
        {"rule": f"Made money {need} full months in a row (month by month)", "now": f"{streak} in a row so far", "ok": streak >= need},
        {"rule": f"At least {g['min_closed_trades']} completed trades (enough decisions to judge)", "now": f"{len(closed)}", "ok": len(closed) >= g["min_closed_trades"]},
        {"rule": "Reviewed every closed trade on time (a lesson for each)", "now": (f"{len(missing)} missing" if missing else "all done"),
         "ok": not missing or not g["lessons_on_every_trade"]},
        {"rule": f"Never more than {g['max_drawdown_pct']}% below its high point", "now": f"worst drop {dd:.1f}%", "ok": dd <= g["max_drawdown_pct"]},
    ]
    spy_txt = f"Total so far {ret:+.1f}%" + (f" vs S&P 500 {spy_return:+.1f}% (for comparison)." if spy_return is not None else ".")
    return {"ready": all(c["ok"] for c in checks), "checks": checks, "months": monthly_results(acct),
            "note": spy_txt + " Even when ready, real money only starts when __OWNER__ switches it on himself."}

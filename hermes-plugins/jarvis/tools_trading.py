"""Market Analyst's trading desk — technical analysis, pre-market snapshot,
a watchlist, and a PAPER (fake-money) trading account that is graded
automatically.

Why paper first (__OWNER__'s goal, 2026-10-14, is to eventually let the analyst
trade real money on its own): an AI trader has to prove an edge before real
money is at risk. Every paper trade records entry, stop, target, size, horizon
and thesis; positions are marked to market with real prices, stops/targets are
honored using the actual intraday highs/lows since entry, and the scorecard
compares results against simply holding SPY over the same period. There is no
broker connection in this file and no way to place a real order.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
DATA = _ROOT / "data"
from shared import trading_accounts as TA  # noqa: E402  (per-trader files: long-term vs swing)
DEFAULT_WATCH = ["SPY", "QQQ", "DIA", "IWM", "BTC-USD"]
MAX_POSITION_PCT = 0.20       # no single paper trade over 20% of the account
MAX_OPEN = 10


def _yf():
    import yfinance as yf
    return yf


def _err(e) -> str:
    return json.dumps({"error": str(e)[:400]})


def _load(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _save(p: Path, obj) -> None:
    DATA.mkdir(exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, default=str))


def _r(x, n=2):
    try:
        return round(float(x), n)
    except Exception:
        return None


# ---- technicals ---------------------------------------------------------------

def market_technicals(args: dict, **kwargs) -> str:
    try:
        t = args["ticker"].upper().strip()
        tf = args.get("timeframe") or "daily"
        period, interval = {"daily": ("1y", "1d"), "hourly": ("60d", "1h"), "15min": ("10d", "15m")}[tf]
        h = _yf().Ticker(t).history(period=period, interval=interval)
        if len(h) < 30:
            return _err(f"Not enough price history for {t}")
        c, hi, lo, v = h["Close"], h["High"], h["Low"], h["Volume"]
        delta = c.diff()
        up, dn = delta.clip(lower=0).ewm(alpha=1 / 14).mean(), (-delta.clip(upper=0)).ewm(alpha=1 / 14).mean()
        rsi = 100 - 100 / (1 + up / dn)
        ema12, ema26 = c.ewm(span=12).mean(), c.ewm(span=26).mean()
        macd = ema12 - ema26
        signal = macd.ewm(span=9).mean()
        sma20, std20 = c.rolling(20).mean(), c.rolling(20).std()
        tr = (hi - lo).combine((hi - c.shift()).abs(), max).combine((lo - c.shift()).abs(), max)
        atr = tr.rolling(14).mean()
        last = float(c.iloc[-1])
        out = {
            "ticker": t, "timeframe": tf, "as_of": str(h.index[-1]), "price": _r(last),
            "rsi14": _r(rsi.iloc[-1], 1),
            "sma20": _r(sma20.iloc[-1]), "sma50": _r(c.rolling(50).mean().iloc[-1]),
            "sma200": _r(c.rolling(200).mean().iloc[-1]) if len(c) >= 200 else None,
            "macd": _r(macd.iloc[-1], 3), "macd_signal": _r(signal.iloc[-1], 3),
            "macd_cross": "bullish" if macd.iloc[-1] > signal.iloc[-1] and macd.iloc[-2] <= signal.iloc[-2]
                          else "bearish" if macd.iloc[-1] < signal.iloc[-1] and macd.iloc[-2] >= signal.iloc[-2] else "none",
            "bollinger_upper": _r(sma20.iloc[-1] + 2 * std20.iloc[-1]), "bollinger_lower": _r(sma20.iloc[-1] - 2 * std20.iloc[-1]),
            "atr14": _r(atr.iloc[-1]), "atr_pct": _r(atr.iloc[-1] / last * 100),
            "volume_vs_20avg": _r(v.iloc[-1] / v.rolling(20).mean().iloc[-1]) if v.iloc[-1] else None,
            "recent_high_20": _r(hi.tail(20).max()), "recent_low_20": _r(lo.tail(20).min()),
            "change_5_bars_pct": _r((last / c.iloc[-6] - 1) * 100),
        }
        if out["sma50"] and out["sma200"]:
            out["trend"] = "uptrend" if last > out["sma50"] > out["sma200"] else "downtrend" if last < out["sma50"] < out["sma200"] else "mixed"
        return json.dumps(out)
    except Exception as e:
        return _err(e)


PREMARKET = {"S&P 500 futures": "ES=F", "Nasdaq futures": "NQ=F", "Dow futures": "YM=F", "Russell 2000 futures": "RTY=F",
             "VIX": "^VIX", "10-year yield": "^TNX", "Oil (WTI)": "CL=F", "Gold": "GC=F", "Bitcoin": "BTC-USD", "Dollar index": "DX-Y.NYB"}


def market_snapshot(args: dict, **kwargs) -> str:
    """Futures, volatility, rates, commodities, crypto, plus the watchlist."""
    try:
        yf = _yf()
        out = {}
        for name, sym in {**PREMARKET, **{w: w for w in _load(TA.path("watch"), DEFAULT_WATCH)}}.items():
            try:
                fi = yf.Ticker(sym).fast_info
                last, prev = fi.get("lastPrice"), fi.get("previousClose")
                out[name] = {"symbol": sym, "price": _r(last), "change_pct": _r((last - prev) / prev * 100) if last and prev else None}
            except Exception:
                out[name] = {"symbol": sym, "error": "no data"}
        return json.dumps({"as_of": time.strftime("%Y-%m-%d %H:%M %Z"), "markets": out})
    except Exception as e:
        return _err(e)


# ---- watchlist ----------------------------------------------------------------

def watchlist(args: dict, **kwargs) -> str:
    w = _load(TA.path("watch"), list(DEFAULT_WATCH))
    for t in args.get("add") or []:
        t = t.upper().strip()
        if t and t not in w:
            w.append(t)
    for t in args.get("remove") or []:
        w = [x for x in w if x != t.upper().strip()]
    if args.get("add") or args.get("remove"):
        _save(TA.path("watch"), w)
    return json.dumps({"watchlist": w})


# ---- paper trading ------------------------------------------------------------

def _book():
    return _load(TA.path("paper"), TA.new_book())


def _price(t: str) -> float:
    tk = _yf().Ticker(t)
    try:
        v = float(tk.fast_info["lastPrice"])
        if v > 0:
            return v
    except Exception:
        pass
    h = tk.history(period="5d")            # option contracts: fast_info isn't always available
    if h is None or h.empty:
        raise ValueError(f"No price for {t}")
    return float(h["Close"].iloc[-1])


def _is_option(t: str) -> bool:
    from shared import trading_rules as tr
    return tr.option_expiry(t) is not None


def _settle(book: dict) -> list[str]:
    """Close positions whose stop or target was hit (using real highs/lows since entry)."""
    yf, notes, still = _yf(), [], []
    from shared import trading_rules as tr
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _Z
    now_et = _dt.now(_Z("America/New_York"))
    for p in book["open"]:
        exp = tr.option_expiry(p["ticker"])
        if exp and (now_et.date() > exp or (now_et.date() == exp and now_et.hour >= 16)):
            try:
                px = _price(p["ticker"])
            except Exception:
                px = 0.0
            _close(book, p, px, "option expired", f"{exp} 16:00:00")
            notes.append(f"{p['ticker']} expired (closed at {px})")
            continue
        try:
            h = yf.Ticker(p["ticker"]).history(start=p["opened"][:10], interval="15m" if p["horizon"] == "day" else "1d")
            hit = None
            for idx, row in h.iterrows():
                if str(idx) < p["opened"]:
                    continue
                long = p["side"] == "long"
                if (long and row["Low"] <= p["stop"]) or (not long and row["High"] >= p["stop"]):
                    hit = ("stop", p["stop"], str(idx)); break
                if (long and row["High"] >= p["target"]) or (not long and row["Low"] <= p["target"]):
                    hit = ("target", p["target"], str(idx)); break
            if hit:
                _close(book, p, hit[1], f"{hit[0]} hit", hit[2])
                notes.append(f"{p['ticker']} {hit[0]} hit at {hit[1]}")
            else:
                still.append(p)
        except Exception:
            still.append(p)
    book["open"] = still
    return notes


def _close(book, p, price, reason, when=None):
    qty = p["qty"]
    pnl = (price - p["entry"]) * qty if p["side"] == "long" else (p["entry"] - price) * qty
    book["cash"] += p["entry"] * qty + pnl
    risk = abs(p["entry"] - p["stop"]) * qty
    book["closed"].append({**p, "exit": _r(price), "closed": when or time.strftime("%Y-%m-%d %H:%M:%S"),
                           "reason": reason, "pnl": _r(pnl), "r_multiple": _r(pnl / risk) if risk else None,
                           "lesson": None})        # filled in at the next study session (trade_lesson_save)


_MARKET_WORDS = re.compile(r"\b(stocks?|shares?|market|markets|wall street|s&p|nasdaq|dow|index|indexes|etf|fund|futures|"
                           r"earnings|revenue|guidance|fed|federal reserve|rates?|yields?|treasur|inflation|cpi|jobs report|"
                           r"economy|economic|gdp|recession|tariffs?|oil|crude|bitcoin|crypto|ethereum|rally|selloff|sell-off|"
                           r"bull|bear|investors?|trading|traders?|analysts?|upgrade|downgrade|price target|technical|rsi|"
                           r"moving average|chart|outlook|forecast|semiconductor|chips?|tech sector|banks?)\b", re.I)


def _off_topic(ticker: str, sources: list) -> list:
    """Titles that have nothing to do with the trade. Empty list = at least one source is relevant."""
    titles = [str(s.get("title", "")) for s in sources if isinstance(s, dict)]
    name = ""
    try:
        import yfinance as yf
        name = (yf.Ticker(ticker).info or {}).get("shortName", "") or ""
    except Exception:
        pass
    words = [w for w in re.findall(r"[A-Za-z]{4,}", name) if w.lower() not in {"corp", "corporation", "trust", "group", "holdings", "class", "fund", "shares", "spdr", "invesco", "ishares"}]
    for ti in titles:
        if re.search(r"(?<![A-Za-z])" + re.escape(ticker) + r"(?![A-Za-z])", ti) or _MARKET_WORDS.search(ti) \
                or any(w.lower() in ti.lower() for w in words):
            return []
    return titles or ["(no titles)"]


def _check_sources(t: str, sources: list) -> str | None:
    """None if the sources are real, read this session (48h) and about this trade; otherwise the refusal JSON."""
    args = {"sources": sources}
    fake = [s for s in (args.get("sources") or []) if not isinstance(s, dict) or not str(s.get("url", "")).startswith("http")
        or re.search(r"example\.(com|org|net)|placeholder|yourdomain|lorem", str(s.get("url", "")) + str(s.get("title", "")), re.I)]
    from shared import source_log
    unread = [s.get("url") for s in (args.get("sources") or []) if isinstance(s, dict) and s.get("url") and not source_log.seen(s["url"])]
    if unread and not fake:
        return json.dumps({"refused": True, "note": "These links weren't opened or returned by your news/web tools in the last "
                   "48 hours, so they can't be checked: " + ", ".join(unread[:4]) + ". Cite only articles you actually "
                   "found with market_news / news_search / web_search / web_read (use their exact links)."})
    if fake or not args.get("sources"):
        return json.dumps({"refused": True, "note": "Every source must be a REAL article or page you actually read this "
                   "session (its real URL from market_news / news_search / web_read). Never invent or use placeholder "
                   "links like example.com — __OWNER__'s rule is never to fabricate. Read real sources, then try again."})
    off = _off_topic(t, args.get("sources") or [])
    if off:
        return json.dumps({"refused": True, "note": ("None of your sources is about this trade or the market: " + "; ".join(off[:3]) +
                   ". A headline that only shares a word with the ticker (e.g. a 'spy' story for SPY) doesn't count. "
                   "Cite an article about " + t + ", its company/sector, or the market/economy moving it.")})
    return None


def paper_open(args: dict, **kwargs) -> str:
    try:
        book = _book()
        _settle(book)
        t, side = args["ticker"].upper().strip(), args.get("side", "long")
        if not args.get("_order_fill"):      # an order's sources were already checked when it was placed
            bad_src = _check_sources(t, args.get("sources") or [])
            if bad_src:
                return bad_src
        stop, target, size = float(args["stop"]), float(args["target"]), float(args["size_usd"])
        equity = book["cash"] + sum(p["entry"] * p["qty"] for p in book["open"])
        if size > book["cash"]:
            return _err("Not enough paper cash.")
        price = _price(t)
        if side == "long" and not (stop < price < target) or side == "short" and not (target < price < stop):
            return _err(f"Stop/target don't bracket the current price {price:.2f} for a {side}.")
        from shared import trading_rules
        broken = trading_rules.check({**args, "ticker": t}, book, price, equity)
        if broken:
            return json.dumps({"refused": True, "broken_rules": broken,
                               "note": "__OWNER__'s money rules are hard limits. Adjust the trade to fit them, or don't take it."})
        contracts = None
        if _is_option(t):
            contracts = int(size // (price * 100))
            if contracts < 1:
                return _err(f"One contract costs ${price * 100:,.0f} (premium {price:.2f} × 100); size_usd is too small.")
            size = contracts * price * 100
        qty = size / price
        pos = {"id": uuid.uuid4().hex[:6], "ticker": t, "side": side, "contracts": contracts, "entry": _r(price, 4), "qty": qty,
               "stop": stop, "target": target, "horizon": args.get("horizon", "swing"),
               "confidence": args.get("confidence"), "thesis": args.get("thesis", ""),
               "strategy": args.get("strategy", ""), "sources": (args.get("sources") or [])[:8],
               "library_used": args.get("library_used", ""),
               "opened": time.strftime("%Y-%m-%d %H:%M:%S")}
        book["cash"] -= size
        book["open"].append(pos)
        _save(TA.path("paper"), book)
        rr = abs(target - price) / abs(price - stop)
        return json.dumps({"opened": {**pos, "qty": _r(qty, 4)}, "reward_to_risk": _r(rr), "cash_left": _r(book["cash"])})
    except Exception as e:
        return _err(e)


def paper_close(args: dict, **kwargs) -> str:
    try:
        book = _book()
        p = next((x for x in book["open"] if x["id"] == args["id"]), None)
        if not p:
            return _err("No open paper position with that id.")
        reason = str(args.get("reason") or "").strip()
        if not reason or __import__("re").search(r"\b(hold|holding|keep|remains intact)\b", reason, __import__("re").I):
            return json.dumps({"not_closed": True, "note": "paper_close SELLS the position. Only call it when you decide to exit, "
                               "with the reason for exiting (stop/target logic, thesis broke, news). If you want to keep holding, "
                               "don't call paper_close."})
        _close(book, p, _price(p["ticker"]), reason)
        book["open"] = [x for x in book["open"] if x["id"] != p["id"]]
        _save(TA.path("paper"), book)
        return json.dumps({"closed": book["closed"][-1]})
    except Exception as e:
        return _err(e)


def paper_portfolio(args: dict, **kwargs) -> str:
    try:
        book = _book()
        notes = _settle(book)
        _save(TA.path("paper"), book)
        open_view, mv = [], 0.0
        for p in book["open"]:
            try:
                px = _price(p["ticker"])
            except Exception:
                px = p["entry"]
            val = p["entry"] * p["qty"] + ((px - p["entry"]) if p["side"] == "long" else (p["entry"] - px)) * p["qty"]
            mv += val
            open_view.append({"id": p["id"], "ticker": p["ticker"], "side": p["side"], "entry": p["entry"], "now": _r(px),
                              "stop": p["stop"], "target": p["target"], "unrealized": _r(val - p["entry"] * p["qty"]),
                              "opened": p["opened"], "horizon": p["horizon"], "thesis": p["thesis"][:160]})
        closed = book["closed"]
        wins = [c for c in closed if (c["pnl"] or 0) > 0]
        equity = book["cash"] + mv
        put_in = TA.deposited(book)            # $100 start + $100 every month
        ret = (equity / put_in - 1) * 100
        try:
            spy = _yf().Ticker("SPY").history(start=book["started"])["Close"]
            spy_ret = (spy.iloc[-1] / spy.iloc[0] - 1) * 100
        except Exception:
            spy_ret = None
        return json.dumps({
            "account": TA.ACCOUNTS[TA.current()]["name"], "money_put_in": _r(put_in), "profit": _r(equity - put_in),
            "plan": "$100 to start + $100 added on the 1st of every month, compounding (same as the real-money plan)",
            "started": book["started"], "starting_cash": book["start_cash"], "equity": _r(equity), "cash": _r(book["cash"]),
            "return_pct": _r(ret), "spy_return_same_period_pct": _r(spy_ret),
            "beating_spy": bool(ret > spy_ret) if spy_ret is not None else None,
            "closed_trades": len(closed), "win_rate_pct": _r(len(wins) / len(closed) * 100) if closed else None,
            "avg_r_multiple": _r(sum(c["r_multiple"] or 0 for c in closed) / len(closed)) if closed else None,
            "just_settled": notes, "open_positions": open_view, "last_5_closed": closed[-5:],
            "closed_trades_missing_a_lesson": [{"id": c["id"], "ticker": c["ticker"], "pnl": c["pnl"], "reason": c["reason"]}
                                               for c in closed if not c.get("lesson")][-10:],
            "graduation_to_real_money": __import__("shared.trading_rules", fromlist=["x"]).graduation(book, equity, spy_ret, TA.current()),
        }, default=str)
    except Exception as e:
        return _err(e)


SCHEMAS = {
    "market_technicals": {"name": "market_technicals",
        "description": "Technical indicators for a ticker: RSI, SMA 20/50/200 and trend, MACD and crossovers, Bollinger Bands, ATR (volatility), volume vs average, 20-bar high/low. Timeframes: daily (swing/long-term), hourly or 15min (day trading).",
        "parameters": {"type": "object", "properties": {"ticker": {"type": "string"},
            "timeframe": {"type": "string", "enum": ["daily", "hourly", "15min"]}}, "required": ["ticker"]}},
    "market_snapshot": {"name": "market_snapshot",
        "description": "Pre-market / whole-market snapshot: index futures, VIX, 10-year yield, oil, gold, dollar, bitcoin, plus every ticker on the watchlist.",
        "parameters": {"type": "object", "properties": {}}},
    "watchlist": {"name": "watchlist",
        "description": "Show, add to, or remove from __OWNER__'s watchlist.",
        "parameters": {"type": "object", "properties": {"add": {"type": "array", "items": {"type": "string"}},
            "remove": {"type": "array", "items": {"type": "string"}}}}},
    "paper_open": {"name": "paper_open",
        "description": ("Open a PAPER (practice-money) trade at the live price. __OWNER__'s money rules are checked first and "
                        "any trade that breaks one is refused (see trading_rules). Needs a stop-loss and target that bracket "
                        "the price, a dollar size, horizon, confidence (0-1), thesis, strategy and the SOURCES behind it."),
        "parameters": {"type": "object", "properties": {
            "ticker": {"type": "string"}, "side": {"type": "string", "enum": ["long", "short"]},
            "size_usd": {"type": "number"}, "stop": {"type": "number"}, "target": {"type": "number"},
            "horizon": {"type": "string", "enum": ["day", "swing", "long"]},
            "confidence": {"type": "number"}, "thesis": {"type": "string"},
            "strategy": {"type": "string", "description": "Which strategy (trend following, breakout, mean reversion, earnings catalyst, value...)."},
            "sources": {"type": "array", "items": {"type": "object", "properties": {
                "title": {"type": "string"}, "url": {"type": "string"}, "date": {"type": "string"}}},
                "description": "REQUIRED: the articles/data behind this trade (title, link, date)."},
            "library_used": {"type": "string", "description": "Which of __OWNER__'s library materials or playbook lessons you followed."}},
            "required": ["ticker", "side", "size_usd", "stop", "target", "horizon", "thesis", "sources"]}},
    "paper_close": {"name": "paper_close", "description": "Close an open paper position at the live price.",
        "parameters": {"type": "object", "properties": {"id": {"type": "string"}, "reason": {"type": "string"}}, "required": ["id"]}},
    "paper_portfolio": {"name": "paper_portfolio",
        "description": "Paper account scorecard: equity, return vs SPY over the same period, win rate, average R multiple, open positions with live P&L (stops/targets settled automatically), recent closed trades.",
        "parameters": {"type": "object", "properties": {}}},
}
def market_options_chain(args: dict, **kwargs) -> str:
    """Calls and puts for a stock near the current price, for one expiration."""
    try:
        t = args["ticker"].upper().strip()
        tk = _yf().Ticker(t)
        exps = list(tk.options or [])
        if not exps:
            return _err(f"No listed options for {t}.")
        exp = args.get("expiration") or next((e for e in exps if (time.mktime(time.strptime(e, "%Y-%m-%d")) - time.time()) / 86400 >= 7), exps[0])
        if exp not in exps:
            return json.dumps({"error": f"{exp} isn't an expiration for {t}", "expirations": exps[:16]})
        spot = _price(t)
        ch = tk.option_chain(exp)

        def rows(df):
            df = df[(df["strike"] >= spot * 0.85) & (df["strike"] <= spot * 1.15)]
            out = []
            for _, r in df.iterrows():
                out.append({"contract": r["contractSymbol"], "strike": float(r["strike"]), "last": _r(float(r["lastPrice"])),
                            "bid": _r(float(r.get("bid") or 0)), "ask": _r(float(r.get("ask") or 0)),
                            "implied_vol_pct": _r(float(r.get("impliedVolatility") or 0) * 100, 1),
                            "volume": int(r.get("volume") or 0) if r.get("volume") == r.get("volume") else 0,
                            "open_interest": int(r.get("openInterest") or 0) if r.get("openInterest") == r.get("openInterest") else 0,
                            "in_the_money": bool(r.get("inTheMoney"))})
            return out[:14]
        return json.dumps({"ticker": t, "price": _r(spot), "expiration": exp, "other_expirations": exps[:12],
                           "calls": rows(ch.calls), "puts": rows(ch.puts),
                           "note": ("To trade one, use paper_open with ticker = the contract symbol, side 'long' (buying only), "
                                    "stop/target on the option's PREMIUM, size_usd ≥ premium × 100 (whole contracts). Prefer "
                                    "liquid contracts (volume and open interest in the hundreds, tight bid/ask).")})
    except Exception as e:
        return _err(e)


def trading_rules_tool(args: dict, **kwargs) -> str:
    from shared import trading_rules as tr
    r = tr.rules()
    return json.dumps({"rules": {tr.PLAIN.get(k, k): v for k, v in r.items() if k not in ("suggested",)},
                       "still_suggested_not_confirmed_by_owner": [tr.PLAIN.get(k, k) for k in r.get("suggested", [])],
                       "approved_by_owner": r.get("approved_by_owner"),
                       "note": "These are hard limits enforced in code. Practice money only."}, default=str)


def trade_lesson_save(args: dict, **kwargs) -> str:
    try:
        book = _book()
        for c in book["closed"]:
            if c["id"] == args["id"]:
                c["lesson"] = args["lesson"][:600]
                _save(TA.path("paper"), book)
                return json.dumps({"saved": True, "trade": c["ticker"], "lesson": c["lesson"]})
        return _err("No closed trade with that id.")
    except Exception as e:
        return _err(e)


def _lib(fn):
    def h(args: dict, **kwargs) -> str:
        try:
            from shared import market_library as ml
            return json.dumps(fn(ml, args or {}), default=str)
        except Exception as e:
            return _err(e)
    return h


SCHEMAS.update({
    "market_library_search": {"name": "market_library_search",
        "description": ("Search __OWNER__'s training library (his books, notes, strategies, rules, saved articles) for what it says "
                        "about a situation — e.g. 'earnings week', 'breakout volume', 'position sizing'. Do this before every "
                        "trade or recommendation and say which file you followed."),
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    "market_library_study": {"name": "market_library_study",
        "description": "Daily study: the next unstudied passages from __OWNER__'s library, in order. Read them and save the key lessons with market_playbook_save (source = the file).",
        "parameters": {"type": "object", "properties": {}}},
    "market_library_overview": {"name": "market_library_overview",
        "description": "What's in __OWNER__'s training library and how much of each file you've studied.",
        "parameters": {"type": "object", "properties": {}}},
    "market_options_chain": {"name": "market_options_chain",
        "description": ("Options for a stock: calls and puts near the current price for one expiration (default: the first one at "
                        "least a week out) — contract symbol, strike, last/bid/ask premium, implied volatility, volume, open "
                        "interest. Use the contract symbol as the ticker in paper_open to BUY a call or put."),
        "parameters": {"type": "object", "properties": {"ticker": {"type": "string"}, "expiration": {"type": "string", "description": "YYYY-MM-DD"}},
                       "required": ["ticker"]}},
    "trading_rules": {"name": "trading_rules",
        "description": "__OWNER__'s money rules (hard limits checked before every trade) and which ones he hasn't confirmed yet. Read before planning trades.",
        "parameters": {"type": "object", "properties": {}}},
    "trade_lesson_save": {"name": "trade_lesson_save",
        "description": ("After a practice trade closes, write its lesson: what happened vs the plan, why, which rule or library "
                        "lesson applied, and what you'll do differently. One per closed trade (paper_portfolio shows ones missing a lesson)."),
        "parameters": {"type": "object", "properties": {"id": {"type": "string"}, "lesson": {"type": "string"}}, "required": ["id", "lesson"]}},
    "market_playbook": {"name": "market_playbook",
        "description": "Read your own playbook: the lessons you've saved from studying markets, strategy and your paper trades (newest last). Read it before analysis.",
        "parameters": {"type": "object", "properties": {"last": {"type": "integer", "description": "How many recent lessons. Default 40."}}}},
    "market_playbook_save": {"name": "market_playbook_save",
        "description": ("Save 1-5 concise lessons to your playbook: a rule, pattern, risk lesson or market insight you'll "
                        "apply, each with its REAL source (article title + link, a library file, or your own trade) — no fluff, "
                        "never invented. kind: news = what current news means for trading going forward; hands_on = what you "
                        "learned placing/managing your own practice trades; strategy = from studying a trading strategy; "
                        "library = from __OWNER__'s training library."),
        "parameters": {"type": "object", "properties": {"topic": {"type": "string"},
                       "kind": {"type": "string", "enum": ["news", "hands_on", "strategy", "library"]},
                       "lessons": {"type": "array", "items": {"type": "string"}}}, "required": ["topic", "kind", "lessons"]}},
})


def market_playbook(args: dict, **kwargs) -> str:
    try:
        lines = [l for l in TA.path("playbook").read_text().splitlines() if l.startswith("- ")]
    except Exception:
        lines = []
    n = int(args.get("last") or 40)
    try:
        from shared import market_books
        books = market_books.for_analyst()
    except Exception:
        books = {}
    out = {"lessons": lines[-n:], "total": len(lines)} if lines else {"lessons": [], "note": "No saved lessons yet."}
    out["books_from_owners_library"] = books
    out["books_note"] = ("These are the books you have read cover to cover and their core principles. Apply them, and when a "
                         "decision follows one, say which book (e.g. 'Graham — margin of safety'). Use market_library_search "
                         "for the details of a passage. __OWNER__'s money rules always override the books.")
    return json.dumps(out)


def market_playbook_save(args: dict, **kwargs) -> str:
    lessons = [str(x).strip() for x in (args.get("lessons") or []) if str(x).strip()][:5]
    if not lessons:
        return json.dumps({"error": "No lessons given."})
    from shared import source_log
    bad = [l for l in lessons for u in source_log.links_in_text(l) if not source_log.seen(u) or re.search(r"example\.(com|org|net)", u)]
    if bad:
        return json.dumps({"refused": True, "note": "A lesson cites a link you didn't actually open or find with your news/web tools "
                           "in the last 48 hours. Cite only real articles you read (their exact links), or your own trade.",
                           "lessons_to_fix": bad[:3]})
    DATA.mkdir(exist_ok=True)
    day = time.strftime("%Y-%m-%d")
    existing = TA.path("playbook").read_text().splitlines() if TA.path("playbook").exists() else ["# Market Analyst playbook", ""]
    kind = args.get("kind") if args.get("kind") in ("news", "hands_on", "strategy", "library") else "strategy"
    existing += [f"- {day} [{kind}|{args.get('topic', 'general')}] {l}" for l in lessons]
    head, body = existing[:2], [l for l in existing[2:] if l.startswith("- ")]
    TA.path("playbook").write_text("\n".join(head + body[-200:]) + "\n")     # keeps the latest 200 lessons
    return json.dumps({"saved": len(lessons), "total": len(body[-200:])})


HANDLERS = {"market_playbook": market_playbook, "market_playbook_save": market_playbook_save,
            "market_technicals": market_technicals, "market_snapshot": market_snapshot, "watchlist": watchlist,
            "paper_open": paper_open, "paper_close": paper_close, "paper_portfolio": paper_portfolio,
            "trading_rules": trading_rules_tool, "trade_lesson_save": trade_lesson_save,
            "market_options_chain": market_options_chain,
            "market_library_search": _lib(lambda ml, a: ml.search(a.get("query", ""))),
            "market_library_study": _lib(lambda ml, a: ml.next_to_study()),
            "market_library_overview": _lib(lambda ml, a: ml.overview())}


# ---------------- weekend tools (Oct 22): backtesting, write-ups, rule proposals, earnings calendar ----------------
def _mw(fn):
    def h(args: dict, **kwargs) -> str:
        try:
            from shared import market_weekend as mw
            return json.dumps(fn(mw, args or {}), default=str)
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})
    return h


SCHEMAS.update({
    "market_backtest": {"name": "market_backtest",
        "description": ("Test a strategy on real past daily prices (Yahoo Finance): strategy = buy_hold, sma_cross, trend_pullback, "
                        "rsi_reversion or breakout; years (0.5-15, default 2); optional stop_pct; fast/slow SMA lengths; lookback "
                        "days for breakouts. Returns trades, win rate, total return vs buy-and-hold, max drawdown, time in market."),
        "parameters": {"type": "object", "properties": {"ticker": {"type": "string"}, "strategy": {"type": "string",
                       "enum": ["buy_hold", "sma_cross", "trend_pullback", "rsi_reversion", "breakout"]}, "years": {"type": "number"},
                       "stop_pct": {"type": "number"}, "fast": {"type": "integer"}, "slow": {"type": "integer"}, "lookback": {"type": "integer"}},
                       "required": ["ticker", "strategy"]}},
    "market_weekend_save": {"name": "market_weekend_save",
        "description": "Save a weekend write-up (review, rules, backtest, experiment, books, bigpicture, research, calendar, gameplan) for __OWNER__'s Market window.",
        "parameters": {"type": "object", "properties": {"kind": {"type": "string"}, "title": {"type": "string"}, "content": {"type": "string"}},
                       "required": ["kind", "title", "content"]}},
    "market_weekend_notes": {"name": "market_weekend_notes", "description": "Read your recent weekend write-ups (newest first).",
        "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}}},
    "market_rules_propose": {"name": "market_rules_propose",
        "description": ("SUGGEST changes to __OWNER__'s money rules (he approves or declines each on the dashboard; nothing changes until "
                        "he does). changes = [{rule (key from trading_rules), new_value, why (evidence from your real trades)}]."),
        "parameters": {"type": "object", "properties": {"changes": {"type": "array", "items": {"type": "object"}}}, "required": ["changes"]}},
    "market_earnings_calendar": {"name": "market_earnings_calendar", "description": "Next earnings dates for up to 25 tickers (Yahoo Finance).",
        "parameters": {"type": "object", "properties": {"tickers": {"type": "array", "items": {"type": "string"}}}, "required": ["tickers"]}},
})
HANDLERS.update({
    "market_backtest": _mw(lambda mw, a: mw.backtest(a["ticker"], a["strategy"], a.get("years") or 2, a.get("stop_pct"),
                                                      int(a.get("fast") or 20), int(a.get("slow") or 50), int(a.get("lookback") or 20))),
    "market_weekend_save": _mw(lambda mw, a: mw.save_note(a.get("kind", "note"), a.get("title", "Weekend notes"), a.get("content", ""))),
    "market_weekend_notes": _mw(lambda mw, a: {"notes": [{k: n[k] for k in ("date", "kind", "title", "content")} for n in mw.notes(int(a.get("limit") or 6))]}),
    "market_rules_propose": _mw(lambda mw, a: mw.propose(a.get("changes") or [])),
    "market_earnings_calendar": _mw(lambda mw, a: {"earnings": mw.earnings_calendar(a.get("tickers") or [])}),
})


# ---------------- standing orders (Oct 22): trades that fill automatically any minute the market is open ----------------
# __OWNER__: trade from the open to the close, not just at session times. The AI places BUY-STOP orders at a breakout
# level (the pivot); code checks prices every minute and opens the trade the moment the price crosses it — the way
# swing traders use real broker orders. Money rules are checked again at the fill. Stops/targets on open trades are
# also checked every few minutes all day.
MAX_CHASE_PCT = 3.0      # don't buy if the price already ran more than 3% past the trigger (Minervini/O'Neil: don't chase)


def paper_order_place(args: dict, **kwargs) -> str:
    try:
        t, side = args["ticker"].upper().strip(), args.get("side", "long")
        trig, stop, target, size = float(args["trigger"]), float(args["stop"]), float(args["target"]), float(args["size_usd"])
        bad = _check_sources(t, args.get("sources") or [])
        if bad:
            return bad
        if side == "long" and not (stop < trig < target) or side == "short" and not (target < trig < stop):
            return _err("For a buy the stop must be below the trigger and the target above it (reverse for a short).")
        price = _price(t)
        if side == "long" and price >= trig or side == "short" and price <= trig:
            return _err(f"Price {price:.2f} is already past the trigger {trig} — use paper_open to buy now, or set a new trigger.")
        book = _book()
        days = max(1, min(int(args.get("expires_days") or 5), 20))
        o = {"id": uuid.uuid4().hex[:6], "ticker": t, "side": side, "trigger": trig, "stop": stop, "target": target, "size_usd": size,
             "horizon": args.get("horizon", "swing"), "strategy": args.get("strategy", ""), "thesis": args.get("thesis", ""),
             "sources": (args.get("sources") or [])[:8], "confidence": args.get("confidence"), "placed": time.strftime("%Y-%m-%d %H:%M"),
             "expires": time.strftime("%Y-%m-%d", time.localtime(time.time() + days * 86400)), "price_when_placed": _r(price)}
        book.setdefault("orders", []).append(o)
        _save(TA.path("paper"), book)
        return json.dumps({"order_placed": o, "note": f"Fills automatically if {t} trades {'above' if side == 'long' else 'below'} {trig} "
                           f"(but not if it gaps more than {MAX_CHASE_PCT}% past it), until {o['expires']}."})
    except Exception as e:
        return _err(e)


def fill_orders() -> list[str]:
    """Called every minute while the market is open (scheduler). Opens orders whose trigger was crossed."""
    book = _book()
    orders, keep, out = book.get("orders") or [], [], []
    today = time.strftime("%Y-%m-%d")
    for o in orders:
        if o["expires"] < today:
            out.append(f"{o['ticker']} order expired unfilled")
            continue
        try:
            px = _price(o["ticker"])
        except Exception:
            keep.append(o)
            continue
        crossed = px >= o["trigger"] if o["side"] == "long" else px <= o["trigger"]
        if not crossed:
            keep.append(o)
            continue
        chase = abs(px - o["trigger"]) / o["trigger"] * 100
        if chase > MAX_CHASE_PCT:
            out.append(f"{o['ticker']} gapped {chase:.1f}% past {o['trigger']} — order cancelled (no chasing)")
            continue
        r = json.loads(paper_open({**{k: o[k] for k in ("ticker", "side", "stop", "target", "size_usd", "horizon", "strategy",
                                                        "thesis", "sources", "confidence")}, "_order_fill": True}))
        if r.get("opened"):
            out.append(f"BOUGHT {o['ticker']} at {r['opened']['entry']} (order {o['id']} filled)" if o["side"] == "long"
                       else f"SHORTED {o['ticker']} at {r['opened']['entry']} (order {o['id']} filled)")
        else:
            out.append(f"{o['ticker']} order {o['id']} not filled: {r.get('broken_rules') or r.get('error') or r.get('note')}")
        book = _book()      # paper_open saved the book
    book["orders"] = keep
    _save(TA.path("paper"), book)
    return out


def settle_now() -> list[str]:
    book = _book()
    notes = _settle(book)
    _save(TA.path("paper"), book)
    return notes


SCHEMAS.update({
    "paper_order_place": {"name": "paper_order_place",
        "description": ("Place a STANDING BUY-STOP order (practice money) that fills automatically the moment the price crosses "
                        "trigger — any minute the market is open, not just during your sessions. Use it for breakouts: trigger = "
                        "the pivot/breakout price (a bit above resistance). Also stop, target, size_usd (sized by risk), horizon, "
                        "strategy, thesis, sources (REAL articles read this session), expires_days (1-20, default 5). Won't fill if "
                        "the price gaps more than 3% past the trigger. Money rules are checked again when it fills."),
        "parameters": {"type": "object", "properties": {
            "ticker": {"type": "string"}, "side": {"type": "string", "enum": ["long", "short"]}, "trigger": {"type": "number"},
            "stop": {"type": "number"}, "target": {"type": "number"}, "size_usd": {"type": "number"},
            "horizon": {"type": "string", "enum": ["day", "swing", "long"]}, "strategy": {"type": "string"}, "thesis": {"type": "string"},
            "sources": {"type": "array", "items": {"type": "object"}}, "confidence": {"type": "number"}, "expires_days": {"type": "integer"}},
            "required": ["ticker", "trigger", "stop", "target", "size_usd", "thesis", "sources"]}},
    "paper_orders": {"name": "paper_orders", "description": "Your standing orders waiting to fill.",
        "parameters": {"type": "object", "properties": {}}},
    "paper_order_cancel": {"name": "paper_order_cancel", "description": "Cancel a standing order by id (setup no longer valid).",
        "parameters": {"type": "object", "properties": {"id": {"type": "string"}, "reason": {"type": "string"}}, "required": ["id"]}},
})


def _cancel(a: dict) -> dict:
    book = _book()
    before = len(book.get("orders") or [])
    book["orders"] = [o for o in book.get("orders") or [] if o["id"] != a.get("id")]
    _save(TA.path("paper"), book)
    return {"cancelled": before != len(book["orders"]), "reason": a.get("reason", "")}


HANDLERS.update({
    "paper_order_place": paper_order_place,
    "paper_orders": lambda a, **k: json.dumps({"orders": _book().get("orders") or []}),
    "paper_order_cancel": lambda a, **k: json.dumps(_cancel(a or {})),
})

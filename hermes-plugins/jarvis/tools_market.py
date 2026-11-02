"""Stock market + news toolset — used by the Market Analyst specialist.

Read-only by design: quotes, price history, company fundamentals, and news.
There is deliberately no trading tool here; the analyst researches and
explains, __OWNER__ decides and places any trade himself.

Data: Yahoo Finance via the free `yfinance` library (no API key), and Google
News RSS for general news search (no key). Both are unofficial/free feeds, so
every handler returns errors as JSON instead of raising.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import httpx


def _err(msg: str) -> str:
    return json.dumps({"error": msg})


def _yf():
    try:
        import yfinance as yf
        return yf
    except ImportError:
        raise RuntimeError("Market data isn't installed yet — run: .venv/bin/python -m pip install yfinance")


def _num(v, nd=2):
    try:
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None


SCHEMAS = {
    "web_search": {
        "name": "web_search",
        "description": ("Search the whole web (works in the background, no browser window). Returns titles, direct links and "
                        "snippets. Use it for news, analysis, earnings, filings, economic data, company sites — then read the "
                        "best results with web_read."),
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
                       "required": ["query"]}},
    "web_read": {
        "name": "web_read",
        "description": ("Open a web page or PDF and read the full article text (title, site, publish date, body). Use it on links "
                        "from web_search or market_news before relying on a story. Paywalled/blocked pages say so — then use "
                        "another outlet."),
        "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},

    "market_quote": {
        "name": "market_quote",
        "description": "Current price snapshot for one or more stock/ETF/crypto tickers (e.g. AAPL, SPY, BTC-USD): last price, day change %, 52-week range, market cap.",
        "parameters": {
            "type": "object",
            "properties": {"tickers": {"type": "array", "items": {"type": "string"}, "description": "Up to 10 ticker symbols."}},
            "required": ["tickers"],
        },
    },
    "market_history": {
        "name": "market_history",
        "description": "Price history summary for a ticker over a period: start/end price, % change, high/low, average volume, and recent daily closes.",
        "parameters": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "period": {"type": "string", "enum": ["5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "ytd"], "description": "Default 3mo."},
            },
            "required": ["ticker"],
        },
    },
    "market_fundamentals": {
        "name": "market_fundamentals",
        "description": "Company fundamentals: sector, business summary, valuation (P/E, forward P/E, P/S, PEG), margins, growth, debt, dividend, analyst target price and rating.",
        "parameters": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
    "market_news": {
        "name": "market_news",
        "description": "Latest news headlines about a specific ticker from Yahoo Finance, with publisher, time and link.",
        "parameters": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}, "limit": {"type": "integer", "description": "Default 8."}},
            "required": ["ticker"],
        },
    },
    "news_search": {
        "name": "news_search",
        "description": "Search recent news articles on any topic (Google News). Returns headline, source, publish time and link. Use for macro news, sectors, earnings, events, or anything not tied to one ticker.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "description": "Default 10."},
                "when": {"type": "string", "enum": ["1d", "7d", "30d"], "description": "Only articles newer than this. Default 7d."},
            },
            "required": ["query"],
        },
    },
}


def market_quote(args: dict, **kwargs) -> str:
    try:
        yf = _yf()
        out = []
        for t in [str(x).upper().strip() for x in args.get("tickers", [])][:10]:
            try:
                fi = yf.Ticker(t).fast_info
                last, prev = fi.get("lastPrice"), fi.get("previousClose")
                out.append({
                    "ticker": t,
                    "price": _num(last),
                    "previous_close": _num(prev),
                    "change_pct": _num((last - prev) / prev * 100) if last and prev else None,
                    "52w_low": _num(fi.get("yearLow")),
                    "52w_high": _num(fi.get("yearHigh")),
                    "market_cap": fi.get("marketCap"),
                    "currency": fi.get("currency"),
                })
            except Exception as e:
                out.append({"ticker": t, "error": f"no data ({e.__class__.__name__})"})
        return json.dumps({"as_of": time.strftime("%Y-%m-%d %H:%M %Z"), "quotes": out})
    except Exception as e:
        return _err(str(e))


def market_history(args: dict, **kwargs) -> str:
    try:
        yf = _yf()
        t = args["ticker"].upper().strip()
        period = args.get("period") or "3mo"
        h = yf.Ticker(t).history(period=period)
        if h.empty:
            return _err(f"No price history for {t}")
        c = h["Close"]
        return json.dumps({
            "ticker": t, "period": period,
            "start": {"date": str(c.index[0].date()), "close": _num(c.iloc[0])},
            "end": {"date": str(c.index[-1].date()), "close": _num(c.iloc[-1])},
            "change_pct": _num((c.iloc[-1] / c.iloc[0] - 1) * 100),
            "high": _num(h["High"].max()), "low": _num(h["Low"].min()),
            "avg_volume": int(h["Volume"].mean()) if "Volume" in h else None,
            "last_10_closes": [{"date": str(i.date()), "close": _num(v)} for i, v in c.tail(10).items()],
        })
    except Exception as e:
        return _err(str(e))


_FUNDAMENTAL_KEYS = {
    "longName": "name", "sector": "sector", "industry": "industry",
    "marketCap": "market_cap", "trailingPE": "pe", "forwardPE": "forward_pe",
    "priceToSalesTrailing12Months": "price_to_sales", "pegRatio": "peg",
    "trailingEps": "eps_ttm", "revenueGrowth": "revenue_growth_yoy",
    "earningsGrowth": "earnings_growth_yoy", "grossMargins": "gross_margin",
    "operatingMargins": "operating_margin", "profitMargins": "profit_margin",
    "debtToEquity": "debt_to_equity", "freeCashflow": "free_cash_flow",
    "dividendYield": "dividend_yield", "beta": "beta",
    "targetMeanPrice": "analyst_target_mean", "recommendationKey": "analyst_rating",
    "numberOfAnalystOpinions": "analyst_count",
}


def market_fundamentals(args: dict, **kwargs) -> str:
    try:
        yf = _yf()
        t = args["ticker"].upper().strip()
        info = yf.Ticker(t).info or {}
        if not info:
            return _err(f"No fundamentals for {t}")
        out = {"ticker": t}
        for k, label in _FUNDAMENTAL_KEYS.items():
            if info.get(k) is not None:
                out[label] = info[k]
        summary = info.get("longBusinessSummary")
        if summary:
            out["business_summary"] = summary[:800]
        return json.dumps(out, default=str)
    except Exception as e:
        return _err(str(e))


def _news_item(n: dict) -> dict:
    c = n.get("content") or {}
    if c:  # newer yfinance format
        return {
            "title": c.get("title"),
            "publisher": (c.get("provider") or {}).get("displayName"),
            "published": c.get("pubDate"),
            "summary": (c.get("summary") or "")[:300],
            "url": (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url"),
        }
    ts = n.get("providerPublishTime")
    return {
        "title": n.get("title"),
        "publisher": n.get("publisher"),
        "published": time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts)) if ts else None,
        "url": n.get("link"),
    }


def market_news(args: dict, **kwargs) -> str:
    try:
        yf = _yf()
        t = args["ticker"].upper().strip()
        items = [_news_item(n) for n in (yf.Ticker(t).news or [])][: int(args.get("limit") or 8)]
        return json.dumps({"ticker": t, "articles": [i for i in items if i.get("title")]})
    except Exception as e:
        return _err(str(e))


def news_search(args: dict, **kwargs) -> str:
    try:
        q = args["query"].strip()
        when = args.get("when") or "7d"
        url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(f"{q} when:{when}")
               + "&hl=en-US&gl=US&ceid=US:en")
        r = httpx.get(url, timeout=15, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        root = ET.fromstring(r.content)
        out = []
        for it in root.iter("item"):
            pub = it.findtext("pubDate")
            try:
                pub = parsedate_to_datetime(pub).strftime("%Y-%m-%d %H:%M UTC")
            except Exception:
                pass
            src = it.find("source")
            out.append({"title": it.findtext("title"), "source": src.text if src is not None else None,
                        "published": pub, "url": it.findtext("link")})
            if len(out) >= int(args.get("limit") or 10):
                break
        return json.dumps({"query": q, "articles": out})
    except Exception as e:
        return _err(f"News search failed: {e}")


def _logged(fn, take_input_url: bool = False):
    """Log every link a tool really returned/opened, so cited sources can be checked (shared/source_log)."""
    def h(a, **k):
        out = fn(a, **k)
        try:
            from shared import source_log
            urls = source_log.urls_in(json.loads(out))
            if take_input_url and a.get("url"):
                urls.append(a["url"])
            source_log.record(urls)
        except Exception:
            pass
        return out
    return h


HANDLERS = {
    "market_quote": market_quote,
    "market_history": market_history,
    "market_fundamentals": market_fundamentals,
    "market_news": _logged(market_news),
    "web_search": _logged(lambda a, **k: __import__("json").dumps(__import__("shared.web_reader", fromlist=["x"]).search(a.get("query", ""), int(a.get("limit") or 8)))),
    "web_read": _logged(lambda a, **k: __import__("json").dumps(__import__("shared.web_reader", fromlist=["x"]).read(a.get("url", ""))), take_input_url=True),
    "news_search": _logged(news_search),
}

"""Headless web access for agents that work in the background (no browser window pops up on __OWNER__'s
screen): search the web and read full articles as clean text.

- search(): DuckDuckGo's plain HTML page, falling back to Bing if DuckDuckGo is rate-limiting.
- read(): downloads a page and extracts the article text (title, publish date when the page says it,
  main paragraphs). Paywalled or bot-blocked pages say so plainly instead of returning junk.
Read-only: these tools can only look, never submit forms or log in.
"""
from __future__ import annotations

import html
import re
import urllib.parse

import httpx

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                    "Version/17.0 Safari/605.1.15", "Accept-Language": "en-US,en;q=0.9"}


def _clean(t: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", t or "")).split())


def _ddg(q: str, n: int) -> list[dict]:
    r = httpx.post("https://html.duckduckgo.com/html/", data={"q": q}, headers=UA, timeout=20, follow_redirects=True)
    if r.status_code != 200 or "result__a" not in r.text:
        raise RuntimeError(f"duckduckgo {r.status_code}")
    out = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',
                         r.text, re.S):
        href = html.unescape(m.group(1))
        if "uddg=" in href:
            href = urllib.parse.unquote(href.split("uddg=")[1].split("&")[0])
        if "duckduckgo.com/y.js" in href:
            continue          # ads
        out.append({"title": _clean(m.group(2)), "url": href, "snippet": _clean(m.group(3))})
        if len(out) >= n:
            break
    return out


def _bing(q: str, n: int) -> list[dict]:
    r = httpx.get("https://www.bing.com/search", params={"q": q, "setlang": "en-US"}, headers=UA, timeout=20, follow_redirects=True)
    if r.status_code != 200:
        raise RuntimeError(f"bing {r.status_code}")
    out = []
    for m in re.finditer(r'<li class="b_algo".*?<h2[^>]*><a[^>]+href="([^"]+)"[^>]*>(.*?)</a></h2>(.*?)</li>', r.text, re.S):
        snip = re.search(r"<p[^>]*>(.*?)</p>", m.group(3), re.S)
        out.append({"title": _clean(m.group(2)), "url": html.unescape(m.group(1)), "snippet": _clean(snip.group(1) if snip else "")})
        if len(out) >= n:
            break
    return out


def search(query: str, limit: int = 8) -> dict:
    errors = []
    for engine in (_ddg, _bing):
        try:
            res = engine(query, limit)
            if res:
                return {"query": query, "results": res, "engine": engine.__name__.strip("_")}
        except Exception as e:
            errors.append(str(e)[:80])
    return {"query": query, "results": [], "note": "Web search is unavailable right now (" + "; ".join(errors) + ")."}


_BLOCK = re.compile(r"(subscribe to (continue|read)|to continue reading|create a free account|sign in to read|"
                    r"are you a robot|verify you are human|access denied|enable javascript and cookies)", re.I)


def read(url: str, max_chars: int = 9000) -> dict:
    from bs4 import BeautifulSoup
    if not re.match(r"https?://", url or ""):
        return {"error": "Give a full link starting with http."}
    if "news.google.com" in url:
        return {"error": "Google News links can't be opened directly — search the headline with web_search to get the "
                         "publisher's own link, then read that."}
    try:
        r = httpx.get(url, headers=UA, timeout=25, follow_redirects=True)
    except Exception as e:
        return {"error": f"Couldn't open the page ({type(e).__name__})."}
    if r.status_code >= 400:
        return {"error": f"The site refused ({r.status_code}) — likely blocks automated reading. Try another source."}
    ctype = r.headers.get("content-type", "")
    if "pdf" in ctype:
        try:
            import io
            from pypdf import PdfReader
            txt = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages[:15])
            return {"url": str(r.url), "title": "", "text": txt[:max_chars], "truncated": len(txt) > max_chars}
        except Exception:
            return {"error": "Couldn't read that PDF."}
    soup = BeautifulSoup(r.text, "lxml")
    title = _clean(soup.title.string if soup.title and soup.title.string else "")
    date = ""
    for sel in ({"property": "article:published_time"}, {"name": "pubdate"}, {"name": "date"}, {"itemprop": "datePublished"}):
        m = soup.find("meta", attrs=sel)
        if m and m.get("content"):
            date = m["content"][:25]
            break
    if not date:
        t = soup.find("time")
        if t:
            date = (t.get("datetime") or t.get_text())[:25]
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg", "figure", "iframe"]):
        tag.decompose()
    body = soup.find("article") or soup.find("main") or soup.body or soup
    paras = [" ".join(p.get_text(" ").split()) for p in body.find_all(["p", "h2", "h3", "li"])]
    paras = [p for p in paras if len(p) > 40 or p.endswith(":")]
    text = "\n".join(paras)
    if len(text) < 300 and _BLOCK.search(r.text):
        return {"url": str(r.url), "title": title, "error": "This page is behind a paywall or bot check — only the headline is "
                                                           "readable. Use another outlet's coverage."}
    site = urllib.parse.urlparse(str(r.url)).netloc.replace("www.", "")
    return {"url": str(r.url), "site": site, "title": title, "published": date, "text": text[:max_chars],
            "truncated": len(text) > max_chars}

"""LinkedIn jobs read through Jarvis's OWN browser (not __OWNER__'s Chrome) for the Career Agent (Oct 22, 2026).

LinkedIn has no official connection for personal job searching, so (__OWNER__'s choice, Oct 22) Jarvis browses it:
- One time: `login` opens a visible browser window on linkedin.com; __OWNER__ signs in himself. The sign-in is kept
  in Jarvis's private browser profile (data/linkedin_profile) — Jarvis never sees or stores the password.
- After that, `search` and `detail` run invisibly with that profile and READ job listings at a slow, human pace
  (a few searches a day). READ-ONLY: it never clicks Apply, Easy Apply, Connect, Message or anything that changes
  his account. __OWNER__ submits applications himself.
- LinkedIn's rules don't allow automated browsing; __OWNER__ accepted that small risk to his account (Oct 22).

Run as a separate process (python -m shared.linkedin_web <command>) so a browser hiccup never affects Jarvis.
"""
from __future__ import annotations

import json
import random
import re
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "jobs"
PROFILE = ROOT / "data" / "linkedin_profile"
STATE = DIR / "linkedin_state.json"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/141.0.0.0 Safari/537.36")


def _j(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _save(p: Path, d) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, default=str))


def state() -> dict:
    return _j(STATE, {})


def logged_in() -> bool:
    s = state()
    return bool(s.get("logged_in_at")) and not s.get("needs_login")


def _ctx(p, headless: bool):
    PROFILE.mkdir(parents=True, exist_ok=True)
    return p.chromium.launch_persistent_context(
        str(PROFILE), headless=headless, user_agent=UA, viewport={"width": 1400, "height": 1000},
        args=["--disable-blink-features=AutomationControlled"])


def _signed_in(url: str) -> bool:
    return "linkedin.com" in url and not any(x in url for x in ("/login", "/checkpoint", "/authwall", "/uas/", "/signup"))


def _pause(a: float = 2.5, b: float = 5.0) -> None:
    time.sleep(random.uniform(a, b))


def detect() -> dict:
    if not PROFILE.exists():
        return {"ok": False, "message": "Not signed in to LinkedIn yet."}
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _ctx(p, headless=True)
        page = ctx.new_page()
        try:
            page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2500)
            url = page.url
        finally:
            ctx.close()
    if not _signed_in(url) or "/feed" not in url:
        _save(STATE, {**state(), "needs_login": True})
        return {"ok": False, "message": "Not signed in to LinkedIn yet.", "url": url}
    _save(STATE, {**state(), "logged_in_at": state().get("logged_in_at") or time.strftime("%Y-%m-%d %H:%M"), "needs_login": False})
    return {"ok": True, "message": "Signed in to LinkedIn."}


def login(timeout_s: int = 900) -> dict:
    """Opens a visible window; __OWNER__ signs in to LinkedIn. Finishes when his LinkedIn home feed appears."""
    from playwright.sync_api import sync_playwright
    ok = False
    with sync_playwright() as p:
        ctx = _ctx(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded", timeout=60000)
        start = time.time()
        while time.time() - start < timeout_s:
            try:
                if not ctx.pages:
                    break
                page = ctx.pages[-1]
                if _signed_in(page.url) and "linkedin.com/login" not in page.url and page.url.rstrip("/") not in ("https://www.linkedin.com", "about:blank"):
                    ok = True
                    page.wait_for_timeout(2000)
                    break
            except Exception:
                pass
            time.sleep(2)
        try:
            ctx.close()
        except Exception:
            pass
    if not ok:
        return {"ok": False, "message": "Didn't finish signing in to LinkedIn."}
    _save(STATE, {**state(), "logged_in_at": time.strftime("%Y-%m-%d %H:%M"), "needs_login": False})
    return {"ok": True, "message": "Signed in to LinkedIn ✓"}


CARDS_JS = r"""
() => {
  const txt = (el) => (el ? (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim() : "");
  const seen = {}; const out = [];
  document.querySelectorAll("a[href*='/jobs/view/']").forEach((a) => {
    const m = a.href.match(/\/jobs\/view\/(?:[^/?]*-)?(\d{6,})/);
    if (!m || seen[m[1]]) return;
    seen[m[1]] = 1;
    const card = a.closest("li") || a.closest("div[data-job-id]") || a.parentElement;
    const lines = (card ? (card.innerText || "") : "").split("\n").map((s) => s.trim()).filter(Boolean);
    const q = (sel) => { const e = card && card.querySelector(sel); return e ? txt(e) : ""; };
    out.push({ id: m[1], title: txt(a).split(" with verification")[0], lines: lines.slice(0, 12),
               company: q(".artdeco-entity-lockup__subtitle, .job-card-container__primary-description, [class*='company-name'], h4"),
               location: q(".artdeco-entity-lockup__caption, .job-card-container__metadata-item, [class*='location']"),
               posted: q("time") });
  });
  return { url: location.href, cards: out };
}
"""

DETAIL_JS = r"""
() => {
  const txt = (el) => (el ? (el.innerText || el.textContent || "").trim() : "");
  const d = document.querySelector("#job-details, .jobs-description__content, .jobs-description, [class*='jobs-description'], .description__text");
  const top = document.querySelector(".job-details-jobs-unified-top-card__container--two-pane, .jobs-unified-top-card, .top-card-layout, main");
  return { url: location.href, title: document.title, top: txt(top).slice(0, 1500), description: txt(d).slice(0, 12000),
           body: d ? "" : txt(document.body).slice(0, 8000) };
}
"""


def _clean_card(c: dict) -> dict:
    title = (c.get("title") or "").strip()
    lines = [l for l in c.get("lines", []) if l and l != title and not l.startswith(title + " with")]
    company = (c.get("company") or "").strip() or (lines[0] if lines else "")
    location = (c.get("location") or "").strip() or (lines[1] if len(lines) > 1 else "")
    return {"id": c["id"], "title": title, "company": company[:120], "location": location[:120],
            "posted": c.get("posted") or "", "link": f"https://www.linkedin.com/jobs/view/{c['id']}/",
            "card_text": " · ".join(lines[:6])[:400]}


def search(queries: list[dict]) -> dict:
    """queries: [{keywords, location, remote(bool), days(1|7)}]. Returns job cards per query (read-only)."""
    from playwright.sync_api import sync_playwright
    results, problems = [], []
    with sync_playwright() as p:
        ctx = _ctx(p, headless=True)
        page = ctx.new_page()
        try:
            for qi, q in enumerate(queries):
                try:      # progress for the dashboard ("Searching LinkedIn: 3 of 12")
                    hs = _j(DIR / "hunt_status.json", {})
                    hs["step"] = f"Searching LinkedIn: {qi + 1} of {len(queries)} ({q.get('keywords')} · {q.get('where') or q.get('location')})"
                    _save(DIR / "hunt_status.json", hs)
                except Exception:
                    pass
                params = {"keywords": q["keywords"], "location": q.get("location") or "United States",
                          "f_TPR": "r86400" if int(q.get("days") or 1) <= 1 else "r604800", "sortBy": "DD"}
                if q.get("remote"):
                    params["f_WT"] = "2"
                if q.get("distance"):
                    params["distance"] = str(q["distance"])
                url = "https://www.linkedin.com/jobs/search/?" + urllib.parse.urlencode(params)
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_timeout(3500)
                    if not _signed_in(page.url):
                        _save(STATE, {**state(), "needs_login": True})
                        return {"ok": False, "needs_login": True, "message": "LinkedIn signed Jarvis out — click “Sign in to LinkedIn” again."}
                    for _ in range(6):      # load more cards: scroll the results list itself, like scrolling by hand
                        page.evaluate("""() => { const l = document.querySelector('.jobs-search-results-list, .scaffold-layout__list, [class*="jobs-search-results"], main ul');
                                                  if (l) { const s = l.closest('[class*="scaffold-layout__list"]') || l; s.scrollTop += 900; l.scrollTop += 900; }
                                                  window.scrollBy(0, 900); }""")
                        page.wait_for_timeout(1100)
                    r = page.evaluate(CARDS_JS)
                    cards = [_clean_card(c) for c in r.get("cards", [])][:25]
                    if cards and not any(c.get("company") for c in cards) and not (DIR / "search_debug.txt").exists():
                        try:      # one-time sample of the page text so the card reader can be matched to LinkedIn's layout
                            (DIR / "search_debug.txt").write_text(page.evaluate("() => document.body.innerText")[:20000])
                        except Exception:
                            pass
                    results.append({"query": q, "jobs": cards})
                except Exception as e:
                    problems.append(f"{q.get('keywords')}: {str(e)[:120]}")
                _pause(4, 8)
        finally:
            ctx.close()
    _save(STATE, {**state(), "needs_login": False, "last_search": time.strftime("%Y-%m-%d %H:%M")})
    return {"ok": True, "results": results, "problems": problems}


def detail(job_id: str) -> dict:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _ctx(p, headless=True)
        page = ctx.new_page()
        try:
            page.goto(f"https://www.linkedin.com/jobs/view/{job_id}/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3500)
            if not _signed_in(page.url):
                _save(STATE, {**state(), "needs_login": True})
                return {"ok": False, "needs_login": True, "message": "LinkedIn signed Jarvis out — click “Sign in to LinkedIn” again."}
            try:      # "See more" only expands the text on the page; it changes nothing
                page.click("button[aria-label*='see more' i], .jobs-description__footer-button", timeout=2500)
                page.wait_for_timeout(800)
            except Exception:
                pass
            r = page.evaluate(DETAIL_JS)
        finally:
            ctx.close()
    t = (r.get("title") or "").split(" | ")
    return {"ok": True, "id": job_id, "link": f"https://www.linkedin.com/jobs/view/{job_id}/",
            "title": t[0].strip() if t else "", "company": t[1].strip() if len(t) > 2 else "",
            "top": r.get("top", ""), "description": r.get("description") or r.get("body", "")}


def _parse_detail(job_id: str, r: dict) -> dict:
    t = (r.get("title") or "").split(" | ")
    top = r.get("top", "") or ""
    loc = ""
    for line in top.splitlines():
        if "·" in line:
            loc = line.split("·")[0].strip()
            break
    return {"ok": True, "id": job_id, "link": f"https://www.linkedin.com/jobs/view/{job_id}/",
            "title": t[0].strip() if t else "", "company": t[1].strip() if len(t) > 2 else "", "location": loc[:120],
            "top": top, "description": r.get("description") or r.get("body", "")}


def details(job_ids: list[str]) -> dict:
    """Reads several job pages in one quiet browser session (company, location, full description). Read-only."""
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as p:
        ctx = _ctx(p, headless=True)
        page = ctx.new_page()
        try:
            for jid in job_ids:
                try:
                    page.goto(f"https://www.linkedin.com/jobs/view/{jid}/", wait_until="domcontentloaded", timeout=60000)
                    page.wait_for_timeout(3000)
                    if not _signed_in(page.url):
                        _save(STATE, {**state(), "needs_login": True})
                        break
                    try:
                        page.click("button[aria-label*='see more' i], .jobs-description__footer-button", timeout=2000)
                        page.wait_for_timeout(600)
                    except Exception:
                        pass
                    out.append(_parse_detail(jid, page.evaluate(DETAIL_JS)))
                except Exception as e:
                    out.append({"ok": False, "id": jid, "message": str(e)[:150]})
                _pause(2.5, 5)
        finally:
            ctx.close()
    return {"ok": True, "jobs": out}


APPLIED_JS = r"""
() => {
  const txt = (el) => (el ? (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim() : "");
  const out = []; const seen = {};
  document.querySelectorAll("a[href*='/jobs/view/']").forEach((a) => {
    const m = a.href.match(/\/jobs\/view\/(?:[^/?]*-)?(\d{6,})/);
    if (!m || seen[m[1]]) return;
    seen[m[1]] = 1;
    const card = a.closest("li") || a.parentElement;
    const lines = (card ? (card.innerText || "") : "").split("\n").map((s) => s.trim()).filter(Boolean);
    out.push({ id: m[1], title: txt(a), lines: lines.slice(0, 10) });
  });
  return { url: location.href, jobs: out };
}
"""


def applied() -> dict:
    """__OWNER__'s own 'Applied' list on LinkedIn (My jobs → Applied). Read-only."""
    from playwright.sync_api import sync_playwright
    jobs = []
    with sync_playwright() as p:
        ctx = _ctx(p, headless=True)
        page = ctx.new_page()
        try:
            page.goto("https://www.linkedin.com/my-items/saved-jobs/?cardType=APPLIED", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
            if not _signed_in(page.url):
                _save(STATE, {**state(), "needs_login": True})
                return {"ok": False, "needs_login": True, "message": "LinkedIn signed Jarvis out — click “Sign in to LinkedIn” again."}
            for _ in range(3):
                page.mouse.wheel(0, 1600)
                page.wait_for_timeout(1200)
            r = page.evaluate(APPLIED_JS)
        finally:
            ctx.close()
    for j in r.get("jobs", []):
        title = (j.get("title") or "").split(" with verification")[0].strip()
        lines = [l for l in j.get("lines", []) if l and not l.startswith(title)]
        when = next((l for l in lines if l.lower().startswith("applied")), "")
        rest = [l for l in lines if l != when]
        jobs.append({"id": j["id"], "title": title, "company": rest[0] if rest else "", "location": rest[1] if len(rest) > 1 else "",
                     "applied_text": when, "link": f"https://www.linkedin.com/jobs/view/{j['id']}/"})
    return {"ok": True, "jobs": jobs}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "detect"
    try:
        if cmd == "login":
            r = login()
        elif cmd == "detect":
            r = detect()
        elif cmd == "search":
            r = search(json.loads(sys.argv[2]))
        elif cmd == "applied":
            r = applied()
        elif cmd == "details":
            r = details(json.loads(sys.argv[2]))
        elif cmd == "detail":
            r = detail(sys.argv[2])
        else:
            r = {"ok": False, "message": f"unknown command {cmd}"}
    except Exception as e:
        r = {"ok": False, "message": f"{type(e).__name__}: {e}"[:400]}
    print("@@RESULT@@" + json.dumps(r, default=str))

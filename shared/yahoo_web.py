"""__OWNER__'s Yahoo Fantasy league read through Jarvis's OWN browser (not his Chrome), because Yahoo stopped
letting personal apps use its Fantasy API in July 2026 (approval program only).

- One time: `login` opens a visible browser window on yahoo.com; __OWNER__ signs in himself. The sign-in is
  kept in Jarvis's private browser profile (data/yahoo_profile) — Jarvis never sees or stores the password.
- After that, `scrape` runs invisibly (headless) with that profile and reads his team page, matchup and
  standings; `free_agents` reads the players list. Results go to data/fantasy/web_*.json, refreshed every
  30 minutes on game days and every 3 hours otherwise (bridge scheduler). READ-ONLY: it never clicks
  anything that changes his team.

Run as a separate process (python -m shared.yahoo_web <command>) so a browser hiccup never affects Jarvis.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "fantasy"
PROFILE = ROOT / "data" / "yahoo_profile"
STATE = DIR / "web_state.json"
ROSTER = DIR / "web_roster.json"
FA = DIR / "web_free_agents.json"
BASE = "https://football.fantasysports.yahoo.com"
TEAM_NAME = __import__("shared.kit", fromlist=["x"]).personal("fantasy_football", "team_name", "")       # from setup
LEAGUE_NAME = __import__("shared.kit", fromlist=["x"]).personal("fantasy_football", "league_name", "")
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
    return bool(state().get("team_url"))


# ---- reading a page: every table row as {cells, player name/link/img, team-pos, status} -------------
EXTRACT_JS = r"""
() => {
  const txt = (el) => (el ? (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim() : "");
  const out = [];
  document.querySelectorAll("table").forEach((t, ti) => {
    const headRows = t.querySelectorAll("thead tr");
    const head = headRows.length ? Array.from(headRows[headRows.length - 1].children).map(txt) : [];
    const rows = [];
    t.querySelectorAll("tbody tr").forEach((tr) => {
      const cells = Array.from(tr.children).map(txt);
      const a = tr.querySelector("a[href*='/nfl/players/'], a[href*='/nfl/teams/'], a.name, a[class*='name']");
      const img = tr.querySelector("img");
      let teamPos = "";
      tr.querySelectorAll("span").forEach((s) => { const v = txt(s); if (!teamPos && /^[A-Za-z]{2,3}\s*-\s*[A-Z,/ ]{1,12}$/.test(v)) teamPos = v; });
      let status = "";
      tr.querySelectorAll("[class*='injury'], [class*='Injury'], abbr").forEach((s) => { const v = txt(s); if (!status && /^(Q|D|O|IR|PUP|NA|SUSP|COV|IR-R|IR-NFI|DTD|P)$/.test(v)) status = v; });
      const note = (tr.querySelector("[class*='injury'], abbr") || {}).title || "";
      rows.push({ cells, name: txt(a), href: a ? a.href : "", img: img ? (img.getAttribute("data-src") || img.currentSrc || img.src || "") : "",
                  team_pos: teamPos, status, status_note: note });
    });
    if (rows.length) out.push({ index: ti, id: t.id || "", head, rows });
  });
  return { url: location.href, title: document.title, tables: out, text: txt(document.body).slice(0, 6000) };
}
"""

SLOTS = {"QB", "WR", "RB", "TE", "W/R/T", "W/R", "W/T", "Q/W/R/T", "FLEX", "K", "DEF", "D/ST", "BN", "IR", "IR+"}


def _col(head: list[str], *names) -> int | None:
    for i, h in enumerate(head):
        hl = h.lower()
        if any(n in hl for n in names):
            return i
    return None


def _num(s: str):
    try:
        return float(re.sub(r"[^\d.\-]", "", s)) if re.search(r"\d", s or "") else None
    except ValueError:
        return None


def parse_roster(page: dict) -> list[dict]:
    """Yahoo team page tables -> players with slot, name, NFL team, position, status, opponent, points."""
    players = []
    for t in page.get("tables", []):
        head = t.get("head") or []
        i_proj = _col(head, "proj")
        i_pts = _col(head, "fan pts", "fpts", "pts")
        if i_pts == i_proj:
            i_pts = None
        i_opp = _col(head, "opp")
        i_rost = _col(head, "% ros", "% own", "owned")
        for r in t["rows"]:
            cells, name = r.get("cells") or [], (r.get("name") or "").strip()
            if not name or not cells:
                continue
            slot = next((c for c in cells[:2] if c.upper() in SLOTS), "")
            if not slot:
                continue
            tp = r.get("team_pos") or ""
            m = re.match(r"([A-Za-z]{2,3})\s*-\s*(.+)", tp)
            team, pos = (m.group(1).upper(), m.group(2).strip()) if m else ("", "")
            if not pos and re.search(r"defense|d/st", " ".join(head).lower()):
                pos = "DEF"
            row_txt = " ".join(cells)
            opp = cells[i_opp] if i_opp is not None and i_opp < len(cells) else ""
            game = ""
            mg = re.search(r"((?:Sun|Mon|Tue|Wed|Thu|Fri|Sat)\s+\d{1,2}:\d{2}\s*[ap]m)\s+((?:@|vs\.?)\s*[A-Za-z]{2,3})", row_txt)
            mf = re.search(r"((?:Final|Halftime|\d(?:st|nd|rd|th)\s+Qtr|End \d\w*)[^@v]*?)\s+((?:@|vs\.?)\s*[A-Za-z]{2,3})", row_txt)
            if mg:
                game, opp = mg.group(1), mg.group(2)
            elif mf:
                game, opp = mf.group(1).strip(), mf.group(2)
            if not opp:
                mo = re.search(r"((?:@|vs)\s?[A-Za-z]{2,3})\b", row_txt)
                opp = mo.group(1) if mo else ""
            bye = bool(re.search(r"\bBye\b", row_txt)) and not mg and not mf
            if bye:
                opp = "Bye"
            aligned = len(cells) == len(head) and not bye
            inj = re.search(r"\b(Questionable|Doubtful|Out|Injured Reserve|IR|Suspended)\b", row_txt)
            players.append({
                "slot": "W/R/T" if slot.upper() == "FLEX" else slot.upper(), "name": name, "team": team, "position": pos,
                "yahoo_status": r.get("status") or ({"Questionable": "Q", "Doubtful": "D", "Out": "O", "Injured Reserve": "IR", "Suspended": "SUSP"}.get(inj.group(1), inj.group(1)) if inj else ""),
                "yahoo_status_note": r.get("status_note") or "", "injury_note": "",
                "opponent": opp.replace("vs.", "vs"), "game": game, "headshot": r.get("img") if (r.get("img") or "").startswith("http") else None,
                "projected": (_num(cells[i_proj]) if aligned and i_proj is not None else (0.0 if bye else None)),
                "points": (_num(cells[i_pts]) if aligned and i_pts is not None else None),
                "percent_owned": _num(cells[i_rost]) if aligned and i_rost is not None else None,
                "href": r.get("href"), "player_key": r.get("href") or name, "bye_week": None})
    seen, out = set(), []
    for p in players:
        k = (p["slot"], p["name"])
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def parse_players(page: dict) -> list[dict]:
    """Players-list page (free agents) -> name, team, position, status, % rostered."""
    out = []
    for t in page.get("tables", []):
        head = t.get("head") or []
        i_rost = _col(head, "% ros", "% own", "roster")
        for r in t["rows"]:
            name = (r.get("name") or "").strip()
            if not name:
                continue
            m = re.match(r"([A-Za-z]{2,3})\s*-\s*(.+)", r.get("team_pos") or "")
            cells = r.get("cells") or []
            out.append({"name": name, "team": m.group(1).upper() if m else "", "position": m.group(2).strip() if m else "",
                        "yahoo_status": r.get("status") or "", "yahoo_status_note": r.get("status_note") or "",
                        "percent_owned": _num(cells[i_rost]) if i_rost is not None and i_rost < len(cells) else None,
                        "headshot": r.get("img") if (r.get("img") or "").startswith("http") else None, "slot": None,
                        "player_key": r.get("href") or name, "injury_note": "", "bye_week": None})
    return out


def parse_matchup(text: str) -> dict:
    """From Yahoo's team-page header: '0.00 vs 0.00 127.97 Orig Proj 117.37 127.97 Live Proj 117.37 <Opponent> <Manager> 2-3-0 | 4th
    ... 59% Projected Winner 41%'."""
    out = {}
    m = re.search(r"([\d.]+)\s+vs\s+([\d.]+)\s+([\d.]+)\s+Orig Proj\s+([\d.]+)\s+([\d.]+)\s+Live Proj\s+([\d.]+)\s+(.+?)\s+(\d+-\d+(?:-\d+)?)\s*\|\s*(\w+)", text)
    if m:
        opp_name = m.group(7).strip()
        parts = opp_name.rsplit(" ", 1)          # last word is the manager's first name
        out = {"me": {"team": TEAM_NAME, "points": m.group(1), "projected": m.group(5)},
               "opponent": {"team": parts[0] if len(parts) == 2 else opp_name, "manager": parts[1] if len(parts) == 2 else "",
                            "points": m.group(2), "projected": m.group(6), "record": m.group(8), "rank": m.group(9)}}
        w = re.search(r"(\d{1,3})%\s+Projected Winner\s+(\d{1,3})%", text)
        if w:
            out["me"]["win_probability"] = int(w.group(1)) / 100
            out["opponent"]["win_probability"] = int(w.group(2)) / 100
    if not out:   # "My Team" page: 'Week 7 vs <Opponent> • 7th 0.00 107.96 vs 0.00 107.26'
        m = re.search(r"Week\s+(\d+)\s+vs\s+(.+?)\s+•\s+(\d+\w\w)\s+([\d.]+)\s+([\d.]+)\s+vs\s+([\d.]+)\s+([\d.]+)", text)
        if m:
            out = {"week": int(m.group(1)),
                   "me": {"team": TEAM_NAME, "points": m.group(4), "projected": m.group(5)},
                   "opponent": {"team": m.group(2).strip(), "rank": m.group(3), "points": m.group(6), "projected": m.group(7)}}
    return out


def parse_header(text: str) -> dict:
    """Best effort: week, record, standing and this week's score/projection from the page text."""
    out = {}
    m = re.search(r"Week\s+(\d{1,2})", text)
    if m:
        out["week"] = int(m.group(1))
    m = re.search(r"\b(\d{1,2}-\d{1,2}(?:-\d{1,2})?)\b\s*[·|,]?\s*(\d{1,2}(?:st|nd|rd|th))", text)
    if m:
        out["record"], out["rank"] = m.group(1), m.group(2)
    return out


# ---- browser plumbing ----------------------------------------------------------------------------

def _ctx(p, headless: bool):
    PROFILE.mkdir(parents=True, exist_ok=True)
    return p.chromium.launch_persistent_context(
        str(PROFILE), headless=headless, user_agent=UA, viewport={"width": 1400, "height": 1000},
        args=["--disable-blink-features=AutomationControlled"])


def _find_team(page) -> dict | None:
    page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2500)
    links = page.eval_on_selector_all("a[href*='/f1/']", "els => els.map(e => [e.href, (e.innerText||'').trim()])")
    teams = [(h, t) for h, t in links if re.search(r"/f1/\d+/\d+(/team)?/?$", h.split("?")[0].split("#")[0])]
    if not teams:   # e.g. links to a team's sub-pages
        teams = [(h, t) for h, t in links if re.search(r"/f1/\d+/\d+(/|$)", h)]
    if not teams:
        return None
    pick = next(((h, t) for h, t in teams if TEAM_NAME.lower() in t.lower()), teams[0])
    m = re.search(r"/f1/(\d+)/(\d+)", pick[0])
    return {"team_url": f"{BASE}/f1/{m.group(1)}/{m.group(2)}", "league_id": m.group(1), "team_id": m.group(2),
            "team_name": pick[1] or TEAM_NAME, "league_url": f"{BASE}/f1/{m.group(1)}"}


def detect() -> dict:
    """Already signed in (cookies kept in Jarvis's browser profile)? Find the team without opening a window."""
    if not PROFILE.exists():
        return {"ok": False, "message": "Not signed in yet."}
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _ctx(p, headless=True)
        page = ctx.new_page()
        try:
            found = _find_team(page)
            url = page.url
        finally:
            ctx.close()
    if not found:
        return {"ok": False, "message": "Not signed in to Yahoo yet." if "login" in url else "Signed in, but no fantasy team was found on this Yahoo account.",
                "url": url}
    _save(STATE, {**found, "logged_in_at": time.strftime("%Y-%m-%d %H:%M")})
    return {"ok": True, **found}


def login(timeout_s: int = 900) -> dict:
    """Opens a visible window; __OWNER__ signs in to Yahoo. Finishes when his fantasy team is found."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _ctx(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://login.yahoo.com/?.done=" + BASE + "/", wait_until="domcontentloaded", timeout=60000)
        found, start = None, time.time()
        while time.time() - start < timeout_s:
            try:
                if "login.yahoo.com" not in page.url and "yahoo.com" in page.url:
                    found = _find_team(page)
                    if found:
                        break
            except Exception:
                pass
            if not ctx.pages:
                break
            page = ctx.pages[-1]
            time.sleep(2)
        ctx.close()
    if not found:
        return {"ok": False, "message": "Didn't finish signing in (or no fantasy team was found on that Yahoo account)."}
    _save(STATE, {**found, "logged_in_at": time.strftime("%Y-%m-%d %H:%M")})
    return {"ok": True, **found}


def _grab(page, url: str) -> dict:
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector("table tbody tr", timeout=20000)
    except Exception:
        pass
    page.wait_for_timeout(1200)
    # lazy-loaded headshots: scroll through once
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(600)
    return page.evaluate(EXTRACT_JS)


def scrape(week: int | None = None) -> dict:
    st = state()
    if not st.get("team_url"):
        return {"ok": False, "message": "Not signed in to Yahoo yet."}
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _ctx(p, headless=True)
        page = ctx.new_page()
        team_page = _grab(page, st["team_url"] + (f"/team?week={int(week)}" if week else ""))
        if "login.yahoo.com" in team_page.get("url", ""):
            ctx.close()
            _save(STATE, {**st, "needs_login": True})
            return {"ok": False, "message": "Yahoo signed Jarvis out — click “Sign in to Yahoo” again.", "needs_login": True}
        if not week:
            (DIR / "last_team_page.json").write_text(json.dumps(team_page)[:2_000_000])
        try:
            match_page = _grab(page, st["team_url"].replace(f"/{st['team_id']}", "") + f"/matchup?mid1={st['team_id']}" + (f"&week={int(week)}" if week else ""))
        except Exception:
            match_page = {}
        try:
            stand_page = _grab(page, st["league_url"] + "?lhst=stand#lhststand")
        except Exception:
            stand_page = {}
        ctx.close()
    roster = parse_roster(team_page)
    out = {"ok": True, "updated": time.strftime("%Y-%m-%d %H:%M"), "week": week or parse_header(team_page.get("text", "")).get("week"),
           "requested_week": week, "players": roster, "header": parse_header(team_page.get("text", "")),
           "page_text": team_page.get("text", "")[:3000], "matchup_text": (match_page.get("text") or "")[:3000],
           "matchup": parse_matchup(team_page.get("text", "")),
           "matchup_tables": [t for t in (match_page.get("tables") or [])][:3],
           "standings_tables": [t for t in (stand_page.get("tables") or [])][:2],
           "parse_note": "" if roster else "Couldn't read the roster table — Yahoo may have changed its page."}
    if not week:
        _save(ROSTER, out)
        _save(STATE, {**st, "needs_login": False, "last_scrape": out["updated"]})
    else:
        _save(DIR / f"web_week_{int(week)}.json", out)
    return out


def free_agents(position: str = "", count: int = 25) -> list[dict]:
    st = state()
    if not st.get("team_url"):
        raise RuntimeError("Not signed in to Yahoo yet.")
    from playwright.sync_api import sync_playwright
    pos = (position or "O").upper()
    pos = {"FLEX": "W/R/T", "D/ST": "DEF", "": "O"}.get(pos, pos)
    with sync_playwright() as p:
        ctx = _ctx(p, headless=True)
        page = ctx.new_page()
        pg = _grab(page, f"{st['league_url']}/players?status=A&pos={pos}&sort=PR&sdir=1")
        ctx.close()
    ps = parse_players(pg)[:count]
    _save(FA, {"updated": time.strftime("%Y-%m-%d %H:%M"), "position": pos, "players": ps})
    return ps


def cached_roster() -> dict:
    return _j(ROSTER, {})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "scrape"
    try:
        if cmd == "login":
            r = login()
        elif cmd == "detect":
            r = detect()
        elif cmd == "scrape":
            r = scrape(int(sys.argv[2]) if len(sys.argv) > 2 else None)
        elif cmd == "free_agents":
            r = {"ok": True, "players": free_agents(sys.argv[2] if len(sys.argv) > 2 else "", int(sys.argv[3]) if len(sys.argv) > 3 else 25)}
        else:
            r = {"ok": False, "message": f"unknown command {cmd}"}
    except Exception as e:
        r = {"ok": False, "message": f"{type(e).__name__}: {e}"[:400]}
    print("@@RESULT@@" + json.dumps(r, default=str))

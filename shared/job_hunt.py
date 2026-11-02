"""Career Agent — job hunting, tailored resumes and cover letters, and the application tracker (Oct 22, 2026).

How it works (Starter Kit — roles and places come from setup: kit/settings.json -> career_agent):
- Finds jobs on LinkedIn through the assistant's own browser (shared/linkedin_web.py; the owner signs in, read-only).
- Roles and places: the ones typed in setup. Remote is listed first when it's one of the choices. Remote jobs are listed, reviewed and
  prepared first; every job carries work_type = remote / hybrid / on-site.
- Applying: the agent prepares everything (tailored resume copy + cover letter) and he submits it himself, then taps
  "I applied" so it's logged. Nothing is ever submitted, sent or applied for by Jarvis.
- His original resume is never changed: it's copied into documents/resumes/base, and every job gets its own edited copy.
- Resumes are tailored by rewording, reordering and emphasizing what's TRUE — never inventing experience, skills,
  certifications, dates or degrees.
- Replies from companies he applied to are priority email (the Coordinator's email triage checks this tracker).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess as _sp
import sys
import sys as _sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "jobs"
PREFS = DIR / "prefs.json"
LEADS = DIR / "leads.json"
APPS = DIR / "applications.json"
REPLIES = DIR / "replies_seen.json"
RESUMES = ROOT / "documents" / "resumes"
BASE = RESUMES / "base"

DEFAULT_PREFS = {
    "searches": [],       # filled from setup (career_agent -> job_searches) by _kit_prefs()
    "locations": [],      # filled from setup (career_agent -> job_locations)
    "big_companies": ["Microsoft", "Google", "Amazon", "AWS", "Apple", "Meta", "NVIDIA", "Anthropic", "OpenAI", "IBM",
                      "Cisco", "CrowdStrike", "Palo Alto Networks", "Salesforce", "Oracle", "Lockheed Martin", "RTX",
                      "Raytheon", "Booz Allen", "Deloitte", "Accenture", "JPMorgan", "Capital One", "ServiceNow",
                      "Intel", "Dell", "Adobe", "Raymond James", "Jabil", "USAA", "Citi", "Leidos", "SAIC", "General Dynamics"],
    "avoid": [],          # companies or words __OWNER__ doesn't want
    "days": 1,            # LinkedIn "posted in the past 24 hours"
    "prefer_remote": True,  # Oct 24 (__OWNER__): "the preferred jobs are remote" — remote first everywhere
}


def _kit_prefs() -> dict:
    """Job searches and places from setup, in the shape the job search expects."""
    from shared import kit
    lst = lambda v: [x.strip() for x in (v.split(",") if isinstance(v, str) else (v or [])) if str(x).strip()]
    searches = [{"keywords": k, "group": k.title()} for k in lst(kit.personal("career_agent", "job_searches", []))]
    states = {"alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
              "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
              "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
              "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
              "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
              "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming", "united states"}
    places = []
    for part in lst(kit.personal("career_agent", "job_locations", [])):      # "Austin, Texas" stays one place
        if places and places[-1].lower() != "remote" and (part.lower() in states or (len(part) == 2 and part.isupper())):
            places[-1] = f"{places[-1]}, {part}"
        else:
            places.append(part)
    locs = []
    for place in places or ["Remote"]:
        if place.lower() == "remote":
            locs.append({"name": "Remote", "location": "United States", "remote": True})
        else:
            locs.append({"name": place, "location": place if "united states" in place.lower() else f"{place}, United States",
                         "distance": 25})
    return {"searches": searches, "locations": locs}


def work_type(job: dict) -> str:
    """remote / hybrid / on-site, from the job's own words (found in the Remote search, or 'Remote'/'Hybrid' in its
    location, title or the top of its page). Not guessed: no sign of remote or hybrid means on-site."""
    loc = " ".join(str(job.get(k) or "") for k in ("location", "title", "top")).lower()
    if "hybrid" in loc:
        return "hybrid"
    if "remote" in loc or job.get("where") == "Remote":
        return "remote"
    return "on-site"


def _remote_first(job: dict) -> int:
    return {"remote": 0, "hybrid": 1}.get(job.get("work_type") or work_type(job), 2)


def _j(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _w(p: Path, d) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, default=str))


def prefs() -> dict:
    p = json.loads(json.dumps(DEFAULT_PREFS))
    p.update(_kit_prefs())             # Starter Kit: roles and places from setup
    p.update(_j(PREFS, {}))            # changes the owner made later by asking the Career Agent win
    return p


def update_prefs(action: str, value: str = "") -> dict:
    p = prefs()
    v = (value or "").strip()
    a = (action or "").lower()
    if a == "add_search" and v:
        p["searches"].append({"keywords": v, "group": "Added by __OWNER__"})
    elif a == "remove_search" and v:
        p["searches"] = [s for s in p["searches"] if s["keywords"].lower() != v.lower()]
    elif a == "avoid" and v:
        p["avoid"].append(v)
    elif a == "unavoid" and v:
        p["avoid"] = [x for x in p["avoid"] if x.lower() != v.lower()]
    elif a == "add_company" and v:
        p["big_companies"].append(v)
    elif a == "days" and v in ("1", "7"):
        p["days"] = int(v)
    else:
        return {"ok": False, "error": f"Unknown change '{action}'.", "prefs": p}
    _w(PREFS, p)
    return {"ok": True, "prefs": p}


# ---- LinkedIn (separate process) -------------------------------------------------------------------

def run_li(*args, timeout: int = 600) -> dict:
    try:
        r = _sp.run([_sys.executable, "-m", "shared.linkedin_web", *map(str, args)], cwd=str(ROOT), capture_output=True,
                    text=True, timeout=timeout)
    except _sp.TimeoutExpired:
        return {"ok": False, "message": "LinkedIn took too long to load — try again later."}
    out = (r.stdout or "").split("@@RESULT@@")
    if len(out) < 2:
        msg = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or ["no output"]
        return {"ok": False, "message": f"Couldn't read LinkedIn: {msg[0][:200]}"}
    return json.loads(out[-1])


def linkedin_status() -> dict:
    from shared import linkedin_web as lw
    s = lw.state()
    return {"signed_in": lw.logged_in(), "needs_login": bool(s.get("needs_login")), "last_search": s.get("last_search")}


# ---- leads ------------------------------------------------------------------------------------------

def leads() -> dict:
    return _j(LEADS, {})


def _save_leads(d: dict) -> None:
    _w(LEADS, d)


def _big(company: str, p: dict) -> bool:
    c = (company or "").lower()
    return any(b.lower() in c for b in p.get("big_companies", []))


def _avoid(job: dict, p: dict) -> bool:
    t = f"{job.get('title', '')} {job.get('company', '')}".lower()
    return any(a.lower() in t for a in p.get("avoid", []))


def hunt() -> dict:
    """Daily LinkedIn search (read-only). New jobs are added as 'new' leads; ones already seen are skipped."""
    p = prefs()
    qs = []
    for s in p["searches"]:
        for loc in p["locations"]:
            qs.append({"keywords": s["keywords"], "location": loc["location"], "remote": loc.get("remote", False),
                       "distance": loc.get("distance"), "days": p.get("days", 1), "group": s.get("group"), "where": loc["name"]})
    r = run_li("search", json.dumps(qs), timeout=1500)
    if not r.get("ok"):
        return r
    d = leads()
    added = 0
    for res in r.get("results", []):
        q = res["query"]
        for job in res.get("jobs", []):
            if not job.get("id") or job["id"] in d or _avoid(job, p):
                continue
            d[job["id"]] = {**job, "status": "new", "found": time.strftime("%Y-%m-%d %H:%M"), "group": q.get("group"),
                            "where": q.get("where"), "big_company": _big(job.get("company", ""), p)}
            d[job["id"]]["work_type"] = work_type(d[job["id"]])
            added += 1
    _save_leads(d)
    # Oct 22: read each new job's own page (company, location, full description) — the search-page cards don't
    # reliably show the company — so every job on the card has its details and can be judged for fit.
    try:
        need = [k for k, v in d.items() if v.get("status") == "new" and not v.get("description")][:25]
        if need:
            hs = _j(DIR / "hunt_status.json", {})
            hs["step"] = f"Reading {len(need)} job descriptions"
            _w(DIR / "hunt_status.json", hs)
            rr = run_li("details", json.dumps(need), timeout=900)
            d = leads()
            for j in rr.get("jobs") or []:
                if j.get("ok") and j["id"] in d:
                    v = d[j["id"]]
                    v["description"] = j.get("description", "")
                    v["top"] = j.get("top", "")
                    v["company"] = v.get("company") or j.get("company", "")
                    v["location"] = v.get("location") or j.get("location", "")
                    v["big_company"] = _big(v.get("company", ""), p)
                    v["work_type"] = work_type(v)
                    if _avoid(v, p):
                        v["status"] = "skipped"
            _save_leads(d)
    except Exception:
        pass
    try:
        synced = sync_linkedin_applied()
    except Exception as e:
        synced = {"ok": False, "message": str(e)[:120]}
    return {"ok": True, "added": added, "searched": len(qs), "problems": r.get("problems", []),
            "linkedin_applied_sync": synced}


def new_leads(limit: int = 30) -> list[dict]:
    """Jobs found but not yet reviewed for fit."""
    rows = [v for v in leads().values() if v.get("status") == "new"]
    for v in rows:
        v.setdefault("work_type", work_type(v))
    rows.sort(key=lambda x: (_remote_first(x), not x.get("big_company"), x.get("found", "")), reverse=False)   # remote first
    return rows[:limit]


def job_detail(job_id: str) -> dict:
    d = leads()
    job = d.get(str(job_id))
    if job and job.get("description"):
        return job
    r = run_li("detail", str(job_id), timeout=180)
    if not r.get("ok"):
        return r
    job = {**(job or {"id": str(job_id), "status": "new", "found": time.strftime("%Y-%m-%d %H:%M")}),
           "description": r.get("description", ""), "top": r.get("top", ""), "link": r.get("link")}
    if not job.get("title"):
        job["title"] = r.get("title", "")
    if not job.get("company"):
        job["company"] = r.get("company", "")
    d[str(job_id)] = job
    _save_leads(d)
    return job


def set_status(job_id: str, status: str, note: str = "") -> dict:
    d = leads()
    job = d.get(str(job_id))
    if not job:
        return {"ok": False, "message": "That job isn't in the list."}
    job["status"] = status
    if note:
        job.setdefault("notes", []).append(f"{time.strftime('%Y-%m-%d')}: {note}")
    _save_leads(d)
    return {"ok": True, "job": job}


# ---- resumes ----------------------------------------------------------------------------------------

BASE_PIN = "current.txt"     # Oct 25: names the base resume, so an older file being touched can't take over


def base_resume() -> Path | None:
    if not BASE.exists():
        return None
    try:
        pinned = (BASE / BASE_PIN).read_text().strip()
        if pinned and (BASE / pinned).is_file():
            return BASE / pinned
    except OSError:
        pass
    files = sorted([f for f in BASE.iterdir() if f.suffix.lower() == ".docx" and not f.name.startswith("~$")],
                   key=lambda f: f.stat().st_mtime, reverse=True)
    return files[0] if files else None


def set_base_resume(name: str) -> dict:
    """Copies __OWNER__'s resume (Word or PDF) into documents/resumes/base. The original is never touched."""
    from shared import doc_tools as dt
    src = dt.find(name)
    BASE.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".pdf":
        conv = dt.convert(str(src), "docx")
        made = Path(conv["path"])
        dst = BASE / f"{src.stem}.docx"
        shutil.move(str(made), dst)
        note = "It was a PDF, so a Word copy was made to edit (check its layout once)."
    elif src.suffix.lower() in (".docx", ".doc"):
        dst = BASE / src.name
        shutil.copy2(src, dst)
        if src.suffix.lower() == ".doc":
            dst = Path(dt.convert(str(dst), "docx")["path"])
        note = ""
    else:
        return {"ok": False, "message": "Please give a Word (.docx) or PDF resume."}
    try:
        (BASE / BASE_PIN).write_text(Path(dst).name)       # Oct 25: the newly given resume is the base from now on
    except OSError:
        pass
    return {"ok": True, "base_resume": str(dst), "original_kept_at": str(src), "note": note}


def resume_text() -> dict:
    b = base_resume()
    if not b:
        return {"ok": False, "message": "No resume yet — __OWNER__ needs to upload it (Documents window) and say it's his resume."}
    import docx
    d = docx.Document(str(b))
    paras = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            for cell in row.cells:
                paras += [p.text for p in cell.paragraphs]
    return {"ok": True, "file": str(b), "text": "\n".join(x for x in paras if x.strip())}


def _folder(job: dict) -> Path:
    # Oct 25: a job keeps using the folder its first file went into (even past midnight) — no second dated folder
    for k in ("folder", "resume_docx", "cover_letter_docx", "resume", "cover_letter"):
        v = job.get(k)
        if not v:
            continue
        pth = Path(str(v))
        pth = pth if k == "folder" else pth.parent
        try:
            if pth.is_dir() and pth.resolve().parent == RESUMES.resolve():
                return pth
        except OSError:
            continue
    safe = lambda s: re.sub(r"[^\w\-. &,()]", "", s or "").strip()[:50]
    f = RESUMES / f"{time.strftime('%Y-%m-%d')} {safe(job.get('company')) or 'Company'} - {safe(job.get('title')) or 'Job'}"
    f.mkdir(parents=True, exist_ok=True)
    return f


def _co(job: dict) -> str:
    """File-name form of the company: 'CrowdStrike, Inc.' -> 'CrowdStrike' (__OWNER__, Oct 22: companyname_resume)."""
    name = re.sub(r"(?:,\s*|\s+)(inc|llc|corp|corporation|co|ltd)\.?$", "", (job.get("company") or "").strip(), flags=re.I)   # Oct 25: "Cisco" stays "Cisco"
    return re.sub(r"[^A-Za-z0-9]", "", name)[:40] or "Company"


def _replace_in_paragraph(par, find: str, repl: str) -> bool:
    if find not in par.text:
        return False
    for run in par.runs:                     # keeps formatting when the text sits inside one run
        if find in run.text:
            run.text = run.text.replace(find, repl)
            return True
    full = par.text.replace(find, repl)      # spans runs: keep the first run's formatting
    for i, run in enumerate(par.runs):
        run.text = full if i == 0 else ""
    return True


def _all_paragraphs(d):
    for p in d.paragraphs:
        yield p
    for t in d.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    yield p


# ---- honesty guards (Oct 24) ---------------------------------------------------------------------------
# On Oct 24 the tailored resumes replaced __OWNER__'s real job title with
# each posting's title and inflated the summary ("extensive experience"). These rules are enforced in code:
# job titles, employers, dates, education, certifications, contact details and his name can never be edited, and
# inflated claims that aren't in his own resume are refused (in resumes and cover letters).
_INFLATED = re.compile(r"\b(extensive|proven track record|proven|expert|expertise in|seasoned|veteran|world[- ]class|"
                       r"perfectly|years of experience|decade|mastered|highly skilled|deep experience|spearheaded)\b", re.I)
_DATEISH = re.compile(r"\b(19|20)\d\d\b|\bpresent\b|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I)
def _real_titles() -> tuple:
    """The owner's real job title from setup (the part before ' - Company' too)."""
    from shared import kit
    t = (kit.personal("career_agent", "protected_title", "") or "").strip().lower()
    return tuple(x for x in {t, t.replace(" – ", " - ").split(" - ")[0].strip()} if x)


class _Titles:
    def __contains__(self, x):
        return x in _real_titles()


_REAL_TITLES = _Titles()


def _base_lines() -> list[str]:
    b = base_resume()
    if not b:
        return []
    import docx
    return [" ".join(p.text.split()) for p in _all_paragraphs(docx.Document(str(b))) if p.text.strip()]


def _owner_words() -> tuple:
    """The owner's name words and current title/employer from setup — lines with them are locked."""
    from shared import kit
    words = [w.lower() for w in kit.owner_full().split() if len(w) > 1 and w.lower() != "the" and w.lower() != "owner"]
    t = (kit.personal("career_agent", "protected_title", "") or "").lower().replace(" – ", " - ")
    if " - " in t:
        words.append(t.split(" - ", 1)[1].strip())
    return tuple(x for x in words if x)


def _protected(lines: list[str]) -> list[str]:
    """Lines that state facts about __OWNER__'s history: role headers (title – employer + dates), education,
    certifications, contact details, his name."""
    out = []
    _dl = lambda x: bool(("–" in x or " - " in x or "|" in x) and _DATEISH.search(x))
    for i, ln in enumerate(lines):
        low = ln.lower()
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if _dl(ln) or "@" in ln or re.search(r"\(\+?\d", ln) \
           or any(w in low for w in ("university", "b.s.", "b.a.", "gpa", "certified", "certification", "intern",
                                     "concentration:", "minor:", "college", "(in progress)") + _owner_words()) \
           or (not ln.lstrip().startswith("•") and _dl(nxt)) \
           or (low.strip() and low.strip() in _real_titles()):
            # Oct 25: the new resume puts the role (title – employer) on its own line above
            # the dates line, and his headline title on its own line — both are locked too
            out.append(ln)
    return out


def _honesty_problems(text: str, base_text: str) -> list[str]:
    probs = []
    for m in set(x.group(0).lower() for x in _INFLATED.finditer(text or "")):
        if m not in base_text.lower():
            probs.append(f"'{m}' overstates his experience (it isn't in his resume) — use his real accomplishments instead")
    return probs


_HEADINGS = ("PROFESSIONAL SUMMARY", "PROFESSIONAL EXPERIENCE", "PERSONAL PROJECTS", "TECHNICAL SKILLS", "EDUCATION",
             "CERTIFICATION", "LEADERSHIP", "CONTACT")


def _fixed_rows(path) -> bool:
    """True when the resume's table rows have exact heights (a PDF converted to Word) — longer text would overlap."""
    import zipfile
    try:
        return 'w:hRule="exact"' in zipfile.ZipFile(str(path)).read("word/document.xml").decode("utf-8", "ignore")
    except Exception:
        return True


def _move_bullet_to_top(d, start: str) -> bool:
    """Moves the bullet that contains `start` to be the first bullet of its job / project (Oct 24: tailoring can
    reorder what's true so the most relevant work comes first)."""
    start = " ".join((start or "").split())[:60]
    pars = list(_all_paragraphs(d))
    for i, p in enumerate(pars):
        if start and start in " ".join(p.text.split()) and p.text.lstrip().startswith("•"):
            j = i
            while j - 1 >= 0 and pars[j - 1].text.lstrip().startswith("•") and pars[j - 1]._p.getparent() is p._p.getparent():
                j -= 1
            if j == i:
                return True
            pars[j]._p.addprevious(p._p)
            return True
    return False


def tailor_resume(job_id: str, edits: list[dict]) -> dict:
    """Makes this job's own copy of the resume and applies edits = [{find, replace}] (exact text from the resume),
    or {find, move_to_top: true} to put that bullet first in its job (optionally with replace too).
    Never edits job titles, employers, dates, education, certifications or contact details (refused in code)."""
    b = base_resume()
    if not b:
        return {"ok": False, "message": "No resume yet — ask __OWNER__ to upload it."}
    job = leads().get(str(job_id))
    if not job:
        return {"ok": False, "message": "That job isn't in the list (find it first)."}
    import docx
    folder = _folder(job)
    dst = folder / f"{_co(job)}_Resume.docx"
    shutil.copy2(b, dst)
    d = docx.Document(str(dst))
    done, missing, refused = [], [], []
    fixed = _fixed_rows(b)                  # PDF-converted resume (fixed line heights) vs a real Word resume (text wraps)
    budget = 0 if fixed else int(sum(len(p.text) for p in _all_paragraphs(d)) * 0.05) + 120   # one-page room
    grown = 0
    base_lines = _base_lines()
    base_text = " ".join(base_lines)
    locked = _protected(base_lines)
    # Oct 24: every new sentence must be backed by his real resume (claim check) — invented experience is refused
    from shared import claim_check as _cc
    _bad = {}
    _new = [(i, (e.get("replace") or "")) for i, e in enumerate(edits or []) if (e.get("find") or "") and (e.get("replace") or "")]
    if _new:
        _found = _cc.unsupported("\n".join(f"[{i}] {r}" for i, r in _new), base_lines)
        for x in _found:
            hit = [i for i, r in _new if x["claim"][:40].lower() in r.lower()] or [i for i, r in _new]
            for i in hit[:1]:
                _bad.setdefault(i, []).append(f"'{x['claim']}' isn't supported by his resume ({x['why']})")
    for _ei, e in enumerate(edits or []):
        f, r = (e.get("find") or ""), (e.get("replace") or "")
        if not f:
            continue
        if _ei in _bad:
            refused.append({"find": f[:80], "why": "; ".join(_bad[_ei]) + " — only use what's actually on his resume"})
            continue
        nf = " ".join(f.split())
        if any(nf in ln or (len(nf) > 12 and ln in nf) or (len(nf) > 12 and nf[:40] in ln) for ln in locked):
            refused.append({"find": f[:80], "why": "job titles, employers, dates, education, certifications and contact details can't be changed — they must stay exactly as on __OWNER__'s resume"})
            continue
        probs = _honesty_problems(r, base_text)
        if probs:
            refused.append({"find": f[:80], "why": "; ".join(probs)})
            continue
        # Oct 24: section headings stay as they are (an edit once turned "PROFESSIONAL SUMMARY" into
        # "PROFESSIONAL SUMMARY\n<new summary>" and the text piled on top of the next lines)
        if any(h in f for h in _HEADINGS):
            refused.append({"find": f[:80], "why": "section headings (PROFESSIONAL SUMMARY, PROFESSIONAL EXPERIENCE, …) can't be edited — "
                                                   "edit the summary paragraph itself, using its exact text as 'find'"})
            continue
        if e.get("move_to_top") and not r:          # Oct 24: put the most relevant bullet first in its job
            moved = _move_bullet_to_top(d, f)
            (done if moved else missing).append(f[:80] + (" (moved to the top)" if moved else ""))
            continue
        r = " ".join(r.replace("\\n", " ").split())      # one paragraph only: no line breaks (real or typed as \n)
        hit = False
        for par in _all_paragraphs(d):
            if f in par.text:
                old_len, new_len = len(par.text), len(par.text.replace(f, r))
                if fixed:
                    limit = int(old_len * 1.05) + 8
                    why = (f"too long — the resume's layout has fixed line heights, so this would overlap the next line. "
                           f"Keep that paragraph under {limit} characters (it would be {new_len}).")
                else:                                    # Oct 24: flowing Word resume — text wraps; keep it to one page
                    limit = old_len + max(0, budget - grown)
                    why = (f"too long — the resume must stay on one page. This paragraph can be at most {limit} characters "
                           f"(it would be {new_len}); shorten it or trim another edit.")
                if new_len > limit:
                    refused.append({"find": f[:80], "why": why})
                    hit = None
                    break
                grown += new_len - old_len
                _replace_in_paragraph(par, f, r)
                if e.get("move_to_top"):
                    _move_bullet_to_top(d, r[:60] or f)
                hit = True
                break
        if hit is None:
            continue
        (done if hit else missing).append(f[:80])
    d.save(dst)
    out = {"ok": True, "resume_word": str(dst), "applied": len(done), "not_found": missing}
    if refused:
        out["refused"] = refused
        out["note"] = "Some edits were refused (to keep the resume truthful and its layout intact) — see why for each, and reword them using only what is on his resume. Then call resume_tailor again with ALL the edits you want (it starts from his original each time)."
    # Oct 24: the PDF is made in the background by the "resume PDFs" step (Word, one at a time) — making it here,
    # inside every retry of every job at once, flooded Word and left "Resume 2/3/4.pdf" copies.
    out["pdf"] = "being made in the background (about a minute)"
    d2 = leads()
    d2[str(job_id)].update(resume=str(dst), resume_docx=str(dst), folder=str(folder))
    _save_leads(d2)
    return out


# ---- cover letter layout (Oct 24: __OWNER__'s example — a classic business letter) ------------------------------
# Centered name, centered contact line (address · phone · email), the date, the recipient block (name, title, company,
# address), "Dear <name>,", the body, "Respectfully yours,", a signature gap and his name. Anything that can't be
# found (his street address, the hiring manager's name or title, the company's address) is simply left out.
_CLOSINGS = re.compile(r"^(best regards|warm regards|kind regards|regards|sincerely|sincerely yours|respectfully|"
                       r"respectfully yours|yours truly|thank you|thanks|cheers)[,.!]?$", re.I)


def contact_info() -> dict:
    """__OWNER__'s name, street address, phone and email exactly as on his resume (blank when not there)."""
    lines = _base_lines()
    text = "\n".join(lines)
    from shared import kit as _k
    name = _k.owner_full()
    email = (re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text) or [None])[0]
    phone = (re.search(r"(\(?\+?\d[\d\s().-]{8,}\d)", text) or [None])[0]
    addr = None
    for ln in lines:
        if re.search(r"^\d{1,6}\s+\w+.*\b(st|street|ave|avenue|rd|road|dr|drive|ln|lane|blvd|way|ct|court|cir|circle|pl|place|ter|terrace)\b", ln, re.I) \
           and not re.search(r"@|\|", ln):
            addr = ln.strip()
            break
    return {"name": name, "address": addr, "phone": phone.strip() if phone else None, "email": email}


def _letter_body(body: str, name: str) -> list[str]:
    """The letter's own paragraphs, without any greeting / sign-off the writer included (the layout adds those)."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", (body or "").strip()) if p.strip()]
    if paras and re.match(r"^(dear|hello|hi|to whom)\b", paras[0], re.I):
        first = paras[0].split("\n", 1)
        paras = ([first[1].strip()] if len(first) > 1 and first[1].strip() else []) + paras[1:]
    while paras:
        last = paras[-1]
        lines = [x.strip() for x in last.split("\n") if x.strip()]
        lines = [x for x in lines if not (_CLOSINGS.match(x) or x.lower() == name.lower() or re.match(r"^(best regards|sincerely|respectfully yours)[,.]?\s*" + re.escape(name) + "$", x, re.I)
                                          or re.fullmatch(r"[\w.+-]+@[\w-]+\.[\w.]+", x) or re.fullmatch(r"\(?\+?[\d\s().-]{9,}", x))]   # contact lines are already in the header
        if not lines:
            paras.pop()
            continue
        paras[-1] = "\n".join(lines)
        break
    return paras


def _build_cover_letter(dst: Path, paragraphs: list[str], company: str, recipient_name: str = "", recipient_title: str = "",
                        company_address: str = "") -> None:
    import docx
    from docx.shared import Pt, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    ci = contact_info()
    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(11.5)
    st.paragraph_format.space_after = Pt(0)
    for s in d.sections:
        s.left_margin = s.right_margin = Inches(1)
        s.top_margin, s.bottom_margin = Inches(1.1), Inches(1)

    def para(text="", size=None, center=False, after=0, before=0, italic=False):
        p = d.add_paragraph()
        if text:
            r = p.add_run(text)
            if size:
                r.font.size = Pt(size)
            r.italic = italic
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after, p.paragraph_format.space_before = Pt(after), Pt(before)
        return p
    para(ci["name"], size=18, center=True, after=2)
    contact = " · ".join(x for x in (ci.get("address"), ci.get("phone"), ci.get("email")) if x)
    if contact:
        para(contact, size=10, center=True)
    para(time.strftime("%B %-d, %Y"), before=40, after=16)
    recip = [x for x in (recipient_name, recipient_title, company) if x and x.strip()]
    recip += [x.strip() for x in re.split(r"\n|;", company_address or "") if x.strip()]
    for ln in recip:
        para(ln.strip())
    para(f"Dear {recipient_name.strip()}," if (recipient_name or "").strip() else "Dear Hiring Manager,", before=16, after=12)
    for t in paragraphs:
        para(" ".join(t.split()), after=12)
    para("Respectfully yours,", before=4)
    para("", after=0)
    para("", after=0)
    para(ci["name"])
    d.save(dst)
    # Oct 24: the letter's PDF is drawn directly (PyMuPDF) in the same layout — Word is never opened for a cover
    # letter (Word only makes the resume PDF, whose layout needs it).
    try:
        _letter_pdf(dst.with_suffix(".pdf"), ci, contact, recip, recipient_name, paragraphs)
    except Exception:
        pass                                        # the background "PDFs" step will make it with Word instead


def _letter_pdf(out: Path, ci: dict, contact: str, recip: list[str], recipient_name: str, paragraphs: list[str]) -> None:
    import html
    import fitz
    e = lambda t: html.escape(" ".join((t or "").split()))
    parts = [f"<p style='text-align:center;font-size:18pt;margin:0 0 2pt 0'>{e(ci['name'])}</p>"]
    if contact:
        parts.append(f"<p style='text-align:center;font-size:10pt;margin:0'>{e(contact)}</p>")
    parts.append(f"<p style='margin:40pt 0 16pt 0'>{e(time.strftime('%B %-d, %Y'))}</p>")
    parts += [f"<p style='margin:0'>{e(x)}</p>" for x in recip]
    greet = f"Dear {recipient_name.strip()}," if (recipient_name or "").strip() else "Dear Hiring Manager,"
    parts.append(f"<p style='margin:16pt 0 12pt 0'>{e(greet)}</p>")
    parts += [f"<p style='margin:0 0 12pt 0'>{e(t)}</p>" for t in paragraphs]
    parts.append("<p style='margin:4pt 0 0 0'>Respectfully yours,</p><p style='margin:0'>&nbsp;</p><p style='margin:0'>&nbsp;</p>")
    parts.append(f"<p style='margin:0'>{e(ci['name'])}</p>")
    body = "<div style='font-family:sans-serif;font-size:11.5pt;line-height:1.25'>" + "".join(parts) + "</div>"
    story = fitz.Story(html=body)
    tmp = out.with_name(out.stem + ".tmp.pdf")
    w = fitz.DocumentWriter(str(tmp))
    page = fitz.paper_rect("letter")
    area = page + (72, 79, -72, -72)                 # 1" margins (1.1" top)
    more = True
    while more:
        dev = w.begin_page(page)
        more, _ = story.place(area)
        story.draw(dev)
        w.end_page()
    w.close()
    tmp.replace(out)


_COVER_TRIES: dict[str, list[float]] = {}


def write_cover_letter(job_id: str, body: str, recipient_name: str = "", recipient_title: str = "",
                       company_address: str = "") -> dict:
    """Saves the cover letter in __OWNER__'s business-letter layout. recipient_name / recipient_title / company_address
    only when the job posting actually gives them — otherwise leave them out (never guess)."""
    job = leads().get(str(job_id))
    if not job:
        return {"ok": False, "message": "That job isn't in the list."}
    base_text = " ".join(_base_lines())
    probs = _honesty_problems(body, base_text)
    for m in re.finditer(r"\b(?:current|present) (?:role|position|job) as (?:an? |the )?([A-Za-z][A-Za-z0-9 /&-]{2,60}?)(?:[,.]| at | for | I )", body or ""):
        if m.group(1).strip().lower() not in _REAL_TITLES:
            from shared import kit as _k
            probs.append(f"his current title is {_k.personal('career_agent', 'protected_title', '') or 'the one on his resume'}, not '{m.group(1).strip()}'")
    if not probs:                                    # Oct 24: claim check — every claim must be on his resume
        from shared import claim_check as _cc
        probs += [f"'{x['claim']}' isn't supported by his resume ({x['why']})" for x in _cc.unsupported(body, _base_lines())]
    if probs:
        _COVER_TRIES.setdefault(str(job_id), []).append(time.time())
        if len(_COVER_TRIES[str(job_id)]) > 3:              # Oct 24: one run tried 14 times — stop and say so
            return {"ok": False, "stop": True, "message": "STOP — 3 honest attempts were refused. Don't try again: tell __OWNER__ "
                    "the cover letter couldn't be written from his real experience for this job (the resume is saved), and "
                    "list what the posting asks for that his resume doesn't show."}
        return {"ok": False, "message": "Cover letter not saved — fix these so it's truthful: " + "; ".join(probs)
                + ". Use 2–3 specific, real accomplishments from his resume (resume_read)."}
    _COVER_TRIES.setdefault(str(job_id), [])
    _COVER_TRIES[str(job_id)] = [t for t in _COVER_TRIES[str(job_id)] if time.time() - t < 900]
    folder = _folder(job)
    dst = folder / f"{_co(job)}_CoverLetter.docx"
    paragraphs = _letter_body(body, contact_info()["name"])
    _build_cover_letter(dst, paragraphs, job.get("company") or "", recipient_name, recipient_title, company_address)
    out = {"ok": True, "cover_letter_word": str(dst), "pdf": "being made in the background (about a minute)"}
    d2 = leads()
    pdf = dst.with_suffix(".pdf")
    d2[str(job_id)].update(cover_letter=str(pdf if pdf.exists() else dst), cover_letter_docx=str(dst), folder=str(folder))
    # Oct 24: a job is only "ready to submit" when its tailored resume exists too (a review run once wrote just a
    # letter, and the card waited for a resume that was never made)
    if d2[str(job_id)].get("resume") or d2[str(job_id)].get("resume_docx"):
        d2[str(job_id)].update(status="ready", ready_at=time.strftime("%Y-%m-%d %H:%M"))
    else:
        out["note"] = "Cover letter saved, but this job has no tailored resume yet — make it with resume_tailor."
    _save_leads(d2)
    return out


# ---- applications -----------------------------------------------------------------------------------

def applications() -> list[dict]:
    return _j(APPS, [])


def mark_applied(job_id: str) -> dict:
    job = leads().get(str(job_id))
    if not job:
        return {"ok": False, "message": "That job isn't in the list."}
    apps = applications()
    if any(a.get("job_id") == str(job_id) for a in apps):
        return {"ok": True, "message": "Already logged as applied."}
    apps.append({"job_id": str(job_id), "company": job.get("company"), "title": job.get("title"), "link": job.get("link"),
                 "applied": time.strftime("%Y-%m-%d"), "resume": job.get("resume"), "cover_letter": job.get("cover_letter"),
                 "status": "applied", "updates": []})
    _w(APPS, apps)
    set_status(job_id, "applied")
    return {"ok": True, "message": f"Logged: applied to {job.get('title')} at {job.get('company')}."}


def add_application(company: str, title: str, link: str = "", applied: str = "") -> dict:
    """For jobs __OWNER__ applied to on his own."""
    apps = applications()
    apps.append({"job_id": f"manual-{int(time.time())}", "company": company, "title": title, "link": link,
                 "applied": applied or time.strftime("%Y-%m-%d"), "status": "applied", "updates": []})
    _w(APPS, apps)
    return {"ok": True, "message": f"Logged: {title} at {company}."}


def update_application(company: str, status: str, note: str = "") -> dict:
    apps = applications()
    hit = [a for a in apps if (a.get("company") or "").lower() == company.lower()] or \
          [a for a in apps if company.lower() in (a.get("company") or "").lower()]
    if not hit:
        return {"ok": False, "message": f"No application to {company} in the tracker."}
    for a in hit:
        a["status"] = status
        a["updates"].append({"date": time.strftime("%Y-%m-%d"), "status": status, "note": note})
    _w(APPS, apps)
    return {"ok": True, "updated": len(hit)}


_GENERIC = {"inc", "llc", "corp", "corporation", "company", "group", "the", "technologies", "technology", "solutions",
            "services", "systems", "global", "international", "consulting", "partners", "co", "ltd", "usa", "us"}
_REPLY_WORDS = re.compile(r"applica|applied|position|role|candida|interview|recruit|hiring|opportunit|offer|next step|"
                          r"assessment|thank you for your interest|unfortunately|moving forward|regret", re.I)


def _company_tokens(name: str) -> list[str]:
    toks = [t for t in re.split(r"[^a-z0-9]+", (name or "").lower()) if t and t not in _GENERIC]
    return [t for t in toks if len(t) >= 4] or ([toks[0]] if toks and len(toks[0]) >= 3 else [])


def match_reply(sender: str, subject: str, snippet: str) -> dict | None:
    """Is this email from/about a company __OWNER__ applied to? Used by the Coordinator's email triage (priority)."""
    apps = applications()
    if not apps:
        return None
    text = f"{subject} {snippet}"
    if not _REPLY_WORDS.search(text):
        return None
    hay = f"{sender} {subject}".lower()
    for a in apps:
        toks = _company_tokens(a.get("company", ""))
        if toks and all(t in hay for t in toks[:2]):
            # Oct 24: an automatic "thank you for applying / we received your application" is NOT hearing back
            # (Microsoft's confirmation was counted as "heard back"). It stays "applied"; the email is still priority.
            confirm = re.search(r"thank(s| you) for (your )?(application|applying|your interest)|application (was |has been )?"
                                r"(received|submitted)|we('ve| have) received your application|received your application|"
                                r"application confirmation|successfully (submitted|applied)", text, re.I)
            st = ("rejected" if re.search(r"unfortunately|not (be )?moving forward|other candidates|regret|not selected", text, re.I)
                  else "offer" if re.search(r"\boffer\b", text, re.I) and not re.search(r"offering|offers", text, re.I)
                  else "interview" if re.search(r"interview|schedule a (call|time)|availability|phone screen", text, re.I)
                  else "applied" if confirm
                  else "heard back")
            return {"company": a.get("company"), "title": a.get("title"), "applied": a.get("applied"), "status": st}
    return None


def note_reply(m: dict, sender: str, subject: str) -> None:
    """Records the reply on the application once (dedupe by sender + subject)."""
    seen = _j(REPLIES, [])
    key = f"{sender}|{subject}"[:300]
    if key in seen:
        return
    seen.append(key)
    _w(REPLIES, seen[-500:])
    update_application(m["company"], m["status"], f"Email: {subject[:120]}")


def summary() -> dict:
    apps = applications()
    d = leads()
    month = time.strftime("%Y-%m-%d", time.localtime(time.time() - 30 * 86400))
    return {"applied_30d": sum(1 for a in apps if a.get("applied", "") >= month),
            "ready": sorted([{**v, "work_type": v.get("work_type") or work_type(v)} for v in d.values() if v.get("status") == "ready"],
                            key=_remote_first),                                     # remote first (Oct 24)
            "new": sum(1 for v in d.values() if v.get("status") == "new"),
            "heard_back": [a for a in apps if a.get("status") in ("heard back", "interview", "offer", "rejected")],
            "base_resume": str(base_resume()) if base_resume() else None}



# ---- fit verdicts (Oct 22): the agent reads each job's description and says whether it's a good fit, and why ----
FITS = ("strong", "good", "maybe", "weak")


def save_fit(job_id: str, fit: str, why: str) -> dict:
    d = leads()
    job = d.get(str(job_id))
    if not job:
        return {"ok": False, "message": "That job isn't in the list."}
    fit = (fit or "").lower()
    if fit not in FITS:
        return {"ok": False, "message": f"fit must be one of {FITS}"}
    job.update(fit=fit, fit_why=(why or "").strip()[:600], fit_at=time.strftime("%Y-%m-%d %H:%M"))
    if fit == "weak" and job.get("status") == "new":
        job["status"] = "skipped"
    elif job.get("status") == "new":
        job["status"] = "reviewed"
    _save_leads(d)
    return {"ok": True}


def reviewed(limit: int = 20) -> list[dict]:
    order = {"strong": 0, "good": 1, "maybe": 2}
    # Oct 24: a job stays in this list after its resume + cover letter are made (status "ready"), so __OWNER__ can
    # download them, open the posting and tap "I applied" right where he asked for them
    rows = [v for v in leads().values() if v.get("status") in ("reviewed", "ready") and v.get("fit") in order]
    for v in rows:
        v.setdefault("work_type", work_type(v))
    rows.sort(key=lambda x: (_remote_first(x), order[x["fit"]], not x.get("big_company"), x.get("fit_at", "")))   # remote first
    return rows[:limit]


# ---- jobs __OWNER__ applied to on LinkedIn himself (read from his LinkedIn "Applied" list) ----
def _applied_date(text: str) -> str:
    t = (text or "").lower()
    now = time.time()
    m = re.search(r"(\d+)\s*(m|mo|h|d|w|y)\b|(\d+)\s*(minute|hour|day|week|month|year)s?", t)
    if not m:
        return time.strftime("%Y-%m-%d")
    n = int(m.group(1) or m.group(3))
    u = (m.group(2) or m.group(4) or "d")
    secs = {"m": 60, "minute": 60, "h": 3600, "hour": 3600, "d": 86400, "day": 86400, "w": 604800, "week": 604800,
            "mo": 2592000, "month": 2592000, "y": 31536000, "year": 31536000}.get(u, 86400)
    return time.strftime("%Y-%m-%d", time.localtime(now - n * secs))


def sync_linkedin_applied() -> dict:
    r = run_li("applied", timeout=180)
    if not r.get("ok"):
        return r
    apps = applications()
    have = {a.get("job_id") for a in apps}
    added = 0
    for j in r.get("jobs", []):
        if j["id"] in have:
            continue
        apps.append({"job_id": j["id"], "company": j.get("company"), "title": j.get("title"), "link": j.get("link"),
                     "applied": _applied_date(j.get("applied_text", "")), "applied_text": j.get("applied_text"),
                     "status": "applied", "updates": [], "source": "LinkedIn (you applied there)"})
        added += 1
        d = leads()
        if j["id"] in d:
            d[j["id"]]["status"] = "applied"
            _save_leads(d)
    _w(APPS, apps)
    return {"ok": True, "added": added, "on_linkedin": len(r.get("jobs", []))}



# ---- custom requests from the card (Oct 22): __OWNER__ pastes a job description; the agent makes a tailored resume
# copy and/or a cover letter as PDFs named CompanyName_Resume.pdf / CompanyName_CoverLetter.pdf ----
CUSTOM = DIR / "custom.json"


def custom_list() -> list[dict]:
    return _j(CUSTOM, [])


def custom_save(rows: list[dict]) -> None:
    _w(CUSTOM, rows[-30:])


def custom_new(company: str, title: str, description: str, want: str, link: str = "") -> dict:
    jid = f"custom-{int(time.time())}"
    d = leads()
    d[jid] = {"id": jid, "title": title or "the role", "company": company, "description": description[:15000],
              "status": "custom", "found": time.strftime("%Y-%m-%d %H:%M"), "link": link or "", "source": "pasted by __OWNER__"}
    _save_leads(d)
    rows = custom_list()
    rows.append({"id": jid, "company": company, "title": title, "want": want, "status": "working",
                 "started": time.strftime("%Y-%m-%d %H:%M"), "link": link or ""})   # Oct 24: keeps the job's link
    custom_save(rows)
    return {"id": jid}


def custom_finish(jid: str, answer: str) -> None:
    job = leads().get(jid, {})
    rows = custom_list()
    for r in rows:
        if r["id"] == jid:
            # Oct 24: PDF if it was made, otherwise the Word file (the PDF copy can fail when Word asks for permission)
            r["resume_pdf"] = job.get("resume") or job.get("resume_docx") or None
            r["cover_pdf"] = job.get("cover_letter") or None
            got = (r["want"] in ("both", "resume") and r["resume_pdf"]) or (r["want"] == "cover" and r["cover_pdf"])
            r["status"] = "done" if got else "failed"
            r["note"] = (answer or "")[:600]
            r["finished"] = time.strftime("%Y-%m-%d %H:%M")
    custom_save(rows)
    if job.get("status") in ("custom", "ready"):
        set_status(jid, "custom_done")


def adopt_uploaded_resume() -> dict | None:
    """If no base resume yet, use the newest uploaded file with 'resume' in its name."""
    if base_resume():
        return None
    up = ROOT / "documents" / "uploads"
    if not up.exists():
        return None
    files = sorted([f for f in up.iterdir() if "resume" in f.name.lower() and f.suffix.lower() in (".pdf", ".docx", ".doc")],
                   key=lambda f: f.stat().st_mtime, reverse=True)
    return set_base_resume(str(files[0])) if files else None



# ---- running a hunt as its own process (Oct 22): survives Jarvis restarts and shows "WORKING" on the card ----
HUNT_STATUS = DIR / "hunt_status.json"


def hunt_status() -> dict:
    st = _j(HUNT_STATUS, {})
    if st.get("running"):
        import os
        alive = False
        try:
            os.kill(int(st.get("pid") or 0), 0)
            alive = True
        except Exception:
            pass
        started = st.get("started_ts") or 0
        if not alive or time.time() - started > 45 * 60:
            st.update(running=False, result=st.get("result") or "stopped before finishing")
            _w(HUNT_STATUS, st)
    return st


def start_hunt() -> dict:
    """Starts the LinkedIn search in its own background process (one at a time)."""
    import subprocess, sys
    st = hunt_status()
    if st.get("running"):
        return {"ok": True, "message": "Already searching LinkedIn — " + (st.get("step") or "starting") + "."}
    log = open(ROOT / "logs" / "job_hunt.log", "a")
    p = subprocess.Popen([sys.executable, "-m", "shared.job_hunt", "hunt"], cwd=str(ROOT), stdout=log, stderr=log,
                         start_new_session=True)
    _w(HUNT_STATUS, {"running": True, "pid": p.pid, "started": time.strftime("%Y-%m-%d %H:%M"), "started_ts": time.time(),
                     "step": "Opening LinkedIn"})
    return {"ok": True, "message": "Searching LinkedIn now — the card shows WORKING while it runs (a few minutes)."}


def _run_hunt_cli() -> None:
    import os
    st = _j(HUNT_STATUS, {})
    st.update(running=True, pid=os.getpid(), started_ts=st.get("started_ts") or time.time(),
              started=st.get("started") or time.strftime("%Y-%m-%d %H:%M"))
    _w(HUNT_STATUS, st)
    try:
        r = hunt()
        if r.get("ok"):
            res = f"found {r.get('added', 0)} new jobs in {r.get('searched')} searches"
            ap = (r.get("linkedin_applied_sync") or {})
            if ap.get("ok"):
                res += f"; {ap.get('on_linkedin', 0)} jobs on your LinkedIn Applied list ({ap.get('added', 0)} new)"
        else:
            res = "problem: " + str(r.get("message") or r)[:200]
    except Exception as e:
        res = f"problem: {type(e).__name__}: {str(e)[:200]}"
    st = _j(HUNT_STATUS, {})
    st.update(running=False, finished=time.strftime("%Y-%m-%d %H:%M"), result=res, step="")
    _w(HUNT_STATUS, st)
    print(time.strftime("%Y-%m-%d %H:%M"), res, flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "hunt":
        _run_hunt_cli()


# ---- __OWNER__'s notes on a resume / cover letter (Oct 22): remake it with his notes, or scrap it and start over ----
REVISIONS = DIR / "revisions.json"
FEEDBACK = DIR / "feedback.jsonl"


def revisions() -> dict:
    return _j(REVISIONS, {})


def feedback(limit: int = 30) -> list[dict]:
    out = []
    try:
        for line in FEEDBACK.read_text().splitlines()[-limit:]:
            out.append(json.loads(line))
    except Exception:
        pass
    return out


def start_revision(job_id: str, note: str, mode: str, what: str) -> dict:
    """Moves the current files to 'older versions' (nothing is deleted), saves __OWNER__'s note, returns the agent's task."""
    d = leads()
    job = d.get(str(job_id))
    if not job:
        return {"ok": False, "message": "That job isn't in the list."}
    mode = "scrap" if mode == "scrap" else "revise"
    what = what if what in ("both", "resume", "cover") else "both"
    old_texts = {}
    folder = Path(job.get("folder") or _folder(job))
    arch = folder / "older versions"
    stamp = time.strftime("%m-%d %H%M")
    for key, label in (("resume", "resume"), ("cover_letter", "cover")):
        if what not in ("both", label):
            continue
        for fld in (key, "resume_docx" if key == "resume" else "cover_letter_docx"):
            p = job.get(fld) if fld else None
            if not p:
                continue
            for ext in (".docx", ".pdf"):
                f = Path(p).with_suffix(ext)
                if f.exists():
                    if ext == ".docx" and mode == "revise":
                        try:
                            import docx
                            old_texts[label] = "\n".join(x.text for x in _all_paragraphs(docx.Document(str(f))) if x.text.strip())[:8000]   # Oct 25: reads table resumes too
                        except Exception:
                            pass
                    arch.mkdir(exist_ok=True)
                    shutil.move(str(f), arch / f"{f.stem} ({stamp}){ext}")
    with FEEDBACK.open("a") as fh:
        fh.write(json.dumps({"date": time.strftime("%Y-%m-%d %H:%M"), "company": job.get("company"), "title": job.get("title"),
                             "what": what, "mode": mode, "note": note}) + "\n")
    revs = revisions()
    revs[str(job_id)] = {"status": "working", "started": time.strftime("%Y-%m-%d %H:%M"), "mode": mode, "what": what, "note": note}
    _w(REVISIONS, revs)
    try:
        from shared import decisions as _d
        _d.record("career", "rejected" if mode == "scrap" else "approved",
                  f"{'Scrapped' if mode == 'scrap' else 'Notes on'} the {what} for {job.get('title')} at {job.get('company')}: {note}",
                  key=f"career|{job_id}|{stamp}")
    except Exception:
        pass
    parts = {"both": "the tailored resume (resume_tailor) AND the cover letter (cover_letter_write)",
             "resume": "the tailored resume only (resume_tailor)", "cover": "the cover letter only (cover_letter_write)"}[what]
    if mode == "scrap":
        req = (f"__OWNER__ SCRAPPED {parts} you made for job_id {job_id} ({job.get('title')} at {job.get('company')}) and wants a "
               f"completely fresh attempt with a different approach. His reason: \"{note}\". Read his resume (resume_read) and the "
               f"job (job_detail {job_id}), check his past notes (resume_feedback), then make it again from scratch.")
    else:
        prev = "\n\n".join(f"PREVIOUS {k.upper()}:\n{v}" for k, v in old_texts.items())
        req = (f"__OWNER__ read {parts} you made for job_id {job_id} ({job.get('title')} at {job.get('company')}) and wants it "
               f"REMADE following his notes exactly, keeping what he didn't mention. HIS NOTES: \"{note}\". Read his resume "
               f"(resume_read), the job (job_detail {job_id}) and his past notes (resume_feedback), then remake it. "
               f"(resume_tailor always starts from his original resume, so include every edit you still want.)\n\n{prev}")
    req += " Never invent experience, skills, certifications, dates or degrees. Finish with 2 lines: what you changed."
    return {"ok": True, "request": req}


def finish_revision(job_id: str, answer: str) -> None:
    revs = revisions()
    job = leads().get(str(job_id), {})
    r = revs.get(str(job_id), {})
    ok_r = bool(job.get("resume")) and Path(str(job.get("resume"))).exists()
    ok_c = bool(job.get("cover_letter")) and Path(str(job.get("cover_letter"))).exists()
    need = {"both": ok_r and ok_c, "resume": ok_r, "cover": ok_c}.get(r.get("what", "both"), ok_r)
    r.update(status="done" if need else "failed", finished=time.strftime("%Y-%m-%d %H:%M"), answer=(answer or "")[:600])
    revs[str(job_id)] = r
    _w(REVISIONS, revs)
    rows = custom_list()
    for c in rows:
        if c["id"] == str(job_id):
            c["resume_pdf"] = job.get("resume") if str(job.get("resume", "")).endswith(".pdf") else c.get("resume_pdf")
            c["cover_pdf"] = job.get("cover_letter") if str(job.get("cover_letter", "")).endswith(".pdf") else c.get("cover_pdf")
            c["note"] = (answer or c.get("note") or "")[:600]
    custom_save(rows)
    if str(job_id).startswith("custom-"):
        set_status(job_id, "custom_done")


# ---- Oct 24: finished PDFs live in __OWNER__'s own "Resume/CoverLetters" folder in Downloads — ONE copy only ----------
# (Finder shows "Resume/CoverLetters"; on disk the slash is stored as a colon.) When a job's PDF is made it is MOVED
# there (not copied), and the job points at it, so the card's download buttons open that same file. The editable Word
# drafts stay in your Jarvis folder → documents → resumes (needed to remake a resume). A file in his folder that Jarvis
# didn't put there (or that he changed) is never replaced: if an identical file is already there, Jarvis's copy just
# goes away; if a different one has the same name, Jarvis's file gets the job title in its name.
import hashlib as _hl


def export_folder() -> Path:
    home = Path.home() / "Downloads"
    if sys.platform == "win32":                       # ":" isn't allowed in Windows folder names
        p = home / "Resume and Cover Letters"
        p.mkdir(parents=True, exist_ok=True)
        return p
    for name in ("Resume:CoverLetters", "Resume/CoverLetters"):
        p = home / name
        if p.is_dir():
            return p
    p = home / "Resume:CoverLetters"                  # shows as "Resume/CoverLetters" in Finder
    p.mkdir(parents=True, exist_ok=True)
    return p


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.stat().st_size == b.stat().st_size and _hl.md5(a.read_bytes()).digest() == _hl.md5(b.read_bytes()).digest()
    except Exception:
        return False


def export_job(job_id: str) -> list[str]:
    """Moves this job's finished PDFs into Resume/CoverLetters (one copy only) and points the job at them."""
    d = leads()
    job = d.get(str(job_id))
    if not job:
        return []
    dest = export_folder()
    done = dict(job.get("exported") or {})
    moved = []
    for key in ("resume", "cover_letter"):
        src = Path(str(job.get(key) or ""))
        if src.suffix.lower() != ".pdf" or not src.exists() or src.parent == dest:
            continue
        rec = next((r for r in done.values() if r.get("key") == key), None)
        target = dest / src.name
        if rec and (dest / rec["as"]).exists():
            t = dest / rec["as"]
            st = t.stat()
            if abs(rec.get("mtime", 0) - st.st_mtime) < 2 and rec.get("size") == st.st_size:
                target = t                                   # Jarvis's own earlier version, untouched → replace it
        if target.exists() and not (rec and target.name == rec.get("as")):
            if _same_file(src, target):                      # identical file already there → no second copy
                src.unlink()
                done[target.name] = {"key": key, "as": target.name, "mtime": target.stat().st_mtime, "size": target.stat().st_size}
                d = leads(); d[str(job_id)][key] = str(target); d[str(job_id)]["exported"] = done; _save_leads(d)
                moved.append(target.name)
                continue
            title = re.sub(r"[^\w\- ]", "", job.get("title") or "")[:40].strip()
            target = dest / f"{src.stem.split('_')[0]} - {title}_{src.stem.split('_', 1)[-1]}{src.suffix}"
            i = 2
            while target.exists() and not _same_file(src, target):
                target = dest / f"{target.stem} {i}{src.suffix}"
                i += 1
        shutil.move(str(src), str(target))
        st = target.stat()
        done = {k: v for k, v in done.items() if v.get("key") != key}
        done[target.name] = {"key": key, "as": target.name, "mtime": st.st_mtime, "size": st.st_size}
        d = leads()
        d[str(job_id)][key] = str(target)
        d[str(job_id)]["exported"] = done
        _save_leads(d)
        moved.append(target.name)
    return moved


# ---- Oct 24: a curated, honest cover letter written in code when the Career Agent couldn't finish one -----------
def auto_cover_letter(job_id: str) -> dict:
    """Writes the cover letter straight from his real resume and the posting: 3 short paragraphs that connect 2-3
    specific resume facts to what the job asks for, plus honest interest for anything he hasn't done. Each draft
    goes through the same checks as cover_letter_write; refused claims are fed back and rewritten (up to 3 rounds)."""
    import os
    from dotenv import load_dotenv
    load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
    from openai import OpenAI
    job = leads().get(str(job_id))
    if not job:
        return {"ok": False, "message": "That job isn't in the list."}
    resume = "\n".join(_base_lines())
    feedback = ""
    for _ in range(3):
        prompt = (
            f"Write the BODY of {__import__('shared.kit', fromlist=['x']).owner_full()}'s cover letter (no greeting, no sign-off, no contact lines): 3 short "
            "paragraphs, 170-230 words, professional and warm, first person.\n"
            "HARD RULES: use ONLY facts written in his resume below. "
            + (f"His title is {__import__('shared.kit', fromlist=['x']).personal('career_agent', 'protected_title', '')}. " if __import__('shared.kit', fromlist=['x']).personal('career_agent', 'protected_title', '') else "")
            + "Pick the 2-3 resume facts that best match the posting and say concretely what he did. "
            "For things the posting wants that his resume doesn't show, do NOT claim them — at most say he's eager to "
            "grow in that area. No 'extensive', 'expert', 'proven track record', 'seasoned', no invented numbers or "
            "results. Name the company and the role.\n"
            + (f"YOUR LAST DRAFT WAS REFUSED for these reasons — fix them: {feedback}\n" if feedback else "")
            + f"\nJOB: {job.get('title')} at {job.get('company')}\n{(job.get('description') or '')[:6000]}\n\n"
            f"HIS RESUME:\n{resume}")
        try:
            r = OpenAI(timeout=90).chat.completions.create(
                model=os.environ.get("JARVIS_LETTER_MODEL", "gpt-4o"), temperature=0.4,
                messages=[{"role": "system", "content": "You write honest, specific cover letters. You never invent experience."},
                          {"role": "user", "content": prompt}])
            body = (r.choices[0].message.content or "").strip()
        except Exception as e:
            return {"ok": False, "message": f"Couldn't reach the writing service: {str(e)[:120]}"}
        out = write_cover_letter(str(job_id), body)
        if out.get("ok"):
            out["message"] = "Cover letter written from your real resume."
            return out
        feedback = out.get("message", "")[:900]
        _COVER_TRIES[str(job_id)] = []                    # these rounds are counted here, not by the agent's limit
    return {"ok": False, "message": "An honest cover letter couldn't be written for this job — the posting asks mostly for "
                                    "experience your resume doesn't show. " + feedback[:300]}


def note_pdf_pages(job_id: str, key: str, pdf) -> int:
    """Oct 25: counts the pages of a finished resume / cover letter PDF and records it on the job (resume_pages /
    cover_letter_pages) so Jarvis can warn __OWNER__ if tailoring pushed it past one page. 0 = couldn't count."""
    try:
        import fitz
        with fitz.open(str(pdf)) as doc:
            # Oct 25: Word can add an empty last page after a full-page resume — drop empty trailing pages
            blank = lambda pg: not pg.get_text().strip() and not pg.get_images() and not pg.get_drawings()
            drop = 0
            while doc.page_count - drop > 1 and blank(doc[doc.page_count - 1 - drop]):
                drop += 1
            if drop:
                doc.delete_pages(doc.page_count - drop, doc.page_count - 1)
                doc.saveIncr()
            n = doc.page_count
    except Exception:
        return 0
    d = leads()
    if str(job_id) in d:
        d[str(job_id)][f"{key}_pages"] = n
        _save_leads(d)
    return n


def make_job_pdfs(job_id: str) -> list[str]:
    """Oct 24: makes this job's missing / outdated PDFs right away (resume with Word in its own folder, one at a
    time; the cover letter PDF is normally already drawn without Word), instead of waiting for the next background
    pass — so the Preview / Download buttons appear as soon as the job is done."""
    import os
    from shared import doc_tools as dt
    made = []
    for key, wkey in (("resume", "resume_docx"), ("cover_letter", "cover_letter_docx")):
        j = leads().get(str(job_id)) or {}
        w = j.get(wkey) or (j.get(key) if str(j.get(key, "")).endswith(".docx") else None)
        if not w or not Path(w).exists():
            continue
        pdf = Path(w).with_suffix(".pdf")
        cur = Path(str(j.get(key) or ""))
        if cur.suffix.lower() == ".pdf" and cur.exists() and cur.stat().st_mtime >= Path(w).stat().st_mtime - 1:
            continue
        if not (pdf.exists() and pdf.stat().st_mtime >= Path(w).stat().st_mtime - 1):
            r = dt.convert(w, "pdf", False, "libreoffice")     # Oct 25: no Word, no macOS prompt (once LibreOffice is installed)
            shutil.move(r["path"], str(pdf))
            os.utime(pdf, None)
        d = leads()
        d[str(job_id)][key] = str(pdf)
        d[str(job_id)].setdefault(wkey, w)
        _save_leads(d)
        note_pdf_pages(job_id, key, pdf)
        made.append(pdf.name)
    return made


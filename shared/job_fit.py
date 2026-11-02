"""Check a job against __OWNER__'s resume BEFORE making a custom resume / cover letter (Oct 24, 2026).

__OWNER__ pastes a job (company, title, description) into the Career Agent; this compares it with his real resume and
says how well he matches: Strong / Good / Maybe / Weak, which key requirements he meets and which he's missing (the
"meets X of Y" count is done in code), and his years of experience worked out in code from the resume dates.
He then chooses: continue (the Career Agent makes the tailored resume + cover letter) or delete the check.

Honesty rules (same as the rest of the Career Agent): a requirement only counts as met when his resume clearly shows
it; "in progress" certifications are NOT held yet; nothing is assumed or inflated.
Checks are kept in data/jobs/checks.json until he decides.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "data" / "jobs" / "checks.json"
VERDICTS = ("strong", "good", "maybe", "weak")


def _load() -> list[dict]:
    try:
        return json.loads(CHECKS.read_text())
    except Exception:
        return []


def _save(rows: list[dict]) -> None:
    CHECKS.parent.mkdir(parents=True, exist_ok=True)
    CHECKS.write_text(json.dumps(rows[-40:], indent=1))


def pending() -> list[dict]:
    return [r for r in _load() if r.get("status") == "checked"]


def get(cid: str) -> dict | None:
    return next((r for r in _load() if r.get("id") == cid), None)


def _resume_lines() -> list[str]:
    from shared import job_hunt as jh
    r = jh.resume_text()
    if not r.get("ok"):
        return []
    seen, out = set(), []
    for ln in r["text"].splitlines():
        ln = " ".join(ln.split())
        if ln and ln not in seen:
            seen.add(ln)
            out.append(ln)
    return out


def _experience(lines: list[str]) -> str:
    """Full-time experience worked out from the resume's own dates (e.g. 'August 2022 – Present')."""
    months = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                               "september", "october", "november", "december"])}
    for ln in lines:
        m = re.search(r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{4})\s*[–-]\s*present", ln, re.I)
        if m:
            start = date(int(m.group(2)), months[m.group(1).lower()], 1)
            t = date.today()
            n = (t.year - start.year) * 12 + (t.month - start.month)
            return (f"{n // 12} years {n % 12} months of full-time work (since {m.group(1).title()} {m.group(2)}, from the line: "
                    f"\"{ln[:90]}\"), plus internships before that")
    return "unknown (no 'Month Year – Present' line found on the resume)"


CHECK_VERSION = 5          # Oct 24: v2 reads the whole resume and allows "partly met"; v3: Good/Strong need half the required items FULLY met; v4: each "partly" says what's lacking; v5: re-check after a new base resume


def _ask(prompt: str, system: str) -> dict:
    from dotenv import load_dotenv
    load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
    from openai import OpenAI
    import os
    r = OpenAI(timeout=120).chat.completions.create(
        model=os.environ.get("JARVIS_FIT_MODEL", "gpt-4o"), temperature=0,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
    return json.loads(r.choices[0].message.content or "{}")


def _quote(lines: list[str], nums) -> str:
    """Evidence is built in code from the resume's REAL lines (by number) — the model can't invent a quote."""
    out = []
    for n in nums or []:
        try:
            i = int(n)
        except Exception:
            continue
        if 1 <= i <= len(lines):
            ln = lines[i - 1] if len(lines[i - 1]) <= 140 else lines[i - 1][:137].rsplit(" ", 1)[0] + "…"
            if ln not in out:
                out.append(ln)
    return " · ".join(out[:2])


_SYSTEM = ("You are a careful, fair recruiter reading a candidate's whole resume. Give credit for what is written — "
           "including the skills/tools list, frameworks, competitions and exercises, and related duties — but never "
           "assume anything that isn't written.")


def check(company: str, title: str, description: str, link: str = "") -> dict:
    lines = _resume_lines()
    if not lines:
        return {"ok": False, "message": "Upload your resume first (Upload new resume)."}
    if len((description or "").strip()) < 80:
        return {"ok": False, "message": "Paste the full job description (at least a few lines) so I can compare it properly."}
    exp = _experience(lines)
    numbered = "\n".join(f"{i + 1}: {ln}" for i, ln in enumerate(lines))
    prompt = (
        "Compare this job with __OWNER__'s resume and say honestly how well he matches.\n"
        "Rules:\n"
        "- Read the WHOLE resume: the Technical Skills / Tools / Frameworks lists, every job bullet, internships, "
        "competitions and exercises (e.g. malware forensics), and projects. A tool named in the skills list (for "
        "example Wireshark, Autopsy, IDA Pro, Carbon Black) IS evidence he has used it.\n"
        "- Pick the 6 to 12 KEY requirements from the posting (required qualifications first, then the most important "
        "preferred ones). For each give status:\n"
        "  'yes' = the resume clearly shows it;\n"
        "  'partly' = the resume shows directly related experience or tools, but less than or different from what's "
        "asked (e.g. writing incident response plans and quarantining devices in an EDR, when the job asks for leading "
        "investigations; or a forensics tool and competition, when the job asks for professional forensic work);\n"
        "  'no' = nothing on the resume relates to it.\n"
        "- For 'yes' and 'partly', list the resume LINE NUMBERS that show it (evidence_lines) and say in a few words "
        "why (note). Only use line numbers from the resume below. For 'partly', also say in a few words exactly what "
        "is lacking compared with the job (gap), e.g. 'no hands-on investigation work listed'.\n"
        "- Certifications marked 'In Progress' are NOT held yet (at most 'partly'). Security clearances and degrees "
        "must be written on the resume to count. Years: use the figure below.\n"
        f"- His experience, worked out from the resume dates: {exp}. Internships are not full-time experience.\n"
        "- verdict: 'strong' = meets all or nearly all required items; 'good' = meets most required items (partly "
        "counts for something), gaps are minor or preferred-only; 'maybe' = some real required gaps he could "
        "address; 'weak' = misses several required items or a hard requirement (clearance, degree, many more years).\n"
        "- chance: one honest sentence on how likely an interview is and why.\n"
        "- summary: two plain sentences for __OWNER__ (calls him 'you').\n"
        "- advice: one sentence on what to emphasize if he applies, or what would close the gap. Never suggest "
        "claiming anything he doesn't have.\n"
        "Return ONLY JSON: {\"verdict\": \"strong|good|maybe|weak\", \"summary\": str, \"chance\": str, \"advice\": str, "
        "\"requirements\": [{\"item\": str, \"required\": true|false, \"status\": \"yes|partly|no\", "
        "\"evidence_lines\": [int], \"note\": str, \"gap\": str}]}\n\n"
        f"JOB: {title or '(title not given)'} at {company}\n{(link and 'Link: ' + link) or ''}\n\nDESCRIPTION:\n{description[:12000]}\n\n"
        "THE OWNER'S RESUME, numbered lines (his real, current resume — the only source of truth):\n" + numbered)
    try:
        data = _ask(prompt, _SYSTEM)
    except Exception:
        return {"ok": False, "message": "The check didn't come back in a readable form — please try again."}
    reqs = [x for x in data.get("requirements") or [] if isinstance(x, dict) and x.get("item")]
    for x in reqs:
        x["status"] = str(x.get("status", "no")).lower()
        if x["status"] not in ("yes", "partly", "no"):
            x["status"] = "no"
        x["evidence"] = _quote(lines, x.get("evidence_lines"))
        if x["status"] != "no" and not x["evidence"]:       # no real resume line behind it → can't count it
            x["status"] = "no"
    # Second look at every "no": a focused re-read for related experience the first pass skipped
    nos = [x for x in reqs if x["status"] == "no"]
    if nos:
        p2 = ("For each requirement below, re-read __OWNER__'s WHOLE resume (skills/tools lists, frameworks, job bullets, "
              "internships, competitions/exercises, projects) and say whether anything relates to it.\n"
              "status: 'yes' (clearly shows it), 'partly' (directly related but less than asked), 'no' (nothing related). "
              "Give the resume line numbers (evidence_lines), a few words why (note), and for 'partly' what is lacking (gap). "
              "Be fair but never assume.\n"
              "Return ONLY JSON: {\"items\": [{\"i\": int, \"status\": \"yes|partly|no\", \"evidence_lines\": [int], \"note\": str, \"gap\": str}]}\n\n"
              "REQUIREMENTS:\n" + "\n".join(f"{i}: {x['item']}" for i, x in enumerate(nos)) +
              "\n\nRESUME, numbered lines:\n" + numbered)
        try:
            for it in (_ask(p2, _SYSTEM).get("items") or []):
                try:
                    x = nos[int(it.get("i"))]
                except Exception:
                    continue
                st = str(it.get("status", "no")).lower()
                ev = _quote(lines, it.get("evidence_lines"))
                if st in ("yes", "partly") and ev:
                    x.update(status=st, evidence=ev, note=str(it.get("note", ""))[:160], gap=str(it.get("gap", ""))[:160])
        except Exception:
            pass
    req_only = [x for x in reqs if x.get("required")]
    verdict = str(data.get("verdict", "")).lower()
    if verdict not in VERDICTS:
        verdict = "maybe"
    # Counts are done here, not by the model. "Partly" counts as half for the safety check on the rating.
    score = sum(1 if x["status"] == "yes" else 0.5 if x["status"] == "partly" else 0 for x in req_only)
    if req_only and score / len(req_only) < 0.5 and verdict in ("strong", "good"):
        verdict = "maybe"
    full_req = sum(1 for x in req_only if x["status"] == "yes")
    if req_only and full_req / len(req_only) < 0.5 and verdict in ("strong", "good"):   # "partly" alone can't make a Good match
        verdict = "maybe"
    if verdict == "weak" and req_only and score / len(req_only) >= 0.6:
        verdict = "maybe"
    item = lambda x: {"item": str(x["item"])[:160], "evidence": x.get("evidence", ""),
                      "note": str(x.get("note", "")).strip().rstrip(".")[:160],
                      "gap": str(x.get("gap", "")).strip().rstrip(".")[:160] if x["status"] == "partly" else "",
                      "required": bool(x.get("required"))}
    row = {
        "id": "chk-" + uuid.uuid4().hex[:8], "status": "checked", "checked": time.strftime("%Y-%m-%d %H:%M"), "v": CHECK_VERSION,
        "company": company.strip(), "title": (title or "").strip(), "link": (link or "").strip(), "description": description[:15000],
        "verdict": verdict, "summary": str(data.get("summary", ""))[:500], "chance": str(data.get("chance", ""))[:300],
        "advice": str(data.get("advice", ""))[:300], "experience": exp,
        "met": [item(x) for x in reqs if x["status"] == "yes"],
        "partly": [item(x) for x in reqs if x["status"] == "partly"],
        "missing": [{"item": str(x["item"])[:160], "required": bool(x.get("required"))} for x in reqs if x["status"] == "no"],
        "count": {"met": sum(1 for x in reqs if x["status"] == "yes"), "partly": sum(1 for x in reqs if x["status"] == "partly"),
                  "total": len(reqs), "required_met": sum(1 for x in req_only if x["status"] == "yes"),
                  "required_partly": sum(1 for x in req_only if x["status"] == "partly"), "required_total": len(req_only)},
    }
    rows = _load()
    rows.append(row)
    _save(rows)
    return {"ok": True, "check": row}


def decide(cid: str, action: str) -> dict:
    rows = _load()
    row = next((r for r in rows if r.get("id") == cid), None)
    if not row:
        return {"ok": False, "message": "That check isn't there anymore."}
    if action == "delete":
        rows = [r for r in rows if r.get("id") != cid]
        _save(rows)
        return {"ok": True, "message": f"Deleted the check for {row.get('company')}."}
    row["status"] = "continued"
    row["decided"] = time.strftime("%Y-%m-%d %H:%M")
    _save(rows)
    return {"ok": True, "check": row}


# ---- Oct 24: the same detailed check for jobs the Career Agent found or prepared (shown on each job) ----

def _brief(row: dict) -> dict:
    return {k: row.get(k) for k in ("verdict", "summary", "chance", "advice", "met", "partly", "missing", "count", "checked", "experience", "v")}


def attach(job_id: str) -> dict:
    """Runs the detailed fit check on a job in the Career Agent's list and saves it on that job (rating, X of Y
    requirements, what he has / what's missing). The job's rating becomes this checked one."""
    from shared import job_hunt as jh
    d = jh.leads()
    job = d.get(str(job_id))
    if not job:
        return {"ok": False, "message": "That job isn't in the list."}
    desc = job.get("description") or ""
    if len(desc) < 80:
        return {"ok": False, "message": "This job has no description saved, so it can't be checked."}
    r = check(job.get("company") or "", job.get("title") or "", desc, job.get("link") or "")
    if not r.get("ok"):
        return r
    row = r["check"]
    rows = _load()                                   # not a pending "Check a job" card — it lives on the job itself
    for x in rows:
        if x.get("id") == row["id"]:
            x["status"] = "attached"
            x["job_id"] = str(job_id)
    _save(rows)
    d = jh.leads()
    d[str(job_id)].update(fitcheck=_brief(row), fit=row["verdict"], fit_why=row["summary"][:600],
                          fit_at=time.strftime("%Y-%m-%d %H:%M"))
    jh._save_leads(d)
    return {"ok": True, "fitcheck": _brief(row)}

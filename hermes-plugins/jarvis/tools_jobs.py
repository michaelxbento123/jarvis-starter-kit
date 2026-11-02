"""Jobs toolset — the Career Agent (Oct 22, 2026). See shared/job_hunt.py and shared/linkedin_web.py."""
from __future__ import annotations

import json

from shared import job_hunt as jh


def _p(name, desc, props=None, req=None):
    return {"name": name, "description": desc, "parameters": {"type": "object", "properties": props or {}, **({"required": req} if req else {})}}


SCHEMAS = {
    "jobs_linkedin_status": _p("jobs_linkedin_status", "Is Jarvis signed in to LinkedIn (__OWNER__ signs in himself with the button on the Career Agent card)."),
    "jobs_search_linkedin": _p("jobs_search_linkedin", "Search LinkedIn now for new jobs matching __OWNER__'s searches (the roles and places from setup). Read-only. Takes a few minutes. Normally runs by itself every morning."),
    "jobs_new": _p("jobs_new", "New LinkedIn jobs not yet reviewed (title, company, location, link; big-name companies first).",
                   {"limit": {"type": "integer"}}),
    "job_detail": _p("job_detail", "Read a job's full description from LinkedIn (by job id).", {"job_id": {"type": "string"}}, ["job_id"]),
    "job_skip": _p("job_skip", "Mark a job as not a fit (it won't be suggested again).", {"job_id": {"type": "string"}, "reason": {"type": "string"}}, ["job_id"]),
    "resume_set_base": _p("resume_set_base", "Make a file __OWNER__ uploaded (Word or PDF, found by name) his base resume. The original is never changed; a working copy goes in documents/resumes/base.",
                          {"file": {"type": "string"}}, ["file"]),
    "resume_read": _p("resume_read", "Read __OWNER__'s base resume text (use the exact wording when making edits)."),
    "resume_tailor": _p("resume_tailor", "Make THIS job's own copy of the resume and apply ALL your edits in one call (it starts from his original each time). Each edit: {find, replace} where find is exact text from the resume (the summary or a bullet), and/or move_to_top=true to put that bullet first in its job so the most relevant work leads. Reword with the posting's keywords and reorder, using only what's true — never add experience, skills, certifications, dates or degrees __OWNER__ doesn't have. The resume must stay one page: keep rewrites about the same length.",
                        {"job_id": {"type": "string"}, "edits": {"type": "array", "items": {"type": "object", "properties": {"find": {"type": "string"}, "replace": {"type": "string"}, "move_to_top": {"type": "boolean"}}}}}, ["job_id", "edits"]),
    "cover_letter_write": _p("cover_letter_write", "Save a cover letter for a job (Word + PDF) in that job's folder, in __OWNER__'s business-letter layout (his name and contact line at the top, the date, the recipient block, 'Dear …,', the letter, 'Respectfully yours,' and his name — the layout adds all of those). body = ONLY the letter's paragraphs, separated by blank lines (no greeting, no sign-off). recipient_name / recipient_title / company_address: fill ONLY if the job posting gives them; otherwise leave them out (it then says 'Dear Hiring Manager,'). Marks the job ready for __OWNER__ to submit.",
                             {"job_id": {"type": "string"}, "body": {"type": "string"}, "recipient_name": {"type": "string"},
                              "recipient_title": {"type": "string"}, "company_address": {"type": "string"}}, ["job_id", "body"]),
    "job_fit_save": _p("job_fit_save", "Save your verdict on a job after reading its description against __OWNER__'s resume: fit = strong | good | maybe | weak, why = 1-3 short sentences (which requirements he meets, which he doesn't — e.g. 'needs CISSP + 5 yrs; he has Security+ in progress, 3 yrs'). Weak fits are dropped automatically.",
                       {"job_id": {"type": "string"}, "fit": {"type": "string", "enum": ["strong", "good", "maybe", "weak"]}, "why": {"type": "string"}}, ["job_id", "fit", "why"]),
    "jobs_reviewed": _p("jobs_reviewed", "Jobs you already reviewed (strong / good / maybe fits) with your reasons, best first."),
    "jobs_sync_linkedin_applied": _p("jobs_sync_linkedin_applied", "Read __OWNER__'s own 'Applied' list on LinkedIn and add any jobs he applied to there (with the date) to the application list. Runs every morning too."),
    "jobs_ready": _p("jobs_ready", "Jobs prepared and waiting for __OWNER__ to submit (with resume and cover letter files)."),
    "job_mark_applied": _p("job_mark_applied", "Log that __OWNER__ applied to a job (only when he says so or taps 'I applied').", {"job_id": {"type": "string"}}, ["job_id"]),
    "job_application_add": _p("job_application_add", "Log a job __OWNER__ applied to on his own.", {"company": {"type": "string"}, "title": {"type": "string"}, "link": {"type": "string"}, "applied": {"type": "string", "description": "YYYY-MM-DD"}}, ["company", "title"]),
    "job_applications": _p("job_applications", "Every job __OWNER__ has applied to: company, job title, date, status (applied / heard back / interview / rejected / offer) and updates from emails."),
    "job_application_update": _p("job_application_update", "Change an application's status (e.g. interview) with a note.", {"company": {"type": "string"}, "status": {"type": "string"}, "note": {"type": "string"}}, ["company", "status"]),
    "resume_feedback": _p("resume_feedback", "__OWNER__'s past notes on the resumes and cover letters you made (what he liked, what to change, what he scrapped and why). Read before tailoring and follow them."),
    "jobs_prefs": _p("jobs_prefs", "See or change what to search for. action: show | add_search | remove_search | avoid (company/word) | unavoid | add_company (big-name list) | days (1 or 7). Only when __OWNER__ asks.",
                     {"action": {"type": "string"}, "value": {"type": "string"}}, ["action"]),
}


def _out(x) -> str:
    return json.dumps(x, indent=1, default=str)[:15000]


def _apps(a):
    return _out(jh.applications())


def _fit_save(a: dict) -> dict:
    """Oct 24: save the agent's quick verdict, then run the detailed check (each requirement vs his resume, counted in
    code) and use THAT as the job's rating — so every rating __OWNER__ sees has 'meets X of Y' behind it."""
    r = jh.save_fit(a["job_id"], a["fit"], a.get("why", ""))
    try:
        from shared import job_fit
        x = job_fit.attach(a["job_id"])
        if x.get("ok"):
            fc = x["fitcheck"]
            d = jh.leads()
            j = d.get(str(a["job_id"]), {})
            mine = any("__OWNER__ tapped" in str(n) for n in j.get("notes") or [])    # never undo his own "Not interested"
            if fc["verdict"] == "weak" and j.get("status") in ("new", "reviewed"):
                j["status"] = "skipped"
            elif fc["verdict"] != "weak" and j.get("status") == "skipped" and not mine:
                j["status"] = "reviewed"
            jh._save_leads(d)
            r["checked"] = {"verdict": fc["verdict"], "meets": f"{fc['count']['met']} of {fc['count']['total']} key requirements"}
            r["note"] = "The detailed check (requirement by requirement) set the final rating shown to __OWNER__."
    except Exception as e:
        r["check_error"] = str(e)[:150]
    return r


HANDLERS = {
    "jobs_linkedin_status": lambda a, **k: _out(jh.linkedin_status()),
    "jobs_search_linkedin": lambda a, **k: _out(jh.hunt()),
    "jobs_new": lambda a, **k: _out([{x: j.get(x) for x in ("id", "title", "company", "location", "where", "group", "big_company", "posted", "link")}
                                     for j in jh.new_leads(int(a.get("limit") or 30))]),
    "job_detail": lambda a, **k: _out(jh.job_detail(a["job_id"])),
    "job_skip": lambda a, **k: _out(jh.set_status(a["job_id"], "skipped", a.get("reason", ""))),
    "resume_set_base": lambda a, **k: _out(jh.set_base_resume(a["file"])),
    "resume_read": lambda a, **k: _out(jh.resume_text()),
    "resume_tailor": lambda a, **k: _out(jh.tailor_resume(a["job_id"], a.get("edits") or [])),
    "cover_letter_write": lambda a, **k: _out(jh.write_cover_letter(a["job_id"], a["body"], a.get("recipient_name") or "",
                                                                     a.get("recipient_title") or "", a.get("company_address") or "")),
    "jobs_ready": lambda a, **k: _out(jh.summary()["ready"]),
    "job_fit_save": lambda a, **k: _out(_fit_save(a)),
    "jobs_reviewed": lambda a, **k: _out([{x: j.get(x) for x in ("id", "title", "company", "location", "fit", "fit_why", "link", "big_company")} for j in jh.reviewed()]),
    "jobs_sync_linkedin_applied": lambda a, **k: _out(jh.sync_linkedin_applied()),
    "job_mark_applied": lambda a, **k: _out(jh.mark_applied(a["job_id"])),
    "job_application_add": lambda a, **k: _out(jh.add_application(a["company"], a["title"], a.get("link", ""), a.get("applied", ""))),
    "job_applications": lambda a, **k: _apps(a),
    "job_application_update": lambda a, **k: _out(jh.update_application(a["company"], a["status"], a.get("note", ""))),
    "resume_feedback": lambda a, **k: _out(jh.feedback(30)),
    "jobs_prefs": lambda a, **k: _out(jh.prefs() if (a.get("action") or "show") == "show" else jh.update_prefs(a["action"], a.get("value", ""))),
}

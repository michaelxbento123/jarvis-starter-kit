"""History toolset — the Documenter specialist's view of everything the team
has done. Thin wrappers over shared/history.py (read-only, except notes and
regenerating a day's journal file)."""
from __future__ import annotations

import json
import time

from shared import history


def _since(days) -> float:
    return time.time() - float(days or 7) * 86400


SCHEMAS = {
    "system_health": {
        "name": "system_health",
        "description": ("Jarvis's system health check: problems and things to know (Mac asleep, scheduled jobs that ran late or "
                        "failed, sign-ins that stopped working, the Lead Tracker left open in Excel, websites blocking checks, videos "
                        "that didn't post), each with how to fix it."),
        "parameters": {"type": "object", "properties": {}}},
    "owner_decisions": {
        "name": "owner_decisions",
        "description": ("__OWNER__'s past decisions — everything he approved, rejected or skipped (the Lead Tracker changes, videos, "
                        "calendar suggestions, email replies) with his reasons. CHECK THIS before suggesting any change: never "
                        "suggest something he already rejected. Optional search words and area (leads, video, calendar, email)."),
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "area": {"type": "string"}}}},
    "history_runs": {
        "name": "history_runs",
        "description": "Past tasks done by Jarvis's specialists: when, who, what was asked, the result, and any actions taken. Newest last.",
        "parameters": {"type": "object", "properties": {
            "specialist": {"type": "string", "enum": list(history.TITLES), "description": "Only this specialist."},
            "days": {"type": "number", "description": "How far back. Default 7."},
            "date": {"type": "string", "description": "A single day, YYYY-MM-DD (overrides days)."},
            "contains": {"type": "string", "description": "Only runs mentioning this text."},
            "limit": {"type": "integer", "description": "Default 25."},
        }},
    },
    "history_approvals": {
        "name": "history_approvals",
        "description": "Emails and other actions that were queued for __OWNER__'s approval, with status (pending/approved/rejected).",
        "parameters": {"type": "object", "properties": {"days": {"type": "number", "description": "Default 7."}}},
    },
    "history_social_posts": {
        "name": "history_social_posts",
        "description": "Social posts queued, posted or failed.",
        "parameters": {"type": "object", "properties": {"days": {"type": "number", "description": "Default 7."}}},
    },
    "history_stats": {
        "name": "history_stats",
        "description": "Counts per specialist over a period: tasks done, actions taken, failures, average time.",
        "parameters": {"type": "object", "properties": {"days": {"type": "number", "description": "Default 7."}}},
    },
    "history_ad_changes": {
        "name": "history_ad_changes",
        "description": "Changes the Ads Strategist made in the Google Ads accounts (policy text fixes), with before/after wording and whether they applied.",
        "parameters": {"type": "object", "properties": {"days": {"type": "number", "description": "Default 7."}}},
    },
    "history_email_actions": {
        "name": "history_email_actions",
        "description": "Emails the Coordinator labeled or archived while tidying (sender, subject, label, when).",
        "parameters": {"type": "object", "properties": {"days": {"type": "number", "description": "Default 7."}}},
    },
    "research_save": {
        "name": "research_save",
        "description": "Save a finished research report (full findings + sources) into the team journal's research folder so the Documenter files it in that day's record.",
        "parameters": {"type": "object", "properties": {
            "title": {"type": "string"}, "report": {"type": "string", "description": "The full written findings (markdown ok)."},
            "sources": {"type": "array", "items": {"type": "string"}, "description": "Outlet, headline/page and URL for each source."},
        }, "required": ["title", "report"]},
    },
    "research_list": {
        "name": "research_list",
        "description": "List saved research reports (newest first), optionally read one.",
        "parameters": {"type": "object", "properties": {
            "days": {"type": "number", "description": "Default 30."},
            "read": {"type": "string", "description": "File name to read in full."},
        }},
    },
    "open_items": {
        "name": "open_items",
        "description": "Everything outstanding: follow-ups (with ids), approvals waiting, videos to review, owners looked up but not contacted.",
        "parameters": {"type": "object", "properties": {}},
    },
    "open_item_add": {
        "name": "open_item_add",
        "description": "Add a follow-up to the open-items list (e.g. 'Reply to Costa about the contract', due 'Friday').",
        "parameters": {"type": "object", "properties": {"text": {"type": "string"}, "due": {"type": "string"},
                                                        "source": {"type": "string", "description": "Who added it (__OWNER__ or a specialist)."}},
                       "required": ["text"]},
    },
    "open_item_done": {
        "name": "open_item_done",
        "description": "Mark a follow-up done by its id (also use for 'contacted <owner>' by adding then completing an item naming them).",
        "parameters": {"type": "object", "properties": {"id": {"type": "string"}, "note": {"type": "string"}}, "required": ["id"]},
    },
    "journal_weekly_save": {
        "name": "journal_weekly_save",
        "description": "Save the written weekly summary to journal/weekly/.",
        "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
    },
    "journal_daily": {
        "name": "journal_daily",
        "description": "Write (or rewrite) the human-readable journal file for a day and return it. Default today.",
        "parameters": {"type": "object", "properties": {"date": {"type": "string", "description": "YYYY-MM-DD"}}},
    },
    "journal_note": {
        "name": "journal_note",
        "description": "Add a short note to today's journal (a decision __OWNER__ made, a follow-up, context worth keeping).",
        "parameters": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
    },
}


def _trim(r: dict) -> dict:
    return {"when": r.get("ts"), "specialist": history.TITLES.get(r.get("key"), r.get("key")),
            "request": (r.get("request") or "")[:300], "result": (r.get("answer") or r.get("error") or "")[:600],
            "actions": r.get("actions_taken") or [], "tools": r.get("tools_used") or [], "seconds": r.get("seconds")}


def history_runs(args: dict, **kwargs) -> str:
    if args.get("date"):
        s, e = history.day_bounds(args["date"])
    else:
        s, e = _since(args.get("days")), None
    rs = history.read_runs(s, e, args.get("specialist"), args.get("contains"))
    lim = int(args.get("limit") or 25)
    return json.dumps({"count": len(rs), "runs": [_trim(r) for r in rs[-lim:]]})


def history_approvals(args: dict, **kwargs) -> str:
    try:
        return json.dumps({"approvals": history.approvals(_since(args.get("days")))})
    except Exception as e:
        return json.dumps({"error": str(e)})


def history_social_posts(args: dict, **kwargs) -> str:
    try:
        return json.dumps({"posts": history.social_posts(_since(args.get("days")))})
    except Exception as e:
        return json.dumps({"error": str(e)})


def history_stats(args: dict, **kwargs) -> str:
    stats = {}
    for r in history.read_runs(_since(args.get("days"))):
        s = stats.setdefault(history.TITLES.get(r["key"], r["key"]), {"tasks": 0, "actions": 0, "failures": 0, "_secs": []})
        s["tasks"] += 1
        s["actions"] += len(r.get("actions_taken") or [])
        s["failures"] += 1 if r.get("error") else 0
        if r.get("seconds"):
            s["_secs"].append(r["seconds"])
    for s in stats.values():
        secs = s.pop("_secs")
        s["avg_seconds"] = round(sum(secs) / len(secs), 1) if secs else None
    return json.dumps({"days": args.get("days") or 7, "by_specialist": stats})


def history_ad_changes(args: dict, **kwargs) -> str:
    try:
        from shared.clients.google_ads_policy import read_changes
        return json.dumps({"changes": read_changes(_since(args.get("days")))})
    except Exception as e:
        return json.dumps({"error": str(e)})


def history_email_actions(args: dict, **kwargs) -> str:
    from shared.email_triage import read_actions
    acts = read_actions(_since(args.get("days")))
    return json.dumps({"count": len(acts), "actions": acts[-60:]})


def research_save(args: dict, **kwargs) -> str:
    p = history.save_research(args["title"], args["report"], args.get("sources"))
    return json.dumps({"saved": f"journal/research/{p.name}"})


def research_list(args: dict, **kwargs) -> str:
    d = history.RESEARCH
    if args.get("read"):
        p = d / args["read"]
        return json.dumps({"file": p.name, "text": p.read_text()[:12000]}) if p.exists() else json.dumps({"error": "not found"})
    cutoff = time.time() - float(args.get("days") or 30) * 86400
    files = sorted((p for p in d.glob("*.md") if p.stat().st_mtime >= cutoff), reverse=True) if d.exists() else []
    return json.dumps({"reports": [{"file": p.name, "title": p.read_text().splitlines()[0].lstrip("# ")} for p in files[:40]]})


def open_items(args: dict, **kwargs) -> str:
    return json.dumps({"open_items": history.open_items()})


def open_item_add(args: dict, **kwargs) -> str:
    return json.dumps({"added": history.open_add(args["text"], args.get("due"), args.get("source") or "__OWNER__")})


def open_item_done(args: dict, **kwargs) -> str:
    it = history.open_done(str(args["id"]), args.get("note", ""))
    return json.dumps({"done": it} if it else {"error": "No open follow-up with that id."})


def journal_weekly_save(args: dict, **kwargs) -> str:
    p = history.save_weekly(args["text"])
    return json.dumps({"saved": f"journal/weekly/{p.name}"})


def journal_daily(args: dict, **kwargs) -> str:
    p = history.write_daily_journal(args.get("date"))
    return json.dumps({"file": str(p), "journal": p.read_text()[:8000]})


def journal_note(args: dict, **kwargs) -> str:
    p = history.add_note(args["text"])
    return json.dumps({"saved_to": str(p)})


def _decisions(args: dict, **kwargs) -> str:
    import json as _j
    from shared import decisions
    return _j.dumps({"decisions": decisions.search(args.get("query") or "", args.get("area") or None)}, default=str)


def _health(args: dict, **kwargs) -> str:
    import json as _j
    from shared import health
    return _j.dumps(health.check(), default=str)


HANDLERS = {
    "system_health": _health,
    "owner_decisions": _decisions,
    "history_runs": history_runs, "history_approvals": history_approvals,
    "history_social_posts": history_social_posts, "history_stats": history_stats,
    "history_ad_changes": history_ad_changes,
    "history_email_actions": history_email_actions,
    "research_save": research_save, "research_list": research_list,
    "open_items": open_items, "open_item_add": open_item_add, "open_item_done": open_item_done,
    "journal_weekly_save": journal_weekly_save,
    "journal_daily": journal_daily, "journal_note": journal_note,
}

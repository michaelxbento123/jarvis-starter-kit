"""Records toolset (Oct 24, 2026): exact, verified answers about what any agent has done. See shared/agent_records.py.

Jarvis must use this (or the VERIFIED RECORDS block attached to __OWNER__'s message) for every question about agent
activity: how many, when, what, results. Every count is done in code from the agents' own logs, in __OWNER__'s local time.
"""
from __future__ import annotations

from datetime import date

from shared import agent_records as ar

_NAMES = {**{v.lower(): k for k, v in ar.TITLES.items()}, "stockbroker": "swing_trader", "coordinator": "executive_assistant",
          "social": "social_media_manager", "ads": "ads_strategist", "real estate": "real_estate_analyst",
          "career": "career_agent", "fantasy": "fantasy_football", "documenter": "documentor", "all": "all"}

SCHEMAS = {
    "agent_records": {
        "name": "agent_records",
        "description": ("EXACT records of what an agent did (or all agents): videos posted and whether they're live, emails "
                        "handled, calendar changes, practice trades and orders, leads added, jobs found and applications, "
                        "fantasy advice, every job each agent ran with its result, and approvals. Counts are computed by code "
                        "in __OWNER__'s local time. ALWAYS use this before answering any question about what an agent did, "
                        "how many, when, or what happened — never count, add up or remember it yourself."),
        "parameters": {"type": "object", "properties": {
            "agent": {"type": "string", "description": "Agent name (Coordinator, Social Media Manager, Ads Strategist, Real Estate Analyst, Career Agent, Stockbroker, Fantasy Football, Documenter) or 'all'. Default: worked out from 'question', else all."},
            "period": {"type": "string", "description": "Plain words: 'today', 'yesterday', 'Friday', 'Oct 22', 'this week', 'last week', 'last 3 days', 'this month', 'in September'. Default: last 7 days."},
            "start": {"type": "string", "description": "Optional exact first day YYYY-MM-DD (overrides period)."},
            "end": {"type": "string", "description": "Optional exact last day YYYY-MM-DD."},
            "question": {"type": "string", "description": "__OWNER__'s question, word for word (helps pick the agent and period)."}}}},
}


def agent_records(args: dict, **kwargs) -> str:
    q = args.get("question") or ""
    name = (args.get("agent") or "").strip().lower()
    if name in ("", "all"):
        agents = ar.agents_from(q) if q and name != "all" else list(ar.ALIASES)
    else:
        key = _NAMES.get(name) or next((k for k, t in ar.TITLES.items() if name in t.lower() or name in k), None)
        agents = [key] if key else ar.agents_from(name)
    if args.get("start"):
        a = date.fromisoformat(args["start"][:10])
        b = date.fromisoformat((args.get("end") or args["start"])[:10])
        words = None
    else:
        a, b, words = ar.period_from(args.get("period") or q)
    return ar.records(agents, a, b, words, detail=len(agents) <= 3)


HANDLERS = {"agent_records": agent_records}

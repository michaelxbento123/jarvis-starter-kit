"""Tickets toolset — the Coordinator's local game finder. See shared/tampa_tickets.py."""
from __future__ import annotations

import json

from shared import tampa_tickets as tt

SCHEMAS = {
    "tampa_games": {
        "name": "tampa_games",
        "description": ("Sports games in your city with tickets under __OWNER__'s price limit (set in setup; "
                        "games from SeatGeek/Ticketmaster, prices seen on ticket sites in web search results, labeled with the site), next 30 days, Friday nights + Saturdays + Sundays only, "
                        "the owner's teams flagged at the top even when over the limit. Uses today's "
                        "check unless refresh=true. Never guess a price."),
        "parameters": {"type": "object", "properties": {
            "refresh": {"type": "boolean", "description": "Check SeatGeek again right now. Default false."},
            "limit": {"type": "integer", "description": "How many games to list. Default 25."}}}},
    "tampa_games_prefs": {
        "name": "tampa_games_prefs",
        "description": ("See or change which games __OWNER__ wants to see. action: show | hide (a team or event word, "
                        "e.g. 'Rowdies') | unhide | favorite (always flag, even over the limit) | unfavorite | set_max "
                        "(dollars per ticket) | set_days (fri_night_weekend, weekend or any) | set_window (days ahead) | "
                        "note. Only change these when __OWNER__ asks."),
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string"}, "value": {"type": "string"}}, "required": ["action"]}},
}


def tampa_games(args: dict, **kwargs) -> str:
    d = tt.refresh() if args.get("refresh") or not tt.load() else tt.load()
    return tt.summary_text(d, int(args.get("limit") or 25))


def tampa_games_prefs(args: dict, **kwargs) -> str:
    a = (args.get("action") or "show").lower()
    if a == "show":
        return json.dumps(tt.prefs(), indent=1)
    r = tt.update_prefs(a, args.get("value"))
    if r.get("ok"):
        tt.refresh()
    return json.dumps(r, indent=1)


HANDLERS = {"tampa_games": tampa_games, "tampa_games_prefs": tampa_games_prefs}

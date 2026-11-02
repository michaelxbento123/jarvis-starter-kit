"""Social Media Manager's studio tools (trends -> original video -> __OWNER__'s
review). See shared/video_studio.py. Reviewing (approve/reject + feedback) is
__OWNER__'s decision: social_review is enabled for Jarvis, and deliberately NOT
given to the Social Media Manager, so it can never approve its own videos.
"""
from __future__ import annotations

import json
import time

from shared import video_studio as vs


def _wrap(fn):
    def h(args: dict, **kwargs) -> str:
        try:
            return json.dumps(fn(args), default=str)
        except vs.VideoRulesError as e:
            return json.dumps({"rejected_by_rules": str(e)})
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"[:500]})
    return h


SCHEMAS = {
    "team_calendar_add": {"name": "team_calendar_add",
        "description": ("Add a task to the TEAM CALENDAR on __OWNER__'s dashboard when he asks an agent to do something at a time "
                        "or on a schedule ('have the market analyst review NVDA every Friday at 3pm', 'remind me Thursday at 9 "
                        "to call the plumber'). At that time the agent does it and the result shows on the calendar. "
                        "agent: executive_assistant, ads_strategist, social_media_manager, real_estate_analyst, market_analyst (long-term investor), swing_trader, "
                        "documentor, fantasy_football, jarvis (whole team) or me (a reminder for __OWNER__). "
                        "when: 'YYYY-MM-DD HH:MM' in __OWNER__'s local time — work it out from today's date. repeat: none, daily, "
                        "weekdays, weekly, monthly."),
        "parameters": {"type": "object", "properties": {"task": {"type": "string"}, "agent": {"type": "string"},
                       "when": {"type": "string"}, "repeat": {"type": "string", "enum": ["none", "daily", "weekdays", "weekly", "monthly"]}},
                       "required": ["task", "agent", "when"]}},
    "team_calendar_list": {"name": "team_calendar_list",
        "description": "What's on the team calendar for the next N days (default 7): each agent's built-in jobs and the tasks __OWNER__ added (with ids). Also gives the current date and time.",
        "parameters": {"type": "object", "properties": {"days": {"type": "integer"}}}},
    "team_calendar_skip": {"name": "team_calendar_skip",
                           "description": ("Skip one of Jarvis's BUILT-IN jobs for one day (or undo a skip) when __OWNER__ asks — e.g. 'skip the property "
                                           "hunt Saturday', 'no 9am post tomorrow', 'skip the market study today'. job = words from the job's title "
                                           "as shown on the team calendar; day = YYYY-MM-DD. If several jobs match, it lists them — ask which. A skipped "
                                           "posting time moves its booked video to the next open time."),
                           "parameters": {"type": "object", "properties": {"job": {"type": "string"}, "day": {"type": "string"},
                                                                            "undo": {"type": "boolean"},
                                                                            "all_matches": {"type": "boolean", "description": "Skip every job that matches (e.g. ALL trading sessions that day)."}},
                                          "required": ["job", "day"]}},
    "team_calendar_remove": {"name": "team_calendar_remove", "description": "Remove a task __OWNER__ added from the team calendar (by id from team_calendar_list). Only when he asks.",
        "parameters": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    "voicemails": {"name": "voicemails",
        "description": ("Messages from __OWNER__'s missed calls that Jarvis answered: who called, their business, callback "
                        "number and message, newest first. mark_heard=true after you've read them to him."),
        "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}, "mark_heard": {"type": "boolean"}}}},
    "library_list": {"name": "library_list", "description": "The Documenter's library: documents __OWNER__ keeps (e.g. the JARVIS Build Overview), with when each was last updated and the formats available (pdf, docx, md, html).",
                     "parameters": {"type": "object", "properties": {}}},
    "library_show": {"name": "library_show", "description": "Open a library document (e.g. 'build overview') in a window on __OWNER__'s dashboard — laptop and phone — with PDF/Word download buttons.",
                     "parameters": {"type": "object", "properties": {"document": {"type": "string", "description": "Title or part of it, e.g. 'build overview'."}}, "required": ["document"]}},
    "library_email_draft": {"name": "library_email_draft",
                            "description": ("When __OWNER__ asks to email a library document: create a Gmail DRAFT (never sent) in his primary Gmail with the "
                                            "document attached. to = recipient email if he gave one (else leave blank — he adds it); note = a short message "
                                            "he wants in the body (his words); format = pdf (default), docx or md. Tell him it's waiting in Gmail Drafts."),
                            "parameters": {"type": "object", "properties": {"document": {"type": "string"}, "to": {"type": "string"}, "note": {"type": "string"},
                                                                             "format": {"type": "string", "enum": ["pdf", "docx", "md"]}, "account": {"type": "string"}},
                                           "required": ["document"]}},
    "leads_show": {"name": "leads_show",
        "description": ("Open __OWNER__'s the Lead Tracker list for him to look at. where='screen' (default) pops open the Leads "
                        "window on the dashboard (also on his phone); where='excel' opens the real file in Excel on the Mac. "
                        "Use whenever he says 'show me the leads', 'open the leads' or 'open the Excel'."),
        "parameters": {"type": "object", "properties": {"where": {"type": "string", "enum": ["screen", "excel"]}}}},
    "social_trends": {"name": "social_trends",
        "description": "Most popular YouTube videos right now in the US (optionally one category: 24 Entertainment, 28 Science & Tech, 25 News, 17 Sports, 26 Howto, 22 People & Blogs, 27 Education), with views, likes, comments and tags.",
        "parameters": {"type": "object", "properties": {"category_id": {"type": "string"}, "limit": {"type": "integer"}}}},
    "social_top_shorts": {"name": "social_top_shorts",
        "description": "Highest-viewed YouTube Shorts on a topic from the last N days — to learn which angles, titles and hooks are working.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "days": {"type": "integer"}}, "required": ["query"]}},
    "social_style_guide": {"name": "social_style_guide",
        "description": "__OWNER__'s style guide for the videos, including every piece of feedback he's given on past drafts. Read it before writing any video.",
        "parameters": {"type": "object", "properties": {}}},
    "social_make_video": {"name": "social_make_video",
        "description": ("Produce an ORIGINAL vertical short video draft for __OWNER__'s review: voiceover, timed captions, "
                        "gameplay/stock footage. MUST run over 61 seconds (TikTok pays only for videos over 1 minute) and "
                        "under 3 minutes: write 9-14 scenes, about 180-220 words total. ENGAGEMENT RULES (checked before rendering): "
                        "scene 1 is ONE hook line of 18 words max (surprising claim/reversal/question, never 'Did you know'); "
                        "each scene 32 words max; mark 1-2 key words per scene with *asterisks* (shown yellow); tease a "
                        "payoff by scene 2-3 (open loop); the LAST scene asks one specific easy comment question and the "
                        "last two scenes include a follow prompt; caption includes a question; 3-5 hashtags; hook_text "
                        "and pin_comment required. Each scene: the narration line and a 2-4 word stock footage search. Too-short scripts are rejected before rendering "
                        "with how many words to add. Takes a few minutes."),
        "parameters": {"type": "object", "properties": {
            "title": {"type": "string"},
            "scenes": {"type": "array", "items": {"type": "object", "properties": {
                "narration": {"type": "string"}, "visual": {"type": "string"}}, "required": ["narration", "visual"]}},
            "caption": {"type": "string", "description": "Post caption: hook + a short question that invites comments."},
            "hook_text": {"type": "string", "description": "2-7 word title card — the FIRST thing people see on the TikTok profile grid, so it must be the specific surprising "
                          "fact itself and different from every other video (e.g. 'Elephants Hold Funerals', 'Cleopatra Beat The Pyramids "
                          "By 2,500 Years'). Never start it with 'Did You Know', 'Ever Wondered' or 'What Would Happen If'. Title Case."},
            "pin_comment": {"type": "string", "description": "A short comment for __OWNER__ to pin after it posts: a question for viewers, or 'Part 2 at 1,000 likes?'."},
            "hashtags": {"type": "array", "items": {"type": "string"}},
            "topic_source": {"type": "string", "description": "What trend inspired it (titles/links/news)."},
            "revises": {"type": "string", "description": "When fixing an existing draft per __OWNER__'s note: that draft's id. The old draft is deleted automatically once the fixed one is made, and the new one pops up for his review."},
            "category": {"type": "string", "description": "The topic-bank category from social_next_topic (required for new videos)."},
            "idea": {"type": "string", "description": "The specific question or fact this video explains, in one line."},
            "same_category_ok": {"type": "boolean", "description": "true ONLY if __OWNER__ explicitly asked for several videos on the same topic/category."},
        }, "required": ["title", "scenes", "caption", "hashtags"]}},
    "social_growth_report": {"name": "social_growth_report",
        "description": ("CONTENT GROWTH: what's working on the social page — views by topic category, title style and posting "
                        "time (TikTok and YouTube separately), the best and worst videos, the category weights the topic "
                        "picker now uses, and what similar explainer Shorts are getting big views this week. Refreshed "
                        "Mondays 7:45am; refresh=true rebuilds it now (competitor check uses YouTube search)."),
        "parameters": {"type": "object", "properties": {"refresh": {"type": "boolean"}}}},
    "social_goal_status": {"name": "social_goal_status",
        "description": ("Progress toward __OWNER__'s goal: 10,000 followers and 100,000 views per month (rolling 30 days), per "
                        "platform — current followers, views in the last 30 and 7 days, the current monthly pace, views per day "
                        "needed, and follower growth per day."),
        "parameters": {"type": "object", "properties": {}}},
    "social_next_topic": {"name": "social_next_topic",
        "description": ("ALWAYS call ONCE first when making new videos, with count = how many videos were asked for. "
                        "Returns one plan per video, each in a DIFFERENT category of __OWNER__'s topic bank (rotating), "
                        "with unused starter ideas and every title already used, so each video is a brand-new idea."),
        "parameters": {"type": "object", "properties": {
            "count": {"type": "integer", "description": "How many videos to plan (default 1)."},
            "exclude": {"type": "array", "items": {"type": "string"}, "description": "Categories __OWNER__ said NOT to use, e.g. ['Politics', 'History']."}}}},
    "social_drafts": {"name": "social_drafts",
        "description": "List video drafts and their status (pending_review, approved, rejected, posted).",
        "parameters": {"type": "object", "properties": {"status": {"type": "string"}}}},
    "social_publish": {"name": "social_publish",
        "description": ("Post an approved video draft to __OWNER__'s TikTok and YouTube Shorts (the social page) via Zernio, with "
                        "caption, hashtags and the AI-content labels. test=true posts it privately so only __OWNER__ can see it — "
                        "use that for the first connection test."),
        "parameters": {"type": "object", "properties": {"draft_id": {"type": "string"}, "test": {"type": "boolean"}},
                       "required": ["draft_id"]}},
    "social_post_status": {"name": "social_post_status",
        "description": "Rarely needed: check one post by its real Zernio post id (from a draft's record — never invent one). For views, likes and whether videos are live, use social_performance instead.",
        "parameters": {"type": "object", "properties": {"post_id": {"type": "string"}}, "required": ["post_id"]}},
    "social_performance": {"name": "social_performance",
        "description": ("How the social page videos are performing on TikTok and YouTube Shorts: views, likes, comments, "
                        "shares per video (newest first) and totals over the last N days (default 14). Use it to report "
                        "results and to learn which topics and hooks work best."),
        "parameters": {"type": "object", "properties": {"days": {"type": "integer"}}}},
    "social_review": {"name": "social_review",
        "description": "Record __OWNER__'s decision on a video draft: approve or reject, with his feedback. Feedback is saved to the style guide and applied to all future videos. Only call when __OWNER__ himself has reviewed the video.",
        "parameters": {"type": "object", "properties": {
            "draft_id": {"type": "string"}, "decision": {"type": "string", "enum": ["approve", "reject"]},
            "feedback": {"type": "string"},
            "post_now": {"type": "boolean", "description": "Only if __OWNER__ explicitly says to post it right now. Otherwise an approved video is booked into the next posting slot (9am, 12pm, 3pm, 6pm, 9pm)."}},
            "required": ["draft_id", "decision"]}},
    "social_show_videos": {"name": "social_show_videos",
        "description": ("Open the video player on __OWNER__'s Jarvis screen so he can watch video drafts and approve or "
                        "reject them right there. Use whenever he asks to see, watch, show or review videos. Leave "
                        "draft_id empty to show every video waiting for review."),
        "parameters": {"type": "object", "properties": {"draft_id": {"type": "string"}}}},
    "social_delete": {"name": "social_delete",
        "description": ("Delete video drafts when __OWNER__ asks (e.g. 'delete that one', 'delete all the rejected ones'). "
                        "Pass draft_ids for specific videos, or which='rejected' / which='waiting' for a whole group. "
                        "Deleted drafts are cancelled if they were booked to post. Never delete without him asking."),
        "parameters": {"type": "object", "properties": {
            "draft_ids": {"type": "array", "items": {"type": "string"}},
            "which": {"type": "string", "enum": ["rejected", "waiting"]}}}},
    "social_revise": {"name": "social_revise",
        "description": ("When __OWNER__ wants a video draft fixed ('make the captions bigger', 'change the hook'), send his note "
                        "here word for word. The Social Media Manager remakes it in the background, the old draft is deleted, "
                        "and the fixed one pops up on his screen in a few minutes."),
        "parameters": {"type": "object", "properties": {"draft_id": {"type": "string"}, "note": {"type": "string"}},
                       "required": ["draft_id", "note"]}},
    "briefing_today": {"name": "briefing_today",
        "description": ("Today's 9:00am briefing, written after every agent briefed Jarvis between 8:00 and 8:55. Use when "
                        "__OWNER__ says 'brief me', 'what's my briefing', 'what did the team say this morning'. Read it to him "
                        "naturally; it also opens on his screen."),
        "parameters": {"type": "object", "properties": {}}},
    "ads_show_reports": {"name": "ads_show_reports",
        "description": "Open the monthly owner reports (written by the Ads Strategist) on __OWNER__'s screen so he can read them, send notes, or put them in his Gmail.",
        "parameters": {"type": "object", "properties": {}}},
    "social_scheduled": {"name": "social_scheduled",
        "description": ("Approved videos waiting for their posting slot (with when each will post), AND videos already "
                        "posted in the last 36 hours with whether TikTok/YouTube confirmed them live. Always mention both."),
        "parameters": {"type": "object", "properties": {}}},
}

TARGET_WORDS = 205      # ~66s at the studio's voice speed (measured: ~3.1 spoken words per second)


def _words(scenes: list) -> int:
    return sum(len(str(sc.get("narration", "")).split()) for sc in scenes)


def _lengthen(a: dict, need: int) -> list:
    """Script too short for payouts: have the writer add real substance (not filler) before voicing it."""
    from openai import OpenAI
    import re as _re
    prompt = (f"This short-video script is {_words(a['scenes'])} words; it must be at least {_words(a['scenes']) + need} words "
              f"(add about {need} words: 2-4 new scenes and/or fuller lines) so the video runs over 64 seconds. Keep the hook "
              "first and the payoff/closing line last. Add only TRUE, specific, interesting facts on the same topic — no filler, "
              "no repetition. Each new scene needs a short visual stock-footage search. Return ONLY JSON: "
              '{"scenes": [{"narration": "...", "visual": "..."}]}\n\nTitle: ' + a["title"] + "\nScenes:\n" + json.dumps(a["scenes"]))
    r = OpenAI(timeout=60).chat.completions.create(model="gpt-4o-mini", temperature=0.4,
                                                    response_format={"type": "json_object"},
                                                    messages=[{"role": "user", "content": prompt}])
    scenes = json.loads(r.choices[0].message.content).get("scenes") or []
    scenes = [{"narration": str(x.get("narration", "")).strip(), "visual": str(x.get("visual", "")).strip() or "abstract background"}
              for x in scenes if str(x.get("narration", "")).strip()]
    if _words(scenes) <= _words(a["scenes"]):
        return a["scenes"]
    scenes[0], scenes[-1] = a["scenes"][0], a["scenes"][-1]     # hook and comment-question ending stay exactly as written
    return scenes


def _render_long_enough(a: dict, old) -> dict:
    """Make the video, lengthening the script automatically (up to 3 tries) if it's too short to earn."""
    import re as _re
    if _words(a["scenes"]) < TARGET_WORDS:
        a["scenes"] = _lengthen(a, TARGET_WORDS - _words(a["scenes"]) + 10)
    for attempt in range(3):
        try:
            return vs.render(a["title"], a["scenes"], a["caption"], a.get("hashtags") or [], a.get("topic_source", ""),
                             revision_of=old, hook_text=a.get("hook_text", ""), pin_comment=a.get("pin_comment", ""))
        except vs.VideoRulesError as e:
            m = _re.search(r"Add about (\d+) more words", str(e))
            if not m or attempt == 2:
                raise
            a["scenes"] = _lengthen(a, int(m.group(1)) + 10)


def _make(a: dict) -> dict:
    import os
    old = a.get("revises") or None
    if not old and a.get("category") and not a.get("same_category_ok"):
        cat = vs.canonical_category(a["category"])
        today = time.strftime("%Y-%m-%d")
        made_recently = [h["title"] for h in vs.topic_history()
                         if h.get("date") == today and vs.canonical_category(h.get("category", "")) == cat
                         and time.time() - (h.get("ts") or 0) < 2700]
        if made_recently:
            raise vs.VideoRulesError(f"You just made a {cat} video (“{made_recently[-1]}”). Each video in a batch needs a "
                                     "different category — use the next plan from social_next_topic.")
    if not old:   # brand-new video: must be an idea never used before
        same = vs.similar_to_used(a.get("title", ""), a.get("idea", ""))
        if not same:   # Oct 24: second check by meaning, against every video ever made + everything live
            script = " ".join(str(x.get("narration", "")) for x in (a.get("scenes") or []) if isinstance(x, dict))
            same = vs.semantic_repeat(a.get("title", ""), a.get("idea", ""), script)
        if same:
            raise vs.VideoRulesError(f"That would repeat an earlier video (“{same}”). __OWNER__ never wants a repeat — pick a "
                                     "completely different subject: call social_next_topic and choose an unused idea.")
    if old:   # fixing a draft: keep its hook text / pinned comment unless new ones were given
        try:
            od = json.loads((vs.DRAFTS / old / "draft.json").read_text())
            a.setdefault("hook_text", od.get("hook_text") or "")
            a.setdefault("pin_comment", od.get("pin_comment") or "")
            if not a.get("hook_text"):
                a["hook_text"] = od.get("hook_text") or ""
            if not a.get("pin_comment"):
                a["pin_comment"] = od.get("pin_comment") or ""
        except Exception:
            pass
    fx = vs.engagement_fix(a["scenes"], a.get("caption", ""), a.get("hashtags") or [], a.get("hook_text", ""),
                           a.get("pin_comment", ""), a.get("title", ""))
    a.update(scenes=fx["scenes"], caption=fx["caption"], hashtags=fx["hashtags"], hook_text=fx["hook_text"], pin_comment=fx["pin_comment"])
    try:
        a["hashtags"] = vs.engagement_check(a["scenes"], a["caption"], a["hashtags"], a["hook_text"], a["pin_comment"])
    except vs.VideoRulesError:
        a["hashtags"] = [str(h).lstrip("#") for h in a["hashtags"]][:5]    # never block a video over these rules
    d = _render_long_enough(a, old)
    if not old:
        cat = a.get("category") or vs.next_topic().get("category", "")
        vs.record_topic(d.get("title") or a["title"], cat, a.get("idea", ""))
        try:
            p = vs.DRAFTS / d["id"] / "draft.json"
            dd = json.loads(p.read_text())
            dd.update(category=cat, idea=a.get("idea", ""))
            p.write_text(json.dumps(dd, indent=1))
        except Exception:
            pass
    if old:   # fixed version is ready: remove the old one and show __OWNER__ the new one
        try:
            vs.delete_drafts([old])
        except Exception:
            pass
        try:
            _show({"draft_id": d["id"]})
        except Exception:
            pass
        return {**d, "next": "The fixed video replaced the old draft and is open on __OWNER__'s screen for review."}
    if os.environ.get("JARVIS_SOCIAL_AUTOPOST", "false").lower() == "true" and os.environ.get("ZERNIO_API_KEY"):
        d["posted"] = vs.publish(d["id"])   # __OWNER__ switched on fully automatic posting
        return {**d, "next": "Posted automatically (auto-post is on). Report what went out."}
    return {**d, "next": "Tell __OWNER__ the draft is ready to watch at the 'video' path, and ask for his approval or feedback. Approving posts it. "
                         "Mention the suggested comment to pin after it posts (pin_comment)."}


def _review(a: dict) -> dict:
    """Record __OWNER__'s decision; an approval posts it right away when Zernio is connected."""
    import os
    d = vs.set_status(a["draft_id"], "approved" if a["decision"] == "approve" else "rejected", a.get("feedback"))
    if a["decision"] == "approve" and os.environ.get("ZERNIO_API_KEY"):
        try:
            if a.get("post_now"):
                d["posted"] = vs.publish(a["draft_id"])
            else:
                d["scheduled"] = vs.schedule_post(a["draft_id"])
                d["next"] = (f"Tell __OWNER__ it's approved and will post to TikTok and YouTube Shorts at "
                             f"{d['scheduled']['posts_at']} (one video per posting slot).")
        except Exception as e:
            d["post_error"] = str(e)[:300]
    return d


def _show(a: dict) -> dict:
    import urllib.request
    body = json.dumps({"draft_id": a.get("draft_id") or None}).encode()
    req = urllib.request.Request("http://127.0.0.1:8765/api/ui/show-videos", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(req, timeout=10).read()
    waiting = [d for d in vs.drafts("pending_review")]
    return {"shown": True, "waiting_for_review": len(waiting),
            "next": "Tell __OWNER__ the videos are on his screen; he can approve or reject each one there."
                    if waiting else "Tell __OWNER__ there are no videos waiting for review right now."}


def _revise(a: dict) -> dict:
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:8765/api/social/revise/{a['draft_id']}",
                                 data=json.dumps({"note": a["note"]}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    return json.loads(urllib.request.urlopen(req, timeout=15).read())


def _library_show(a: dict) -> dict:
    import urllib.request
    from shared import doc_library
    r = doc_library.get(a.get("document") or "")
    req = urllib.request.Request("http://127.0.0.1:8765/api/ui/show-library", data=json.dumps({"doc_id": r["id"]}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(req, timeout=15).read()
    return {"opened": r["title"], "updated": r.get("updated"),
            "next": "Tell __OWNER__ it's open on his screen (laptop and phone), with PDF and Word download buttons."}


def _library_email(a: dict) -> dict:
    from shared import doc_library
    return doc_library.email_draft(a.get("document") or "", a.get("to") or "", a.get("note") or "",
                                   a.get("format") or "pdf", a.get("account") or "primary")


def _team_skip(a: dict) -> dict:
    import urllib.request
    from shared import agenda
    day = (a.get("day") or "")[:10]
    hits = agenda.find_routine(a.get("job") or "", day)
    if a.get("all_matches") and hits:
        res = []
        for h in hits:
            req = urllib.request.Request("http://127.0.0.1:8765/api/calendar/skip", data=json.dumps(
                {"rid": h["rid"], "day": day, "skip": not a.get("undo")}).encode(), headers={"Content-Type": "application/json"}, method="POST")
            res.append({"job": h["title"], "time": h["time"], **json.loads(urllib.request.urlopen(req, timeout=20).read())})
        return {"day": day, "changed": res}
    if len(hits) != 1:
        return {"matches": hits, "note": "No built-in job matched — check the title on the team calendar." if not hits
                else "Several jobs match — ask __OWNER__ which one (or pass more of its title)."}
    req = urllib.request.Request("http://127.0.0.1:8765/api/calendar/skip", data=json.dumps(
        {"rid": hits[0]["rid"], "day": day, "skip": not a.get("undo")}).encode(), headers={"Content-Type": "application/json"}, method="POST")
    r = json.loads(urllib.request.urlopen(req, timeout=20).read())
    return {"job": hits[0]["title"], "time": hits[0]["time"], "day": day, **r}


def _leads_show(a: dict) -> dict:
    """Open __OWNER__'s leads: the Leads window on the dashboard (works on his phone too) or the real file in Excel."""
    import urllib.request
    where = (a.get("where") or "screen").lower()
    if where == "excel":
        import subprocess
        from shared import leads_book
        if not leads_book.BOOK.exists():
            return {"error": f"Couldn't find the leads file at {leads_book.BOOK}."}
        subprocess.Popen(["open", str(leads_book.BOOK)])
        return {"opened": "excel", "next": "Tell __OWNER__ the Lead Tracker file is opening in Excel. Remind him to close Excel "
                "when he's done so Jarvis can add new leads to it."}
    req = urllib.request.Request("http://127.0.0.1:8765/api/ui/show-leads", data=b"{}",
                                 headers={"Content-Type": "application/json"}, method="POST")
    urllib.request.urlopen(req, timeout=10).read()
    return {"opened": "screen", "next": "Tell __OWNER__ his leads are open on screen (the Leads window)."}


def _briefing(a: dict) -> dict:
    import urllib.request
    r = json.loads(urllib.request.urlopen("http://127.0.0.1:8765/api/briefing/today", timeout=10).read())
    if not r.get("ready"):
        return {"ready": False, "next": "Tell __OWNER__ today's briefing isn't ready — the team briefs Jarvis between 8:00 and 8:55am. Offer to ask a specific agent instead."}
    try:
        req = urllib.request.Request("http://127.0.0.1:8765/api/ui/show-briefing", data=b"{}",
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=10).read()
    except Exception:
        pass
    return {"ready": True, "briefing": r["text"]}


def _voicemails(a: dict) -> dict:
    from shared import voicemail as vm
    rows = vm.messages(int(a.get("limit") or 10))
    if a.get("mark_heard"):
        vm.mark_heard()
    return {"voicemails": rows, "unheard": sum(1 for r in rows if not r.get("heard")),
            "note": "Jarvis answers __OWNER__'s missed calls and takes these messages (name, callback number, business, message)."}


def _cal_add(a: dict) -> dict:
    from shared import agenda
    t = agenda.add_task(a.get("task", ""), a.get("agent", ""), a.get("when", ""), a.get("repeat") or "none", added_by="Jarvis (asked by __OWNER__)")
    return {"added": t, "next": f"Tell __OWNER__ it's on the team calendar: {agenda.AGENT_NAMES[t['agent']]} — “{t['title']}” at {t['when']}"
                                + (f", repeating {t['repeat']}" if t["repeat"] != "none" else "") + "."}


def _cal_list(a: dict) -> dict:
    from shared import agenda
    c = agenda.calendar(None, int(a.get("days") or 7))
    return {"now": c["now"], "events": [{k: e.get(k) for k in ("start", "agent_name", "title", "kind", "id", "repeat", "status")}
                                        for e in c["events"] if not e.get("empty") and not e.get("all_day")][:120]}


HANDLERS = {
    "team_calendar_add": _wrap(lambda a: _cal_add(a)),
    "team_calendar_list": _wrap(lambda a: _cal_list(a)),
    "team_calendar_skip": _wrap(lambda a: _team_skip(a)),
    "team_calendar_remove": _wrap(lambda a: {"removed": __import__("shared.agenda", fromlist=["x"]).remove_task(a["id"])}),
    "voicemails": _wrap(lambda a: _voicemails(a)),
    "leads_show": _wrap(lambda a: _leads_show(a)),
    "library_list": _wrap(lambda a: {"documents": __import__("shared.doc_library", fromlist=["x"]).items()}),
    "library_show": _wrap(lambda a: _library_show(a)),
    "library_email_draft": _wrap(lambda a: _library_email(a)),
    "social_trends": _wrap(lambda a: {"trending": vs.youtube_trending(category_id=a.get("category_id"), limit=int(a.get("limit") or 20))}),
    "social_top_shorts": _wrap(lambda a: {"top_shorts": vs.youtube_top_shorts(a["query"], int(a.get("days") or 7))}),
    "social_style_guide": _wrap(lambda a: {"style_guide": vs.style_guide(), "topic_bank": vs.topic_bank()}),
    "social_make_video": _wrap(lambda a: _make(a)),
    "social_growth_report": _wrap(lambda a: __import__("shared.content_growth", fromlist=["x"]).refresh()
                                  if a.get("refresh") else (__import__("shared.content_growth", fromlist=["x"]).saved()
                                  or __import__("shared.content_growth", fromlist=["x"]).refresh())),
    "social_goal_status": _wrap(lambda a: __import__("shared.social_goal", fromlist=["x"]).status()),
    "social_next_topic": _wrap(lambda a: vs.next_topics(a.get("count") or 1, a.get("exclude"))),
    "social_drafts": _wrap(lambda a: {"drafts": [{k: d.get(k) for k in ("id", "created", "title", "status", "video", "feedback")} for d in vs.drafts(a.get("status"))][:20],
                                      "topics_used_last_14_days": vs.recent_titles(14),
                                      "rule": "Do NOT pick any topic (or the same subject, e.g. sharks) from topics_used_last_14_days."}),
    "social_review": _wrap(lambda a: _review(a)),
    "social_scheduled": _wrap(lambda a: {"scheduled": vs.scheduled_posts(), "posted_recently": vs.recent_posts()}),
    "social_show_videos": _wrap(lambda a: _show(a)),
    "briefing_today": _wrap(lambda a: _briefing(a)),
    "ads_show_reports": _wrap(lambda a: json.loads(__import__("urllib.request", fromlist=["x"]).urlopen(
        __import__("urllib.request", fromlist=["x"]).Request("http://127.0.0.1:8765/api/ads/reports/show", data=b"{}",
        headers={"Content-Type": "application/json"}, method="POST"), timeout=10).read())),
    "social_revise": _wrap(lambda a: _revise(a)),
    "social_delete": _wrap(lambda a: vs.delete_drafts(a.get("draft_ids"), a.get("which"))),
    "social_performance": _wrap(lambda a: vs.performance(int(a.get("days") or 14))),
    "social_publish": _wrap(lambda a: vs.publish(a["draft_id"], bool(a.get("test")))),
    "social_post_status": _wrap(lambda a: (
        {"error": "That isn't a real Zernio post id. Don't make ids up: for view counts and whether videos are live use "
                  "social_performance (exact numbers from the official TikTok and YouTube APIs)."}
        if not __import__("re").fullmatch(r"[A-Za-z0-9_-]{12,}", str(a.get("post_id", "")))
        else __import__("shared.clients.zernio", fromlist=["x"]).post_status(a["post_id"]))),
}

"""Drives one voice/text turn: submits to Hermes, streams events back to the
UI over the WebSocket hub, updates jarvisMode as it goes. See the "Voice
turn data flow" section of docs/architecture.md — this function is that
sequence, implemented. Event names/fields verified live 2026-07-13 against
a running `hermes gateway` — see hermes_client.py's stream_run_events
docstring for the confirmed shapes.
"""
from __future__ import annotations

import re

from bridge.jarvis_bridge import hermes_client, ws
from shared import state_store
from shared.clients import tts

# SOUL.md tells the model not to use markdown since responses are spoken,
# but a small local model doesn't reliably follow style instructions every
# time (verified live: "144" still came back as "**144**" despite the
# instruction) — this is a deterministic backstop so stray formatting
# never reaches TTS or the UI regardless of the model's compliance.
_MD_BOLD_ITALIC = re.compile(r"\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|\*(.+?)\*|___(.+?)___|__(.+?)__|_(.+?)_")
_MD_HEADER = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_MD_BULLET = re.compile(r"^[ \t]*[-*+][ \t]+", re.MULTILINE)
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_CODE = re.compile(r"`([^`]+)`")
_MD_HRULE = re.compile(r"^[ \t]*-{3,}[ \t]*$", re.MULTILINE)


def _strip_markdown(text: str) -> str:
    text = _MD_LINK.sub(r"\1", text)
    text = _MD_CODE.sub(r"\1", text)
    text = _MD_HRULE.sub("", text)
    text = _MD_HEADER.sub("", text)
    text = _MD_BULLET.sub("", text)
    text = _MD_BOLD_ITALIC.sub(lambda m: next(g for g in m.groups() if g is not None), text)
    return text.strip()

# One continuous conversation for every turn (typed or wake-word), rather
# than each interaction starting fresh — so Jarvis actually has context
# from earlier in the conversation. Originally implemented by passing a
# fixed "conversation" name to Hermes, on the assumption that Hermes would
# look up and load prior messages for that name server-side (and reuse the
# KV-cache for the ~5100-token tool/instruction prompt while at it) —
# verified live this was never true for POST /v1/runs specifically (see
# hermes_client.py's start_run docstring), so every turn silently ran with
# zero history the entire time, regardless of that name. Now tracked and
# resent explicitly via shared/state_store.py's conversation history,
# which is what /v1/runs actually honors.
async def run_turn(prompt: str, speak: bool = True) -> str:
    """speak=True for voice turns (Jarvis answers out loud); typed turns and
    scheduled jobs pass speak=False and get a written reply only."""
    await ws.broadcast_mode("thinking")  # capture finished, waiting on Hermes
    try:
        return await _run_turn(prompt, speak)
    finally:
        # Whatever happens (error, dropped stream, voice off), never leave the
        # screen saying SPEAKING/THINKING when Jarvis is actually done.
        await ws.broadcast_mode("idle")


async def _run_turn(prompt: str, speak: bool = True) -> str:
    # New-video requests and "is it making the video?" are handled here directly, never left to the
    # chat model (which twice said a video was being made when nothing had started).
    from bridge.jarvis_bridge import video_jobs
    quick = None
    if video_jobs.wants_post_now(prompt):
        quick = video_jobs.post_now(prompt)
        if video_jobs.wants_new_videos(prompt):
            quick += " " + video_jobs.enqueue(prompt)
    elif video_jobs.is_status_question(prompt):
        quick = video_jobs.status_text()
    elif video_jobs.wants_new_videos(prompt):
        quick = video_jobs.enqueue(prompt)
    elif re.search(r"\b(video|videos)\b", prompt, re.I) and video_jobs._STATUS.search(prompt):
        quick = video_jobs.status_text()
    if quick is not None:
        state_store.append_conversation_turn(prompt, quick)
        await ws.broadcast_response_final(quick)
        import os as _os
        if speak and _os.environ.get("JARVIS_VOICE_ENABLED", "true").lower() != "false":
            await ws.broadcast_mode("speaking")
            await tts.speak(quick)
        return quick
    history = state_store.get_conversation_history()
    # Oct 24: questions about what an agent did get the VERIFIED RECORDS (counted by code) attached, and the answer is
    # checked against them before __OWNER__ sees or hears it (__OWNER__: "I don't want Jarvis to ever be wrong").
    facts = _verified_facts(prompt)
    run_id = await hermes_client.start_run(_with_live_status(prompt, facts), conversation_history=history)

    final_text = ""
    async for event in hermes_client.stream_run_events(run_id):
        name = event["event"]
        data = event["data"]

        if name == "tool.started":
            await ws.broadcast_tool_event("tool_started", _tool_name(data))
        elif name == "tool.completed":
            await ws.broadcast_tool_event("tool_completed", _tool_name(data))
            # Tool handlers (hermes-plugins/jarvis) write straight to the
            # shared SQLite store from Hermes's process, not through this
            # bridge — so the only way the UI's panels see a tool's effect
            # (a fresh inbox message, an ads report, a new deal) is if we
            # push a snapshot here. Without this, gmail_list_important etc.
            # would run successfully but the Inbox panel would just sit
            # stale until something else happened to trigger a refresh.
            await ws.broadcast_full_snapshot()
        elif name == "message.delta":
            delta = data.get("delta", "") if isinstance(data, dict) else str(data)
            final_text += delta
            if not facts:                 # activity answers are shown only after they're checked against the records
                await ws.broadcast_assistant_delta(delta)
        elif name == "run.completed":
            if isinstance(data, dict) and data.get("output"):
                final_text = data["output"]
            if facts and final_text.strip():
                final_text = await _check_against_records(prompt, final_text, facts)
            final_text = _strip_markdown(final_text)
            state_store.append_conversation_turn(prompt, final_text)
            await ws.broadcast_response_final(final_text)
            await ws.broadcast_full_snapshot()
            # "speaking" now covers actual audio playback, not just text
            # streaming — the orb stays lit for the real duration of
            # Jarvis's voice instead of flashing back to idle the instant
            # text finishes arriving.
            import os as _os
            if speak and final_text.strip() and _os.environ.get("JARVIS_VOICE_ENABLED", "true").lower() != "false":
                # Deliberately NOT refocusing Jarvis here, even though
                # there's an answer ready — audio doesn't need window
                # focus to play, and the user explicitly wants to keep
                # looking at the browser while Jarvis speaks over it, not
                # have his window yanked back to front the instant there's
                # something to say. The only thing that brings the browser
                # back down is an explicit close — either the user closes
                # it themselves, or asks Jarvis to (see
                # shared/clients/web_browser.py's close()).
                await ws.broadcast_mode("speaking")
                await tts.speak(final_text)
            await ws.broadcast_mode("idle")

    return final_text


def _tool_name(data) -> str:
    if isinstance(data, dict):
        return data.get("tool") or data.get("name") or "unknown"
    return "unknown"


def _verified_facts(prompt: str) -> str | None:
    try:
        from shared import agent_records
        return agent_records.facts(prompt)
    except Exception:
        return None


async def _check_against_records(question: str, answer: str, facts: str) -> str:
    """Second look before __OWNER__ sees the answer: any number, date, time, title or status that doesn't match the
    VERIFIED RECORDS is corrected, and anything the records don't show is not claimed. Falls back to the original
    answer only if the check itself can't run."""
    import asyncio
    import logging
    import os

    def _run() -> str:
        from pathlib import Path
        from dotenv import load_dotenv
        load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
        from openai import OpenAI
        r = OpenAI(timeout=45).chat.completions.create(
            model=os.environ.get("JARVIS_VERIFY_MODEL", "gpt-4o-mini"), temperature=0,
            messages=[{"role": "system", "content": (
                "You are Jarvis's fact checker. You get __OWNER__'s question, VERIFIED RECORDS (counted by code from the "
                "agents' own logs — always correct) and Jarvis's draft answer. Return the final answer __OWNER__ will read "
                "and hear.\n"
                "Rules: 1) Every number, count, date, time, title, ticker, price, amount and live/posted status must match "
                "the VERIFIED RECORDS exactly — fix any that don't. 2) Remove or correct any claim about what an agent did "
                "that the records contradict or don't support; if the records don't cover what __OWNER__ asked, say plainly "
                "that you don't have it rather than guessing. Other facts in the draft that the records simply don't cover "
                "(live prices, web results, advice) may stay unchanged. "
                "3) Make sure the answer actually answers the question and is thorough: give the exact count first, then "
                "the specifics (what, when, results, live status, anything that went wrong or is still waiting), so __OWNER__ "
                "doesn't need to ask a follow-up. 4) Keep Jarvis's voice (calls __OWNER__ 'sir'), plain sentences, no "
                "markdown, no mention of 'records', 'logs' or this check. 5) If the draft is already correct and complete, "
                "return it unchanged. Return ONLY the final answer text.")},
                {"role": "user", "content": f"QUESTION:\n{question}\n\n{facts}\n\nJARVIS'S DRAFT ANSWER:\n{answer}"}])
        return (r.choices[0].message.content or "").strip()

    try:
        fixed = await asyncio.wait_for(asyncio.to_thread(_run), 50)
        if fixed:
            if fixed != answer.strip():
                logging.getLogger(__name__).info("records check corrected an answer: %r -> %r", answer[:300], fixed[:300])
            return fixed
    except Exception:
        logging.getLogger(__name__).exception("records check failed; sending the original answer")
    return answer


def _with_live_status(prompt: str, facts: str | None = None) -> str:
    """Jarvis is the team's manager: every message __OWNER__ sends goes to him together with the live TEAM BOARD
    (what each agent is doing, finished today, what's scheduled, what's waiting on __OWNER__, problems),
    built from the real records. __OWNER__ never sees it; Jarvis answers from it instead of guessing."""
    try:
        from bridge.jarvis_bridge import team_board
        b = team_board.board()
    except Exception:
        return prompt
    out = (prompt + "\n\n[" + b + "\n— This board is your up-to-date knowledge as the team's manager. Answer __OWNER__ "
           "from it; don't read it out word for word. If something isn't on it, use agent_records (exact records of what any "
           "agent did) or ask the right agent with ask_specialist rather than guessing.]")
    if facts:
        out += ("\n\n[" + facts + "\n— __OWNER__ is asking about what the team did. Answer ONLY from these VERIFIED RECORDS "
                "(or call agent_records for a different agent or period). Use the EXACT counts given; never count a list or "
                "add numbers up yourself. Be thorough: lead with the exact answer, then the specifics — what, when, results, "
                "whether it's live, anything that failed or is still waiting. If the records don't show something, say so "
                "plainly; never guess.]")
    return out

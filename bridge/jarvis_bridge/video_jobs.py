"""New-video requests never depend on Jarvis's chat model deciding to act.

Any message asking for new videos ("make me 3 videos", "I need one more video for tomorrow,
no politics") is caught here BEFORE it reaches the model, queued, and made one video at a
time by the Social Media Manager. __OWNER__ gets an honest reply right away, a message as each
video finishes, and "is it making the video?" is answered from the real job state.
The morning script (scripts/hermes/daily_video.py) uses the same queue via /api/social/make-videos.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DRAFTS = ROOT / "social" / "drafts"

_NUM = {"a": 1, "an": 1, "one": 1, "another": 1, "two": 2, "couple": 2, "three": 3, "four": 4, "five": 5,
        "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "few": 3}
_VIDEO = r"(videos?|shorts?|tiktoks?|clips?)"
_CREATE = re.compile(r"\b(make|making|made|create|creating|created|creation|produce|producing|generate|"
                     r"render|need|want|give me|get me|do|another|one more|new)\b", re.I)
_NOT_NEW = re.compile(r"\b(review|approve|approved|reject|delete|remove|fix|revise|edit|change|show|watch|see|"
                      r"preview|post|posted|posting|upload|schedule|scheduled|caption|views?|perform|stats?|"
                      r"how many .* should|which|why|what happened)\b", re.I)
_STATUS = re.compile(r"\b(is|are|did|has|have|how|will|does|do)\b.*\b(it|they|he|you|video|videos)\b.*"
                     r"\b(creat\w*|mak\w*|work\w*|done|ready|long|finish\w*|start\w*|progress)\b", re.I | re.S)

_state: dict = {"queue": [], "running": None, "done": [], "worker": None, "started": None}


def wants_new_videos(text: str) -> bool:
    t = " ".join((text or "").split())
    if not re.search(r"\b" + _VIDEO + r"\b", t, re.I) or not _CREATE.search(t):
        return False
    if _STATUS.search(t) and not re.search(r"\b(make|create|produce|generate|give me|i need|i want)\b", t, re.I):
        return False   # "is it making the video?" is a status question
    if _NOT_NEW.search(t) and not re.search(r"\b(make|create|produce|generate)\b.*\b(new|more|another|\d+|one|two|three)\b", t, re.I):
        return False
    return True


def is_status_question(text: str) -> bool:
    return bool(re.search(r"\b" + _VIDEO + r"\b", text or "", re.I) and _STATUS.search(text or "")) and busy()


def count_from(text: str) -> int:
    m = re.search(r"\b(\d{1,2}|a couple of|couple of|a few|few|one|two|three|four|five|six|seven|eight|nine|ten|another|an?)"
                  r"\s+(?:more\s+|new\s+|original\s+|short\s+|different\s+|other\s+|extra\s+)*" + _VIDEO, text or "", re.I)
    if not m:
        return 1
    w = m.group(1).lower().replace("a couple of", "couple").replace("couple of", "couple").replace("a few", "few")
    n = int(w) if w.isdigit() else _NUM.get(w, 1)
    return max(1, min(n, 6))


def busy() -> bool:
    return bool(_state["running"] or _state["queue"])


def status_text() -> str:
    if not busy():
        done = [d for d in _state["done"] if time.time() - d["at"] < 3600]
        if done:
            return "Nothing is being made right now, sir. Finished in the last hour: " + "; ".join(
                f"“{d['title']}”" if d.get("title") else f"one that failed ({d.get('error', '')[:80]})" for d in done) + "."
        return "No video is being made right now, sir. Ask me for one and I'll start it immediately."
    r = _state["running"]
    mins = int((time.time() - r["started"]) / 60) if r else 0
    left = len(_state["queue"])
    return (f"Yes, sir — the Social Media Manager is making video {r['n']} of {r['of']} now "
            f"(started {mins} min ago; each takes about 2-4 minutes)."
            + (f" {left} more after this one." if left else ""))


def _draft_ids() -> set:
    return {p.parent.name for p in DRAFTS.glob("*/draft.json")} if DRAFTS.exists() else set()


def _draft(i: str) -> dict:
    try:
        return json.loads((DRAFTS / i / "draft.json").read_text())
    except Exception:
        return {}


def enqueue(request: str, count: int | None = None, source: str = "chat") -> str:
    n = count or count_from(request)
    batch = f"{time.time():.0f}"
    for k in range(1, n + 1):
        _state["queue"].append({"request": request, "n": k, "of": n, "batch": batch, "source": source})
    if not _state["worker"] or _state["worker"].done():
        _state["worker"] = asyncio.create_task(_worker())
    ahead = 1 if _state["running"] else 0
    eta = 3 * n
    return (f"On it, sir — the Social Media Manager is making {n} new video{'s' if n > 1 else ''} now"
            f"{', one at a time' if n > 1 else ''} ({'a different topic for each, ' if n > 1 else ''}about {eta}-{eta + n} minutes"
            + (" after the one already in progress" if ahead else "") + "). I'll tell you as each one is ready.")


async def _worker() -> None:
    from bridge.jarvis_bridge import ws
    from bridge.jarvis_bridge.routes_agents import _load_specialists
    S = await asyncio.to_thread(_load_specialists)
    while _state["queue"]:
        job = _state["queue"].pop(0)
        job["started"] = time.time()
        _state["running"] = job
        before = _draft_ids()
        req = (f"__OWNER__'s request: \"{job['request']}\"\n\nMake exactly ONE new video now — this is video {job['n']} of "
               f"{job['of']} for this request. Follow any topics he asked for or ruled out (pass ruled-out categories "
               f"as exclude to social_next_topic). Unless he asked for one topic, it must be a different category from "
               f"the other videos in this batch. You MUST call social_make_video before you answer.")
        answer, err = "", ""
        for attempt in range(2):     # one automatic retry if no video came out
            try:
                r = await asyncio.to_thread(S.run_specialist, "social_media_manager", req)
                answer = r.get("answer", "")
            except Exception as e:
                err = f"{type(e).__name__}: {e}"[:200]
            new = [i for i in _draft_ids() - before if _draft(i).get("status") == "pending_review"]
            if new:
                break
            req += f"\n\n(Your last attempt didn't produce a video: {(err or answer)[:300]}. Fix that and make it now.)"
        _state["running"] = None
        if new:
            d = _draft(sorted(new)[-1])
            _state["done"].append({"title": d.get("title"), "at": time.time()})
            msg = (f"Video {job['n']} of {job['of']} is ready for your review, sir: “{d.get('title')}”"
                   + (f" ({d.get('category')}" if d.get("category") else "")
                   + (f", {round(d.get('seconds') or 0)} seconds)." if d.get("category") else f" — {round(d.get('seconds') or 0)} seconds."))
        else:
            _state["done"].append({"title": None, "error": err or answer, "at": time.time()})
            msg = (f"Sir, video {job['n']} of {job['of']} couldn't be made after two tries. "
                   f"What the Social Media Manager said: {(err or answer)[:300]}")
        _state["done"] = _state["done"][-20:]
        try:
            await ws.broadcast_response_final(msg)
            await ws.broadcast_full_snapshot()
        except Exception:
            pass


async def wait_until_idle(timeout: float = 3600) -> None:
    end = time.time() + timeout
    while busy() and time.time() < end:
        await asyncio.sleep(5)


# ---- "post one of the approved videos now" — handled directly too, never left to the chat model ----------
_POST_NOW = re.compile(r"\b(post|publish|put up|upload|send out)\b", re.I)
_NOW = re.compile(r"\b(now|right now|right away|immediately|asap|tonight|today)\b|\b(one|1) of the approved\b|\bthe (6th|sixth|missed|missing|next) (one|video)\b", re.I)


def wants_post_now(text: str) -> bool:
    t = " ".join((text or "").split())
    return bool(_POST_NOW.search(t) and _NOW.search(t) and re.search(r"\b(videos?|approved|one|it|flamingo\w*|\w+ video)\b", t, re.I)
                and not re.search(r"\b(don'?t|do not|never|stop|cancel)\b\W+(\w+\W+){0,3}post", t, re.I))


def post_now(text: str) -> str:
    """Moves the matching approved video (or the next one in line) to post right now."""
    words = {w for w in re.findall(r"[a-z]{4,}", (text or "").lower())} - {"post", "video", "videos", "approved", "right",
                                                                             "that", "this", "today", "tonight", "with", "have", "hasnt", "been", "make", "create", "tomorrow"}
    drafts = []
    for p in DRAFTS.glob("*/draft.json") if DRAFTS.exists() else []:
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        if d.get("status") in ("scheduled", "approved") and (p.parent / "video.mp4").exists():
            drafts.append((p, d))
    if not drafts:
        return "There's no approved video waiting to post, sir. Approve one in the video review and I'll post it right away."
    def score(pd):
        title = (pd[1].get("title") or "").lower()
        return (-sum(1 for w in words if w in title), pd[1].get("post_at") or 9e12)
    p, d = sorted(drafts, key=score)[0]
    d.update(status="scheduled", post_at=time.time() + 5, post_at_text="now", post_attempts=0)
    d.pop("post_error", None)
    p.write_text(json.dumps(d, indent=1))
    return f"Posting “{d.get('title')}” now, sir — it goes out within a minute and I'll confirm when TikTok and YouTube say it's live."

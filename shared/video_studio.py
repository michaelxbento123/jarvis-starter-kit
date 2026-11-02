"""Social Media Manager's studio: finds what's trending, and turns a script
into an original vertical short (1080x1920) — Kokoro voiceover, big bold
captions timed to the voice, stock footage from Pexels (free, licensed for
reuse) or a clean animated background when no footage is available. With
__OWNER__'s own recorded gameplay in social/gameplay/ (e.g. Minecraft parkour —
Mojang's guidelines allow videos of gameplay you record), videos become the
popular split-screen: topic footage on top, gameplay underneath.

__OWNER__'s rules (2026-10-14): original videos inspired by what's trending
(no reposting other people's videos); every video waits for his approval;
his feedback is saved to the style guide and applied to every later video;
switch to automatic posting only once the quality meets his standard.

Keys (free): YOUTUBE_API_KEY (YouTube Data API, for trends),
PEXELS_API_KEY (stock footage). Without them it still works: trends fall back
to news, backgrounds fall back to generated motion graphics.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "social"
DRAFTS = STUDIO / "drafts"
CACHE = STUDIO / "cache"
STYLE = ROOT / "data" / "social_style.md"
GAMEPLAY = STUDIO / "gameplay"   # __OWNER__'s own recorded gameplay (e.g. Minecraft parkour)
W, H = 1080, 1920
MIN_SECONDS = float(os.environ.get("JARVIS_SOCIAL_MIN_SECONDS", "64"))     # TikTok pays only for videos over 1 minute (margin for encoding)
MAX_SECONDS = 170.0                                                       # YouTube Shorts must be under 3 minutes


class VideoRulesError(Exception):
    pass

DEFAULT_STYLE = """# Social video style guide
__OWNER__'s standards for the short videos. The Social Media Manager reads this before every video;
his feedback on each draft is added below automatically.

- Niche: whatever is trending and fascinating (set a specific niche here any time).
- Length: MORE than 60 seconds (aim for 65-75) so every video qualifies for TikTok's Creator Rewards
  payouts, and under 3 minutes so it's still a YouTube Short. The studio refuses anything 61s or shorter.
- First line is a hook that stops the scroll in under 2 seconds; save the payoff for the end.
- Short punchy sentences, one idea per line, end with a question or a reason to follow.
- Original, factual, no misleading claims, no other creators' footage.

## Retention and interaction playbook (Oct 19 — get the page booming)
- HOOK (first 2 seconds): scene 1 is ONE short line (18 words max) — a surprising claim, a "you've been lied
  to" reversal, or a question the viewer can't answer. Never start with "Did you know" or "In this video".
  Every video also gets a clean title card (hook_text, 2-7 words, Title Case) shown at the top for the first 3 seconds.
- OPEN LOOP: by scene 2 or 3, promise something coming later ("but the third one is the strangest") and
  pay it off near the end, so people stay to the last second.
- PACE: every scene is one quick idea (32 words max) with a new visual, so the picture changes every few
  seconds. Cut any line that doesn't add a new fact.
- KEY WORDS: mark 1-2 important words per scene with *asterisks*; they show up yellow on screen.
  Numbers show up yellow automatically.
- ENDING: the last scene asks ONE specific, easy-to-answer comment question ("Which one would you
  survive? Comment 1, 2 or 3") and a follow prompt ("follow for part 2"). Where it fits, word the very
  last line so it flows back into the first line (loop), so people watch it twice.
- CAPTION: a short question that invites comments, then 3-5 hashtags (mix 1-2 big ones with niche ones).
- PINNED COMMENT: every draft comes with a suggested comment for __OWNER__ to pin after it posts
  (a question or "Part 2 at 1,000 likes?") — pinned questions get more replies.
- SERIES: winners get "Part 2", "Part 3"... and the end says "follow so you don't miss part 3".

## Feedback log
"""


def style_guide() -> str:
    if not STYLE.exists():
        STYLE.parent.mkdir(exist_ok=True)
        STYLE.write_text(DEFAULT_STYLE)
    return STYLE.read_text()


def add_feedback(draft_id: str, feedback: str) -> None:
    style_guide()
    with open(STYLE, "a") as f:
        f.write(f"- {time.strftime('%Y-%m-%d')} (draft {draft_id}): {feedback.strip()}\n")


# ---- trends --------------------------------------------------------------------

def _yt(path: str, params: dict) -> dict:
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise RuntimeError("YOUTUBE_API_KEY isn't set — add a free YouTube Data API key to .env to see YouTube trends.")
    r = httpx.get(f"https://www.googleapis.com/youtube/v3/{path}", params={**params, "key": key}, timeout=20)
    r.raise_for_status()
    return r.json()


def _video_stats(ids: list[str]) -> list[dict]:
    if not ids:
        return []
    d = _yt("videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(ids[:50])})
    out = []
    for v in d.get("items", []):
        s, st = v["snippet"], v.get("statistics", {})
        out.append({"title": s["title"], "channel": s["channelTitle"], "published": s["publishedAt"][:10],
                    "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0) or 0),
                    "comments": int(st.get("commentCount", 0) or 0), "duration": v["contentDetails"]["duration"],
                    "tags": s.get("tags", [])[:8], "category_id": s.get("categoryId")})
    return out


def youtube_trending(region: str = "US", category_id: str | None = None, limit: int = 20) -> list[dict]:
    p = {"part": "id", "chart": "mostPopular", "regionCode": region, "maxResults": min(limit, 50)}
    if category_id:
        p["videoCategoryId"] = category_id
    ids = [v["id"] for v in _yt("videos", p).get("items", [])]
    return sorted(_video_stats(ids), key=lambda x: -x["views"])


def youtube_top_shorts(query: str, days: int = 7, limit: int = 15) -> list[dict]:
    after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    d = _yt("search", {"part": "id", "q": query, "type": "video", "order": "viewCount", "videoDuration": "short",
                       "publishedAfter": after, "maxResults": min(limit, 50), "regionCode": "US"})
    ids = [i["id"]["videoId"] for i in d.get("items", []) if i.get("id", {}).get("videoId")]
    return sorted(_video_stats(ids), key=lambda x: -x["views"])


# ---- footage -------------------------------------------------------------------

def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise RuntimeError("Video tools missing — run: .venv/bin/python -m pip install imageio-ffmpeg")


def pexels_clip(query: str, min_seconds: float) -> Path | None:
    key = os.environ.get("PEXELS_API_KEY")
    if not key or not query:
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    try:
        r = httpx.get("https://api.pexels.com/videos/search", headers={"Authorization": key},
                      params={"query": query, "orientation": "portrait", "per_page": 8, "size": "medium"}, timeout=20)
        r.raise_for_status()
        for v in r.json().get("videos", []):
            if v.get("duration", 0) < min(min_seconds, 6):
                continue
            files = sorted([f for f in v.get("video_files", []) if f.get("height", 0) >= f.get("width", 1) and f.get("height", 0) >= 1280],
                           key=lambda f: abs(f.get("height", 0) - 1920))
            if not files:
                continue
            p = CACHE / f"pexels_{v['id']}.mp4"
            if not p.exists():
                with httpx.stream("GET", files[0]["link"], timeout=60, follow_redirects=True) as s:
                    s.raise_for_status()
                    with open(p, "wb") as f:
                        for chunk in s.iter_bytes():
                            f.write(chunk)
            return p
    except Exception:
        return None
    return None


def _duration(path: Path) -> float:
    r = subprocess.run([_ffmpeg(), "-i", str(path)], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


RECENT = ROOT / "data" / "social_recent_gameplay.json"
INDEX = ROOT / "data" / "gameplay_index.json"
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm")


def _is_runner(p: Path) -> bool:
    return p.name.startswith("runner_")


def gameplay_clip() -> Path | None:
    """Pick the gameplay file for the next video. __OWNER__'s own recordings are
    used whenever there are any (the generated runner clips are the fallback),
    rotating so back-to-back videos don't use the same file when possible."""
    GAMEPLAY.mkdir(parents=True, exist_ok=True)
    clips = [p for p in GAMEPLAY.iterdir() if p.suffix.lower() in VIDEO_EXT]
    real = [p for p in clips if not _is_runner(p)]
    if real and os.environ.get("JARVIS_GAMEPLAY_PREFER_REAL", "true").lower() != "false":
        clips = real
    if not clips:
        return None
    import random
    try:
        recent = json.loads(RECENT.read_text())
    except Exception:
        recent = []
    keep = max(0, min(len(clips) - 1, 3))
    fresh = [c for c in clips if c.name not in recent[-keep:]] if keep else clips
    pick = random.choice(fresh or clips)
    RECENT.parent.mkdir(exist_ok=True)
    RECENT.write_text(json.dumps((recent + [pick.name])[-20:]))
    return pick


def _index() -> dict:
    try:
        return json.loads(INDEX.read_text())
    except Exception:
        return {}


def _save_index(ix: dict) -> None:
    INDEX.parent.mkdir(exist_ok=True)
    INDEX.write_text(json.dumps(ix, indent=1))


def scan_gameplay(path: Path) -> dict:
    """One-time scan of a recording: its length and the stretches where the
    picture barely moves (menus, pause screens, loading, standing still), so
    clips skip them. Cached by file name + size. A 4-hour file takes a few
    minutes the first time; it's sampled at 2 frames per second at low res."""
    ix = _index()
    key = f"{path.name}:{path.stat().st_size}"
    if key in ix and ix[key].get("scanned", True):
        return ix[key]
    prev = ix.get(key, {})
    dur = _duration(path)
    # keyframes only: ~10x faster than decoding every frame, plenty for spotting still stretches
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-skip_frame", "nokey", "-i", str(path), "-an", "-vf",
                        "scale=320:-2,freezedetect=n=0.004:d=3", "-vsync", "0", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=7200)
    starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", r.stderr)]
    static = [[a, ends[i] if i < len(ends) else dur] for i, a in enumerate(starts)]
    entry = {"duration": dur, "static": static, "cursor": prev.get("cursor", 0.0), "passes": prev.get("passes", 0),
             "scanned": True, **({"crop": prev["crop"]} if prev.get("crop") else {})}
    ix[key] = entry
    _save_index(ix)
    return entry


def next_segment(path: Path, need: float = 60.0) -> float:
    """Where the next video's gameplay starts in this file. Walks forward
    through the recording so every video gets fresh, non-overlapping footage,
    skipping still/menu stretches; wraps to the start after the whole file
    has been used."""
    if _is_runner(path):
        import random
        return random.uniform(0, max(0.0, _duration(path) - need))
    e = scan_gameplay(path)
    dur, cur = e["duration"], e.get("cursor", 0.0)
    for _ in range(500):
        if cur + need > dur:
            cur, e["passes"] = 0.0, e.get("passes", 0) + 1
        clash = next((b for a, b in e["static"] if a < cur + need and b > cur), None)
        if clash is None:
            break
        cur = clash + 1.0
    return cur


def gameplay_crop(path: Path) -> str | None:
    """Optional per-recording crop (w:h:x:y) — e.g. a screen recording with the
    menu bar and black side bars around the actual gameplay."""
    if _is_runner(path):
        return None
    return _index().get(f"{path.name}:{path.stat().st_size}", {}).get("crop")


def set_crop(path: Path, crop: str) -> None:
    ix = _index()
    key = f"{path.name}:{path.stat().st_size}"
    ix.setdefault(key, {"duration": _duration(path), "static": [], "cursor": 0.0, "passes": 0, "scanned": False})
    ix[key]["crop"] = crop
    _save_index(ix)


def advance_cursor(path: Path, end_pos: float) -> None:
    if _is_runner(path):
        return
    ix = _index()
    key = f"{path.name}:{path.stat().st_size}"
    if key in ix:
        ix[key]["cursor"] = end_pos + 2.0
        _save_index(ix)


def layout() -> str:
    """split (topic footage top, gameplay bottom), gameplay (full-screen gameplay), or stock."""
    want = (os.environ.get("JARVIS_SOCIAL_LAYOUT") or "auto").lower()
    has = any(p.suffix.lower() in (".mp4", ".mov", ".m4v", ".mkv", ".webm") for p in GAMEPLAY.glob("*")) if GAMEPLAY.exists() else False
    if want == "auto":
        return "split" if has else "stock"
    return want if (want == "stock" or has) else "stock"


# ---- captions --------------------------------------------------------------------

_FONTS = ["/System/Library/Fonts/Supplemental/Arial Black.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
          "/Library/Fonts/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc",
          "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def _font(size: int):
    from PIL import ImageFont
    for f in _FONTS:
        if os.path.exists(f):
            try:
                return ImageFont.truetype(f, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _plain(text: str) -> str:
    """Narration without the *key word* markers (what the voice actually says)."""
    return re.sub(r"\s+", " ", text.replace("*", "")).strip()


def _caption_png(text: str, path: Path, highlight: bool = False) -> None:
    """Big captions. Words marked *like this* and numbers are drawn yellow; highlight=True makes it all yellow."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, 520), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font = _font(92)
    toks = []
    for w in text.split():
        emph = highlight or "*" in w or bool(re.search(r"\d", w))
        w = w.replace("*", "").upper()
        if w:
            toks.append((w, emph))
    lines, cur = [], []
    for tok in toks:
        t = " ".join(x for x, _ in cur + [tok])
        if d.textlength(t, font=font) > W - 140 and cur:
            lines.append(cur); cur = [tok]
        else:
            cur.append(tok)
    lines.append(cur)
    space = d.textlength(" ", font=font)
    y = (520 - len(lines) * 110) // 2
    for ln in lines:
        x = (W - d.textlength(" ".join(w for w, _ in ln), font=font)) / 2
        for w, emph in ln:
            d.text((x, y), w, font=font, fill=(255, 221, 0, 255) if emph else (255, 255, 255, 255),
                   stroke_width=9, stroke_fill=(0, 0, 0, 255))
            x += d.textlength(w, font=font) + space
        y += 110
    img.save(path)


_CLEAN_FONTS = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def _clean_font(size: int):
    from PIL import ImageFont
    for f in _CLEAN_FONTS:
        if os.path.exists(f):
            try:
                return ImageFont.truetype(f, size)
            except Exception:
                continue
    return _font(size)


def _hook_png(text: str, path: Path) -> None:
    """The opening title card: a dark frosted panel with a thin accent bar, a small 'THE SOCIAL PAGE' label
    and the hook in clean white type — calm and professional, not a sticker."""
    from PIL import Image, ImageDraw, ImageFilter
    text = re.sub(r"\s+", " ", text.replace("*", "")).strip()
    font, small = _clean_font(78), _clean_font(30)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if probe.textlength(t, font=font) > W - 260 and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    lines = lines[:3]
    _pg = (__import__("shared.kit", fromlist=["x"]).personal("social_media_manager", "page_name", "") or "").upper()
    label = "   ".join(" ".join(w) for w in _pg.split()) if _pg else ""
    tw = max([probe.textlength(ln, font=font) for ln in lines] + [probe.textlength(label, font=small)])
    bw, bh = tw + 140, 70 + len(lines) * 86 + 40
    x0, y0 = (W - bw) / 2, 40
    img = Image.new("RGBA", (W, int(y0 + bh + 60)), (0, 0, 0, 0))
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x0 + 6, y0 + 14, x0 + bw + 6, y0 + bh + 14), radius=30, fill=(0, 0, 0, 150))
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=30, fill=(14, 17, 24, 215), outline=(255, 255, 255, 46), width=2)
    d.rounded_rectangle((x0 + 26, y0 + 34, x0 + 34, y0 + bh - 34), radius=4, fill=(64, 196, 255, 255))   # accent bar
    tx = x0 + 70
    d.text((tx, y0 + 30), label, font=small, fill=(120, 205, 255, 255))
    y = y0 + 78
    for ln in lines:
        d.text((tx, y), ln, font=font, fill=(255, 255, 255, 255))
        y += 86
    img.save(path)


def engagement_fix(scenes: list, caption: str, hashtags: list, hook_text: str, pin_comment: str, title: str = "") -> dict:
    """Repairs the retention/interaction rules automatically instead of rejecting the script (Oct 21: rejections
    made the writer give up on 5 of 6 morning videos). Returns fixed fields + what was changed."""
    import copy
    sc = copy.deepcopy([dict(x) for x in scenes if str(x.get("narration", "")).strip()])
    notes = []
    if not sc:
        return {"scenes": scenes, "caption": caption, "hashtags": hashtags, "hook_text": hook_text, "pin_comment": pin_comment, "fixed": []}
    # weak opener: "Did you know (that) X?" -> "X."
    first = sc[0]["narration"].strip()
    m = re.match(r"\s*(did you know( that)?|have you ever wondered|ever wondered|in this video,?( we'll| i'll)?|today,? we('re| are)? (going to )?(look at|talk about|explore)|hey guys,?|welcome( back)?( to [^.,!]*)?[.,!]?)\s*", first, re.I)
    if m and len(first) > m.end() + 5:
        rest = first[m.end():].strip()
        if re.match(r"(why|how|what|who|where|when)\b", rest, re.I):
            rest = rest.rstrip(".") + ("" if rest.endswith("?") else "?")      # "Ever wondered why X?" -> "Why X?"
        else:
            rest = rest.rstrip("?").strip()
            rest = rest + ("." if not rest.endswith((".", "!")) else "")      # "Did you know X?" -> "X."
        sc[0]["narration"] = rest[0].upper() + rest[1:]
        notes.append("removed the weak opener")
    # split scenes that run long (keeps the picture changing every few seconds)
    out = []
    for x in sc:
        words = _plain(x["narration"]).split()
        if len(words) > 32:
            parts = [y.strip() for y in re.split(r"(?<=[.!?])\s+", x["narration"]) if y.strip()]
            chunk = ""
            for y in parts:
                if chunk and len(_plain(chunk + " " + y).split()) > 30:
                    out.append({**x, "narration": chunk}); chunk = y
                else:
                    chunk = (chunk + " " + y).strip()
            if chunk:
                out.append({**x, "narration": chunk})
            if len(parts) > 1:
                notes.append("split a long scene")
        else:
            out.append(x)
    sc = out
    # hook: if scene 1 is long, move everything after its first sentence into a new scene 2
    if len(_plain(sc[0]["narration"]).split()) > 18:
        parts = [y.strip() for y in re.split(r"(?<=[.!?])\s+", sc[0]["narration"]) if y.strip()]
        if len(parts) > 1 and len(_plain(parts[0]).split()) <= 18:
            sc[0:1] = [{**sc[0], "narration": parts[0]}, {**sc[0], "narration": " ".join(parts[1:])}]
            notes.append("shortened the hook")
        else:   # one long sentence: break it at the first comma that leaves a short opening line
            txt = sc[0]["narration"]
            for mm in re.finditer(r",\s+(and\s+)?", txt):
                head = txt[:mm.start()].strip()
                if 4 <= len(_plain(head).split()) <= 18:
                    tail = txt[mm.end():].strip()
                    sc[0:1] = [{**sc[0], "narration": head + "."}, {**sc[0], "narration": tail[0].upper() + tail[1:]}]
                    notes.append("shortened the hook")
                    break
    # caption needs a question
    question = next((q.strip() for q in re.findall(r"[^.!?]*\?", caption or "")), "")
    last = _plain(sc[-1]["narration"])
    if not question:
        question = next((q.strip() for q in re.findall(r"[^.!?]*\?", last)), "") or "Which part surprised you most?"
        caption = (caption or title).rstrip() + " " + question
        notes.append("added a question to the caption")
    # ending: one easy comment question + a follow prompt
    if "?" not in last:
        sc.append({"narration": f"{question} Comment below, and follow for part 2.", "visual": sc[-1].get("visual", "")})
        notes.append("added an ending comment question")
    elif "follow" not in " ".join(_plain(x["narration"]) for x in sc[-2:]).lower():
        sc[-1]["narration"] = sc[-1]["narration"].rstrip() + " Follow for part 2."
        notes.append("added a follow prompt")
    # title card = the first thing people see on the profile grid: specific and different every time (Oct 22)
    generic = re.compile(r"^\s*(did you know( that)?|have you ever wondered|ever wondered|what would happen if|you won't believe)\s*", re.I)
    if hook_text and generic.match(hook_text):
        rest = generic.sub("", hook_text).strip(" ?!.")
        hook_text = rest.title() if len(rest.split()) >= 2 else ""
        notes.append("made the title card specific")
    try:
        recent = [str(d.get("hook_text") or "").lower() for d in drafts()[:40]]
    except Exception:
        recent = []
    if hook_text and hook_text.lower() in recent:
        hook_text = ""      # already used — rebuild it from this video's title below
    hw = len((hook_text or "").split())
    if not (2 <= hw <= 7):
        words = re.sub(r"[^\w' ]", "", generic.sub("", title or _plain(sc[0]["narration"]))).split()
        hook_text = " ".join(words[:6]).title() if len(words) >= 2 else "Wait Until The End"
        notes.append("made the title card")
    if not (pin_comment or "").strip():
        pin_comment = f"{question} 👇 Part 2 at 1,000 likes?"
        notes.append("wrote the pinned comment")
    tags = list(hashtags or [])
    for t in ("facts", "didyouknow", "learnontiktok"):
        if len({str(h).lstrip("#").lower() for h in tags}) >= 3:
            break
        if t not in {str(h).lstrip("#").lower() for h in tags}:
            tags.append(t)
    return {"scenes": sc, "caption": caption, "hashtags": tags, "hook_text": hook_text, "pin_comment": pin_comment, "fixed": notes}


def engagement_check(scenes: list, caption: str, hashtags: list, hook_text: str, pin_comment: str) -> list:
    """Retention / interaction rules every video must meet. Returns cleaned hashtags or raises with what to fix."""
    probs = []
    words = lambda t: len(_plain(str(t)).split())
    if not scenes:
        raise VideoRulesError("No scenes.")
    if words(scenes[0].get("narration", "")) > 18:
        probs.append(f"Scene 1 (the hook) is {words(scenes[0]['narration'])} words; make it ONE punchy line of 18 words or fewer "
                     "(surprising claim, reversal, or question) so it lands in under 2 seconds.")
    if re.match(r"\s*(did you know|in this video|today we|hey guys|welcome)", _plain(scenes[0].get("narration", "")), re.I):
        probs.append("Scene 1 starts with a weak opener ('Did you know' / 'In this video' / 'Welcome'). Open with the most surprising claim instead.")
    long = [i + 1 for i, sc in enumerate(scenes) if words(sc.get("narration", "")) > 32]
    if long:
        probs.append(f"Scene(s) {long} are over 32 words. Split them so the picture changes every few seconds.")
    hw = len((hook_text or "").split())
    if not (2 <= hw <= 7):
        probs.append("hook_text (the title card shown for the first 3 seconds) must be 2-7 words in Title Case, e.g. 'This Fish Shouldn't Exist'.")
    end = " ".join(_plain(sc.get("narration", "")) for sc in scenes[-2:])
    if "?" not in _plain(scenes[-1].get("narration", "")):
        probs.append("The last scene must ask ONE specific comment question viewers can answer in a word or two (e.g. 'Which one would you pick? Comment 1, 2 or 3.').")
    if "follow" not in end.lower():
        probs.append("The last two scenes must include a follow prompt (e.g. 'Follow for part 2.').")
    if "?" not in (caption or ""):
        probs.append("The caption must include a short question that invites comments.")
    if not (pin_comment or "").strip():
        probs.append("pin_comment is required: a short comment for __OWNER__ to pin after posting (a question, or 'Part 2 at 1,000 likes?').")
    tags = []
    for h in hashtags or []:
        h = "#" + str(h).strip().lstrip("#").replace(" ", "")
        if len(h) > 1 and h.lower() not in [t.lower() for t in tags]:
            tags.append(h)
    if len(tags) < 3:
        probs.append("Use 3-5 hashtags (1-2 big ones plus niche ones).")
    if probs:
        raise VideoRulesError("Engagement rules not met — fix these and call again:\n- " + "\n- ".join(probs))
    return [t.lstrip("#") for t in tags[:5]]


def _chunks(sentence: str, n: int = 3) -> list[str]:
    w = sentence.split()
    return [" ".join(w[i:i + n]) for i in range(0, len(w), n)] or [sentence]


def _wav_seconds(p: str) -> float:
    with wave.open(p) as w:
        return w.getnframes() / w.getframerate()


# ---- render ----------------------------------------------------------------------

def render(title: str, scenes: list[dict], caption: str, hashtags: list[str], topic_source: str = "",
           voice: str | None = None, revision_of: str | None = None, hook_text: str = "", pin_comment: str = "") -> dict:
    """scenes: [{"narration": "...", "visual": "pexels search query"}]. Returns the draft record."""
    from shared.clients import tts
    ff = _ffmpeg()
    did = time.strftime("%Y%m%d-") + uuid.uuid4().hex[:4]
    out = DRAFTS / did
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    voice = voice or os.environ.get("JARVIS_SOCIAL_VOICE") or os.environ.get("JARVIS_KOKORO_VOICE", "bm_george")
    # Voice every scene first, so the length rule can be checked before the slow video render.
    speed = float(os.environ.get("JARVIS_SOCIAL_SPEED", "1.1"))
    voiced = []
    for i, sc in enumerate(scenes):
        narration = re.sub(r"\s+", " ", sc["narration"]).strip()     # keeps *key word* marks for the captions
        wav = tts.synthesize_kokoro(_plain(narration), voice=voice, speed=speed)
        dur = _wav_seconds(wav) + 0.15
        shutil.move(wav, work / f"a{i}.wav")
        voiced.append((narration, dur))
    total = sum(d for _, d in voiced)
    if not (MIN_SECONDS <= total <= MAX_SECONDS):
        shutil.rmtree(out, ignore_errors=True)
        words = sum(len(_plain(n).split()) for n, _ in voiced)
        if total < MIN_SECONDS:
            need = MIN_SECONDS - total
            raise VideoRulesError(
                f"Script runs {total:.1f}s; it must be at least {MIN_SECONDS:.0f}s so the finished video is over a minute (TikTok pays only for those). Add about "
                f"{int(need * words / total) + 8} more words (1-3 more scenes) and try again.")
        raise VideoRulesError(f"Script runs {total:.1f}s; keep it under {MAX_SECONDS:.0f}s for YouTube Shorts.")
    segs, used_stock = [], 0
    mode = layout()
    game = gameplay_clip() if mode in ("split", "gameplay") else None
    if game is None:
        mode = "stock"
    import random
    g_len = _duration(game) if game else 0
    g_pos = next_segment(game, 60.0) if game else 0.0
    half = H // 2
    for i, sc in enumerate(scenes):
        narration, dur = voiced[i]
        # captions timed by share of characters in the spoken sentence
        parts = _chunks(narration)
        total = sum(len(_plain(p)) for p in parts) or 1
        t, overlays = 0.0, []
        if i == 0 and hook_text.strip():      # big hook banner across the top for the first seconds
            hpng = work / "hook.png"
            _hook_png(hook_text, hpng)
            overlays.append((hpng, 0.0, min(dur, 3.5), 470, True))   # y≈470: inside the profile-grid crop
        for j, ptxt in enumerate(parts):
            span = dur * len(_plain(ptxt)) / total
            png = work / f"c{i}_{j}.png"
            _caption_png(ptxt, png, highlight=(i == 0 and j == 0))
            overlays.append((png, t, t + span))
            t += span
        bh = half if mode == "split" else H          # height of the topic-footage area
        clip = pexels_clip(sc.get("visual", ""), dur) if mode != "gameplay" else None
        inputs = []
        if clip:
            used_stock += 1
            inputs += ["-stream_loop", "-1", "-i", str(clip)]
            top = (f"[0:v]scale={W}:{bh}:force_original_aspect_ratio=increase,crop={W}:{bh},"
                   f"setsar=1,fps=30,trim=0:{dur:.2f},setpts=PTS-STARTPTS,eq=brightness=-0.06[top]")
        else:
            hue = (i * 47) % 360
            inputs += ["-f", "lavfi", "-i", f"color=c=0x101828:s={W}x{bh}:d={dur:.2f}:r=30"]
            top = (f"[0:v]geq=r='16+40*sin(2*PI*(X/W+T/6))':g='24+30*sin(2*PI*(Y/H+T/8))':"
                   f"b='60+60*sin(2*PI*((X+Y)/(W+H)+T/5))',hue=h={hue},format=yuv420p,setsar=1[top]")
        inputs += ["-i", str(work / f"a{i}.wav")]
        first_overlay = 2
        if mode in ("split", "gameplay"):
            inputs += ["-stream_loop", "-1", "-ss", f"{g_pos % max(g_len, 1):.2f}", "-i", str(game)]  # fast seek, even in hours-long files
            gh = half if mode == "split" else H
            pre = f"crop={gameplay_crop(game)}," if gameplay_crop(game) else ""
            gp = (f"[2:v]{pre}scale={W}:{gh}:force_original_aspect_ratio=increase,crop={W}:{gh},setsar=1,fps=30,"
                  f"trim=0:{dur:.2f},setpts=PTS-STARTPTS[gp]")
            g_pos += dur
            first_overlay = 3
            if mode == "split":
                bg = f"{top};{gp};[top][gp]vstack=inputs=2,format=yuv420p[bg]"
            else:
                bg = f"{gp};[gp]null[bg]"
        else:
            bg = top.replace("[top]", "[bg]")
        cap_y = half - 260 if mode == "split" else int(H * 0.58)
        chain, last = [bg], "bg"
        for k, ov in enumerate(overlays):
            png, a, b = ov[:3]
            oy = ov[3] if len(ov) > 3 else cap_y
            idx = first_overlay + k
            if len(ov) > 4 and ov[4]:      # title card: gentle fade in and out
                inputs += ["-loop", "1", "-t", f"{dur:.2f}", "-i", str(png)]
                chain.append(f"[{idx}:v]format=rgba,"      # no fade-in: frame 1 is the cover on the profile grid
                             f"fade=t=out:st={max(b - 0.45, 0.4):.2f}:d=0.45:alpha=1[h{k}]")
                src = f"[h{k}]"
            else:
                inputs += ["-i", str(png)]
                src = f"[{idx}:v]"
            chain.append(f"[{last}]{src}overlay=0:{oy}:enable='between(t,{a:.2f},{b:.2f})'[v{k}]")
            last = f"v{k}"
        seg = work / f"s{i}.mp4"
        cmd = [ff, "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(chain),
               "-map", f"[{last}]", "-map", "1:a", "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-ar", "44100", "-ac", "2", str(seg)]
        subprocess.run(cmd, check=True, timeout=300)
        segs.append(seg)
    if game:
        advance_cursor(game, g_pos)
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs))
    video = out / "video.mp4"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", "-movflags", "+faststart", str(video)], check=True, timeout=300)
    shutil.rmtree(work, ignore_errors=True)
    final = _duration(video)
    if final <= 61.0:   # belt and braces: the finished file itself must be over a minute
        shutil.rmtree(out, ignore_errors=True)
        raise VideoRulesError(f"Finished video came out at {final:.1f}s; it must be over 61s. Add 1-2 scenes and try again.")
    total = final
    record = {"id": did, "created": time.strftime("%Y-%m-%d %H:%M"), "title": title, "status": "pending_review",
              "caption": caption, "hashtags": hashtags, "topic_source": topic_source, "voice": voice,
              "scenes": scenes, "stock_footage_scenes": used_stock, "layout": mode,
              "gameplay": game.name if game else None, "seconds": round(total, 1),
              "eligibility": {"tiktok_over_60s": total > 60, "youtube_short_under_3min": total < 180,
                              "vertical_9x16": True, "original": True, "music": "none"}, "video": f"social/drafts/{did}/video.mp4",
              "hook_text": hook_text, "pin_comment": pin_comment}
    if revision_of:
        record["revision_of"] = revision_of
    (out / "draft.json").write_text(json.dumps(record, indent=1))
    (out / "caption.txt").write_text(f"{caption}\n\n{' '.join('#' + h.lstrip('#') for h in hashtags)}\n"
                                     + (f"\nComment to pin after posting:\n{pin_comment}\n" if pin_comment else ""))
    return record


def drafts(status: str | None = None) -> list[dict]:
    out = []
    for p in sorted(DRAFTS.glob("*/draft.json"), reverse=True) if DRAFTS.exists() else []:
        d = json.loads(p.read_text())
        if not status or d.get("status") == status:
            out.append(d)
    return out


def set_status(draft_id: str, status: str, feedback: str | None = None) -> dict:
    p = DRAFTS / draft_id / "draft.json"
    if not p.exists():
        raise FileNotFoundError(f"No draft {draft_id}")
    d = json.loads(p.read_text())
    d["status"] = status
    d["reviewed"] = time.strftime("%Y-%m-%d %H:%M")
    if feedback:
        d["feedback"] = feedback
        add_feedback(draft_id, feedback)
    p.write_text(json.dumps(d, indent=1))
    if status in ("approved", "rejected"):
        try:
            from shared import decisions
            decisions.record("video", status, f"Video “{d.get('title')}” ({d.get('category') or 'no category'})",
                             feedback or "", key=f"video|{(d.get('title') or '').lower()}")
        except Exception:
            pass
    return d


# ---- publishing (Zernio -> TikTok + YouTube Shorts) -----------------------------

POST_LOG = ROOT / "logs" / "social_posts.jsonl"


def publish(draft_id: str, test: bool = False) -> dict:
    """Post an APPROVED draft (or any draft privately when test=True)."""
    from shared.clients import zernio
    p = DRAFTS / draft_id / "draft.json"
    if not p.exists():
        raise FileNotFoundError(f"No draft {draft_id}")
    d = json.loads(p.read_text())
    if not test and d.get("status") not in ("approved", "scheduled") and os.environ.get("JARVIS_SOCIAL_AUTOPOST", "false").lower() != "true":
        raise VideoRulesError(f"Draft {draft_id} is '{d.get('status')}', not approved — __OWNER__ approves videos before they post.")
    if not test and d.get("status") == "posted":
        raise VideoRulesError(f"Draft {draft_id} was already posted.")
    if (d.get("seconds") or 0) <= 61:
        raise VideoRulesError("Video isn't over 61 seconds, so it wouldn't qualify for payouts — not posting.")
    if not test:
        d.setdefault("post_key", f"jarvis-{draft_id}-{uuid.uuid4().hex[:8]}")   # same key on every retry of this draft
        d.setdefault("first_post_attempt", time.time())
        p.write_text(json.dumps(d, indent=1))
    if not test and d.get("media_url"):
        res = zernio.post_video(DRAFTS / draft_id / "video.mp4", d.get("caption", ""), d.get("title", ""),
                                d.get("hashtags", []), test=test, idempotency_key=d["post_key"], media_url=d["media_url"])
    else:
        try:
            url = zernio.upload(DRAFTS / draft_id / "video.mp4")
        except Exception:
            raise
        if not test:
            d["media_url"] = url
            p.write_text(json.dumps(d, indent=1))
        res = zernio.post_video(DRAFTS / draft_id / "video.mp4", d.get("caption", ""), d.get("title", ""),
                                d.get("hashtags", []), test=test, idempotency_key=d.get("post_key"), media_url=url)
    if not test:
        d["status"] = "posted"
        d["posted"] = time.strftime("%Y-%m-%d %H:%M")
        d["zernio_post_id"] = res.get("post_id")
        p.write_text(json.dumps(d, indent=1))
    POST_LOG.parent.mkdir(exist_ok=True)
    with open(POST_LOG, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "draft": draft_id, "title": d.get("title"),
                            "test": test, **res}) + "\n")
    return res


def _youtube_direct(a: dict) -> None:
    """YouTube's own count (YouTube Data API) is fresher than Zernio's for Shorts — use the higher of the two,
    and keep the total = TikTok + YouTube."""
    yt = (a.get("platforms") or {}).get("youtube")
    if not yt or not yt.get("url"):
        return
    m = re.search(r"(?:v=|shorts/|youtu\.be/)([\w-]{11})", yt["url"])
    if not m:
        return
    try:
        items = _yt("videos", {"part": "statistics", "id": m.group(1)}).get("items")
    except Exception:
        return
    if items == []:          # YouTube says this video no longer exists (__OWNER__ deleted it)
        yt.update(removed=True, views=0, likes=0, comments=0)
        st = {}
    else:
        st = (items or [{}])[0].get("statistics", {})
    for k, src in (("views", "viewCount"), ("likes", "likeCount"), ("comments", "commentCount")):
        if st.get(src) is not None:
            yt[k] = max(int(st[src]), int(yt.get(k) or 0))
    tot = a.setdefault("total", {})
    for k in ("views", "likes", "comments"):
        vals = [p.get(k) for p in a["platforms"].values() if isinstance(p.get(k), (int, float))]
        if vals:
            tot[k] = sum(vals)


def views_by_platform(days: int = 7) -> dict:
    """From the numbers already saved in each posted draft (refreshed every 30 min): views per platform."""
    cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    out = {"tiktok": 0, "youtube": 0, "checked": None}
    for d in drafts("posted"):
        if (d.get("posted") or "")[:10] < cutoff:
            continue
        st = d.get("stats") or {}
        for p in ("tiktok", "youtube"):
            out[p] += int(((st.get("platforms") or {}).get(p) or {}).get("views") or 0)
        if st.get("checked") and (not out["checked"] or st["checked"] > out["checked"]):
            out["checked"] = st["checked"]
    return out


def performance(days: int = 14) -> dict:
    """How the posted videos are doing (views, likes, comments, shares), newest first, plus totals.
    Saves the latest numbers into each draft so the style guide work can learn from them."""
    from shared.clients import zernio
    cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    rows, totals = [], {}
    for d in drafts("posted"):
        if not d.get("zernio_post_id") or (d.get("posted") or "")[:10] < cutoff:
            continue
        try:
            a = zernio.post_analytics(d["zernio_post_id"])
        except Exception as e:
            rows.append({"title": d.get("title"), "posted": d.get("posted"), "error": str(e)[:200]})
            continue
        _youtube_direct(a)
        # Oct 22: Zernio sometimes reports TikTok "views" as 0 while "reach" (people who saw it) is filled in, which made
        # the month's TikTok views drop from ~2,800 to ~1,150. Views never go down, so keep the highest number seen
        # for each video, and use reach when views comes back as 0. (A video deleted from YouTube is the exception.)
        prev = (d.get("stats") or {}).get("platforms") or {}
        for plat, m in (a.get("platforms") or {}).items():
            if not isinstance(m, dict) or m.get("removed"):
                continue
            if not m.get("views") and m.get("reach"):
                m["views"] = m["reach"]
            old_m = prev.get(plat) or {}
            for k in ("views", "likes", "comments", "shares", "saves"):
                if isinstance(old_m.get(k), (int, float)) and old_m[k] > (m.get(k) or 0):
                    m[k] = old_m[k]
        for plat, old_m in prev.items():      # platform missing from this answer: keep what we had
            if plat not in (a.get("platforms") or {}) and old_m:
                a.setdefault("platforms", {})[plat] = old_m
        tot = a.setdefault("total", {})
        for k in ("views", "likes", "comments", "shares", "saves"):
            vals = [m.get(k) for m in (a.get("platforms") or {}).values() if isinstance(m, dict) and isinstance(m.get(k), (int, float))]
            if vals:
                tot[k] = sum(vals)
        t = a.get("total") or {}
        for k in ("views", "likes", "comments", "shares", "saves"):
            if isinstance(t.get(k), (int, float)):
                totals[k] = totals.get(k, 0) + t[k]
        d["stats"] = {**a, "checked": time.strftime("%Y-%m-%d %H:%M")}
        (DRAFTS / d["id"] / "draft.json").write_text(json.dumps(d, indent=1))
        rows.append({"title": d.get("title"), "posted": d.get("posted"), **a})
    if not rows:
        return {"videos": [], "note": f"No videos posted in the last {days} days yet."}
    return {"videos": rows, "totals": totals, "count": len(rows),
            "note": "Numbers can lag a few hours behind TikTok/YouTube."}


# ---- posting slots: approved videos go out spaced through the day -------------
# Drafts are made early (6:15, 7:15, 8:15am) so 3 are ready by 9am. Approving one
# books it into the next free slot — 9am, 11:30am, 2pm, 4:30pm, 7pm, 9:30pm by default — one video per
# slot, so posts are spread 4-5 hours apart (bursts can look like spam).

def post_slots() -> list[tuple[int, int]]:
    raw = os.environ.get("JARVIS_POST_SLOTS", "9:00,11:30,14:00,16:30,19:00,21:30")
    out = []
    for part in raw.split(","):
        try:
            h, m = part.strip().split(":")
            out.append((int(h), int(m)))
        except ValueError:
            pass
    return sorted(out) or [(9, 0), (11, 30), (14, 0), (16, 30), (19, 0), (21, 30)]


def _booked() -> set[int]:
    return {int(d["post_at"]) for d in drafts("scheduled") if d.get("post_at")}


def _slot_skipped(t: datetime) -> bool:
    try:
        from shared import agenda
        return agenda.is_skipped(f"post_{t:%H%M}", t.date().isoformat())
    except Exception:
        return False


def next_slot(after: float | None = None) -> float:
    """Earliest free posting slot at least 2 minutes from now (skipping slots __OWNER__ skipped on the calendar)."""
    start = max(after or 0, time.time() + 120)
    booked = _booked()
    day = datetime.fromtimestamp(start).replace(hour=0, minute=0, second=0, microsecond=0)
    for _ in range(14):
        for h, m in post_slots():
            t = day.replace(hour=h, minute=m).timestamp()
            if t >= start and int(t) not in booked and not _slot_skipped(day.replace(hour=h, minute=m)):
                return t
        day += timedelta(days=1)
    return start


def open_slots_on(day, from_ts: float | None = None) -> int:
    """How many of that day's posting slots have no video booked (__OWNER__, Oct 22: when ready videos already
    fill the slots, the morning makes no new ones — or only enough to fill what's still open)."""
    booked = _booked() | {int(d["post_at"]) for d in drafts("posted") if d.get("post_at")}
    base = datetime(day.year, day.month, day.day)
    return sum(1 for h, m in post_slots()
               if int(base.replace(hour=h, minute=m).timestamp()) not in booked
               and base.replace(hour=h, minute=m).timestamp() >= (from_ts or 0)
               and not _slot_skipped(base.replace(hour=h, minute=m)))


def awaiting_review() -> list[dict]:
    return [d for d in drafts() if d.get("status") in ("pending_review", "approved") and not d.get("post_error")]


def morning_count(max_count: int = 6) -> int:
    """Videos to make this morning = today's open posting slots, minus videos already waiting for __OWNER__'s review."""
    free = open_slots_on(datetime.now().date(), time.time())
    return max(0, min(max_count, free - len(awaiting_review())))


def _when(ts: float) -> str:
    dt = datetime.fromtimestamp(ts)
    today = datetime.now().date()
    day = "today" if dt.date() == today else "tomorrow" if dt.date() == today + timedelta(days=1) else dt.strftime("%A")
    return f"{dt.strftime('%I:%M %p').lstrip('0')} {day}"


def schedule_post(draft_id: str) -> dict:
    p = DRAFTS / draft_id / "draft.json"
    d = json.loads(p.read_text())
    if d.get("status") == "posted":
        raise VideoRulesError(f"Draft {draft_id} was already posted.")
    t = next_slot()
    d.update(status="scheduled", post_at=t, post_at_text=_when(t))
    p.write_text(json.dumps(d, indent=1))
    return {"draft_id": draft_id, "title": d.get("title"), "posts_at": d["post_at_text"]}


def scheduled_posts() -> list[dict]:
    rows = [{"draft_id": d["id"], "title": d.get("title"), "post_at": d.get("post_at"),
             "posts_at": _when(d["post_at"]) if d.get("post_at") else None} for d in drafts("scheduled")]
    return sorted(rows, key=lambda r: r["post_at"] or 0)


def recent_posts(hours: int = 36) -> list[dict]:
    """Videos that went out recently, with whether TikTok / YouTube confirmed them live."""
    cutoff = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - hours * 3600))
    return [{"draft_id": d["id"], "title": d.get("title"), "posted": d.get("posted"), "live": d.get("live") or {},
             "confirmed": bool(d.get("live_final"))}
            for d in drafts("posted") if (d.get("posted") or "") >= cutoff]


_LIVE_OK = {"published", "posted", "live", "completed", "success"}
_LIVE_BAD = {"failed", "error", "rejected", "cancelled", "canceled"}


def confirm_live() -> list[dict]:
    """After a video is handed to Zernio it says "publishing". This asks Zernio again until TikTok and
    YouTube each report it live (with its link) or report a problem. Returns the videos that just
    finished checking so Jarvis can tell __OWNER__. Gives up after 24 hours of checking."""
    from shared.clients import zernio
    out = []
    cutoff = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - 3 * 86400))
    for d in drafts("posted"):
        if d.get("live_final") or not d.get("zernio_post_id") or (d.get("posted") or "") < cutoff:
            continue
        p = DRAFTS / d["id"] / "draft.json"
        try:
            st = zernio.post_status(d["zernio_post_id"])
        except Exception as e:
            d["live_check_error"] = str(e)[:200]
            p.write_text(json.dumps(d, indent=1))
            continue
        live = {}
        for x in st.get("platforms") or []:
            status = str(x.get("status") or "").lower()
            live[x.get("platform") or "?"] = {"status": status, "url": x.get("url"), "error": x.get("error")}
        d["live"], d["live_checked"] = live, time.strftime("%Y-%m-%d %H:%M")
        done = bool(live) and all(v["status"] in _LIVE_OK | _LIVE_BAD or v.get("url") for v in live.values())
        too_long = time.time() - time.mktime(time.strptime(d["posted"], "%Y-%m-%d %H:%M")) > 86400
        if done or too_long:
            d["live_final"] = True
            out.append({"draft_id": d["id"], "title": d.get("title"), "live": live, "gave_up": not done})
        p.write_text(json.dumps(d, indent=1))
    return out


def _is_network_error(msg: str) -> bool:
    return bool(re.search(r"nodename|servname|timed out|timeout|connection|broken pipe|network|temporar|unreachable|"
                          r"name resolution|502|503|504|ssl", msg or "", re.I))


def post_due() -> list[dict]:
    """Called every 30s by the bridge. Posts at most ONE due video per call; if the
    Mac was off and several slots were missed, the rest move to the next free slots
    so they still go out spaced apart."""
    now = time.time()
    due = [d for d in drafts("scheduled") if d.get("post_at") and d["post_at"] <= now]
    if not due:
        return []
    due.sort(key=lambda d: d["post_at"])
    # A posting time __OWNER__ skipped on the calendar: move that video to the next open slot instead of posting it.
    moved = []
    for d in list(due):
        if _slot_skipped(datetime.fromtimestamp(float(d["post_at"]))):
            p = DRAFTS / d["id"] / "draft.json"
            dd = json.loads(p.read_text())
            dd["post_at"] = None
            p.write_text(json.dumps(dd, indent=1))
            t = next_slot()
            dd.update(post_at=t, post_at_text=_when(t), moved_for_skip=True)
            p.write_text(json.dumps(dd, indent=1))
            due.remove(d)
            moved.append({"draft_id": d["id"], "title": d.get("title"), "rebooked": True, "posts_at": _when(t)})
    if not due:
        return moved
    hour = time.localtime().tm_hour
    if (hour >= 22 or hour < 8) and now - due[0]["post_at"] > 5400:
        # Missed while the Mac was asleep and it's now late at night: don't post into a dead hour —
        # move every missed video to the next normal posting slots instead.
        for d in due:
            p = DRAFTS / d["id"] / "draft.json"
            dd = json.loads(p.read_text())
            dd["post_at"] = None
            p.write_text(json.dumps(dd, indent=1))
        for d in due:
            p = DRAFTS / d["id"] / "draft.json"
            dd = json.loads(p.read_text())
            t = next_slot()
            dd.update(post_at=t, post_at_text=_when(t), missed_while_asleep=True)
            p.write_text(json.dumps(dd, indent=1))
        return [{"draft_id": d["id"], "title": d.get("title"), "rebooked": True} for d in due]
    first, rest = due[0], due[1:]
    out = []
    try:
        res = publish(first["id"])
        out.append({"draft_id": first["id"], "title": first.get("title"), "posted": res})
    except Exception as e:
        p = DRAFTS / first["id"] / "draft.json"
        d = json.loads(p.read_text())
        tries = int(d.get("post_attempts") or 0) + 1
        if tries < 3:   # brief network hiccups (e.g. "Broken pipe"): try again in 10 minutes, up to 3 times
            d.update(post_attempts=tries, post_at=time.time() + 600, last_post_error=str(e)[:300])
            p.write_text(json.dumps(d, indent=1))
            out.append({"draft_id": first["id"], "title": first.get("title"), "retrying": True, "error": str(e)[:300]})
        elif _is_network_error(str(e)) and int(d.get("rebooked_after_failure") or 0) < 3 \
                and time.time() - float(d.get("first_post_attempt") or time.time()) < 20 * 3600:
            # The Mac's internet was down (Oct 20: "nodename nor servname" left a video stuck) — book the next free
            # slot instead of giving up, up to 3 times.
            d.update(post_at=None)
            p.write_text(json.dumps(d, indent=1))
            t = next_slot()
            d.update(post_at=t, post_at_text=_when(t), post_attempts=0, last_post_error=str(e)[:300],
                     rebooked_after_failure=int(d.get("rebooked_after_failure") or 0) + 1)
            p.write_text(json.dumps(d, indent=1))
            out.append({"draft_id": first["id"], "title": first.get("title"), "rebooked": True, "error": str(e)[:300]})
        else:
            d.update(status="approved", post_error=str(e)[:300], post_attempts=tries)   # out of the queue; Jarvis reports it
            p.write_text(json.dumps(d, indent=1))
            out.append({"draft_id": first["id"], "title": first.get("title"), "error": str(e)[:300]})
    for d in rest:   # missed slots: rebook, keeping the spacing
        p = DRAFTS / d["id"] / "draft.json"
        dd = json.loads(p.read_text())
        dd["post_at"] = None
        p.write_text(json.dumps(dd, indent=1))
        t = next_slot()
        dd.update(post_at=t, post_at_text=_when(t))
        p.write_text(json.dumps(dd, indent=1))
    return out


# ---- deleting drafts ---------------------------------------------------------------
# "Delete" moves a draft to social/trash (kept 7 days in case of a mistake, then
# removed for good). Feedback already saved to the style guide stays. Videos that
# were already posted are only removed from this Mac, not from TikTok/YouTube.
TRASH = STUDIO / "trash"


def delete_drafts(draft_ids: list[str] | None = None, which: str | None = None) -> dict:
    """Delete specific drafts, or a group: which = 'rejected' | 'waiting' (not yet reviewed)."""
    targets = []
    if draft_ids:
        targets = [i for i in draft_ids if re.fullmatch(r"[\w-]+", i or "")]
    elif which in ("rejected", "waiting"):
        status = "rejected" if which == "rejected" else "pending_review"
        targets = [d["id"] for d in drafts(status)]
    TRASH.mkdir(parents=True, exist_ok=True)
    deleted, missing, notes = [], [], []
    for i in targets:
        src = DRAFTS / i
        if not src.exists():
            missing.append(i)
            continue
        d = json.loads((src / "draft.json").read_text()) if (src / "draft.json").exists() else {}
        if d.get("status") == "posted":
            notes.append(f"“{d.get('title')}” was already posted — removed from your Mac only; it stays on TikTok/YouTube.")
        dest = TRASH / f"{i}-{int(time.time())}"
        shutil.move(str(src), str(dest))
        deleted.append({"id": i, "title": d.get("title")})
    purge_trash()
    return {"deleted": deleted, "not_found": missing, "notes": notes}


def purge_trash(days: int = 7) -> None:
    if not TRASH.exists():
        return
    cutoff = time.time() - days * 86400
    for p in TRASH.iterdir():
        try:
            if p.stat().st_mtime < cutoff:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass


def recent_titles(days: int = 14) -> list[dict]:
    """Every video title from the last N days — current drafts AND deleted ones — so topics aren't repeated."""
    cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    out = [{"title": d.get("title"), "status": d.get("status"), "created": d.get("created"), "feedback": d.get("feedback")}
           for d in drafts() if (d.get("created") or "") >= cutoff]
    if TRASH.exists():
        for p in TRASH.glob("*/draft.json"):
            try:
                d = json.loads(p.read_text())
            except Exception:
                continue
            if (d.get("created") or "") >= cutoff:
                out.append({"title": d.get("title"), "status": "deleted by __OWNER__", "created": d.get("created"),
                            "feedback": d.get("feedback")})
    return sorted(out, key=lambda r: r.get("created") or "", reverse=True)


def topic_bank() -> str:
    """__OWNER__'s list of categories for the social page (data/social_topic_bank.md) — he can edit it any time."""
    p = ROOT / "data" / "social_topic_bank.md"
    return p.read_text() if p.exists() else ""


# ---- topic picker: every video gets a category (rotated) and an idea that has never been used ----

TOPIC_HISTORY = ROOT / "data" / "social_topic_history.json"
_STOP = set("a an the of to in on and or for is are was were why how what who when where does do did you your "
            "this that it its with about from into than then they them we our i me my be been can will would "
            "know didnt didn't facts fact fascinating amazing surprising truth secret real really things thing "
            "explained explains here behind ever most just happen happens happened need new top".split())


def _key_words(text: str) -> set:
    w = re.findall(r"[a-z0-9']+", (text or "").lower())
    out = set()
    for x in w:
        x = x.strip("'")
        if x in _STOP or len(x) < 3:
            continue
        if x.endswith("ies") and len(x) > 4:
            x = x[:-3] + "y"
        elif x.endswith("s") and not x.endswith("ss") and len(x) > 4:
            x = x[:-1]
        out.add(x)
    return out


def topic_history() -> list[dict]:
    """Permanent list of every video idea ever made (kept forever, unlike the 7-day trash)."""
    try:
        h = json.loads(TOPIC_HISTORY.read_text())
    except Exception:
        h = []
    if not h:   # first run: seed from everything already made
        seen = set()
        for d in drafts():
            seen.add(d.get("title"))
            h.append({"title": d.get("title"), "category": d.get("category", ""), "idea": d.get("idea", ""),
                      "date": (d.get("created") or "")[:10]})
        for r in recent_titles(3650):
            if r.get("title") not in seen:
                h.append({"title": r.get("title"), "category": "", "idea": "", "date": (r.get("created") or "")[:10]})
        TOPIC_HISTORY.parent.mkdir(exist_ok=True)
        TOPIC_HISTORY.write_text(json.dumps(h, indent=1))
    return h


def record_topic(title: str, category: str, idea: str) -> None:
    h = topic_history()
    category = canonical_category(category)
    h.append({"title": title, "category": category, "idea": idea, "date": time.strftime("%Y-%m-%d"), "ts": time.time()})
    TOPIC_HISTORY.write_text(json.dumps(h, indent=1))


def topic_categories() -> list[dict]:
    """Categories and starter ideas parsed from data/social_topic_bank.md (__OWNER__ can edit that file)."""
    cats, cur = [], None
    for line in topic_bank().splitlines():
        m = re.match(r"##\s*\d+\.\s*(.+)", line)
        if m:
            cur = {"name": re.sub(r"\s*\(.*?\)\s*$", "", m.group(1)).strip(), "text": "", "ideas": []}
            cats.append(cur)
            continue
        if line.startswith("## "):
            cur = None
            continue
        if cur is not None:
            cur["text"] += line + "\n"
    for c in cats:
        m = re.search(r"Ideas:(.*?)(?:\n\s*\n|$)", c["text"], re.S)
        if m:
            c["ideas"] = [i.strip(" .\n") for i in re.split(r"\s·\s", " ".join(m.group(1).split())) if i.strip(" .")]
    return cats


def similar_to_used(title: str, idea: str = "") -> str | None:
    """Returns the earlier title this one repeats (same subject), or None if it's new."""
    new = _key_words(title) | _key_words(idea)
    if not new:
        return None
    pool = list(topic_history())
    try:   # Oct 24: also everything live on YouTube / TikTok (catches videos that never went through a draft)
        pv = json.loads((ROOT / "data" / "platform_videos.json").read_text())
        pool += [{"title": v.get("title")} for v in (pv.get("youtube") or {}).get("videos") or []]
    except Exception:
        pass
    for h in pool:
        old = _key_words(h.get("title", "")) | _key_words(h.get("idea", ""))
        if not old:
            continue
        common = len(new & old)
        # same subject: 2+ key words shared (and half the shorter title), or a one-subject title like "...Sharks?"
        if (common >= 2 and common / min(len(new), len(old)) >= 0.5) or (common >= 1 and min(len(new), len(old)) == 1):
            return h.get("title")
    return None


# ---- Oct 24 (__OWNER__: "make sure Jarvis doesn't make ANY repeat videos") ---------------------------------------
# Two checks before any new video is made: the key-word check above, and a meaning check against EVERY video ever
# made (posted, scheduled, waiting, rejected, deleted — the permanent topic history plus the trash) AND everything
# live on TikTok and YouTube right now (official API list), so a repeat can't slip through with different wording.

def all_past_videos() -> list[str]:
    seen, out = set(), []

    def add(t, why):
        t = " ".join(str(t or "").split())
        k = t.lower()
        if t and k not in seen:
            seen.add(k)
            out.append(f"{t} [{why}]")
    for h in topic_history():
        add(h.get("title"), "made " + str(h.get("date") or ""))
        if h.get("idea") and h.get("idea", "").lower() != str(h.get("title", "")).lower():
            add(h.get("idea"), "idea used " + str(h.get("date") or ""))
    for d in drafts():
        add(d.get("title"), d.get("status") or "draft")
    if TRASH.exists():
        for p in TRASH.glob("*/draft.json"):
            try:
                add(json.loads(p.read_text()).get("title"), "rejected/deleted")
            except Exception:
                pass
    try:
        pv = json.loads((ROOT / "data" / "platform_videos.json").read_text())
        for v in (pv.get("youtube") or {}).get("videos") or []:
            add(v.get("title"), "live on YouTube")
        for v in (pv.get("tiktok") or {}).get("videos") or []:
            add(re.split(r"[.!?#]", v.get("desc") or v.get("title") or "")[0], "live on TikTok")
    except Exception:
        pass
    return out


def semantic_repeat(title: str, idea: str = "", script: str = "") -> str | None:
    """Asks the model whether this new video covers the same subject as ANY earlier one. Returns the earlier title, or
    None. If the check can't run, returns None (the key-word check still applies)."""
    past = all_past_videos()
    if not past:
        return None
    try:
        from dotenv import load_dotenv
        load_dotenv(__import__("shared.kit", fromlist=["x"]).hermes_home() / ".env")
        from openai import OpenAI
        r = OpenAI(timeout=40).chat.completions.create(
            model=os.environ.get("JARVIS_REPEAT_MODEL", "gpt-4o-mini"), temperature=0, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": (
                "You stop a short-video channel from repeating itself. A NEW video is a REPEAT if it covers the same "
                "subject, premise or main fact as ANY earlier video, even worded differently (e.g. 'Why we dream' vs "
                "'What your brain does while you sleep and dream'; 'The animal that survives in space' vs 'Tardigrades: "
                "the toughest creature'). It is NOT a repeat just for sharing a broad theme (two different space topics, "
                "two different animals, two different money topics). Return ONLY JSON: "
                "{\"repeat\": true|false, \"earlier\": \"exact earlier title or empty\", \"why\": \"short reason\"}")},
                {"role": "user", "content": f"NEW VIDEO\ntitle: {title}\nidea: {idea}\n" + (f"script start: {script[:600]}\n" if script else "")
                                            + "\nEARLIER VIDEOS (all of them):\n" + "\n".join(past[-400:])}])
        j = json.loads(r.choices[0].message.content or "{}")
        if j.get("repeat"):
            return (str(j.get("earlier") or "an earlier video").split(" [")[0]) + (f" — {j.get('why')}" if j.get("why") else "")
    except Exception:
        return None
    return None


def canonical_category(name: str) -> str:
    """Match whatever the agent wrote ("Politics", "politics & government") to the bank's category name."""
    n = re.sub(r"[^a-z]", "", (name or "").lower())
    if not n:
        return ""
    for c in topic_categories():
        k = re.sub(r"[^a-z]", "", c["name"].lower())
        if n == k or k.startswith(n) or n.startswith(k) or (len(n) >= 5 and n[:8] == k[:8]):
            return c["name"]
    return name


_RESERVED: dict = {}   # category -> time handed out (so back-to-back picks differ even before videos are made)


def next_topics(count: int = 1, exclude: list | None = None) -> dict:
    """Plan `count` videos at once: each in a DIFFERENT category, each with unused ideas."""
    count = max(1, min(int(count or 1), 10))
    picks = []
    for _ in range(count):
        t = next_topic(exclude)
        if "category" not in t:
            return t
        picks.append(t)
    return {"videos": [{"video": i + 1, **p} for i, p in enumerate(picks)],
            "rule": ("One video per entry, each in its own category (unless __OWNER__ asked for one topic). Pass each "
                     "entry's category and idea to social_make_video.")}


def recent_categories(minutes: int = 45) -> list[str]:
    cutoff = time.time() - minutes * 60
    out = [c for c, t in _RESERVED.items() if t >= cutoff]
    today = time.strftime("%Y-%m-%d")
    hist = [h for h in topic_history() if h.get("date") == today and h.get("category")]
    try:
        made = [h for h in hist if h.get("ts", 0) >= cutoff]
    except TypeError:
        made = []
    return out + [canonical_category(h["category"]) for h in made]


def _public_examples(category: str) -> list:
    """The most-viewed Shorts in this category this week (titles + views) — for angle ideas only, never to copy."""
    try:
        from shared import content_growth
        return content_growth.trending_titles(category)
    except Exception:
        return []


def next_topic(exclude: list | None = None) -> dict:
    """Pick the category to use next (the one used longest ago — never two in a row) and list its
    starter ideas that haven't been used yet, plus every title already used in that category."""
    cats = topic_categories()
    if not cats:
        return {"note": "No topic bank found (data/social_topic_bank.md)."}
    hist = topic_history()
    last_used = {}
    for i, h in enumerate(hist):
        if h.get("category"):
            last_used[canonical_category(h["category"])] = i
    prev = next((canonical_category(h.get("category")) for h in reversed(hist) if h.get("category")), None)
    now = time.time()
    for c, t in list(_RESERVED.items()):   # a pick that wasn't turned into a video within 45 min is released
        if now - t > 2700:
            _RESERVED.pop(c, None)
        else:
            last_used[c] = max(last_used.get(c, -1), len(hist) + (t - now) / 1e6)
    order = sorted(range(len(cats)), key=lambda i: (last_used.get(cats[i]["name"], -1), i))
    banned = {canonical_category(x) for x in (exclude or [])}
    order = [i for i in order if cats[i]["name"] not in banned] or order
    # Content Growth: weight categories by how their videos perform (shared/content_growth.py).
    # Every 4th video is an experiment: the least-recently-used category, whatever its numbers.
    experiment = False
    try:
        from shared import content_growth
        w = content_growth.saved_weights()
    except Exception:
        w = {}
    made = len([h for h in hist if h.get("category")]) + len(_RESERVED)
    free = [i for i in order if cats[i]["name"] != prev and cats[i]["name"] not in _RESERVED]
    if w and free and made % 4 != 3:
        n = len(hist) + 1

        def _score(i):
            since = n - last_used.get(cats[i]["name"], -n)   # videos since this category was last used
            return w.get(cats[i]["name"], 1.0) * min(since, 12)
        free = sorted(free, key=lambda i: (-_score(i), order.index(i)))
    elif w and free:
        experiment = True
    pick = cats[free[0]] if free else cats[order[0]]
    _RESERVED[pick["name"]] = now
    unused = [i for i in pick["ideas"] if not similar_to_used(i)]
    return {"category": pick["name"], "how_to_cover_it": pick["text"].split("Ideas:")[0].strip(),
            "why_this_category": ("Experiment slot: testing a category we haven't used much." if experiment else
                                  f"Performance weight {w.get(pick['name'], 1.0)}x (public popularity this week + our own videos' views, "
                                  "from today's growth report)." if w else
                                  "Rotation (not enough view data yet to weight categories)."),
            "doing_best_publicly_in_this_category": _public_examples(pick["name"]),
            "unused_starter_ideas": unused,
            "already_used_in_this_category": [h["title"] for h in hist if h.get("category") == pick["name"]],
            "all_titles_ever_used": [h["title"] for h in hist][-80:],
            "rule": ("Make ONE video in this category on a NEW idea: either an unused starter idea or (better when "
                     "something is trending) a fresh specific idea of your own in this category. It must not share a "
                     "subject with any title ever used. Pass category and idea to social_make_video.")}

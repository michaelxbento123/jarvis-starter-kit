"""Views straight from TikTok and YouTube themselves (Oct 22).

Zernio's per-post analytics only covers the exact post Jarvis thinks it made — when a post timed out and a different
copy went live (or a copy was deleted), Jarvis lost track. So every 30 minutes Jarvis now reads:
  * YouTube: every video on the channel with its views/likes/comments (YouTube Data API, the key in .env)
  * TikTok: the public profile page @<handle>, the same numbers __OWNER__ sees in the app (a background browser,
    in its own process so a browser problem can't affect Jarvis)
and matches each platform video to its draft (by the video's link, or by caption/title when the live copy is a
different one). The numbers land in each draft's stats and feed the dashboard, the goal and the growth report.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "platform_videos.json"
TT_PROFILE = ROOT / "data" / "tiktok_profile"
HANDLE = __import__("shared.kit", fromlist=["x"]).personal("social_media_manager", "tiktok_handle", "")   # from setup


def _j(p: Path, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default


def _norm(s: str) -> str:
    s = re.sub(r"#\w+", " ", (s or "").lower())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", s)).strip()


def _similar(a: str, b: str) -> float:
    a, b = _norm(a)[:120], _norm(b)[:120]
    return SequenceMatcher(None, a, b).ratio() if a and b else 0.0


# ---------------- YouTube ----------------

def youtube_videos() -> list[dict]:
    from shared import video_studio as vs
    ids = []
    for d in vs.drafts("posted"):
        url = (((d.get("stats") or {}).get("platforms") or {}).get("youtube") or {}).get("url") or \
              ((d.get("live") or {}).get("youtube") or {}).get("url") or ""
        m = re.search(r"(?:v=|shorts/|youtu\.be/)([\w-]{11})", url)
        if m:
            ids.append(m.group(1))
    if not ids:
        return []
    ch = None
    for i in ids[:5]:
        it = (vs._yt("videos", {"part": "snippet", "id": i}).get("items") or [])
        if it:
            ch = it[0]["snippet"]["channelId"]
            break
    if not ch:
        return []
    up = vs._yt("channels", {"part": "contentDetails", "id": ch})["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    vids, token = [], None
    for _ in range(6):
        r = vs._yt("playlistItems", {"part": "contentDetails", "playlistId": up, "maxResults": 50, **({"pageToken": token} if token else {})})
        vids += [x["contentDetails"]["videoId"] for x in r.get("items", [])]
        token = r.get("nextPageToken")
        if not token:
            break
    out = []
    for k in range(0, len(vids), 50):
        r = vs._yt("videos", {"part": "snippet,statistics", "id": ",".join(vids[k:k + 50])})
        for v in r.get("items", []):
            st = v.get("statistics", {})
            out.append({"id": v["id"], "title": v["snippet"].get("title", ""), "desc": v["snippet"].get("description", ""),
                        "created": v["snippet"].get("publishedAt"), "url": f"https://www.youtube.com/watch?v={v['id']}",
                        "views": int(st.get("viewCount") or 0), "likes": int(st.get("likeCount") or 0),
                        "comments": int(st.get("commentCount") or 0)})
    return out


# ---------------- TikTok (public profile, background browser) ----------------

def _tiktok_scrape() -> dict:
    """Runs in its own process: open the public profile and collect each video's numbers."""
    from playwright.sync_api import sync_playwright
    items: dict[str, dict] = {}

    def take(lst):
        for it in lst or []:
            vid = str(it.get("id") or "")
            st = it.get("stats") or {}
            st2 = it.get("statsV2") or {}
            num = lambda a, b: int(st.get(a) if st.get(a) is not None else (st2.get(b) or 0) or 0)
            if vid:
                items[vid] = {"id": vid, "desc": it.get("desc", ""), "created": it.get("createTime"),
                              "url": f"https://www.tiktok.com/@{HANDLE}/video/{vid}",
                              "views": num("playCount", "playCount"), "likes": num("diggCount", "diggCount"),
                              "comments": num("commentCount", "commentCount"), "shares": num("shareCount", "shareCount"),
                              "saves": num("collectCount", "collectCount")}

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(TT_PROFILE), headless=True, viewport={"width": 1280, "height": 900},
                                                   user_agent=("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                                                               "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"))
        page = ctx.new_page()

        def on_resp(r):
            if "/api/post/item_list" in r.url or "/api/creator/item_list" in r.url:
                try:
                    take(r.json().get("itemList"))
                except Exception:
                    pass
        page.on("response", on_resp)
        page.goto(f"https://www.tiktok.com/@{HANDLE}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6000)
        try:   # first batch is often embedded in the page itself
            raw = page.locator("script#__UNIVERSAL_DATA_FOR_REHYDRATION__").first.text_content(timeout=3000)
            data = json.loads(raw or "{}")
            scope = (data.get("__DEFAULT_SCOPE__") or {})
            for v in scope.values():
                if isinstance(v, dict) and isinstance(v.get("itemList"), list):
                    take(v["itemList"])
        except Exception:
            pass
        for _ in range(8):   # scroll to load older videos
            page.mouse.wheel(0, 4000)
            page.wait_for_timeout(1500)
        ctx.close()
    return {"ok": bool(items), "videos": list(items.values()),
            "message": "" if items else "TikTok didn't show the video list (it may have asked for a check) — keeping the last numbers."}


def tiktok_videos(timeout: int = 150) -> dict:
    try:
        r = subprocess.run([sys.executable, "-m", "shared.platform_stats", "tiktok"], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": "TikTok took too long to load."}
    out = (r.stdout or "").split("@@RESULT@@")
    if len(out) < 2:
        return {"ok": False, "message": ((r.stderr or "").strip().splitlines() or ["no output"])[-1][:200]}
    return json.loads(out[-1])


def zernio_tiktok_videos(days: int = 40) -> list[dict]:
    from shared.clients import zernio
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    out = {}
    for post in zernio.list_posts(since, platform="tiktok"):
        pid = post.get("_id") or post.get("id")
        tt = next((x for x in post.get("platforms") or [] if x.get("platform") == "tiktok"), {})
        url = tt.get("platformPostUrl") or ""
        vid = _vid_id(url, "tiktok")
        if not pid or not vid or str(tt.get("status") or "").lower() in ("failed", "cancelled"):
            continue
        try:
            a = zernio.post_analytics(pid)
        except Exception:
            continue
        m = (a.get("platforms") or {}).get("tiktok") or a.get("total") or {}
        views = int(m.get("views") or 0) or int(m.get("reach") or 0)
        prev = out.get(vid)
        if prev and prev["views"] >= views:
            continue
        out[vid] = {"id": vid, "desc": post.get("content", ""), "url": f"https://www.tiktok.com/@{HANDLE}/video/{vid}",
                    "views": views, "likes": int(m.get("likes") or 0), "comments": int(m.get("comments") or 0),
                    "shares": int(m.get("shares") or 0), "saves": int(m.get("saves") or 0), "zernio_post_id": pid}
    return list(out.values())


# ---------------- match platform videos to Jarvis's drafts ----------------

def _vid_id(url: str, plat: str) -> str:
    m = re.search(r"/video/(\d+)", url or "") if plat == "tiktok" else re.search(r"(?:v=|shorts/|youtu\.be/)([\w-]{11})", url or "")
    return m.group(1) if m else ""


def refresh() -> dict:
    """Pull both platforms and write the real numbers into each posted draft."""
    from shared import video_studio as vs
    cache = _j(CACHE, {})
    report = {}
    try:
        yt = youtube_videos()
        if yt:
            cache["youtube"] = {"updated": time.strftime("%Y-%m-%d %H:%M"), "videos": yt}
        report["youtube"] = f"{len(yt)} videos"
        # Oct 24: YouTube Analytics (Studio's numbers) once __OWNER__ has connected it. Each video keeps the HIGHER of
        # its Analytics views and its public count (Analytics finishes ~1 day behind, the public count lags Studio);
        # views on videos later deleted are kept separately so the all-time total matches Studio.
        try:
            from shared import youtube_analytics as ya
            if yt and ya.connected():
                n = ya.numbers()
                live_ids = set()
                for v in yt:
                    live_ids.add(v["id"])
                    v["views_public"] = v["views"]
                    v["views"] = max(v["views"], n["per_video"].get(v["id"], 0))
                gone = sum(x for k, x in n["per_video"].items() if k not in live_ids)
                cache["youtube"]["analytics"] = {"all_time": n["all_time"], "month": n["month"], "month_name": n["month_name"],
                                                 "deleted_videos_views": gone, "updated": n["updated"]}
                report["youtube_analytics"] = f"{n['all_time']} views all time"
        except Exception as e:
            report["youtube_analytics"] = f"error: {str(e)[:160]}"
    except Exception as e:
        report["youtube"] = f"error: {str(e)[:120]}"
    tt = {"ok": False}
    try:   # 1st choice: TikTok's official API (exact numbers) once __OWNER__ has connected it
        from shared import tiktok_official as tto
        if tto.connected():
            ov = tto.videos()
            tto.clear_error()
            if ov:
                tt = {"ok": True, "videos": ov, "source": "TikTok (official)"}
    except Exception as e:
        report["tiktok_official"] = f"error: {str(e)[:160]}"
        try:
            tto.note_error(str(e))
        except Exception:
            pass
    if not tt.get("ok"):
        tt = tiktok_videos()
    if tt.get("ok"):
        cache["tiktok"] = {"updated": time.strftime("%Y-%m-%d %H:%M"), "videos": tt["videos"], "source": tt.get("source") or "TikTok profile"}
        report["tiktok"] = f"{len(tt.get('videos') or [])} videos (from {tt.get('source') or 'TikTok profile'})"
    else:
        # Backup: Zernio. Look up EVERY post Zernio made (also copies Jarvis lost track of after a timeout) and
        # take each one's TikTok numbers; when Zernio's 'views' is 0 but 'reach' isn't, use reach.
        try:
            zv = zernio_tiktok_videos()
            if zv:
                cache["tiktok"] = {"updated": time.strftime("%Y-%m-%d %H:%M"), "videos": zv, "source": "Zernio (backup)"}
            report["tiktok"] = f"TikTok page unavailable ({tt.get('message')}); used Zernio for {len(zv)} videos"
        except Exception as e:
            report["tiktok"] = f"TikTok page unavailable and Zernio failed: {str(e)[:120]}"
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=1))

    drafts = vs.drafts("posted")
    for plat in ("tiktok", "youtube"):
        vids = (cache.get(plat) or {}).get("videos") or []
        if not vids:
            continue
        by_id = {v["id"]: v for v in vids}
        used = set()
        for d in drafts:
            st = d.setdefault("stats", {}).setdefault("platforms", {})
            cur = st.get(plat) or {}
            url = cur.get("url") or ((d.get("live") or {}).get(plat) or {}).get("url") or ""
            v = by_id.get(_vid_id(url, plat))
            if not v:   # the live copy is a different one (retry / deleted duplicate) — match by caption or title
                text = d.get("caption", "") if plat == "tiktok" else d.get("title", "")
                best = max(((_similar(text, x["desc"] if plat == "tiktok" else x["title"]), x) for x in vids if x["id"] not in used),
                           key=lambda t: t[0], default=(0, None))
                v = best[1] if best[0] >= 0.75 else None
            if not v:
                if url and _vid_id(url, plat) and plat == "youtube":
                    cur.update(removed=True, views=0)       # not on the channel any more
                continue
            used.add(v["id"])
            backup = plat == "tiktok" and (cache.get("tiktok") or {}).get("source", "").startswith("Zernio")
            for k in ("views", "likes", "comments", "shares", "saves"):
                if k in v:
                    cur[k] = max(int(v[k] or 0), int(cur.get(k) or 0)) if backup else v[k]
            cur.update(url=v["url"], source=(cache.get(plat) or {}).get("source") or f"{plat} directly", removed=False)
            st[plat] = cur
            d["stats"]["checked"] = time.strftime("%Y-%m-%d %H:%M")
            tot = d["stats"].setdefault("total", {})
            for k in ("views", "likes", "comments"):
                tot[k] = sum(int((m or {}).get(k) or 0) for m in st.values() if isinstance(m, dict) and not m.get("removed"))
            (vs.DRAFTS / d["id"] / "draft.json").write_text(json.dumps(d, indent=1))
    return report


if __name__ == "__main__":
    if sys.argv[1:] == ["tiktok"]:
        try:
            res = _tiktok_scrape()
        except Exception as e:
            res = {"ok": False, "message": f"{type(e).__name__}: {str(e)[:200]}"}
        print("@@RESULT@@" + json.dumps(res))

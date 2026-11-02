"""Content Growth for the Social Media Manager (the social page).

Learns from __OWNER__'s own posted videos which topic categories, title styles and posting times get
the most views (TikTok and YouTube counted separately), checks what similar explainer Shorts are
getting big views right now, and turns that into category weights the topic picker uses — so strong
categories come up more often and weak ones less, while every batch still uses different categories
and every 4th video is an "experiment" in the least-used category. Nothing here posts anything.
Saved to data/content_growth.json — refreshed EVERY DAY at 5:30am (before the first video of the day): our own
videos' exact views (TikTok's official API + YouTube) AND what's doing best publicly right now in every category
(the most-viewed Shorts of the last 7 days per category, YouTube Data API). __OWNER__, Oct 22: "the most popular
videos online — those categories are what we should be using", checked every day.
"""
from __future__ import annotations

import json
import re
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "content_growth.json"
MIN_AGE_HOURS = 48          # a video needs 2 days of views before it's compared
MIN_VIDEOS_PER_CATEGORY = 2  # fewer than this = not enough data, weight stays neutral (1.0)


def _views(d: dict) -> dict:
    pl = ((d.get("stats") or {}).get("platforms") or {})
    tt = int((pl.get("tiktok") or {}).get("views") or 0)
    yt = int((pl.get("youtube") or {}).get("views") or 0)
    tot = (d.get("stats") or {}).get("total") or {}
    likes, comments, shares, saves = (int(tot.get(k) or 0) for k in ("likes", "comments", "shares", "saves"))
    # "Follow signal": the actions that go with people following a page (shares and saves count most).
    # The platforms don't report follows per video, so this is the best per-video measure available.
    signal = likes + 2 * comments + 3 * shares + 3 * saves + 5 * int(tot.get("followers_gained") or 0)
    return {"tiktok": tt, "youtube": yt, "total": tt + yt, "follow_signal": signal,
            "follow_signal_per_1k": round(1000 * signal / (tt + yt), 1) if tt + yt else 0.0}


def phase() -> str:
    """'followers' until the page has 10,000 followers (__OWNER__, Oct 17), then 'views'."""
    try:
        from shared import social_goal
        f = (social_goal.status(refresh=False) or {}).get("followers") or {}
        best = max([x for x in f.values() if x is not None], default=None)
        return "views" if best is not None and best >= social_goal.GOAL["followers"] else "followers"
    except Exception:
        return "followers"


def _age_hours(d: dict) -> float:
    try:
        return (time.time() - time.mktime(time.strptime(d["posted"], "%Y-%m-%d %H:%M"))) / 3600
    except Exception:
        return 0


def title_style(title: str) -> list[str]:
    t = (title or "").strip()
    low = t.lower()
    out = []
    if t.endswith("?"):
        out.append("asks a question")
    if low.startswith("why "):
        out.append("starts with 'Why'")
    if low.startswith(("what would happen", "what happens if", "what if")):
        out.append("'What would happen if…'")
    if low.startswith("how "):
        out.append("starts with 'How'")
    if re.search(r"\b\d+\b", t):
        out.append("has a number")
    if re.search(r"\byou(r)?\b", low):
        out.append("talks to 'you'")
    if re.search(r"\b(secret|truth|nobody|never|actually|real reason|weird|strange|scary)\b", low):
        out.append("curiosity/surprise word")
    return out or ["plain statement"]


def _slot(d: dict) -> str:
    try:
        h = int(d["posted"][11:13])
    except Exception:
        return "unknown"
    return "morning (before noon)" if h < 12 else "afternoon (12–5pm)" if h < 17 else "evening (5pm+)"


def _avg(rows: list[dict], key: str = "total") -> float:
    return round(statistics.mean(r["views"][key] for r in rows), 1) if rows else 0.0


def _group(rows: list[dict], keyfn) -> list[dict]:
    g: dict[str, list] = {}
    for r in rows:
        for k in (keyfn(r) if isinstance(keyfn(r), list) else [keyfn(r)]):
            g.setdefault(k, []).append(r)
    out = [{"name": k, "videos": len(v), "avg_views": _avg(v), "avg_tiktok": _avg(v, "tiktok"),
            "avg_youtube": _avg(v, "youtube"), "avg_follow_signal_per_1k": _avg(v, "follow_signal_per_1k"),
            "best": max(v, key=lambda r: r["views"]["total"])["title"]}
           for k, v in g.items()]
    return sorted(out, key=lambda x: -(x["avg_follow_signal_per_1k"] * 50 + x["avg_views"]) if phase() == "followers" else -x["avg_views"])


def posted_videos() -> list[dict]:
    from shared import video_studio as vs
    rows = []
    for d in vs.drafts("posted"):
        if not (d.get("stats") or {}).get("checked"):
            continue
        rows.append({"title": d.get("title", ""), "category": vs.canonical_category(d.get("category") or "") or "unknown",
                     "posted": d.get("posted", ""), "age_hours": round(_age_hours(d)), "views": _views(d),
                     "slot": _slot(d), "styles": title_style(d.get("title", ""))})
    return rows


def weights(rows: list[dict] | None = None) -> dict:
    """Category -> weight between 0.5 and 2.0 (1.0 = average or not enough data)."""
    rows = [r for r in (rows if rows is not None else posted_videos()) if r["age_hours"] >= MIN_AGE_HOURS]
    if len(rows) < 4:
        return {}
    overall = statistics.median([r["views"]["total"] for r in rows]) or 1
    sig_overall = statistics.mean([r["views"]["follow_signal_per_1k"] for r in rows]) or 0
    following = phase() == "followers"
    out = {}
    for c in _group(rows, lambda r: r["category"]):
        if c["videos"] >= MIN_VIDEOS_PER_CATEGORY and c["name"] != "unknown":
            v = c["avg_views"] / overall
            if following and sig_overall > 0:   # until 10,000 followers: follow signals count 70%, views 30%
                score = 0.7 * (c["avg_follow_signal_per_1k"] / sig_overall) + 0.3 * v
            else:
                score = v
            out[c["name"]] = round(max(0.5, min(2.0, score)), 2)
    return out


def competitor_check(categories: list[str], per_category: int = 1) -> list[dict]:
    """What similar explainer Shorts are getting big views this week (YouTube; TikTok has no public search API)."""
    from shared import video_studio as vs
    out = []
    for c in categories:
        q = re.sub(r"[&,]", " ", c).split("(")[0].strip() + " explained"
        try:
            top = vs.youtube_top_shorts(q, days=7, limit=10)[:3]
        except Exception as e:
            out.append({"category": c, "error": str(e)[:120]})
            continue
        out.append({"category": c, "search": q,
                    "top": [{"title": v.get("title"), "views": v.get("views"), "channel": v.get("channel")} for v in top]})
    return out


def _cat_query(name: str) -> str:
    q = re.sub(r"\(.*?\)", "", name)
    q = re.sub(r"[&,\"'.…]", " ", q)
    q = re.sub(r"\bexplained\b", "", q, flags=re.I)
    return " ".join(q.split()) + " explained"


def public_check(categories: list[str]) -> list[dict]:
    """What's doing best PUBLICLY in each category right now: the most-viewed short videos of the last 7 days
    (YouTube Shorts search, US). Score = median views of the top 5 (so one viral fluke doesn't decide it).
    TikTok has no public search API, so the public side comes from YouTube Shorts — the same topics trend on both."""
    from shared import video_studio as vs
    out = []
    for c in categories:
        q = _cat_query(c)
        try:
            top = vs.youtube_top_shorts(q, days=7, limit=10)
        except Exception as e:
            out.append({"category": c, "search": q, "error": str(e)[:120]})
            continue
        views = sorted((int(v.get("views") or 0) for v in top), reverse=True)[:5]
        out.append({"category": c, "search": q, "median_top5_views": int(statistics.median(views)) if views else 0,
                    "top": [{"title": v.get("title"), "views": v.get("views"), "channel": v.get("channel"),
                             "published": v.get("published")} for v in top[:3]]})
    return sorted(out, key=lambda x: -(x.get("median_top5_views") or 0))


def public_weights(pub: list[dict]) -> dict:
    vals = [x["median_top5_views"] for x in pub if x.get("median_top5_views")]
    if len(vals) < 4:
        return {}
    mid = statistics.median(vals) or 1
    return {x["category"]: round(max(0.5, min(2.0, x["median_top5_views"] / mid)), 2)
            for x in pub if x.get("median_top5_views")}


def combine(own: dict, public: dict) -> dict:
    """Final category weight: public popularity 60% + our own videos 40% (public only when we lack data)."""
    out = {}
    for c in set(own) | set(public):
        if c in own and c in public:
            out[c] = round(0.6 * public[c] + 0.4 * own[c], 2)
        else:
            out[c] = public.get(c, own.get(c))
    return out


def refresh(with_competitors: bool = True) -> dict:
    rows = posted_videos()
    ready = [r for r in rows if r["age_hours"] >= MIN_AGE_HOURS]
    w = weights(rows)
    cats = _group(ready, lambda r: r["category"])
    rep = {
        "updated": time.strftime("%Y-%m-%d %H:%M"),
        "videos_compared": len(ready),
        "note": (f"Compares videos at least {MIN_AGE_HOURS} hours old. Views shown are totals so far (TikTok + YouTube), "
                 "with each platform separately."),
        "by_video": sorted(ready, key=lambda r: -r["views"]["total"]),
        "by_category": cats,
        "by_title_style": _group(ready, lambda r: r["styles"]),
        "by_posting_time": _group(ready, lambda r: r["slot"]),
        "totals": {"tiktok": sum(r["views"]["tiktok"] for r in ready), "youtube": sum(r["views"]["youtube"] for r in ready)},
        "own_category_weights": w,
        "category_weights": w,
        "priority": ("FOLLOWERS until 10,000 (then views): topics are ranked 70% by follow signals per 1,000 views "
                     "(likes, comments, and especially shares and saves) and 30% by views." if phase() == "followers"
                     else "VIEWS (10,000 followers reached): topics ranked by views."),
        "pin_these_on_tiktok": [r["title"] for r in sorted(ready, key=lambda r: (-r["views"]["follow_signal_per_1k"] * 50 - r["views"]["total"]))[:3]],
        "how_weights_work": ("Categories with more views than your typical video get picked more often (up to 2x), weaker "
                             "ones less often (down to 0.5x). Categories with fewer than 2 compared videos stay at 1x. "
                             "Every batch still uses different categories, and every 4th video tests the least-used category."),
    }
    if with_competitors:
        try:   # public popularity of EVERY category (daily)
            from shared import video_studio as vs
            pub = public_check([c["name"] for c in vs.topic_categories()])
            rep["public_by_category"] = pub
            pw = public_weights(pub)
            rep["public_category_weights"] = pw
            if pw:
                rep["category_weights"] = combine(w, pw)
            ours = {c["name"]: c for c in cats}
            rep["best_categories_today"] = [
                {"category": x["category"], "public_median_top5_views": x.get("median_top5_views"),
                 "our_avg_views": (ours.get(x["category"]) or {}).get("avg_views"),
                 "our_videos": (ours.get(x["category"]) or {}).get("videos", 0),
                 "final_weight": rep["category_weights"].get(x["category"], 1.0)}
                for x in sorted(pub, key=lambda x: -rep["category_weights"].get(x["category"], 1.0))]
            rep["how_weights_work"] = ("Every day at 5:30am: each category gets a weight from 0.5x to 2x. 60% comes from how "
                                       "the most-viewed Shorts in that category did publicly this past week, 40% from how OUR "
                                       "videos in it did (exact TikTok + YouTube views; our part only counts once a category has "
                                       "2+ videos at least 2 days old). Higher weight = picked more often. Every batch still uses "
                                       "different categories, and every 4th video tests a less-used category so new winners can show up.")
        except Exception as e:
            rep["public_error"] = str(e)[:200]
        try:
            from shared import video_studio as vs
            names = [c["name"] for c in cats[:2]] + [c["name"] for c in vs.topic_categories()
                                                      if c["name"] not in {x["name"] for x in cats}][:2]
            rep["competitors"] = competitor_check(names)
        except Exception as e:
            rep["competitors_error"] = str(e)[:200]
    elif OUT.exists():
        try:
            prev = json.loads(OUT.read_text())
            rep["competitors"] = prev.get("competitors", [])
            for k in ("public_by_category", "public_category_weights", "best_categories_today"):
                if prev.get(k):
                    rep[k] = prev[k]
            if prev.get("public_category_weights"):
                rep["category_weights"] = combine(w, prev["public_category_weights"])
        except Exception:
            pass
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(rep, indent=1))
    return rep


def saved() -> dict:
    try:
        return json.loads(OUT.read_text())
    except Exception:
        return {}


def saved_weights() -> dict:
    return saved().get("category_weights") or {}


def trending_titles(category: str, n: int = 3) -> list[dict]:
    for x in saved().get("public_by_category") or []:
        if x.get("category") == category:
            return x.get("top", [])[:n]
    return []


def summary_line() -> str:
    r = saved()
    if not r.get("by_category"):
        return "Growth report: not enough posted videos to compare yet (needs 4+ videos at least 2 days old)."
    top, low = r["by_category"][0], r["by_category"][-1]
    s = f"Growth report ({r['updated'][:10]}): best category {top['name']} (avg {top['avg_views']:,.0f} views)"
    if low is not top:
        s += f", weakest {low['name']} (avg {low['avg_views']:,.0f})"
    st = r.get("by_title_style") or []
    if st:
        s += f"; best title style: {st[0]['name']}"
    return s + "."

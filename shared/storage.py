"""Video storage cleanup (the Documenter's job, __OWNER__'s rule of Oct 16 2026):
every 4 weeks, delete the OLDEST 2 weeks of the social page video files from this Mac only — never from
TikTok or YouTube (nothing is sent to them). Only videos that are already posted or were rejected are
removed; anything still waiting for review, approved or scheduled is never touched. The draft record
(title, caption, stats) stays so history and the growth report keep working.

Cycle: anchored to the first video's date. On each cleanup day (anchor + 28 days) the videos made in the
first 14 days of that 4-week window (and anything older) are removed; then the next window starts."""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRAFTS = ROOT / "social" / "drafts"
STATE = ROOT / "data" / "storage_state.json"
LOG = ROOT / "logs" / "storage_cleanup.jsonl"
SAFE_STATUSES = {"posted", "rejected"}
HEAVY = {".mp4", ".mov", ".m4v", ".wav", ".mp3", ".m4a", ".aac", ".webm", ".png", ".jpg"}


def _size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def _drafts() -> list[tuple[Path, dict]]:
    out = []
    for f in DRAFTS.glob("*/draft.json") if DRAFTS.exists() else []:
        try:
            out.append((f.parent, json.loads(f.read_text())))
        except Exception:
            pass
    return out


def _created(d: dict, folder: Path) -> date:
    try:
        return datetime.strptime((d.get("created") or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return date.fromtimestamp(folder.stat().st_mtime)


def _state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        ds = _drafts()
        first = min((_created(d, f) for f, d in ds), default=date.today())
        st = {"anchor": first.isoformat()}
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(st, indent=1))
        return st


def schedule() -> dict:
    st = _state()
    anchor = date.fromisoformat(st["anchor"])
    nxt = anchor + timedelta(days=28)
    return {"next_cleanup": nxt.isoformat(), "removes_videos_made_before": (anchor + timedelta(days=14)).isoformat(),
            "last_cleanup": st.get("last")}


def status() -> dict:
    vids = sum(1 for f, d in _drafts() if (f / "video.mp4").exists())
    sc = schedule()
    return {"video_files_on_mac": vids, "videos_gb": round(_size(DRAFTS) / 1e9, 2),
            "trash_gb": round(_size(ROOT / "social" / "trash") / 1e9, 2),
            "gameplay_gb": round(_size(ROOT / "social" / "gameplay") / 1e9, 2), **sc,
            "rule": "Every 4 weeks the oldest 2 weeks of posted/rejected videos are removed from this Mac only — never from TikTok or YouTube."}


def cleanup(force: bool = False) -> dict | None:
    """Runs when the cleanup day has arrived (called daily by the scheduler)."""
    st = _state()
    anchor = date.fromisoformat(st["anchor"])
    due = anchor + timedelta(days=28)
    if date.today() < due and not force:
        return None
    cutoff = anchor + timedelta(days=14)
    removed, freed, kept = [], 0, []
    for folder, d in _drafts():
        if _created(d, folder) >= cutoff or d.get("video_removed_from_mac"):
            continue
        if d.get("status") not in SAFE_STATUSES:
            kept.append(d.get("title"))
            continue
        for f in folder.iterdir():
            if f.is_file() and f.suffix.lower() in HEAVY:
                freed += f.stat().st_size
                f.unlink()
        d["video_removed_from_mac"] = time.strftime("%Y-%m-%d")
        (folder / "draft.json").write_text(json.dumps(d, indent=1))
        removed.append(d.get("title"))
    # next window starts where this one's second half began
    while anchor + timedelta(days=28) <= date.today():
        anchor += timedelta(days=28)
    st.update(anchor=anchor.isoformat(), last={"date": date.today().isoformat(), "removed": len(removed),
                                                "freed_mb": round(freed / 1e6), "kept_not_posted": len(kept)})
    STATE.write_text(json.dumps(st, indent=1))
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M"), "removed": removed, "freed_mb": round(freed / 1e6),
                            "kept_because_not_posted": kept, "cutoff": cutoff.isoformat()}) + "\n")
    return {"removed": len(removed), "freed_mb": round(freed / 1e6), "titles": removed[:30], "kept_not_posted": kept,
            "note": "Removed from this Mac only — the videos are still on TikTok and YouTube."}

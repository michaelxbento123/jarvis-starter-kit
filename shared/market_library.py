"""__OWNER__'s training library for the Market Analyst (folder: your Jarvis folder/market_library).
Reads PDFs, Word files, text/markdown notes and links.txt; splits them into passages and keeps a
searchable index (data/market_library_index.json), rebuilt when files change. The analyst searches it
before decisions and studies it topic by topic (progress in data/market_library_progress.json)."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "market_library"
INDEX = ROOT / "data" / "market_library_index.json"
PROGRESS = ROOT / "data" / "market_library_progress.json"
EXTS = {".pdf", ".docx", ".txt", ".md"}


def _files() -> list[Path]:
    if not LIB.exists():
        return []
    return sorted(p for p in LIB.rglob("*") if p.is_file() and p.suffix.lower() in EXTS and p.name != "READ_ME_FIRST.txt"
                  and not p.name.startswith("."))


def _text(p: Path) -> str:
    s = p.suffix.lower()
    if s == ".pdf":
        from pypdf import PdfReader
        return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
    if s == ".docx":
        import docx
        return "\n".join(par.text for par in docx.Document(str(p)).paragraphs)
    txt = p.read_text(errors="ignore")
    if p.name.lower() == "links.txt":
        from shared import web_reader
        parts = []
        for url in re.findall(r"https?://\S+", txt)[:40]:
            r = web_reader.read(url, max_chars=20000)
            if r.get("text"):
                parts.append(f"[{r.get('title') or url}]({url})\n{r['text']}")
        return "\n\n".join(parts)
    return txt


def _chunks(text: str, size: int = 1200) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=[A-Z0-9#•\-])", text) if p.strip()]
    out, cur = [], ""
    for p in paras:
        if len(cur) + len(p) > size and cur:
            out.append(cur)
            cur = ""
        cur += (" " if cur else "") + " ".join(p.split())
    if cur:
        out.append(cur)
    return out


def build(force: bool = False) -> dict:
    try:
        idx = json.loads(INDEX.read_text())
    except Exception:
        idx = {"files": {}}
    files = _files()
    changed = False
    seen = set()
    for p in files:
        rel = str(p.relative_to(LIB))
        seen.add(rel)
        m = p.stat().st_mtime
        if not force and idx["files"].get(rel, {}).get("mtime") == m:
            continue
        try:
            chunks = _chunks(_text(p))
            idx["files"][rel] = {"mtime": m, "chunks": chunks, "added": time.strftime("%Y-%m-%d %H:%M")}
        except Exception as e:
            idx["files"][rel] = {"mtime": m, "chunks": [], "error": f"couldn't read: {type(e).__name__}"}
        changed = True
    for rel in list(idx["files"]):
        if rel not in seen:
            idx["files"].pop(rel)
            changed = True
    if changed or not INDEX.exists():
        INDEX.parent.mkdir(exist_ok=True)
        INDEX.write_text(json.dumps(idx))
    return idx


def overview() -> dict:
    idx = build()
    prog = _progress()
    try:   # the cover-to-cover reader (shared/market_books.py) is the real record of what was read
        from shared import market_books
        mb = json.loads(market_books.STATE.read_text()) if hasattr(market_books, "STATE") and market_books.STATE.exists() else {}
    except Exception:
        mb = {}
    return {"files": [{"file": k, "passages": len(v["chunks"]), "studied": len(prog.get(k, [])),
                       **({"read": {x: mb[k].get(x) for x in ("title", "author", "year", "status", "sections_done", "sections_total",
                                                               "lessons", "principles", "finished", "note", "summary")}} if k in mb else {}),
                       **({"problem": v["error"]} if v.get("error") else {})} for k, v in idx["files"].items()],
            "folder": "your Jarvis folder/market_library"}


_STOP = set("the a an and or of to in on for is are was be with that this it as at by from your you not but if".split())


def search(query: str, limit: int = 6) -> dict:
    idx = build()
    words = [w for w in re.findall(r"[a-z0-9]+", (query or "").lower()) if w not in _STOP and len(w) > 2]
    if not words:
        return {"results": []}
    scored = []
    for f, v in idx["files"].items():
        for i, c in enumerate(v["chunks"]):
            low = c.lower()
            sc = sum(low.count(w) for w in words) + 3 * sum(1 for w in set(words) if w in low)
            if sc:
                scored.append((sc, f, i, c))
    scored.sort(key=lambda x: -x[0])
    return {"results": [{"file": f, "passage": i, "text": c} for _, f, i, c in scored[:limit]],
            "note": "From __OWNER__'s library. Say which file you followed. His money rules override anything here."}


def _progress() -> dict:
    try:
        return json.loads(PROGRESS.read_text())
    except Exception:
        return {}


def next_to_study(n: int = 4) -> dict:
    """The next unstudied passages, file by file, for the daily study session."""
    idx = build()
    prog = _progress()
    for f, v in idx["files"].items():
        done = set(prog.get(f, []))
        todo = [i for i in range(len(v["chunks"])) if i not in done][:n]
        if todo:
            for i in todo:
                prog.setdefault(f, []).append(i)
            PROGRESS.write_text(json.dumps(prog))
            return {"file": f, "passages": [{"n": i, "text": v["chunks"][i]} for i in todo],
                    "left_in_file": len(v["chunks"]) - len(prog[f])}
    return {"note": "Everything in the library has been studied (or it's empty). Study market news and your trades instead."}

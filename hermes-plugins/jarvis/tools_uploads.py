"""Uploads toolset — lets Jarvis's specialists read files __OWNER__ drops into
the Jarvis "uploads" folder (default: <project>/uploads, or JARVIS_UPLOADS_DIR).

Reads PDF, Word (.docx), Excel (.xlsx), CSV, and plain text/markdown/JSON.
Long files are returned in pages of ~12,000 characters (use `offset`).
Read-only: nothing here modifies or deletes the files.
"""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
PAGE = 12000
TEXT_EXT = {".txt", ".md", ".json", ".log", ".html", ".htm", ".xml", ".yaml", ".yml"}


def uploads_dir() -> Path:
    d = Path(os.environ.get("JARVIS_UPLOADS_DIR", _ROOT / "uploads")).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _err(msg: str) -> str:
    return json.dumps({"error": msg})


SCHEMAS = {
    "uploads_list": {
        "name": "uploads_list",
        "description": "List the files __OWNER__ has put in his Jarvis uploads folder, newest first, with size and date.",
        "parameters": {"type": "object", "properties": {}},
    },
    "uploads_read": {
        "name": "uploads_read",
        "description": "Read the text of an uploaded file (PDF, Word, Excel, CSV, text). Long files come back in pages; pass the returned next_offset to keep reading.",
        "parameters": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "Exact name from uploads_list (partial names are matched if unique)."},
                "offset": {"type": "integer", "description": "Character offset to continue from. Default 0."},
            },
            "required": ["filename"],
        },
    },
}


def uploads_list(args: dict, **kwargs) -> str:
    d = uploads_dir()
    files = sorted((p for p in d.iterdir() if p.is_file() and not p.name.startswith(".")),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    import time
    return json.dumps({"folder": str(d), "files": [
        {"name": p.name, "kb": round(p.stat().st_size / 1024, 1),
         "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))}
        for p in files[:50]]})


def _find(name: str) -> Path | None:
    d = uploads_dir()
    exact = d / Path(name).name
    if exact.is_file():
        return exact
    hits = [p for p in d.iterdir() if p.is_file() and name.lower() in p.name.lower()]
    return hits[0] if len(hits) == 1 else None


def _extract(p: Path) -> str:
    ext = p.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        r = PdfReader(str(p))
        return "\n\n".join(f"[page {i + 1}]\n{(pg.extract_text() or '').strip()}" for i, pg in enumerate(r.pages))
    if ext == ".docx":
        import docx
        doc = docx.Document(str(p))
        parts = [para.text for para in doc.paragraphs if para.text.strip()]
        for t in doc.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts)
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
        parts = []
        for ws in wb.worksheets:
            parts.append(f"[sheet {ws.title}]")
            for row in ws.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    parts.append(",".join("" if v is None else str(v) for v in row))
        return "\n".join(parts)
    if ext == ".csv":
        with open(p, newline="", encoding="utf-8", errors="replace") as f:
            buf = io.StringIO()
            w = csv.writer(buf)
            for row in csv.reader(f):
                w.writerow(row)
            return buf.getvalue()
    if ext in TEXT_EXT or ext == "":
        return p.read_text(encoding="utf-8", errors="replace")
    raise ValueError(f"Can't read {ext} files yet (PDF, Word, Excel, CSV and text work).")


def uploads_read(args: dict, **kwargs) -> str:
    p = _find(args.get("filename", ""))
    if p is None:
        return _err("File not found (or name matches several files) — call uploads_list first.")
    try:
        text = _extract(p)
    except ImportError as e:
        return _err(f"Reader not installed ({e.name}) — run: .venv/bin/python -m pip install pypdf python-docx openpyxl")
    except Exception as e:
        return _err(f"Couldn't read {p.name}: {e}")
    off = max(0, int(args.get("offset") or 0))
    chunk = text[off:off + PAGE]
    nxt = off + PAGE if off + PAGE < len(text) else None
    return json.dumps({"file": p.name, "total_chars": len(text), "offset": off,
                       "next_offset": nxt, "text": chunk})


HANDLERS = {"uploads_list": uploads_list, "uploads_read": uploads_read}

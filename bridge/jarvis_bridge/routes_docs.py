"""Documents window (Documenter, Oct 22): upload files from the Mac or phone, then convert, clean up, combine or
sign them with one tap. Uses shared/doc_tools.py directly (no AI). Files live in your Jarvis folder → documents
(uploads go to documents/uploads). Originals are never changed — every result is a new copy — and nothing is ever
sent anywhere. Signing makes a PREVIEW first; the final signed copy is only saved when __OWNER__ confirms."""
from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from shared import doc_tools as dt

router = APIRouter(prefix="/api/docs")
UP = dt.DOCS / "uploads"
HIDE = {"library", "signature"}


def _safe(rel: str) -> Path:
    if (rel or "").startswith("@resumes/"):            # Oct 24: finished PDFs live in Downloads → Resume/CoverLetters
        from shared import job_hunt as _jh
        base = _jh.export_folder().resolve()
        p = (base / rel[len("@resumes/"):]).resolve()
        if p.parent != base or not p.is_file():
            raise HTTPException(404, "File not found in Resume/CoverLetters.")
        return p
    p = (dt.DOCS / (rel or "")).resolve()
    if dt.DOCS.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404, "File not found in the documents folder.")
    return p


def _rel(path: str | Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(dt.DOCS.resolve()))
    except Exception:
        return str(path)


@router.get("/list")
async def list_docs():
    rows = []
    dt.DOCS.mkdir(exist_ok=True)
    for f in sorted(dt.DOCS.rglob("*"), key=lambda f: -f.stat().st_mtime):
        try:
            rel = f.relative_to(dt.DOCS)
        except ValueError:
            continue
        if not f.is_file() or f.name.startswith(".") or (rel.parts and rel.parts[0] in HIDE):
            continue
        rows.append({"file": str(rel), "name": f.name, "ext": f.suffix.lower().lstrip("."), "kb": max(1, round(f.stat().st_size / 1024)),
                     "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime)),
                     "preview": "(signed - PREVIEW)" in f.name})
        if len(rows) >= 150:
            break
    return {"files": rows, "folder": "your Jarvis folder → documents", "signature_ready": dt.SIG.exists()}


@router.post("/upload")
async def upload(request: Request):
    form = await request.form()
    UP.mkdir(parents=True, exist_ok=True)
    saved = []
    for _k, v in form.multi_items():
        if not isinstance(v, UploadFile) and not hasattr(v, "filename"):
            continue
        name = re.sub(r"[^\w\-. ()&,]", "_", Path(v.filename or "upload").name).strip() or "upload"
        dst = UP / name
        i = 2
        while dst.exists():
            dst = UP / f"{Path(name).stem} {i}{Path(name).suffix}"
            i += 1
        dst.write_bytes(await v.read())
        saved.append(_rel(dst))
    if not saved:
        return {"ok": False, "message": "No file came through — try again."}
    return {"ok": True, "saved": saved, "message": f"Uploaded {len(saved)} file{'s' if len(saved) != 1 else ''}."}


@router.get("/file")
async def get_file(path: str, download: int = 0):
    p = _safe(path)
    if download:
        return FileResponse(p, filename=p.name, headers={"Cache-Control": "no-cache"})
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


@router.get("/zip")
async def get_zip(paths: str, name: str = "Documents"):
    """Oct 24: one tap downloads several files (e.g. a job's resume + cover letter) as one .zip — used on the phone,
    where a page can only start one download per tap."""
    import io
    import zipfile
    from fastapi.responses import Response
    files = [_safe(x) for x in paths.split("|") if x.strip()][:6]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, arcname=f.name)
    safe = re.sub(r"[^\w\-. ()&,]", "", name).strip()[:80] or "Documents"
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.zip"', "Cache-Control": "no-cache"})


def _own_addresses() -> set[str]:
    """This Mac's own network addresses (loopback, Wi-Fi, Tailscale) — a request from one of them is __OWNER__ on the Mac."""
    import subprocess
    ips = {"127.0.0.1", "::1", "localhost"}
    try:
        out = subprocess.run(["/sbin/ifconfig"], capture_output=True, text=True, timeout=5).stdout
        ips |= set(re.findall(r"inet6?\s+([0-9a-fA-F:.]+)", out))
    except Exception:
        pass
    return ips


@router.post("/save-to-downloads")
async def save_to_downloads(body: dict, request: Request):
    """Oct 24: "Download resume + cover letter" on the Mac — both files are copied straight into ~/Downloads at once
    (a browser window lets a page start only one download per click). From the phone this answers local=False and the
    page downloads one .zip instead. Copies only — nothing is moved or deleted; an existing file of the same name is
    kept and the copy gets " 2" added."""
    import shutil
    host = (request.client.host if request.client else "") or ""
    if host not in _own_addresses():
        return {"ok": True, "local": False}
    from shared import job_hunt as _jh                 # Oct 24: his Downloads → "Resume/CoverLetters" folder
    dest = _jh.export_folder()
    saved = []
    import subprocess
    already = [ _safe(r) for r in (body.get("files") or [])[:6] if str(r).startswith("@resumes/") ]
    if already and len(already) == len((body.get("files") or [])[:6]):
        try:                                            # show them in Finder — no second copy is made
            __import__("shared.kit", fromlist=["x"]).open_path(str(already[0]), reveal=True)
        except Exception:
            pass
        return {"ok": True, "local": True, "saved": [p.name for p in already],
                "message": "They're already in Downloads → Resume/CoverLetters (opened it in Finder): " + " and ".join(p.name for p in already)}
    for rel in (body.get("files") or [])[:6]:
        if str(rel).startswith("@resumes/"):
            continue
        src = _safe(rel)
        dst = dest / src.name
        i = 2
        while dst.exists():
            dst = dest / f"{src.stem} {i}{src.suffix}"
            i += 1
        shutil.copy2(src, dst)
        saved.append(dst.name)
    return {"ok": True, "local": True, "saved": saved,
            "message": "Saved to Downloads → Resume/CoverLetters: " + " and ".join(saved) if saved else "Nothing to save."}


def _paths(r) -> list[str]:
    out = []
    if isinstance(r, dict):
        for k, v in r.items():
            if k in ("path", "preview", "final", "pdf", "docx") and isinstance(v, str):
                out.append(_rel(v))
            elif k == "paths" and isinstance(v, list):
                out += [_rel(x) for x in v]
    return out


@router.post("/action")
async def action(body: dict):
    act, files = body.get("action", ""), body.get("files") or []
    paths = [str(_safe(f)) for f in files]
    try:
        if act == "pdf":
            res = [await asyncio.to_thread(dt.convert, p, "pdf") for p in paths]
        elif act == "word":
            res = [await asyncio.to_thread(dt.convert, p, "docx") for p in paths]
        elif act == "clean":
            res = [await asyncio.to_thread(dt.reformat, p) for p in paths]
        elif act == "combine":
            name = (body.get("name") or "").strip() or f"Combined {time.strftime('%Y-%m-%d %H%M')}"
            res = [await asyncio.to_thread(dt.combine, paths, name)]
        elif act == "sign":
            if len(paths) != 1:
                return {"ok": False, "message": "Pick one document to sign."}
            res = [await asyncio.to_thread(lambda: dt.sign(paths[0], open_preview=False))]
        elif act == "confirm_sign":
            res = [await asyncio.to_thread(dt.confirm_signed, Path(paths[0]).name.split(" (signed")[0] if paths else "")]
        else:
            return {"ok": False, "message": "Unknown action."}
    except dt.DocError as e:
        return {"ok": False, "message": str(e)}
    except Exception as e:
        return {"ok": False, "message": f"That didn't work: {type(e).__name__}: {str(e)[:200]}"}
    made = [x for r in res for x in _paths(r)]
    try:
        from shared import decisions
        decisions.record("documents", "approved", f"Documents: {act} → {', '.join(Path(m).name for m in made)[:300]}")
    except Exception:
        pass
    msg = {"pdf": "PDF made", "word": "Word file made", "clean": "Cleaned-up copy made", "combine": "Combined into one PDF",
           "sign": "Signature placed — check the preview", "confirm_sign": "Signed copy saved"}[act]
    return {"ok": True, "made": made, "message": msg + (": " + ", ".join(Path(m).name for m in made) if made else "."),
            "placed": (res[0] or {}).get("placed") if act == "sign" else None}

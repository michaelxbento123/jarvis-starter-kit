"""Documents Expert: convert, reformat, create, combine, fill and sign documents.

Rules: never changes an original — every result is a NEW file saved next to the original (or in
your Jarvis folder/documents for new documents); never sends, emails or submits anything. Signing makes
a "(signed - PREVIEW)" copy and opens it in Preview; it becomes the final "(signed)" file only after
__OWNER__ says it looks right.

Converting Office files uses LibreOffice when installed (runs invisibly), otherwise Microsoft Word /
Excel / PowerPoint on the Mac. PDF -> Word uses pdf2docx; everything PDF uses PyMuPDF + pypdf.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "documents"
SIG_IN = DOCS / "signature"
SIG = ROOT / "data" / "signature" / "signature.png"
HOME = Path.home()
SOFFICE = [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"), Path("/opt/homebrew/bin/soffice"), Path("/usr/local/bin/soffice"),
           Path(r"C:\Program Files\LibreOffice\program\soffice.exe"), Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe")]
OFFICE_IN = {".doc", ".docx", ".rtf", ".odt", ".txt", ".xls", ".xlsx", ".csv", ".ods", ".ppt", ".pptx", ".odp", ".pages", ".wpd"}
IMAGES = {".png", ".jpg", ".jpeg", ".heic", ".tif", ".tiff", ".bmp", ".gif", ".webp"}


class DocError(Exception):
    pass


# ---- finding files ---------------------------------------------------------------------------------

def _search_roots() -> list[Path]:
    return [DOCS, ROOT / "uploads", HOME / "Downloads", HOME / "Desktop", HOME / "Documents"]


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def find(name: str) -> Path:
    """A file by full path, exact name, or part of its name (newest match wins)."""
    p = Path(os.path.expanduser(name or ""))
    if p.is_absolute() and p.exists():
        return p
    want = (name or "").strip().lower()
    wk = _key(want)
    if not want:
        raise DocError("Which file? Give its name.")
    hits = []
    for root in _search_roots():
        if not root.exists():
            continue
        depth_ok = root in (DOCS, ROOT / "uploads")
        it = root.rglob("*") if depth_ok else [x for x in root.glob("*")] + [x for x in root.glob("*/*")]
        for f in it:
            try:
                if f.is_file() and not f.name.startswith((".", "~$")) and "node_modules" not in f.parts:
                    n, st = _key(f.name), _key(f.stem)
                    if n == wk or (wk and (wk in n or wk in st)):
                        hits.append(f)
            except OSError:
                pass
    if not hits:
        raise DocError(f"Couldn't find a file called “{name}” in Downloads, Desktop, Documents or your Jarvis folder → documents.")
    exact = [h for h in hits if _key(h.name) == wk or _key(h.stem) == wk]
    return max(exact or hits, key=lambda f: f.stat().st_mtime)


def list_files() -> list[dict]:
    DOCS.mkdir(exist_ok=True)
    out = []
    for f in sorted(DOCS.rglob("*"), key=lambda f: -f.stat().st_mtime):
        if f.is_file() and not f.name.startswith(".") and SIG_IN not in f.parents:
            out.append({"file": str(f.relative_to(DOCS)), "kb": round(f.stat().st_size / 1024), "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))})
    return out[:60]


def _out(src: Path, label: str, ext: str, folder: Path | None = None) -> Path:
    folder = folder or src.parent
    base = f"{src.stem} ({label})" if label else src.stem
    p = folder / f"{base}{ext}"
    i = 2
    while p.exists():
        p = folder / f"{base} {i}{ext}"
        i += 1
    return p


def _safe_name(title: str) -> str:
    return re.sub(r"[^\w\-. ()&,]", "", title).strip()[:90] or "Document"


# ---- reading ---------------------------------------------------------------------------------------

def read_text(name: str, max_chars: int = 20000) -> dict:
    f = find(name)
    ext = f.suffix.lower()
    if ext == ".pdf":
        import pymupdf as fitz
        doc = fitz.open(f)
        txt = "\n\n".join(f"[page {i + 1}]\n{p.get_text()}" for i, p in enumerate(doc))
        info = {"pages": doc.page_count, "has_form_fields": any(True for p in doc for _ in p.widgets())}
    elif ext == ".docx":
        import docx
        d = docx.Document(f)
        txt = "\n".join(p.text for p in d.paragraphs)
        for t in d.tables:
            for r in t.rows:
                txt += "\n" + " | ".join(c.text for c in r.cells)
        info = {"paragraphs": len(d.paragraphs), "tables": len(d.tables)}
    elif ext in (".txt", ".md", ".csv"):
        txt, info = f.read_text(errors="ignore"), {}
    else:
        tmp = convert(str(f), "pdf", keep=False)
        return {**read_text(tmp["path"], max_chars), "file": str(f)}
    return {"file": str(f), **info, "text": txt[:max_chars], "truncated": len(txt) > max_chars}


# ---- converting ------------------------------------------------------------------------------------

def _soffice() -> Path | None:
    return next((p for p in SOFFICE if p.exists()), None) or (Path(shutil.which("soffice")) if shutil.which("soffice") else None)


def _osa(script: str, timeout: int = 180) -> None:
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise DocError(f"Microsoft Office couldn't do it: {r.stderr.strip()[:200]}")


_SANDBOX_IDS = {"Microsoft Word": "com.microsoft.Word", "Microsoft Excel": "com.microsoft.Excel",
                "Microsoft PowerPoint": "com.microsoft.Powerpoint"}


def _office_sandbox(app: str) -> Path | None:
    """The Office app's own Documents folder, where it can open and save files without asking permission."""
    try:
        d = Path.home() / "Library" / "Containers" / _SANDBOX_IDS[app] / "Data" / "Documents" / "Jarvis conversions"
        d.mkdir(parents=True, exist_ok=True)
        probe = d / ".jarvis-write-test"
        probe.write_text("ok")
        probe.unlink()
        return d
    except Exception:
        return None


def _office_convert(app: str, src: Path, dst: Path) -> str:
    s, d = str(src).replace('"', '\\"'), str(dst).replace('"', '\\"')
    if app == "Microsoft Word":
        _osa(f'''tell application "Microsoft Word"
            set theDoc to open file name (POSIX file "{s}" as string) with read only
            save as theDoc file name (POSIX file "{d}" as string) file format format PDF
            close theDoc saving no
        end tell''')
    elif app == "Microsoft Excel":
        _osa(f'''tell application "Microsoft Excel"
            set wb to open workbook workbook file name (POSIX file "{s}" as string) with read only
            save workbook as wb filename (POSIX file "{d}" as string) file format PDF file format
            close wb saving no
        end tell''')
    else:
        _osa(f'''tell application "Microsoft PowerPoint"
            open (POSIX file "{s}" as string)
            set p to active presentation
            save p in (POSIX file "{d}" as string) as save as PDF
            close p
        end tell''')
    return app


def _app_running(app: str) -> bool:
    try:
        return subprocess.run(["pgrep", "-x", app], capture_output=True, timeout=5).returncode == 0
    except Exception:
        return True                                   # unsure → never close it


def _quit_app_later(app: str, idle: int = 90) -> None:
    """Quits an Office app Jarvis opened, once no Jarvis conversion has used it for `idle` seconds (so a batch of
    PDFs doesn't open and close Word over and over). __OWNER__'s own documents are never touched: it only quits when
    no document is open."""
    import threading
    _quit_app_later.last = time.time()

    def go():
        time.sleep(idle)
        if time.time() - getattr(_quit_app_later, "last", 0) < idle - 1:
            return
        try:
            subprocess.run(["osascript", "-e", f'''tell application "{app}"
                if (count of documents) is 0 then quit saving no
            end tell'''], capture_output=True, text=True, timeout=30)
        except Exception:
            pass
    threading.Thread(target=go, daemon=True).start()


def _office_close_leftovers(app: str) -> None:
    """Closes any Jarvis conversion copy (named jarvis-…) still open in Word after an error, without saving."""
    if app != "Microsoft Word":
        return
    try:
        subprocess.run(["osascript", "-e", '''tell application "Microsoft Word"
            repeat with d in (documents whose name starts with "jarvis-")
                close d saving no
            end repeat
        end tell'''], capture_output=True, text=True, timeout=30)
    except Exception:
        pass


def _office_to_pdf(src: Path, dst: Path, engine: str | None = None) -> str:
    # Oct 25: the Career Agent's resume PDFs ask for engine="libreoffice" — copying files into Word's own folder makes
    # macOS ask '"python3.11" would like to access data from other apps'. Everything else keeps using Word as before
    # (LibreOffice only when Word isn't installed).
    so = _soffice()
    if so and (engine == "libreoffice" or sys.platform != "darwin" or not Path("/Applications/Microsoft Word.app").exists()):
        with tempfile.TemporaryDirectory() as td:
            prof = Path(tempfile.gettempdir()) / "jarvis-libreoffice-profile"   # Oct 25: its own settings, so it works even if __OWNER__ has LibreOffice open
            r = subprocess.run([str(so), f"-env:UserInstallation={prof.as_uri()}", "--headless", "--norestore",
                                "--convert-to", "pdf", "--outdir", td, str(src)],
                               capture_output=True, text=True, timeout=240)
            made = Path(td) / (src.stem + ".pdf")
            if not made.exists():
                raise DocError(f"LibreOffice couldn't convert it: {(r.stderr or r.stdout).strip()[:200]}")
            shutil.move(str(made), dst)
        return "LibreOffice"
    ext = src.suffix.lower()
    if sys.platform != "darwin":
        raise DocError("Turning Office files into PDFs needs LibreOffice (free, libreoffice.org) on this computer.")
    # Oct 24: Microsoft Office on a Mac is "sandboxed" — it asks permission (Grant File Access) for every file outside
    # its own folder. So the file is copied INTO the Office app's own folder, converted there (no prompt), and the PDF
    # is moved to where it belongs. The original file is never opened in Office.
    app = ("Microsoft Word" if ext in (".doc", ".docx", ".rtf", ".txt", ".odt") else
           "Microsoft Excel" if ext in (".xls", ".xlsx", ".csv") else
           "Microsoft PowerPoint" if ext in (".ppt", ".pptx") else None)
    if app:
        # Oct 24 (2nd fix): Word got several resumes at once, a conversion in its own folder failed, and the old
        # "convert in place" fallback made Word ask Grant File Access for each original file. Now: one conversion at a
        # time (a lock shared by every Jarvis process), up to 3 tries in Office's own folder, any leftover Jarvis
        # window closed after a failure — and NEVER the original file, so the permission box can't appear. If it
        # still fails, the error goes back (the "resume PDFs" step retries later).
        box = _office_sandbox(app)
        if not box:
            raise DocError(f"Couldn't use {app}'s own folder for the conversion — nothing was opened.")
        import fcntl
        last = None
        with open(Path(tempfile.gettempdir()) / "jarvis-office.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            was_open = _app_running(app)          # Oct 24: if Jarvis opened Word itself, it closes it again after
            try:
                for attempt in range(3):
                    tag = uuid.uuid4().hex[:8]
                    tmp_src, tmp_pdf = box / f"jarvis-{tag}{ext}", box / f"jarvis-{tag}.pdf"
                    try:
                        shutil.copy2(src, tmp_src)
                        used = _office_convert(app, tmp_src, tmp_pdf)
                        if tmp_pdf.exists():
                            shutil.move(str(tmp_pdf), dst)
                            return used
                        last = DocError(f"{app} didn't produce the PDF.")
                    except Exception as e:
                        last = e
                        _office_close_leftovers(app)
                    finally:
                        for t in (tmp_src, tmp_pdf):
                            try:
                                t.unlink()
                            except Exception:
                                pass
                    time.sleep(3 + attempt * 4)
            finally:
                if not was_open:
                    _quit_app_later(app)
                fcntl.flock(lock, fcntl.LOCK_UN)
        raise DocError(f"{app} couldn't make the PDF right now ({str(last)[:120]}) — it will be tried again.")
    s, d = str(src).replace('"', '\\"'), str(dst).replace('"', '\\"')
    if ext in (".doc", ".docx", ".rtf", ".txt", ".odt"):
        _osa(f'''tell application "Microsoft Word"
            set theDoc to open file name (POSIX file "{s}" as string) with read only
            save as theDoc file name (POSIX file "{d}" as string) file format format PDF
            close theDoc saving no
        end tell''')
        return "Microsoft Word"
    if ext in (".xls", ".xlsx", ".csv"):
        _osa(f'''tell application "Microsoft Excel"
            set wb to open workbook workbook file name (POSIX file "{s}" as string) with read only
            save workbook as wb filename (POSIX file "{d}" as string) file format PDF file format
            close wb saving no
        end tell''')
        return "Microsoft Excel"
    if ext in (".ppt", ".pptx"):
        _osa(f'''tell application "Microsoft PowerPoint"
            open (POSIX file "{s}" as string)
            set p to active presentation
            save p in (POSIX file "{d}" as string) as save as PDF
            close p
        end tell''')
        return "Microsoft PowerPoint"
    if ext == ".pages":
        _osa(f'''tell application "Pages"
            set theDoc to open (POSIX file "{s}")
            export theDoc to (POSIX file "{d}") as PDF
            close theDoc saving no
        end tell''')
        return "Pages"
    raise DocError(f"Can't turn a {ext} file into a PDF without LibreOffice. Install it (free) and try again.")


def convert(name: str, to: str, keep: bool = True, engine: str | None = None) -> dict:
    """to: pdf, docx, png (one image per page), txt."""
    src = find(name)
    ext, to = src.suffix.lower(), to.lower().lstrip(".")
    if to == "word":
        to = "docx"
    folder = None if keep else Path(tempfile.mkdtemp())
    if to == "pdf":
        dst = _out(src, "", ".pdf", folder) if src.suffix.lower() != ".pdf" else None
        if ext == ".pdf":
            raise DocError("That file is already a PDF.")
        if ext in IMAGES:
            from PIL import Image
            try:
                import pillow_heif  # noqa: F401  (optional: iPhone HEIC photos)
                pillow_heif.register_heif_opener()
            except Exception:
                pass
            Image.open(src).convert("RGB").save(dst, "PDF", resolution=150)
            how = "Pillow"
        elif ext in OFFICE_IN:
            how = _office_to_pdf(src, dst, engine)
        else:
            raise DocError(f"I don't know how to turn a {ext} file into a PDF.")
        return {"path": str(dst), "made_with": how}
    if to == "docx":
        if ext == ".pdf":
            from pdf2docx import Converter
            dst = _out(src, "", ".docx", folder)
            cv = Converter(str(src))
            try:
                cv.convert(str(dst))
            finally:
                cv.close()
            return {"path": str(dst), "made_with": "pdf2docx",
                    "note": "PDF → Word keeps the text, tables and layout as closely as possible; check complex layouts."}
        so = _soffice()
        if ext in (".doc", ".rtf", ".odt", ".txt", ".pages") and so:
            with tempfile.TemporaryDirectory() as td:
                subprocess.run([str(so), "--headless", "--convert-to", "docx", "--outdir", td, str(src)], capture_output=True, timeout=240)
                made = Path(td) / (src.stem + ".docx")
                if not made.exists():
                    raise DocError("LibreOffice couldn't convert it to Word.")
                dst = _out(src, "", ".docx", folder)
                shutil.move(str(made), dst)
            return {"path": str(dst), "made_with": "LibreOffice"}
        raise DocError("Turning that into Word needs LibreOffice (free) — or ask for a PDF instead.")
    if to in ("png", "jpg", "images"):
        import pymupdf as fitz
        pdf = src if ext == ".pdf" else Path(convert(str(src), "pdf", keep=False)["path"])
        doc = fitz.open(pdf)
        outs = []
        for i, page in enumerate(doc):
            p = _out(src, f"page {i + 1}", ".png")
            page.get_pixmap(dpi=150).save(p)
            outs.append(str(p))
        return {"paths": outs}
    if to == "txt":
        t = read_text(str(src), 10_000_000)["text"]
        dst = _out(src, "", ".txt", folder)
        dst.write_text(t)
        return {"path": str(dst)}
    raise DocError("I can convert to: pdf, docx (Word), png (page images) or txt.")


# ---- PDF tools -------------------------------------------------------------------------------------

def _as_pdf(f: Path) -> Path:
    return f if f.suffix.lower() == ".pdf" else Path(convert(str(f), "pdf", keep=False)["path"])


def combine(names: list[str], output_name: str = "") -> dict:
    import pymupdf as fitz
    files = [find(n) for n in names]
    if len(files) < 2:
        raise DocError("Give at least two files to combine.")
    out = fitz.open()
    for f in files:
        out.insert_pdf(fitz.open(_as_pdf(f)))
    dst = _out(files[0].with_name(_safe_name(output_name) + ".pdf") if output_name else files[0], "" if output_name else "combined", ".pdf")
    out.save(dst)
    return {"path": str(dst), "pages": out.page_count, "order": [f.name for f in files]}


def _pages(spec: str, n: int) -> list[int]:
    out = []
    for part in re.split(r"[,\s]+", spec or ""):
        if not part:
            continue
        a, _, b = part.partition("-")
        lo, hi = int(a), int(b or a)
        out += [i for i in range(lo, hi + 1) if 1 <= i <= n]
    return out


def extract_pages(name: str, pages: str) -> dict:
    import pymupdf as fitz
    src = find(name)
    doc = fitz.open(_as_pdf(src))
    keep = _pages(pages, doc.page_count)
    if not keep:
        raise DocError(f"No valid pages in “{pages}” (the file has {doc.page_count}).")
    out = fitz.open()
    for p in keep:
        out.insert_pdf(doc, from_page=p - 1, to_page=p - 1)
    dst = _out(src, f"pages {pages}", ".pdf")
    out.save(dst)
    return {"path": str(dst), "pages": keep}


def form_fields(name: str) -> dict:
    import pymupdf as fitz
    src = find(name)
    doc = fitz.open(_as_pdf(src))
    fields = []
    for i, page in enumerate(doc):
        for w in page.widgets():
            fields.append({"page": i + 1, "name": w.field_name, "type": w.field_type_string, "value": w.field_value,
                           "label_nearby": page.get_textbox(fitz.Rect(w.rect.x0 - 160, w.rect.y0 - 14, w.rect.x0, w.rect.y1)).strip()[:60],
                           "choices": w.choice_values or None})
    return {"file": str(src), "fields": fields,
            "note": "No fillable fields — fill it by placing text instead (place_text)." if not fields else ""}


def fill_form(name: str, values: dict) -> dict:
    import pymupdf as fitz
    src = find(name)
    doc = fitz.open(_as_pdf(src))
    done, missing = [], set(values)
    for page in doc:
        for w in page.widgets():
            if w.field_name in values:
                v = values[w.field_name]
                if w.field_type_string == "CheckBox":
                    w.field_value = w.on_state() if str(v).lower() in ("true", "yes", "1", "x", "on", "checked") else "Off"
                else:
                    w.field_value = str(v)
                w.update()
                done.append(w.field_name)
                missing.discard(w.field_name)
    dst = _out(src, "filled", ".pdf")
    doc.save(dst)
    return {"path": str(dst), "filled": done, "not_found": sorted(missing)}


def place_text(name: str, items: list[dict]) -> dict:
    """items: [{page, text, x_in, y_in, size}] — inches from the top-left corner."""
    import pymupdf as fitz
    src = find(name)
    doc = fitz.open(_as_pdf(src))
    for it in items:
        page = doc[int(it.get("page", 1)) - 1]
        page.insert_text((float(it["x_in"]) * 72, float(it["y_in"]) * 72), str(it["text"]), fontsize=float(it.get("size", 11)), fontname="helv")
    dst = _out(src, "filled", ".pdf")
    doc.save(dst)
    return {"path": str(dst)}


# ---- creating & reformatting -----------------------------------------------------------------------

def _styles(d) -> None:
    from docx.shared import Pt, RGBColor
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(11)
    st.paragraph_format.space_after, st.paragraph_format.line_spacing = Pt(6), 1.15
    for name, size in (("Title", 22), ("Heading 1", 15), ("Heading 2", 12.5), ("Heading 3", 11.5)):
        s = d.styles[name]
        s.font.name, s.font.size, s.font.bold = "Calibri", Pt(size), True
        s.font.color.rgb = RGBColor(0x1F, 0x2A, 0x44)
        s.paragraph_format.space_before, s.paragraph_format.space_after = Pt(12 if name != "Title" else 0), Pt(6)
    for sec in d.sections:
        from docx.shared import Inches
        sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Inches(1)


def _page_numbers(d) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    for sec in d.sections:
        p = sec.footer.paragraphs[0] if sec.footer.paragraphs else sec.footer.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.text = ""
        run = p.add_run()
        for tag, txt in (("begin", None), (None, "PAGE"), ("end", None)):
            if tag:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), tag)
            else:
                el = OxmlElement("w:instrText")
                el.set(qn("xml:space"), "preserve")
                el.text = txt
            run._r.append(el)


def _inline(par, text: str) -> None:
    for i, chunk in enumerate(re.split(r"(\*\*[^*]+\*\*)", text)):
        if chunk.startswith("**") and chunk.endswith("**"):
            par.add_run(chunk[2:-2]).bold = True
        elif chunk:
            par.add_run(chunk)


def create(title: str, body: str, file_name: str = "", signature_line: bool = False, page_numbers: bool = True) -> dict:
    """body: simple markdown — # / ## / ### headings, '- ' bullets, '1. ' numbered, **bold**, '| a | b |' tables,
    blank line between paragraphs. Saves Word + PDF in your Jarvis folder → documents."""
    import docx
    from docx.shared import Pt
    d = docx.Document()
    _styles(d)
    if title:
        d.add_paragraph(title, style="Title")
    lines = (body or "").splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip():
            i += 1
            continue
        if ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            if rows:
                t = d.add_table(rows=len(rows), cols=max(len(r) for r in rows))
                t.style = "Table Grid"
                for r, row in enumerate(rows):
                    for c, val in enumerate(row):
                        cell = t.cell(r, c)
                        cell.text = ""
                        _inline(cell.paragraphs[0], val)
                        if r == 0:
                            for run in cell.paragraphs[0].runs:
                                run.bold = True
            continue
        m = re.match(r"^(#{1,3})\s+(.*)", ln)
        if m:
            d.add_paragraph(m.group(2), style=f"Heading {len(m.group(1))}")
        elif re.match(r"^\s*[-*•]\s+", ln):
            _inline(d.add_paragraph(style="List Bullet"), re.sub(r"^\s*[-*•]\s+", "", ln))
        elif re.match(r"^\s*\d+[.)]\s+", ln):
            _inline(d.add_paragraph(style="List Number"), re.sub(r"^\s*\d+[.)]\s+", "", ln))
        else:
            _inline(d.add_paragraph(), ln)
        i += 1
    if signature_line:
        d.add_paragraph()
        d.add_paragraph()
        p = d.add_paragraph("_______________________________          Date: ____________________")
        p.paragraph_format.space_after = Pt(0)
        d.add_paragraph("Signature")
    if page_numbers:
        _page_numbers(d)
    DOCS.mkdir(exist_ok=True)
    stem = _safe_name(file_name or title)
    dst = _out(DOCS / f"{stem}.docx", "", ".docx")
    d.save(dst)
    out = {"word": str(dst)}
    try:
        out["pdf"] = convert(str(dst), "pdf")["path"]
    except Exception as e:
        out["pdf_error"] = str(e)[:200]
    return out


def reformat(name: str, title: str = "", page_numbers: bool = True) -> dict:
    """Clean, consistent formatting for a Word document: one font, even spacing, real headings, 1-inch margins,
    page numbers. The wording is not changed. Saves '(clean)' Word + PDF next to the original."""
    import docx
    src = original = find(name)
    if src.suffix.lower() != ".docx":
        if src.suffix.lower() == ".pdf":
            src = Path(convert(str(src), "docx")["path"])
        elif src.suffix.lower() in (".doc", ".rtf", ".odt", ".txt", ".pages"):
            src = Path(convert(str(src), "docx")["path"])
        else:
            raise DocError("Reformatting works on Word documents (and PDFs, which are turned into Word first).")
    d = docx.Document(src)
    _styles(d)
    for p in d.paragraphs:
        txt = p.text.strip()
        if not txt:
            continue
        sname = p.style.name if p.style is not None else "Normal"
        if sname.startswith(("Heading", "Title", "List")):
            pass
        elif (len(txt) < 70 and not txt.endswith((".", ",", ";", ":")) and p.runs and all(r.bold for r in p.runs if r.text.strip())) \
                or (len(txt) < 60 and txt.isupper() and len(txt.split()) <= 8):
            p.style = d.styles["Heading 2"]
            if txt.isupper():
                for r in p.runs:
                    r.text = r.text.title()
        else:
            p.style = d.styles["Normal"]
        for r in p.runs:
            r.font.name = None
            r.font.size = None
            r.font.color.rgb = None
            r.font.highlight_color = None
        pf = p.paragraph_format
        pf.first_line_indent = None
        pf.left_indent = None if not sname.startswith("List") else pf.left_indent
        pf.space_before = pf.space_after = pf.line_spacing = None
    if title:
        first = d.paragraphs[0] if d.paragraphs else d.add_paragraph()
        first.insert_paragraph_before(title, style="Title")
    if page_numbers:
        _page_numbers(d)
    dst = _out(original, "clean", ".docx")
    d.save(dst)
    out = {"word": str(dst), "note": "Wording unchanged; fonts, spacing, headings, margins and page numbers cleaned up."}
    try:
        out["pdf"] = convert(str(dst), "pdf")["path"]
    except Exception as e:
        out["pdf_error"] = str(e)[:200]
    return out


# ---- signatures ------------------------------------------------------------------------------------

def signature_status() -> dict:
    if SIG.exists():
        return {"ready": True, "saved": time.strftime("%Y-%m-%d", time.localtime(SIG.stat().st_mtime))}
    photos = [f for f in SIG_IN.glob("*") if f.suffix.lower() in IMAGES and not f.name.startswith("Your saved signature")] if SIG_IN.exists() else []
    return {"ready": False, "photos_waiting": [f.name for f in photos],
            "how": "Sign your name in black or dark blue pen on plain white paper, take a straight-on photo, and put it "
                   "in your Jarvis folder → documents → signature. Then ask Jarvis to set up your signature."}


def setup_signature(threshold: int = 0) -> dict:
    """Turns the newest photo in documents/signature into a clean transparent signature (data/signature/)."""
    from PIL import Image, ImageFilter, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except Exception:
        pass
    photos = sorted([f for f in SIG_IN.glob("*") if f.suffix.lower() in IMAGES and not f.name.startswith("Your saved signature")],
                    key=lambda f: -f.stat().st_mtime) if SIG_IN.exists() else []   # never re-process our own preview
    if not photos:
        raise DocError(signature_status()["how"])
    color = ImageOps.exif_transpose(Image.open(photos[0])).convert("RGB")
    color.thumbnail((2400, 2400))
    im = color.convert("L")
    bg = im.filter(ImageFilter.GaussianBlur(40))                       # even out shadows / uneven lighting
    import numpy as np
    a = np.asarray(im, dtype=np.float32)
    b = np.asarray(bg, dtype=np.float32) + 1
    ratio = np.clip(a / b, 0, 1.2)                                     # ink ≈ well below 1, paper ≈ 1
    cut = (threshold / 255) if threshold else 0.78
    ink = ratio < cut
    # Lined / colored paper: printed rule lines are bluish (or reddish) while pen ink is near-neutral or dark,
    # so drop pixels that are clearly tinted and not very dark.
    # A pixel that's a mix of paper and pen ink gets more neutral the darker it is; a mix of paper and a printed
    # colored rule line stays tinted. So anything noticeably more tinted than an ink/paper mix would be is a line.
    rgb = np.asarray(color, dtype=np.float32)
    tint = rgb.max(axis=2) - rgb.min(axis=2)
    paper_tint = np.asarray(Image.fromarray(np.clip(tint, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(40)), dtype=np.float32)
    f = np.clip((b - a) / np.maximum(b - 25, 1), 0, 1)              # how much of the pixel is "dark stuff"
    expected = paper_tint * (1 - f) + 4 * f
    ink &= ~(tint > expected + 14)
    # clear leftover specks from the removed lines (anything thinner than a pen stroke)
    _m = Image.fromarray((ink * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(5))
    ink &= np.asarray(_m) > 0
    if ink.mean() < 0.0005:
        raise DocError("I couldn't find the signature in that photo — use dark pen on white paper, good light, filling most of the photo.")
    ys, xs = np.where(ink)
    pad = 12
    y0, y1, x0, x1 = max(ys.min() - pad, 0), min(ys.max() + pad, ink.shape[0]), max(xs.min() - pad, 0), min(xs.max() + pad, ink.shape[1])
    from PIL import ImageFilter as _IF
    keep = np.asarray(Image.fromarray((ink * 255).astype(np.uint8)).filter(_IF.GaussianBlur(0.8)), dtype=np.float32) / 255
    alpha = (np.clip((cut - ratio) / 0.18, 0, 1) * keep)[y0:y1, x0:x1]
    rgba = np.zeros((y1 - y0, x1 - x0, 4), dtype=np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2] = 20, 24, 60               # dark blue-black ink
    rgba[..., 3] = (alpha * 255).astype(np.uint8)
    out = Image.fromarray(rgba, "RGBA")
    if out.width > 1000:
        out = out.resize((1000, int(out.height * 1000 / out.width)), Image.LANCZOS)
    SIG.parent.mkdir(parents=True, exist_ok=True)
    out.save(SIG)
    try:
        SIG.chmod(0o600)
    except Exception:
        pass
    preview = DOCS / "signature" / "Your saved signature (preview).png"
    canvas = Image.new("RGB", (out.width + 80, out.height + 80), "white")
    canvas.paste(out, (40, 40), out)
    canvas.save(preview)
    _open(preview)
    return {"ok": True, "from_photo": photos[0].name, "preview": str(preview),
            "note": "Opened a preview. If it looks faint or has smudges, take a new photo (better light) and set it up again."}


def _open(p: Path) -> None:
    try:
        __import__("shared.kit", fromlist=["x"]).open_path(str(p))
    except Exception:
        pass


LABELS = ["authorized signature", "signature of", "sign here", "signature", "signed by", "signed", "x ____"]


def _find_spots(doc) -> list[dict]:
    import pymupdf as fitz
    spots = []
    for pno in range(doc.page_count - 1, -1, -1):
        page = doc[pno]
        for lab in LABELS:
            for r in page.search_for(lab):
                right = page.get_textbox(fitz.Rect(r.x1, r.y0 - 2, min(r.x1 + 260, page.rect.x1), r.y1 + 2))
                if "_" in right or right.strip() in ("", ":"):
                    mode = "right"
                else:
                    mode = "above"
                above_line = any(d.get("rect") and abs(d["rect"].y1 - r.y0) < 18 and d["rect"].width > 60 and d["rect"].height < 3
                                 and d["rect"].x0 - 20 <= r.x0 for d in page.get_drawings())
                if above_line or (page.get_textbox(fitz.Rect(r.x0 - 10, r.y0 - 16, r.x0 + 200, r.y0)).count("_") > 5):
                    mode = "above"
                spots.append({"page": pno, "rect": r, "mode": mode, "label": lab})
            if spots:
                return spots
    return spots


def sign(name: str, page: int | None = None, x_in: float | None = None, y_in: float | None = None,
         width_in: float = 1.9, add_date: bool = True, open_preview: bool = True) -> dict:
    """Places __OWNER__'s signature (and today's date by the 'Date' label) and opens a PREVIEW copy.
    Auto-finds the signature line, or use page + x_in/y_in (inches from the top-left) to place it exactly."""
    import pymupdf as fitz
    if not SIG.exists():
        raise DocError("No signature saved yet. " + signature_status()["how"])
    src = find(name)
    pdf = _as_pdf(src)
    doc = fitz.open(pdf)
    from PIL import Image
    sw, sh = Image.open(SIG).size
    w = width_in * 72
    h = w * sh / sw
    if h > 0.75 * 72:
        h = 0.75 * 72
        w = h * sw / sh
    placed = []
    if x_in is not None and y_in is not None:
        pg = doc[(page or doc.page_count) - 1]
        x, y = x_in * 72, y_in * 72
        rect = fitz.Rect(x, y - h, x + w, y)
        pg.insert_image(rect, filename=str(SIG), keep_proportion=True, overlay=True)
        placed.append({"page": pg.number + 1, "where": f"{x_in}in from left, {y_in}in from top (bottom of signature)"})
    else:
        spots = _find_spots(doc)
        if page:
            spots = [s for s in spots if s["page"] == page - 1] or spots
        if not spots:
            raise DocError("I couldn't find a signature line. Tell me the page and roughly where (e.g. 'page 3, bottom left') "
                           "and I'll place it there.")
        s = spots[0]
        pg, r = doc[s["page"]], s["rect"]
        if s["mode"] == "right":
            rect = fitz.Rect(r.x1 + 6, r.y1 + 3 - h, r.x1 + 6 + w, r.y1 + 3)
        else:
            rect = fitz.Rect(r.x0, r.y0 - 2 - h, r.x0 + w, r.y0 - 2)
        pg.insert_image(rect, filename=str(SIG), keep_proportion=True, overlay=True)
        placed.append({"page": s["page"] + 1, "where": f"by “{s['label']}” ({'to the right' if s['mode'] == 'right' else 'on the line above it'})"})
        if add_date:
            dates = [d for d in pg.search_for("date") if abs(d.y0 - r.y0) < 40 or (d.y0 > r.y0 and d.y0 - r.y0 < 80)]
            if dates:
                d = min(dates, key=lambda d: abs(d.y0 - r.y0) + abs(d.x0 - r.x1) / 10)
                right = pg.get_textbox(fitz.Rect(d.x1, d.y0 - 2, min(d.x1 + 200, pg.rect.x1), d.y1 + 2))
                today = time.strftime("%m/%d/%Y")
                if "_" in right or not right.strip() or right.strip() == ":":
                    pg.insert_text((d.x1 + 10, d.y1 - 1), today, fontsize=11, fontname="helv")
                else:
                    pg.insert_text((d.x0, d.y0 - 4), today, fontsize=11, fontname="helv")
                placed.append({"page": pg.number + 1, "where": f"date {today} by “Date”"})
    dst = _out(src, "signed - PREVIEW", ".pdf")
    doc.save(dst)
    if open_preview:
        _open(dst)
    return {"preview": str(dst), "placed": placed,
            "next": "It's open in Preview. If it looks right, say so and I'll save the final signed copy; if not, tell me "
                    "what to move (e.g. 'a bit higher', 'smaller', 'page 2')."}


def confirm_signed(name: str = "") -> dict:
    """Turns the newest '(signed - PREVIEW)' file into the final '(signed)' copy."""
    cands = []
    for root in _search_roots():
        if root.exists():
            cands += [f for f in root.rglob("*(signed - PREVIEW)*.pdf")] if root in (DOCS, ROOT / "uploads") else \
                     [f for f in root.glob("*(signed - PREVIEW)*.pdf")] + [f for f in root.glob("*/*(signed - PREVIEW)*.pdf")]
    if name:
        cands = [f for f in cands if name.lower() in f.name.lower()] or cands
    if not cands:
        raise DocError("There's no signed preview waiting.")
    prev = max(cands, key=lambda f: f.stat().st_mtime)
    final = prev.with_name(re.sub(r"\(signed - PREVIEW\)( \d+)?", "(signed)", prev.name))
    i = 2
    while final.exists():
        final = prev.with_name(re.sub(r"\(signed - PREVIEW\)( \d+)?", f"(signed) {i}", prev.name))
        i += 1
    prev.rename(final)
    return {"final": str(final)}

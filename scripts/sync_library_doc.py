#!/usr/bin/env python3
"""Rebuild a library document's copies from its markdown (used by Claude after updating the master Claude Doc).

Usage: python3 scripts/sync_library_doc.py jarvis-build-overview
Needs pandoc + LibreOffice (soffice). Makes .html (shown in the dashboard), .docx and .pdf next to the .md and
refreshes the 'updated' time in documents/library/index.json.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shared import doc_library  # noqa: E402

CSS = """body{font-family:-apple-system,Helvetica,Arial,sans-serif;max-width:900px;margin:24px auto;padding:0 18px;line-height:1.55;color:#14202a;font-size:15px}
h1{font-size:26px}h2{font-size:20px;margin-top:34px;border-bottom:1px solid #d8e2ea;padding-bottom:6px}
table{border-collapse:collapse;width:100%;font-size:13px;margin:10px 0;display:block;overflow-x:auto}
th,td{border:1px solid #cfd9e1;padding:6px 8px;vertical-align:top;text-align:left}th{background:#eef4f8}
code{background:#f1f4f7;padding:1px 4px;border-radius:3px;font-size:12.5px;word-break:break-word}
li{margin:3px 0}"""

# Oct 24 (__OWNER__): two labelled overviews, both kept up to date — PRIVATE (everything, for him) and PUBLIC (no
# personal info, safe to post). doc_id: (file name, label shown in the Documenter's library, master Claude Doc, aliases)
TITLES = {"jarvis-build-overview": ("JARVIS Build Overview", "JARVIS — PRIVATE Complete Build Overview (for you only)",
                                    "https://claude.ai/artifact/A2pZnRBMB6pL7c3oLzs1Jz",
                                    ["build overview", "jarvis overview", "overview", "build document", "private overview",
                                     "full overview", "comprehensive overview"]),
          "jarvis-case-study-public": ("JARVIS Project Case Study", "JARVIS — PUBLIC Project Case Study (safe to post)",
                                       "https://claude.ai/artifact/XSJQV3GxMztx1mHALpZ7CX",
                                       ["case study", "public overview", "public case study", "linkedin overview",
                                        "linkedin", "public version"])}


def main(doc_id: str) -> None:
    title, label, src, aliases = TITLES[doc_id]
    folder = doc_library.LIB / doc_id
    folder.mkdir(parents=True, exist_ok=True)
    md = folder / f"{title}.md"
    with tempfile.TemporaryDirectory() as t:
        css = Path(t) / "s.css"
        css.write_text(CSS)
        subprocess.run(["pandoc", str(md), "-f", "gfm", "-s", "--metadata", f"title={title}", "-H", "/dev/stdin",
                        "-o", str(folder / f"{title}.html")], input=f"<style>{CSS}</style><meta name='viewport' content='width=device-width,initial-scale=1'>".encode(), check=True)
        subprocess.run(["pandoc", str(md), "-f", "gfm", "-o", str(folder / f"{title}.docx")], check=True)
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", t, str(folder / f"{title}.html")],
                       check=True, capture_output=True)
        shutil.copy(Path(t) / f"{title}.pdf", folder / f"{title}.pdf")
    folder.mkdir(parents=True, exist_ok=True)
    doc_library.register(doc_id, label, title, src, aliases)
    print("synced", [p.name for p in folder.iterdir()])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "jarvis-build-overview")

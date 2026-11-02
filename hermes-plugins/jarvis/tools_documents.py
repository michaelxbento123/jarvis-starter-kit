"""Documents Expert tools. Never changes an original (new copies only) and never sends anything."""
from __future__ import annotations

import json

SCHEMAS = {
    "doc_list": {"name": "doc_list", "description": "Files in __OWNER__'s documents folder (your Jarvis folder → documents), newest first.",
                 "parameters": {"type": "object", "properties": {}}},
    "doc_read": {"name": "doc_read", "description": "Read a document's text (PDF, Word, text; others are converted first). Files are found by name or part of the name in Downloads, Desktop, Documents and the documents folder.",
                 "parameters": {"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]}},
    "doc_convert": {"name": "doc_convert", "description": "Convert a file: to = pdf (from Word, Excel, PowerPoint, Pages, text or a photo), docx (Word, from PDF or old .doc), png (each page as an image) or txt. Saves a new file next to the original.",
                    "parameters": {"type": "object", "properties": {"file": {"type": "string"}, "to": {"type": "string"}}, "required": ["file", "to"]}},
    "doc_combine": {"name": "doc_combine", "description": "Combine several files (PDFs, Word, photos…) into one PDF, in the order given.",
                    "parameters": {"type": "object", "properties": {"files": {"type": "array", "items": {"type": "string"}}, "output_name": {"type": "string"}}, "required": ["files"]}},
    "doc_extract_pages": {"name": "doc_extract_pages", "description": "Copy some pages of a PDF into a new PDF, e.g. pages '1-3,5'.",
                          "parameters": {"type": "object", "properties": {"file": {"type": "string"}, "pages": {"type": "string"}}, "required": ["file", "pages"]}},
    "doc_form_fields": {"name": "doc_form_fields", "description": "List a PDF's fillable form fields (name, type, current value, nearby label, choices).",
                        "parameters": {"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]}},
    "doc_fill_form": {"name": "doc_fill_form", "description": "Fill a PDF's form fields: values = {field name: value} (checkboxes: yes/no). ONLY with information __OWNER__ gave you — never guess personal details. Saves a '(filled)' copy.",
                      "parameters": {"type": "object", "properties": {"file": {"type": "string"}, "values": {"type": "object"}}, "required": ["file", "values"]}},
    "doc_place_text": {"name": "doc_place_text", "description": "Type text onto a PDF without form fields: items = [{page, text, x_in, y_in, size}] (inches from the top-left). Saves a '(filled)' copy.",
                       "parameters": {"type": "object", "properties": {"file": {"type": "string"}, "items": {"type": "array", "items": {"type": "object"}}}, "required": ["file", "items"]}},
    "doc_create": {"name": "doc_create",
                   "description": ("Create a professional document (letter, contract, invoice, cover letter, agreement, form…) as Word + PDF in "
                                   "your Jarvis folder → documents. body is simple markdown: # / ## / ### headings, '- ' bullets, '1. ' "
                                   "numbered, **bold**, '| a | b |' tables, blank lines between paragraphs. signature_line adds a signature and date line."),
                   "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "body": {"type": "string"}, "file_name": {"type": "string"},
                                                                    "signature_line": {"type": "boolean"}, "page_numbers": {"type": "boolean"}}, "required": ["title", "body"]}},
    "doc_reformat": {"name": "doc_reformat", "description": "Clean up a Word document (or PDF, turned into Word first): one font, even spacing, real headings, 1-inch margins, page numbers. Wording unchanged. Saves '(clean)' Word + PDF.",
                     "parameters": {"type": "object", "properties": {"file": {"type": "string"}, "title": {"type": "string"}}, "required": ["file"]}},
    "doc_signature_status": {"name": "doc_signature_status", "description": "Is __OWNER__'s signature saved; if not, how to add it.",
                             "parameters": {"type": "object", "properties": {}}},
    "doc_signature_setup": {"name": "doc_signature_setup", "description": "Turn the newest photo in your Jarvis folder → documents → signature into __OWNER__'s clean saved signature, and open a preview. threshold (optional, 150-230) if it came out too faint or too heavy.",
                            "parameters": {"type": "object", "properties": {"threshold": {"type": "integer"}}}},
    "doc_sign": {"name": "doc_sign",
                 "description": ("Place __OWNER__'s signature (and today's date by the 'Date' label) on a document ONLY when he asked to sign it. "
                                 "Finds the signature line automatically, or give page and x_in/y_in (inches from the top-left, the bottom of the "
                                 "signature) to place it exactly; width_in to resize (default 1.9). Makes a '(signed - PREVIEW)' PDF and opens it "
                                 "in Preview — nothing is final until doc_sign_confirm."),
                 "parameters": {"type": "object", "properties": {"file": {"type": "string"}, "page": {"type": "integer"}, "x_in": {"type": "number"},
                                                                  "y_in": {"type": "number"}, "width_in": {"type": "number"}, "add_date": {"type": "boolean"}},
                                "required": ["file"]}},
    "storage_status": {"name": "storage_status", "description": "How much space the social page videos (and gameplay footage) use on the Mac, and when the next automatic video cleanup is.",
                       "parameters": {"type": "object", "properties": {}}},
    "doc_sign_confirm": {"name": "doc_sign_confirm", "description": "__OWNER__ said the signed preview looks right: save it as the final '(signed)' PDF.",
                         "parameters": {"type": "object", "properties": {"file": {"type": "string"}}}},
}


def _dt():
    from shared import doc_tools
    return doc_tools


IMPL = {
    "doc_list": lambda a: {"folder": "your Jarvis folder → documents", "files": _dt().list_files()},
    "doc_read": lambda a: _dt().read_text(a["file"]),
    "doc_convert": lambda a: _dt().convert(a["file"], a["to"]),
    "doc_combine": lambda a: _dt().combine(a["files"], a.get("output_name", "")),
    "doc_extract_pages": lambda a: _dt().extract_pages(a["file"], a["pages"]),
    "doc_form_fields": lambda a: _dt().form_fields(a["file"]),
    "doc_fill_form": lambda a: _dt().fill_form(a["file"], a.get("values") or {}),
    "doc_place_text": lambda a: _dt().place_text(a["file"], a.get("items") or []),
    "doc_create": lambda a: _dt().create(a["title"], a["body"], a.get("file_name", ""), bool(a.get("signature_line")), a.get("page_numbers", True) is not False),
    "doc_reformat": lambda a: _dt().reformat(a["file"], a.get("title", "")),
    "doc_signature_status": lambda a: _dt().signature_status(),
    "doc_signature_setup": lambda a: _dt().setup_signature(int(a.get("threshold") or 0)),
    "doc_sign": lambda a: _dt().sign(a["file"], a.get("page"), a.get("x_in"), a.get("y_in"), float(a.get("width_in") or 1.9), a.get("add_date", True) is not False),
    "doc_sign_confirm": lambda a: _dt().confirm_signed(a.get("file", "")),
    "storage_status": lambda a: __import__("shared.storage", fromlist=["x"]).status(),
}


def _w(fn):
    def h(args: dict, **kwargs) -> str:
        try:
            return json.dumps(fn(args or {}), default=str)
        except ImportError as e:
            return json.dumps({"error": f"A document tool isn't installed yet ({e.name}). Restart Jarvis with the Jarvis icon on the Desktop — it installs it automatically."})
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"[:400]})
    return h


HANDLERS = {k: _w(v) for k, v in IMPL.items()}

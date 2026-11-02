"""Jarvis's access to __OWNER__'s lead tracker (data/Lead Tracker.xlsx, made from the kit's blank tracker on first use).

PERMISSIONS (__OWNER__, 2026-10-15): Jarvis may ADD content — new leads, and filling in
cells that are currently EMPTY. Anything that changes or removes existing content
(overwriting a filled cell, deleting a row) is only PROPOSED: it waits on the dashboard
(Real Estate Analyst card) until __OWNER__ approves it.

Safety on every write:
- never write into a formula cell (the sheet's rule: only yellow input cells are typed in)
- refuse while the file is open in Excel (it would overwrite our change on save)
- a timestamped backup copy is made first (data/leads_backups/, last 30 kept)
- written to a temp copy, re-opened and checked (no lost values, formulas, dropdowns,
  sheets), then swapped in; every change logged to logs/leads_changes.jsonl
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
BOOK = Path(os.path.expanduser(os.environ.get("JARVIS_LEADS_FILE", str(ROOT / "data" / "Lead Tracker.xlsx"))))
if not BOOK.exists() and not os.environ.get("JARVIS_LEADS_FILE"):
    # Starter Kit: start from the blank tracker that comes with the kit (formulas and dropdowns ready)
    try:
        import shutil as _sh
        BOOK.parent.mkdir(parents=True, exist_ok=True)
        _sh.copy2(ROOT / "kit" / "Lead Tracker (blank).xlsx", BOOK)
    except Exception:
        pass
SHEET = "Property Tracker"
BACKUPS = ROOT / "data" / "leads_backups"
PENDING = ROOT / "data" / "leads_pending.json"
LOG = ROOT / "logs" / "leads_changes.jsonl"
FIRST_ROW, LAST_ROW = 2, 497          # rows with dropdowns / pre-built formulas (extended from 197 on Oct 24)
ADDED_BY_COL = 37                     # column AK "Added By": "__OWNER__"  or "JARVIS" (Oct 24)


def _mark_added_by(ws, r: int, who: str) -> None:
    """Fill the Added By cell so __OWNER__ can see at a glance who added the lead (blue = JARVIS, gray = __OWNER__)."""
    from openpyxl.styles import PatternFill, Font, Alignment
    c = ws.cell(r, ADDED_BY_COL)
    if not _empty(c.value):
        return
    who = "__OWNER__" if str(who).strip().lower().startswith("owner") else "JARVIS"
    c.value = who
    if who == "JARVIS":
        c.fill, c.font = PatternFill("solid", fgColor="FFBDD7EE"), Font(name="Arial", size=10, bold=True, color="FF1F4E79")
    else:
        c.fill, c.font = PatternFill("solid", fgColor="FFF2F2F2"), Font(name="Arial", size=10, color="FF404040")
    c.alignment = Alignment(horizontal="center", vertical="center")

FIELDS = {   # column -> name used by the agents (input cells only)
    1: "property", 2: "city_county", 3: "property_type", 4: "source", 5: "owner_name", 6: "owner_phone",
    7: "owner_email", 8: "owner_mailing_address", 9: "years_owned", 10: "mortgage_status", 11: "date_contacted",
    12: "status", 13: "units", 14: "asking_price", 15: "gross_scheduled_income", 16: "vacancy_credit_loss",
    17: "other_income", 19: "operating_expenses", 22: "down_payment_pct", 25: "interest_rate",
    26: "amortization_years", 27: "closing_costs", 28: "immediate_repairs", 29: "initial_reserves",
    35: "buyer_assigned", 36: "notes"}
CALCULATED = {18: "effective_gross_income", 20: "noi", 21: "cap_rate", 23: "down_payment_dollars", 24: "loan_amount",
              30: "total_cash_invested", 31: "annual_debt_service", 32: "annual_cash_flow", 33: "cash_on_cash",
              34: "dscr"}
COL = {v: k for k, v in FIELDS.items()}
CHOICES = {
    "property_type": ["Apartment", "Mobile Home Park", "Retail", "Office", "Industrial", "Self-Storage", "Mixed-Use", "Other"],
    "status": ["New Lead", "Contacted", "Negotiating", "Under Contract", "Dead", "Closed"],
    "mortgage_status": ["Free & Clear", "Financed", "Unknown"],
}
NUMERIC = {"years_owned", "units", "asking_price", "gross_scheduled_income", "vacancy_credit_loss", "other_income",
           "operating_expenses", "down_payment_pct", "interest_rate", "amortization_years", "closing_costs",
           "immediate_repairs", "initial_reserves"}


class LeadsError(Exception):
    pass


def _is_formula(v) -> bool:
    return isinstance(v, str) and v.startswith("=")


def _empty(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _clean(field: str, value):
    if value is None:
        return None
    if field in CHOICES:
        for c in CHOICES[field]:
            if str(value).strip().lower() == c.lower():
                return c
        if field == "property_type":
            v = str(value).lower()
            if "mobile" in v or "rv" in v or "park" in v:
                return "Mobile Home Park"
            if "plex" in v or "apartment" in v or "unit" in v or "multi" in v:
                return "Apartment"
            return "Other"
        raise LeadsError(f"{field} must be one of: {', '.join(CHOICES[field])}")
    if field in NUMERIC:
        try:
            s = str(value).replace("$", "").replace(",", "").replace("%", "").strip()
            n = float(s)
            if field in ("down_payment_pct", "interest_rate") and n > 1:
                n = n / 100          # 25 -> 0.25, as the sheet expects
            return int(n) if n.is_integer() and field not in ("down_payment_pct", "interest_rate") else n
        except ValueError:
            raise LeadsError(f"{field} must be a number (got {value!r})")
    return str(value).strip()


def _holders() -> list[str]:
    """Names of other apps that have the Leads file open right now (empty = free)."""
    try:
        r = subprocess.run(["lsof", "-F", "pc", str(BOOK)], capture_output=True, text=True, timeout=10)
    except Exception:
        return []
    names, pid = [], None
    for line in r.stdout.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("c") and pid != str(os.getpid()):
            name = line[1:]
            # Ignore background readers that never save over the file: the Claude helper workspace on this Mac
            # (com.apple.Virtualization…), Spotlight, Quick Look, backups.
            if any(x in name.lower() for x in ("virtualization", "mds", "quicklook", "backupd", "fileprovider")):
                continue
            names.append(name)
    return sorted(set(names))


def _open_in_excel() -> bool:
    return bool(_holders())


def _load(data_only: bool = False):
    if not BOOK.exists():
        raise LeadsError(f"Can't find the tracker at {BOOK}")
    return openpyxl.load_workbook(BOOK, data_only=data_only)


def _fingerprint(wb) -> dict:
    ws = wb[SHEET]
    vals = {(c.row, c.column): c.value for row in ws.iter_rows() for c in row if c.value is not None}
    return {"vals": vals, "sheets": wb.sheetnames,
            "dv": sorted((str(d.sqref), d.formula1) for d in ws.data_validations.dataValidation),
            "links": sum(1 for row in ws.iter_rows() for c in row if c.hyperlink)}


def _write(mutate, description: str, allow_changed: set | None = None) -> dict:
    """Apply `mutate(ws)` safely. allow_changed: cells __OWNER__ approved changing/removing."""
    if _open_in_excel():
        apps = _holders()
        if apps:
            who = "Excel" if any("excel" in a.lower() for a in apps) else ", ".join(apps)
            raise LeadsError(f"The Lead Tracker file is still open in {who}. Close that window (or quit {who}) and click again.")
    mtime = BOOK.stat().st_mtime
    wb = _load()
    before = _fingerprint(wb)
    ws = wb[SHEET]
    result = mutate(ws) or {}
    if callable(description):              # Oct 24: the log says what was ACTUALLY done, not what was planned
        description = description(result)
    tmp = BOOK.with_name(f".jarvis-tmp-{uuid.uuid4().hex[:6]}.xlsx")
    try:
        wb.calculation.fullCalcOnLoad = True        # Excel recalculates every formula when opened
    except Exception:
        pass
    wb.save(tmp)
    after = _fingerprint(openpyxl.load_workbook(tmp))
    allow = allow_changed or set()
    lost = [p for p, v in before["vals"].items() if p not in allow and after["vals"].get(p) != v]
    if lost or after["sheets"] != before["sheets"] or after["dv"] != before["dv"] or after["links"] < before["links"]:
        tmp.unlink(missing_ok=True)
        raise LeadsError(f"Safety check failed — nothing was changed (would have altered {len(lost)} existing cell(s)).")
    if BOOK.stat().st_mtime != mtime:
        tmp.unlink(missing_ok=True)
        raise LeadsError("The file changed while I was working on it — nothing was changed. Try again.")
    BACKUPS.mkdir(parents=True, exist_ok=True)
    shutil.copy2(BOOK, BACKUPS / f"Leads-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}.xlsx")
    for old in sorted(BACKUPS.glob("Leads-*.xlsx"))[:-30]:
        old.unlink(missing_ok=True)
    os.replace(tmp, BOOK)
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "change": description, **result}, default=str) + "\n")
    return result


# ---- reading -----------------------------------------------------------------------------

def read(limit: int = 300, query: str | None = None) -> dict:
    wb = _load(data_only=True)
    ws = wb[SHEET]
    rows = []
    for r in range(FIRST_ROW, LAST_ROW + 1):
        if _empty(ws.cell(r, 1).value):
            continue
        rec = {"row": r}
        for c, name in {**FIELDS, **CALCULATED}.items():
            v = ws.cell(r, c).value
            if v is not None:
                rec[name] = v
        if query and query.lower() not in json.dumps(rec, default=str).lower():
            continue
        rows.append(rec)
    nxt = next_empty_row()
    return {"file": BOOK.name, "leads": rows[:limit], "count": len(rows), "next_empty_row": nxt,
            "note": ("Calculated columns (NOI, cap rate, DSCR...) only show after Excel has recalculated the file. "
                     + (f"WARNING: the pre-built formulas in empty rows from {nxt} down point 4 rows too low, so "
                        "calculations for newly added rows will be wrong until __OWNER__ approves the formula repair."
                        if formula_rows_broken() else ""))}


def next_empty_row() -> int:
    ws = _load()[SHEET]
    for r in range(FIRST_ROW, LAST_ROW + 1):
        if all(_empty(ws.cell(r, c).value) for c in FIELDS):
            return r
    return ws.max_row + 1


def _row_broken(ws, r: int) -> bool:
    """True when this row's calculated cells point at a different row's numbers."""
    import re
    for c in CALCULATED:
        for m in re.finditer(r"[A-Z]{1,2}(\d+)", str(ws.cell(r, c).value or "") if _is_formula(ws.cell(r, c).value) else ""):
            if int(m.group(1)) != r:
                return True
    return False


def formula_rows_broken() -> bool:
    ws = _load()[SHEET]
    return any(_row_broken(ws, r) for r in range(FIRST_ROW, LAST_ROW + 1))


# ---- adding (allowed on its own) ---------------------------------------------------------------

def add_lead(fields: dict, added_by: str = "JARVIS") -> dict:
    data = {k: _clean(k, v) for k, v in fields.items() if k in COL and not _empty(v)}
    if not data.get("property"):
        raise LeadsError("A new lead needs at least the property name/address.")
    data.setdefault("status", "New Lead")
    data.setdefault("mortgage_status", "Unknown")     # never guess mortgage status
    existing = read()["leads"]
    dup = [l for l in existing if str(l.get("property", "")).strip().lower() == data["property"].strip().lower()]
    if dup:
        raise LeadsError(f"That property is already in the tracker (row {dup[0]['row']}). Use leads_fill to add to it.")

    def mutate(ws):
        r = next_empty_row()
        skipped = []
        for name, v in data.items():
            cell = ws.cell(r, COL[name])
            if _is_formula(cell.value) or not _empty(cell.value):
                skipped.append(name)
                continue
            cell.value = v
        _mark_added_by(ws, r, added_by)
        return {"row": r, "added": {k: v for k, v in data.items() if k not in skipped}, "skipped": skipped}
    res = _write(mutate, f"added lead {data['property']}")
    out = {**res, "saved": True}
    if _row_broken(_load()[SHEET], res["row"]):
        out["warning"] = ("This row's NOI / cap rate / DSCR formulas point at the wrong row, so its calculations "
                          "will be wrong until __OWNER__ approves the formula repair (now waiting on his dashboard).")
        try:
            propose_formula_repair()
        except LeadsError:
            pass
    return out


def add_leads(items: list[dict]) -> dict:
    """Add several new leads in ONE safe write (one backup). Skips duplicates."""
    existing = read(limit=10000)["leads"]
    have = {str(l.get("property", "")).strip().lower() for l in existing}
    clean = []
    for fields in items:
        data = {k: _clean(k, v) for k, v in fields.items() if k in COL and not _empty(v)}
        if not data.get("property") or data["property"].strip().lower() in have:
            continue
        data.setdefault("status", "New Lead")
        data.setdefault("mortgage_status", "Unknown")
        have.add(data["property"].strip().lower())
        clean.append(data)
    if not clean:
        return {"added": []}

    def mutate(ws):
        added = []
        for data in clean:
            r = next((x for x in range(FIRST_ROW, LAST_ROW + 1)
                      if all(_empty(ws.cell(x, c).value) for c in FIELDS)), None)
            if r is None:
                break
            for name, v in data.items():
                cell = ws.cell(r, COL[name])
                if not _is_formula(cell.value) and _empty(cell.value):
                    cell.value = v
            _mark_added_by(ws, r, "JARVIS")
            added.append({"row": r, "property": data["property"]})
        return {"added": added}
    # Oct 24: on Oct 23 the scan found 15 but only 13 fit (the sheet's prepared rows end at row LAST_ROW) and the
    # log still said "added 15". Now the log records the real number, and a full sheet is flagged to __OWNER__.
    res = _write(mutate, lambda r: f"added {len(r.get('added') or [])} leads (property scan)"
                 + (f"; {len(clean) - len(r.get('added') or [])} found but NOT added — no empty rows left in the sheet (prepared rows end at row {LAST_ROW})"
                    if len(r.get("added") or []) < len(clean) else ""))
    if len(res.get("added") or []) < len(clean):
        res["not_added"] = len(clean) - len(res.get("added") or [])
        try:
            from shared import history
            msg = (f"the Lead Tracker is full: the sheet's prepared rows end at row {LAST_ROW}, so the property scan couldn't add "
                   f"{res['not_added']} new lead(s). Decide whether to add more rows to the sheet.")
            if not any(str(o.get("text", "")).startswith("the Lead Tracker is full") for o in history.open_items()):
                history.open_add(msg, source="Real Estate Analyst")
        except Exception:
            pass
    ws = _load()[SHEET]
    if any(_row_broken(ws, a["row"]) for a in res["added"]):
        try:
            propose_formula_repair()
        except LeadsError:
            pass
    return res


def fill_blanks(row: int, fields: dict, reason: str = "") -> dict:
    """Fill EMPTY input cells of an existing lead. Anything that would overwrite a value
    becomes a proposal for __OWNER__ instead."""
    data = {k: _clean(k, v) for k, v in fields.items() if k in COL and not _empty(v)}
    ws = _load()[SHEET]
    if _empty(ws.cell(row, 1).value):
        raise LeadsError(f"Row {row} has no lead in it.")
    fill, propose = {}, {}
    for name, v in data.items():
        cur = ws.cell(row, COL[name]).value
        if _is_formula(cur):
            continue
        if _empty(cur):
            fill[name] = v
        elif str(cur).strip() != str(v).strip():
            propose[name] = (cur, v)
    out = {"row": row, "filled": {}, "needs_owners_ok": []}
    if fill:
        def mutate(w):
            for name, v in fill.items():
                w.cell(row, COL[name]).value = v
            return {"row": row, "filled": fill}
        out.update(_write(mutate, f"filled blanks in row {row}"))
    for name, (cur, v) in propose.items():
        out["needs_owners_ok"].append(propose_change(row, name, v, reason or "updated information"))
    return out


# ---- changing / removing (__OWNER__'s approval required) ---------------------------------------

def _pending() -> list:
    try:
        return json.loads(PENDING.read_text())
    except Exception:
        return []


def _save_pending(items: list) -> None:
    PENDING.parent.mkdir(exist_ok=True)
    PENDING.write_text(json.dumps(items, indent=1, default=str))


def propose_change(row: int, field: str, new_value, reason: str) -> dict:
    ws = _load()[SHEET]
    if field not in COL:
        raise LeadsError(f"Unknown field {field!r}")
    try:
        from shared import decisions
        prev = decisions.was_rejected(decisions.leads_key(row, field, _clean(field, new_value)))
        if prev:
            raise LeadsError(f"__OWNER__ already rejected this exact change on {prev['ts'][:10]}"
                             + (f" (his reason: {prev['reason']})" if prev.get("reason") else "") + " — don't suggest it again.")
    except LeadsError:
        raise
    except Exception:
        pass
    cur = ws.cell(row, COL[field]).value
    item = {"id": uuid.uuid4().hex[:8], "kind": "change", "row": row, "field": field,
            "property": ws.cell(row, 1).value, "old": cur, "new": _clean(field, new_value), "reason": reason,
            "proposed": time.strftime("%Y-%m-%d %H:%M")}
    _save_pending(_pending() + [item])
    return item


def propose_delete(row: int, reason: str) -> dict:
    ws = _load()[SHEET]
    try:
        from shared import decisions
        prev = decisions.was_rejected(decisions.leads_key(row, "remove", None))
        if prev:
            raise LeadsError(f"__OWNER__ already rejected removing row {row} on {prev['ts'][:10]} — don't suggest it again.")
    except LeadsError:
        raise
    except Exception:
        pass
    if _empty(ws.cell(row, 1).value):
        raise LeadsError(f"Row {row} has no lead in it.")
    item = {"id": uuid.uuid4().hex[:8], "kind": "remove", "row": row, "property": ws.cell(row, 1).value,
            "reason": reason, "proposed": time.strftime("%Y-%m-%d %H:%M")}
    _save_pending(_pending() + [item])
    return item


def propose_formula_repair() -> dict:
    if not formula_rows_broken():
        raise LeadsError("The formulas are already correct.")
    if any(p["kind"] == "formula_repair" for p in _pending()):
        return {"already_proposed": True}
    item = {"id": uuid.uuid4().hex[:8], "kind": "formula_repair", "property": "(empty rows)",
            "reason": ("The pre-built formulas in the empty rows point 4 rows too low (row 110's NOI uses row 114's "
                       "numbers), so any new lead would calculate wrong. This rewrites only those empty rows' formulas "
                       "to use their own row, copied from your existing correct formulas."),
            "proposed": time.strftime("%Y-%m-%d %H:%M")}
    _save_pending(_pending() + [item])
    return item


def pending() -> list:
    return _pending()


def decide(item_id: str, approve: bool, reason: str = "") -> dict:
    items = _pending()
    item = next((p for p in items if p["id"] == item_id), None)
    if not item:
        raise LeadsError("That request isn't pending anymore.")
    if approve:
        _apply(item)
    _save_pending([p for p in items if p["id"] != item_id])
    with open(LOG, "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "decision": "approved" if approve else "rejected",
                            **item}, default=str) + "\n")
    try:
        from shared import decisions
        about = (f"the Lead Tracker row {item.get('row')} ({item.get('property')}): change {item.get('field')} "
                 f"from {item.get('old')!r} to {item.get('new')!r}" if item["kind"] == "change"
                 else f"the Lead Tracker: remove row {item.get('row')} ({item.get('property')})" if item["kind"] == "remove"
                 else "the Lead Tracker: formula repair in the empty rows")
        decisions.record("leads", "approved" if approve else "rejected", about, reason or "",
                         key=decisions.leads_key(item.get("row"), item.get("field") or item["kind"], item.get("new")),
                         suggested_because=item.get("reason", ""))
    except Exception:
        pass
    return {"ok": True, "applied": approve, "item": item}


def _apply(item: dict) -> None:
    row = item.get("row")
    if item["kind"] == "change":
        col = COL[item["field"]]

        def mutate(ws):
            if str(ws.cell(row, 1).value) != str(item["property"]):
                raise LeadsError("The rows moved since this was proposed — nothing was changed.")
            ws.cell(row, col).value = item["new"]
            return {"row": row, "field": item["field"], "old": item["old"], "new": item["new"]}
        _write(mutate, f"approved change row {row} {item['field']}", allow_changed={(row, col)})
    elif item["kind"] == "remove":
        def mutate(ws):
            if str(ws.cell(row, 1).value) != str(item["property"]):
                raise LeadsError("The rows moved since this was proposed — nothing was changed.")
            for c in FIELDS:              # clear the lead's input cells; formulas stay, so the row is reusable
                ws.cell(row, c).value = None
            return {"row": row, "removed": item["property"]}
        _write(mutate, f"approved removal of row {row}", allow_changed={(row, c) for c in FIELDS})
    elif item["kind"] == "formula_repair":
        import re

        def mutate(ws):
            template = {c: ws.cell(FIRST_ROW, c).value for c in CALCULATED}
            fixed, cells = 0, set()
            for r in range(FIRST_ROW, LAST_ROW + 1):
                if not _row_broken(ws, r):
                    continue                       # rows that already calculate correctly are never touched
                for c, f in template.items():
                    cur = ws.cell(r, c).value
                    if not _is_formula(cur):
                        continue
                    new = re.sub(r"([A-Z]{1,2})" + str(FIRST_ROW) + r"\b", lambda m: m.group(1) + str(r), f)
                    if new != cur:
                        ws.cell(r, c).value = new
                        fixed += 1
            return {"formulas_fixed": fixed}
        wb_cells = set()
        ws0 = _load()[SHEET]
        for r in range(FIRST_ROW, LAST_ROW + 1):
            if _row_broken(ws0, r):
                wb_cells |= {(r, c) for c in CALCULATED}
        _write(mutate, "approved formula repair in empty rows", allow_changed=wb_cells)

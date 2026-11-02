import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import type { CSSProperties } from "react";
import { BRIDGE_HTTP } from "./useAgents";

interface Lead {
  row: number;
  property?: string;
  city_county?: string;
  type?: string;
  units?: number | string;
  owner?: string;
  phone?: string;
  email?: string;
  mailing?: string;
  years_owned?: number | string;
  mortgage?: string;
  status?: string;
  date_contacted?: string | null;
  source?: string;
  asking_price?: number | string;
  buyer?: string;
  notes?: string;
  score?: number | null;
  why: string[];
  flood: string;
  listing: string;
  listing_link?: string | null;
  deal: string;
  missing: string[];
  cap_rate?: number;
  dscr?: number;
  noi?: number;
  cash_on_cash?: number;
}

type SortKey = "score" | "row" | "property" | "county" | "type" | "units" | "status" | "flood" | "cap";

const county = (l: Lead) => (l.city_county || "").split(",").slice(1).join(",").replace(/county/i, "").trim() || (l.city_county || "");
const city = (l: Lead) => (l.city_county || "").split(",")[0].trim();

// the Lead Tracker, read-only, refreshed every 15 seconds (it re-reads the file whenever it changes).
export function LeadsViewer({ onClose }: { onClose: () => void }) {
  const [rows, setRows] = useState<Lead[] | null>(null);
  const [saved, setSaved] = useState("");
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  const [cty, setCty] = useState("All");
  const [typ, setTyp] = useState("All");
  const [sort, setSort] = useState<{ k: SortKey; desc: boolean }>({ k: "score", desc: true });
  const [open, setOpen] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/leads/list`)).json();
      if (!d.ok) {
        setErr(d.message || "Couldn't read the leads file.");
        return;
      }
      setErr("");
      setRows(d.rows);
      setSaved(d.saved);
    } catch {
      setErr("Couldn't reach Jarvis.");
    }
  }, []);

  useEffect(() => {
    load();
    const t = window.setInterval(load, 15000);
    return () => window.clearInterval(t);
  }, [load]);

  const counties = useMemo(() => ["All", ...Array.from(new Set((rows || []).map(county).filter(Boolean))).sort()], [rows]);
  const types = useMemo(() => ["All", ...Array.from(new Set((rows || []).map((l) => l.type || "").filter(Boolean))).sort()], [rows]);

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = (rows || []).filter(
      (l) =>
        (cty === "All" || county(l) === cty) &&
        (typ === "All" || l.type === typ) &&
        (!needle || JSON.stringify(l).toLowerCase().includes(needle)),
    );
    const val = (l: Lead): string | number => {
      switch (sort.k) {
        case "score": return l.score ?? -1;
        case "row": return l.row;
        case "property": return (l.property || "").toLowerCase();
        case "county": return county(l).toLowerCase();
        case "type": return (l.type || "").toLowerCase();
        case "units": return Number(l.units) || 0;
        case "status": return (l.status || "").toLowerCase();
        case "flood": return l.flood;
        case "cap": return l.cap_rate ?? -1;
      }
    };
    return [...list].sort((a, b) => {
      const x = val(a), y = val(b);
      const c = x < y ? -1 : x > y ? 1 : 0;
      return sort.desc ? -c : c;
    });
  }, [rows, q, cty, typ, sort]);

  const phone = usePhone();
  const head = (k: SortKey, label: string, w?: number) => (
    <th
      onClick={() => setSort((s) => ({ k, desc: s.k === k ? !s.desc : k === "score" || k === "cap" || k === "units" }))}
      style={{ ...th, width: w, color: sort.k === k ? "var(--cyan)" : "var(--text-muted-2)" }}
    >
      {label}
      {sort.k === k ? (sort.desc ? " ▾" : " ▴") : ""}
    </th>
  );

  const floodColor = (f: string) => (f === "X" ? "#5be3a0" : f === "unchecked" ? "var(--text-muted-2)" : "#ff8a8a");
  const listColor = (s: string) => (s === "possibly listed" ? "#ffb020" : s === "no listing found" ? "#5be3a0" : "var(--text-muted-2)");

  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 150, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div
        className="jv-modal-box" onClick={(e) => e.stopPropagation()}
        style={{ width: "min(1400px, 96vw)", height: "92vh", background: "rgba(6,20,26,0.97)", border: "1px solid var(--panel-border)", borderRadius: 10, display: "flex", flexDirection: "column", overflow: "hidden" }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: phone ? 8 : 14, padding: phone ? "12px 12px 10px" : "14px 20px", borderBottom: "1px solid var(--panel-border)", flexWrap: phone ? "wrap" : undefined }}>
          <div style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)" }}>LEADS 2026</div>
          <div style={{ fontSize: 11.5, color: "var(--text-muted-2)" }}>
            {rows ? `${shown.length} of ${rows.length} leads` : "Loading…"}
            {saved && !phone ? ` · file last saved ${saved} · refreshes every 15s` : ""}
          </div>
          <div style={{ flex: 1 }} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search address, owner, notes…" style={{ ...inp, ...(phone ? { flexBasis: "100%", order: 5 } : {}) }} />
          <select value={cty} onChange={(e) => setCty(e.target.value)} style={{ ...inp, ...(phone ? { order: 6, flex: 1 } : {}) }}>
            {counties.map((c) => <option key={c}>{c}</option>)}
          </select>
          <select value={typ} onChange={(e) => setTyp(e.target.value)} style={{ ...inp, ...(phone ? { order: 7, flex: 1 } : {}) }}>
            {types.map((c) => <option key={c}>{c}</option>)}
          </select>
          <button className="jv-close" onClick={onClose} style={{ ...inp, cursor: "pointer" }}>✕ Close</button>
        </div>
        {err && <div style={{ padding: "8px 20px", fontSize: 12.5, color: "#ffb020" }}>{err}</div>}
        {phone && (
          <div style={{ flex: 1, overflow: "auto", padding: "4px 12px 16px" }}>
            {shown.map((l) => (
              <div key={l.row} onClick={() => setOpen(open === l.row ? null : l.row)}
                style={{ border: "1px solid rgba(58,214,255,0.2)", borderRadius: 12, padding: "12px 14px", margin: "10px 0", background: open === l.row ? "rgba(58,214,255,0.07)" : "rgba(4,14,18,0.5)" }}>
                <div style={{ display: "flex", gap: 10, alignItems: "baseline" }}>
                  <span style={{ fontSize: 20, fontWeight: 700, color: "var(--text-bright)", minWidth: 34 }}>{l.score ?? "—"}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 15, color: "var(--text-bright)" }}>{l.property}</div>
                    <div style={{ fontSize: 12.5, color: "var(--text-muted-2)" }}>{city(l)} · {county(l)} · row {l.row}</div>
                  </div>
                </div>
                <div style={{ fontSize: 13, color: "var(--text-bright-2)", marginTop: 6, lineHeight: 1.6 }}>
                  {l.type}{l.units ? ` · ${l.units} units` : ""}{l.owner ? ` · ${l.owner}` : ""}
                  <br />
                  <span style={{ color: floodColor(l.flood) }}>Flood: {l.flood === "unchecked" ? "not checked" : l.flood}</span>
                  {" · "}<span style={{ color: listColor(l.listing) }}>{l.listing === "not checked yet" ? "listing not checked" : l.listing}</span>
                  {" · "}{l.cap_rate != null ? `${(l.cap_rate * 100).toFixed(1)}% cap` : "deal needs info"}
                  {l.status ? <> · {l.status}</> : null}
                </div>
                {open === l.row && (
                  <div style={{ marginTop: 10, paddingTop: 10, borderTop: "1px solid rgba(58,214,255,0.15)", fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.7 }}>
                    <Field k="Owner phone" v={l.phone} />
                    <Field k="Owner email" v={l.email} />
                    <Field k="Owner mailing address" v={l.mailing} />
                    <Field k="Years owned" v={l.years_owned} />
                    <Field k="Mortgage" v={l.mortgage} />
                    <Field k="Date contacted" v={l.date_contacted} />
                    <Field k="Asking price" v={l.asking_price != null && l.asking_price !== "" ? `$${Number(l.asking_price).toLocaleString()}` : null} />
                    <Field k="Buyer assigned" v={l.buyer} />
                    <div style={{ marginTop: 6 }}><b>Why this score:</b> {l.why.length ? l.why.join("; ") : "—"}</div>
                    <div><b>Deal numbers:</b> {l.deal || `needs ${l.missing.join(", ")}`}</div>
                    {l.listing_link && <div><a href={l.listing_link} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)" }}>Open the listing</a></div>}
                    {l.notes && <div style={{ color: "var(--text-muted-2)" }}><b>Notes:</b> {l.notes}</div>}
                  </div>
                )}
              </div>
            ))}
            {rows && shown.length === 0 && <div style={{ padding: 20, fontSize: 13, color: "var(--text-muted-2)" }}>No leads match.</div>}
          </div>
        )}
        <div style={{ flex: 1, overflow: "auto", display: phone ? "none" : undefined }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12.5 }}>
            <thead style={{ position: "sticky", top: 0, background: "rgba(6,20,26,1)", zIndex: 1 }}>
              <tr>
                {head("score", "Score", 64)}
                {head("row", "Row", 50)}
                {head("property", "Property")}
                {head("county", "County", 110)}
                {head("type", "Type", 130)}
                {head("units", "Units", 56)}
                <th style={th}>Owner</th>
                {head("status", "Status", 96)}
                {head("flood", "Flood", 70)}
                <th style={{ ...th, width: 120 }}>Listed?</th>
                {head("cap", "Deal", 150)}
              </tr>
            </thead>
            <tbody>
              {shown.map((l) => (
                <Fragment key={l.row}>
                  <tr onClick={() => setOpen(open === l.row ? null : l.row)} style={{ cursor: "pointer", background: open === l.row ? "rgba(58,214,255,0.08)" : undefined }}>
                    <td style={{ ...td, color: "var(--text-bright)", fontWeight: 700 }}>{l.score ?? "—"}</td>
                    <td style={td}>{l.row}</td>
                    <td style={{ ...td, color: "var(--text-bright)" }}>{l.property}<div style={{ fontSize: 11, color: "var(--text-muted-2)" }}>{city(l)}</div></td>
                    <td style={td}>{county(l)}</td>
                    <td style={td}>{l.type}</td>
                    <td style={td}>{l.units ?? ""}</td>
                    <td style={td}>{l.owner}</td>
                    <td style={td}>{l.status}</td>
                    <td style={{ ...td, color: floodColor(l.flood) }}>{l.flood === "unchecked" ? "—" : l.flood}</td>
                    <td style={{ ...td, color: listColor(l.listing) }}>{l.listing === "not checked yet" ? "—" : l.listing}</td>
                    <td style={td}>{l.cap_rate != null ? `${(l.cap_rate * 100).toFixed(1)}% cap` : <span style={{ color: "var(--text-muted-2)" }}>needs info</span>}</td>
                  </tr>
                  {open === l.row && (
                    <tr>
                      <td colSpan={11} style={{ padding: "10px 18px 16px", borderBottom: "1px solid rgba(58,214,255,0.15)", background: "rgba(58,214,255,0.04)" }}>
                        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: "6px 24px", fontSize: 12.5, color: "var(--text-bright-2)" }}>
                          <Field k="Owner phone" v={l.phone} />
                          <Field k="Owner email" v={l.email} />
                          <Field k="Owner mailing address" v={l.mailing} />
                          <Field k="Years owned" v={l.years_owned} />
                          <Field k="Mortgage" v={l.mortgage} />
                          <Field k="Date contacted" v={l.date_contacted} />
                          <Field k="Asking price" v={l.asking_price != null && l.asking_price !== "" ? `$${Number(l.asking_price).toLocaleString()}` : null} />
                          <Field k="Buyer assigned" v={l.buyer} />
                          <Field k="Source" v={l.source} />
                        </div>
                        <div style={{ marginTop: 10, fontSize: 12.5, color: "var(--text-bright-2)", lineHeight: 1.55 }}>
                          <div><b>Why this score:</b> {l.why.length ? l.why.join("; ") : "—"}</div>
                          <div><b>Deal numbers:</b> {l.deal || `needs ${l.missing.join(", ")}`}</div>
                          <div>
                            <b>Listing check:</b> {l.listing}
                            {l.listing_link && (
                              <> — <a href={l.listing_link} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)" }}>open the listing</a></>
                            )}
                          </div>
                          {l.notes && <div style={{ marginTop: 4, color: "var(--text-muted-2)" }}><b>Notes:</b> {l.notes}</div>}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
          {rows && shown.length === 0 && <div style={{ padding: 20, fontSize: 13, color: "var(--text-muted-2)" }}>No leads match.</div>}
        </div>
        <div style={{ padding: "8px 20px", fontSize: 11, color: "var(--text-muted)", borderTop: "1px solid var(--panel-border)" }}>
          View only — nothing here changes your spreadsheet. {phone ? "Tap a lead for details." : "Changes you make in Excel show up here after you save the file. Click a row for details."}
        </div>
      </div>
    </div>
  );
}

function Field({ k, v }: { k: string; v?: string | number | null }) {
  return (
    <div>
      <span style={{ color: "var(--text-muted-2)" }}>{k}: </span>
      {v === null || v === undefined || v === "" ? <span style={{ color: "var(--text-muted)" }}>—</span> : String(v)}
    </div>
  );
}

const th: CSSProperties = { textAlign: "left", padding: "9px 10px", fontSize: 11, letterSpacing: 0.5, fontWeight: 600, borderBottom: "1px solid var(--panel-border)", cursor: "pointer", userSelect: "none", whiteSpace: "nowrap" };
const td: CSSProperties = { padding: "8px 10px", borderBottom: "1px solid rgba(58,214,255,0.08)", color: "var(--text-bright-2)", verticalAlign: "top" };
const inp: CSSProperties = { background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright)", borderRadius: 14, padding: "6px 12px", fontFamily: "var(--font-body)", fontSize: 12 };


function usePhone() {
  const q = "(max-width: 760px)";
  const [m, setM] = useState(() => typeof window !== "undefined" && window.matchMedia(q).matches);
  useEffect(() => {
    const mq = window.matchMedia(q);
    const f = () => setM(mq.matches);
    mq.addEventListener("change", f);
    return () => mq.removeEventListener("change", f);
  }, []);
  return m;
}

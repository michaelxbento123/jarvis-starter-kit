import { useCallback, useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { BRIDGE_HTTP } from "./useAgents";

interface Item {
  id: string;
  kind: "change" | "remove" | "formula_repair";
  row: number | null;
  reason: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  changed: string[];
  still_matches: boolean;
}

const show = (v: unknown) => (v === null || v === undefined || v === "" ? "(blank)" : String(v));

// Before/after view of every change waiting for __OWNER__'s OK on the Lead Tracker.
export function LeadsChanges({ onClose }: { onClose: () => void }) {
  const [items, setItems] = useState<Item[] | null>(null);
  const [fields, setFields] = useState<string[]>([]);
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [talk, setTalk] = useState<Item | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/leads/pending-preview`)).json();
      setItems(d.items);
      setFields(d.fields);
      setLabels(d.labels);
    } catch {
      setMsg("Couldn't reach Jarvis.");
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);

  async function decide(id: string | null, approve: boolean) {
    setBusy(true);
    try {
      const url = id ? "/api/leads/decide" : "/api/leads/decide-all";
      const d = await (await fetch(`${BRIDGE_HTTP}${url}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, approve }) })).json();
      setMsg(d.message || "");
    } catch {
      setMsg("Couldn't reach Jarvis.");
    }
    setBusy(false);
    load();
  }

  const cell = (it: Item, f: string, which: "before" | "after") => {
    const changed = it.changed.includes(f);
    const v = show(it[which][f]);
    if (!changed) return <span style={{ color: "var(--text-bright-2)" }}>{v === "(blank)" ? "" : v}</span>;
    return which === "before" ? (
      <span style={{ color: "#ff8a8a", textDecoration: "line-through", background: "rgba(255,107,107,0.12)", padding: "1px 6px", borderRadius: 4 }}>{v}</span>
    ) : (
      <span style={{ color: "#5be3a0", background: "rgba(91,227,160,0.14)", padding: "1px 6px", borderRadius: 4, fontWeight: 700 }}>{v}</span>
    );
  };

  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 160, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div className="jv-modal-box" onClick={(e) => e.stopPropagation()} style={{ position: "relative", width: "min(1300px, 96vw)", height: "90vh", background: "rgba(6,20,26,0.97)", border: "1px solid var(--panel-border)", borderRadius: 10, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 14, padding: "14px 20px", borderBottom: "1px solid var(--panel-border)" }}>
          <div style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)" }}>CHANGES WAITING FOR YOUR OK — LEADS 2026</div>
          <div style={{ flex: 1 }} />
          {items && items.length > 1 && (
            <>
              <button disabled={busy} style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} onClick={() => decide(null, true)}>✓ Approve all {items.length}</button>
              <button disabled={busy} style={{ ...btn, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.5)" }} onClick={() => decide(null, false)}>✕ Reject all</button>
            </>
          )}
          <button className="jv-close" style={btn} onClick={onClose}>✕ Close</button>
        </div>
        <div style={{ padding: "10px 20px", fontSize: 12.5, color: "var(--text-muted-2)", lineHeight: 1.5 }}>
          Each row shows exactly how that line of your spreadsheet looks now (<span style={{ color: "#ff8a8a" }}>red = what goes away</span>) and after the change (<span style={{ color: "#5be3a0" }}>green = new value</span>). Nothing changes until you approve. A backup copy of the file is saved before every change.
          {msg && <div style={{ marginTop: 6, color: "var(--cyan)" }}>{msg}</div>}
        </div>
        <div style={{ flex: 1, overflow: "auto", padding: "0 20px 20px" }}>
          {items === null && <div style={{ color: "var(--text-muted-2)" }}>Loading…</div>}
          {items && items.length === 0 && <div style={{ color: "var(--text-muted-2)", fontSize: 13 }}>Nothing is waiting — you're all caught up.</div>}
          {items && items.length > 0 && (
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12.5 }}>
              <thead style={{ position: "sticky", top: 0, background: "rgba(6,20,26,1)" }}>
                <tr>
                  <th style={th}>Row</th>
                  <th style={th}></th>
                  {fields.map((f) => <th key={f} style={th}>{labels[f] || f}</th>)}
                  <th style={th}>Your call</th>
                </tr>
              </thead>
              <tbody>
                {items.map((it) =>
                  it.kind === "formula_repair" ? (
                    <tr key={it.id}>
                      <td style={td}>—</td>
                      <td style={td} colSpan={fields.length + 1}>Repair the formulas in the empty rows (no lead data changes). {it.reason}</td>
                      <td style={td}>
                        <Buttons busy={busy} onYes={() => decide(it.id, true)} onNo={() => decide(it.id, false)} />
                        <button style={{ ...btn, marginTop: 6 }} onClick={() => setTalk(it)}>Discuss</button>
                      </td>
                    </tr>
                  ) : (
                    [
                      <tr key={it.id + "b"}>
                        <td style={{ ...td, borderBottom: "none", color: "var(--text-bright)", fontWeight: 700 }} rowSpan={2}>{it.row}</td>
                        <td style={{ ...td, borderBottom: "none", color: "var(--text-muted-2)", fontSize: 11 }}>NOW</td>
                        {fields.map((f) => <td key={f} style={{ ...td, borderBottom: "none" }}>{cell(it, f, "before")}</td>)}
                        <td style={{ ...td, borderBottom: "none" }} rowSpan={2}>
                          {it.still_matches ? <Buttons busy={busy} onYes={() => decide(it.id, true)} onNo={() => decide(it.id, false)} />
                            : <span style={{ color: "#ffb020" }}>The rows moved since this was suggested — reject it.</span>}
                          <button style={{ ...btn, marginTop: 6 }} onClick={() => setTalk(it)}>Discuss</button>
                        </td>
                      </tr>,
                      <tr key={it.id + "a"}>
                        <td style={{ ...td, color: "var(--text-muted-2)", fontSize: 11 }}>AFTER</td>
                        {fields.map((f) => <td key={f} style={td}>{cell(it, f, "after")}</td>)}
                      </tr>,
                      <tr key={it.id + "r"}>
                        <td />
                        <td colSpan={fields.length + 2} style={{ padding: "2px 10px 12px", fontSize: 11.5, color: "var(--text-muted-2)", borderBottom: "1px solid rgba(58,214,255,0.15)" }}>Why: {it.reason}</td>
                      </tr>,
                    ]
                  ),
                )}
              </tbody>
            </table>
          )}
        </div>
        {talk && <Discuss item={talk} onClose={() => { setTalk(null); load(); }} />}
      </div>
    </div>
  );
}

function Discuss({ item, onClose }: { item: Item; onClose: () => void }) {
  const [thread, setThread] = useState<{ q: string; a: string }[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    fetch(`${BRIDGE_HTTP}/api/leads/discuss/${item.id}`).then((r) => r.json()).then((d) => setThread(d.thread || [])).catch(() => {});
  }, [item.id]);
  async function send() {
    const text = q.trim();
    if (!text || busy) return;
    setBusy(true);
    setThread((t) => [...t, { q: text, a: "…thinking (this can take up to a minute)" }]);
    setQ("");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/leads/discuss`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: item.id, question: text }) })).json();
      setThread(d.thread || [...thread, { q: text, a: d.answer }]);
    } catch {
      setThread((t) => [...t.slice(0, -1), { q: text, a: "Couldn't reach Jarvis." }]);
    }
    setBusy(false);
  }
  const what = item.kind === "change" ? `Row ${item.row}: ${item.changed.join(", ")} ${show(item.before[item.changed[0]])} → ${show(item.after[item.changed[0]])}`
    : item.kind === "remove" ? `Remove row ${item.row}` : "Formula repair";
  return (
    <div style={{ position: "absolute", right: 0, top: 0, bottom: 0, width: "min(460px, 92vw)", background: "rgba(4,14,18,0.99)", borderLeft: "1px solid var(--panel-border)", display: "flex", flexDirection: "column", zIndex: 5 }}>
      <div style={{ display: "flex", alignItems: "center", padding: "14px 16px", borderBottom: "1px solid var(--panel-border)", gap: 10 }}>
        <div style={{ flex: 1 }}>
          <div style={{ fontFamily: "var(--font-heading)", fontSize: 11, letterSpacing: 2, color: "var(--cyan)" }}>DISCUSS WITH THE REAL ESTATE ANALYST</div>
          <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 4 }}>{item.before.property ? String(item.before.property) + " · " : ""}{what}</div>
        </div>
        <button style={btn} onClick={onClose}>✕</button>
      </div>
      <div style={{ flex: 1, overflow: "auto", padding: 16, display: "flex", flexDirection: "column", gap: 12 }}>
        {thread.length === 0 && (
          <div style={{ fontSize: 12.5, color: "var(--text-muted-2)", lineHeight: 1.5 }}>
            Ask anything about this change — e.g. "Why is this wrong?", "How many lots does this park really have?", "Put 40 instead." If you ask for a
            different change, the analyst suggests it and it shows up here for your OK.
          </div>
        )}
        {thread.map((t, i) => (
          <div key={i} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <div style={{ alignSelf: "flex-end", maxWidth: "85%", background: "rgba(58,214,255,0.12)", border: "1px solid rgba(58,214,255,0.3)", borderRadius: 10, padding: "8px 11px", fontSize: 12.5, color: "var(--text-bright)" }}>{t.q}</div>
            <div style={{ alignSelf: "flex-start", maxWidth: "92%", background: "rgba(255,255,255,0.04)", border: "1px solid rgba(255,255,255,0.08)", borderRadius: 10, padding: "8px 11px", fontSize: 12.5, color: "var(--text-bright-2)", whiteSpace: "pre-wrap", lineHeight: 1.5 }}>{t.a}</div>
          </div>
        ))}
      </div>
      <div style={{ display: "flex", gap: 8, padding: 12, borderTop: "1px solid var(--panel-border)" }}>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") send(); }}
          placeholder="Ask about this change and press Enter…"
          style={{ flex: 1, background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright)", borderRadius: 14, padding: "8px 12px", fontFamily: "var(--font-body)", fontSize: 12.5 }}
        />
        <button disabled={busy} style={btn} onClick={send}>{busy ? "…" : "Send"}</button>
      </div>
    </div>
  );
}

function Buttons({ busy, onYes, onNo }: { busy: boolean; onYes: () => void; onNo: () => void }) {
  return (
    <div style={{ display: "flex", gap: 6 }}>
      <button disabled={busy} style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} onClick={onYes}>✓</button>
      <button disabled={busy} style={{ ...btn, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.5)" }} onClick={onNo}>✕</button>
    </div>
  );
}

const th: CSSProperties = { textAlign: "left", padding: "9px 10px", fontSize: 11, color: "var(--text-muted-2)", fontWeight: 600, borderBottom: "1px solid var(--panel-border)", whiteSpace: "nowrap" };
const td: CSSProperties = { padding: "7px 10px", borderBottom: "1px solid rgba(58,214,255,0.08)", verticalAlign: "top" };
const btn: CSSProperties = { background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16, padding: "6px 12px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" };

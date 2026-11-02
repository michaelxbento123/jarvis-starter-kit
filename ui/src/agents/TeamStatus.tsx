import { useCallback, useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { BRIDGE_HTTP } from "./useAgents";

export type TeamTab = "now" | "today" | "later";

interface NowRow { key: string; agent: string; working: boolean; what: string; for_min?: number | null }
interface DoneItem { time: string; what: string; result: string; actions: string[] }
interface DoneRow { key: string; agent: string; items: DoneItem[] }
interface LaterRow { time: string; agent: string; what: string }
interface Team { updated: string; now: NowRow[]; today: DoneRow[]; later: LaterRow[]; tomorrow: LaterRow[]; ongoing: { agent: string; what: string }[] }

const TABS: { k: TeamTab; label: string }[] = [
  { k: "now", label: "Working right now" },
  { k: "today", label: "Done today" },
  { k: "later", label: "Rest of today" },
];

// The Documenter's three views of the team: who's working on what, what got done today, what's coming up.
export function TeamStatus({ start, onClose }: { start: TeamTab; onClose: () => void }) {
  const [tab, setTab] = useState<TeamTab>(start);
  const [d, setD] = useState<Team | null>(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await fetch(`${BRIDGE_HTTP}/api/team`);
      const x = r.ok ? await r.json() : null;
      if (!x || !Array.isArray(x.now)) {
        setErr("Jarvis needs a restart to load this window (close the Jarvis window and Terminal, then double-click Jarvis on your Desktop).");
        return;
      }
      setD(x);
      setErr("");
    } catch {
      setErr("Couldn't reach Jarvis.");
    }
  }, []);
  useEffect(() => {
    load();
    const t = window.setInterval(load, 10000);
    return () => window.clearInterval(t);
  }, [load]);

  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 150, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div className="jv-modal-box" onClick={(e) => e.stopPropagation()} style={{ width: "min(980px, 95vw)", height: "88vh", background: "rgba(6,20,26,0.97)", border: "1px solid var(--panel-border)", borderRadius: 10, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "14px 20px", borderBottom: "1px solid var(--panel-border)" }}>
          <div style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)", marginRight: 10 }}>THE TEAM</div>
          {TABS.map((t) => (
            <button key={t.k} onClick={() => setTab(t.k)} style={{ ...pill, ...(tab === t.k ? pillOn : {}) }}>{t.label}</button>
          ))}
          <div style={{ flex: 1 }} />
          <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{d ? `updated ${d.updated} · live` : ""}</span>
          <button className="jv-close" onClick={onClose} style={pill}>✕</button>
        </div>
        {err && <div style={{ padding: "8px 20px", color: "#ffb020", fontSize: 12.5 }}>{err}</div>}
        <div style={{ flex: 1, overflow: "auto", padding: "16px 22px 24px" }}>
          {!d && !err && <div style={{ color: "var(--text-muted-2)" }}>Loading…</div>}

          {d && tab === "now" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {d.now.map((r) => (
                <div key={r.key} style={{ ...rowBox, borderColor: r.working ? "rgba(91,227,160,0.55)" : "rgba(58,214,255,0.15)" }}>
                  <span style={{ width: 9, height: 9, borderRadius: 5, marginTop: 5, flexShrink: 0, background: r.working ? "#5be3a0" : "var(--text-muted)", boxShadow: r.working ? "0 0 8px #5be3a0" : "none" }} />
                  <div style={{ width: 190, flexShrink: 0, color: "var(--text-bright)", fontWeight: 700 }}>{r.agent}</div>
                  <div style={{ flex: 1, color: r.working ? "var(--text-bright-2)" : "var(--text-muted-2)" }}>
                    {r.working ? <b style={{ color: "#5be3a0" }}>WORKING{r.for_min != null ? ` (${r.for_min} min)` : ""} — </b> : null}
                    {r.what}
                  </div>
                </div>
              ))}
            </div>
          )}

          {d && tab === "today" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              {d.today.map((r) => (
                <div key={r.key}>
                  <div style={{ fontFamily: "var(--font-heading)", fontSize: 11, letterSpacing: 1.5, color: "var(--cyan)", marginBottom: 6 }}>
                    {r.agent.toUpperCase()} · {r.items.length ? `${r.items.length} thing${r.items.length > 1 ? "s" : ""} today` : "nothing yet today"}
                  </div>
                  {r.items.map((i, n) => {
                    const id = `${r.key}-${n}`;
                    return (
                      <div key={id} onClick={() => setOpen(open === id ? null : id)} style={{ display: "flex", gap: 12, padding: "5px 0", cursor: i.result ? "pointer" : "default", fontSize: 13, color: "var(--text-bright-2)" }}>
                        <span style={{ width: 46, flexShrink: 0, color: "var(--text-muted-2)" }}>{fmt(i.time)}</span>
                        <div style={{ flex: 1 }}>
                          {i.what}
                          {i.actions.length > 0 && <span style={{ color: "#5be3a0", fontSize: 11.5 }}> · did: {i.actions.join(", ").replace(/_/g, " ")}</span>}
                          {i.result && open !== id && <span style={{ color: "var(--text-muted)", fontSize: 11.5 }}> · click for the result</span>}
                          {i.result && open === id && <div style={{ marginTop: 4, color: "var(--text-muted-2)", fontSize: 12.5, lineHeight: 1.5 }}>{i.result}</div>}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          )}

          {d && tab === "later" && (
            <div>
              <Section title="LATER TODAY">
                {d.later.length === 0 ? <Empty text="Nothing else scheduled today." /> : d.later.map((r, i) => <Line key={i} r={r} />)}
              </Section>
              <Section title="ALL DAY, IN THE BACKGROUND">
                {d.ongoing.map((r, i) => (
                  <div key={i} style={{ display: "flex", gap: 12, padding: "5px 0", fontSize: 13 }}>
                    <span style={{ width: 70, flexShrink: 0, color: "var(--text-muted-2)" }}>ongoing</span>
                    <span style={{ width: 180, flexShrink: 0, color: "var(--text-bright)" }}>{r.agent}</span>
                    <span style={{ color: "var(--text-bright-2)" }}>{r.what}</span>
                  </div>
                ))}
              </Section>
              <Section title="FIRST THING TOMORROW">
                {d.tomorrow.length === 0 ? <Empty text="Nothing scheduled." /> : d.tomorrow.map((r, i) => <Line key={i} r={r} />)}
              </Section>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

const fmt = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  if (Number.isNaN(h)) return hhmm;
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")}${h < 12 ? "a" : "p"}`;
};

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div style={{ marginBottom: 20 }}>
      <div style={{ fontFamily: "var(--font-heading)", fontSize: 11, letterSpacing: 1.5, color: "var(--cyan)", marginBottom: 6 }}>{title}</div>
      {children}
    </div>
  );
}
function Line({ r }: { r: LaterRow }) {
  return (
    <div style={{ display: "flex", gap: 12, padding: "5px 0", fontSize: 13 }}>
      <span style={{ width: 70, flexShrink: 0, color: "var(--text-muted-2)" }}>{r.time}</span>
      <span style={{ width: 180, flexShrink: 0, color: "var(--text-bright)" }}>{r.agent}</span>
      <span style={{ color: "var(--text-bright-2)" }}>{r.what}</span>
    </div>
  );
}
function Empty({ text }: { text: string }) {
  return <div style={{ fontSize: 13, color: "var(--text-muted-2)" }}>{text}</div>;
}

const pill: CSSProperties = { background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright-2)", borderRadius: 16, padding: "6px 13px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" };
const pillOn: CSSProperties = { background: "rgba(58,214,255,0.18)", borderColor: "var(--cyan)", color: "var(--cyan)" };
const rowBox: CSSProperties = { display: "flex", gap: 12, alignItems: "flex-start", padding: "10px 14px", border: "1px solid", borderRadius: 8, fontSize: 13 };

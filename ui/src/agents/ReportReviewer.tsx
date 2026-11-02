import { useCallback, useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { BRIDGE_HTTP } from "./useAgents";

interface Report {
  id: string;
  business: string;
  account: string;
  month: string;
  subject: string;
  body: string;
  status: "ready" | "revising" | "in_gmail" | "discarded";
  note: string | null;
  updated: string;
  versions: number;
  gmail?: { to: string; when: string } | null;
}

// Monthly owner reports: read them here first, send notes to get them rewritten,
// then put the final one in your Gmail Drafts (addressed to you).
export function ReportReviewer({ startId, onClose }: { startId?: string | null; onClose: () => void }) {
  const [reports, setReports] = useState<Report[] | null>(null);
  const [idx, setIdx] = useState(0);
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (keepId?: string | null) => {
    try {
      const r = await fetch(`${BRIDGE_HTTP}/api/ads/reports`);
      const list: Report[] = ((await r.json()).reports ?? []).filter((x: Report) => x.status !== "discarded");
      setReports(list);
      const at = keepId ? list.findIndex((x) => x.id === keepId) : -1;
      setIdx(at >= 0 ? at : 0);
    } catch {
      setReports([]);
      setMsg("Couldn't reach Jarvis to load the reports.");
    }
  }, []);

  useEffect(() => {
    load(startId);
  }, [load, startId]);

  const r = reports && reports.length ? reports[Math.min(idx, reports.length - 1)] : null;

  // While one is being rewritten, refresh so the new version appears on its own.
  useEffect(() => {
    if (r?.status !== "revising") return;
    const t = window.setInterval(() => load(r.id), 5000);
    return () => window.clearInterval(t);
  }, [r?.status, r?.id, load]);

  async function act(kind: "revise" | "to-gmail" | "discard") {
    if (!r) return;
    setBusy(true);
    try {
      const res = await fetch(`${BRIDGE_HTTP}/api/ads/reports/${r.id}/${kind}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(kind === "revise" ? { note } : {}),
      });
      const d = await res.json();
      setMsg(d.message || "");
      if (kind === "revise") setNote("");
      await load(r.id);
    } catch {
      setMsg("Couldn't reach Jarvis — try again.");
    }
    setBusy(false);
  }

  const statusLine =
    r?.status === "revising" ? (
      <span style={{ color: "var(--cyan)" }}>being rewritten with your notes…</span>
    ) : r?.status === "in_gmail" ? (
      <span style={{ color: "#5be3a0" }}>in your Gmail Drafts{r.gmail?.when ? ` (${r.gmail.when})` : ""}</span>
    ) : (
      <span style={{ color: "#ffb020" }}>waiting for your review</span>
    );

  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 150, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div
        className="jv-modal-box" onClick={(e) => e.stopPropagation()}
        style={{
          width: "min(900px, 94vw)",
          height: "min(860px, 92vh)",
          background: "rgba(6,20,26,0.97)",
          border: "1px solid var(--panel-border)",
          borderRadius: 10,
          display: "flex",
          flexDirection: "column",
          overflow: "hidden",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 20px", borderBottom: "1px solid rgba(58,214,255,0.25)" }}>
          <span style={{ fontFamily: "var(--font-heading)", fontSize: 14, letterSpacing: 2, color: "var(--cyan)", fontWeight: 700 }}>
            OWNER REPORTS {reports && reports.length > 0 ? `· ${Math.min(idx, reports.length - 1) + 1} OF ${reports.length}` : ""}
          </span>
          <button className="jv-close" onClick={onClose} style={{ background: "transparent", border: "none", color: "var(--text-muted-2)", cursor: "pointer", fontSize: 18 }}>
            ✕
          </button>
        </div>

        {reports === null ? (
          <div style={{ padding: 30, color: "var(--text-muted-2)" }}>Loading…</div>
        ) : !r ? (
          <div style={{ padding: 30, color: "var(--text-bright-2)", fontSize: 14, lineHeight: 1.6 }}>
            No owner reports yet. The Ads Strategist writes them on the 1st of each month at 10am — or ask Jarvis for one any time
            (“have the ads strategist write this month's owner reports”).
          </div>
        ) : (
          <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", padding: "16px 22px", gap: 12 }}>
            <div>
              <div style={{ fontSize: 17, color: "var(--text-bright)", fontWeight: 700 }}>
                {r.business} — {r.month}
              </div>
              <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 4 }}>
                {statusLine}
                {r.versions > 0 ? ` · version ${r.versions + 1}` : ""}
              </div>
            </div>

            {/* the email itself, as the owner would read it */}
            <div style={{ flex: 1, minHeight: 0, overflowY: "auto", background: "rgba(234,252,255,0.04)", border: "1px solid rgba(58,214,255,0.2)", borderRadius: 8, padding: "16px 20px" }}>
              <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginBottom: 10 }}>
                Subject: <span style={{ color: "var(--text-bright-2)" }}>{r.subject}</span>
              </div>
              <div style={{ fontSize: 14, color: "var(--text-bright-2)", lineHeight: 1.65, whiteSpace: "pre-wrap", opacity: r.status === "revising" ? 0.45 : 1 }}>{r.body}</div>
            </div>

            {r.status === "revising" ? (
              <div style={{ fontSize: 12.5, color: "var(--text-body)" }}>
                Your notes: <span style={{ color: "var(--text-accent)" }}>“{r.note}”</span> — the new version will appear here automatically.
              </div>
            ) : (
              <>
                <textarea
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && note.trim()) act("revise");
                  }}
                  placeholder="Notes for the Ads Strategist, e.g. “shorter”, “lead with the profit number”, “don't mention the brand campaign”"
                  rows={2}
                  style={inputStyle}
                />
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  <button disabled={busy || !note.trim()} onClick={() => act("revise")} style={{ ...btn, opacity: note.trim() ? 1 : 0.5, background: note.trim() ? "rgba(58,214,255,0.18)" : "transparent" }}>
                    ✎ Send notes — rewrite it
                  </button>
                  <button disabled={busy} onClick={() => act("to-gmail")} style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }}>
                    {r.status === "in_gmail" ? "Put this version in Gmail again" : "Looks good — put it in my Gmail Drafts"}
                  </button>
                  <button disabled={busy} onClick={() => act("discard")} style={{ ...btn, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.45)" }}>
                    Set aside
                  </button>
                </div>
              </>
            )}
            {msg && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{msg}</div>}
            {reports.length > 1 && (
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <button disabled={idx <= 0} onClick={() => { setIdx(idx - 1); setMsg(""); }} style={{ ...btn, opacity: idx <= 0 ? 0.4 : 1 }}>
                  ← Previous
                </button>
                <button disabled={idx >= reports.length - 1} onClick={() => { setIdx(idx + 1); setMsg(""); }} style={{ ...btn, opacity: idx >= reports.length - 1 ? 0.4 : 1 }}>
                  Next →
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

const btn: CSSProperties = {
  background: "rgba(58,214,255,0.08)",
  border: "1px solid rgba(58,214,255,0.5)",
  color: "var(--cyan)",
  borderRadius: 18,
  padding: "8px 14px",
  fontFamily: "var(--font-body)",
  fontSize: 12.5,
  cursor: "pointer",
};
const inputStyle: CSSProperties = {
  background: "rgba(4,14,18,0.8)",
  border: "1px solid rgba(58,214,255,0.35)",
  borderRadius: 8,
  padding: "8px 12px",
  color: "var(--text-bright)",
  fontFamily: "var(--font-body)",
  fontSize: 12.5,
  outline: "none",
  resize: "none",
};

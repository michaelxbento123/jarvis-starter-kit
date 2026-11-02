import type { CSSProperties } from "react";
import { MinimizeButton } from "./CardDock";
import { useState } from "react";
import { createPortal } from "react-dom";
import type { Agent, AgentGame, AgentTable } from "./useAgents";
import { BRIDGE_HTTP } from "./useAgents";

const KIND_COLOR: Record<string, string> = {
  "needs you": "#ffb020",
  problem: "#ff6b6b",
  done: "#5be3a0",
  watch: "#ffd166",
  email: "#ffb020",
};

const oneLine = (x: string) => (x || "").replace(/[#*_>`]/g, "").replace(/\s+/g, " ").trim();

export function StatusPill({ status }: { status: Agent["status"] }) {
  const working = status === "working";
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        fontFamily: "var(--font-body)",
        fontSize: 11,
        letterSpacing: 1,
        color: working ? "#5be3a0" : "var(--text-muted-2)",
        border: `1px solid ${working ? "rgba(91,227,160,0.5)" : "rgba(91,154,168,0.35)"}`,
        borderRadius: 12,
        padding: "2px 9px",
        whiteSpace: "nowrap",
      }}
    >
      <span
        style={{
          width: 7,
          height: 7,
          borderRadius: "50%",
          background: working ? "#5be3a0" : "var(--text-muted)",
          boxShadow: working ? "0 0 8px #5be3a0" : "none",
          animation: working ? "jarvis-pulse 1.2s infinite" : undefined,
        }}
      />
      {working ? "WORKING" : "IDLE"}
    </span>
  );
}

// Oct 24: small archive button on each email on the Coordinator card (archives it and takes it off the card)
function EmailArchiveChip({ id }: { id: string }) {
  const [state, setState] = useState<"" | "busy" | "done" | "err">("");
  const go = async (e: { stopPropagation: () => void }) => {
    e.stopPropagation();
    setState("busy");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/email/archive`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id }) })).json();
      setState(d.ok ? "done" : "err");
    } catch { setState("err"); }
  };
  return (
    <button className="jv-mail-chip" onClick={go} title="Archive this email (out of your inbox and off the card — nothing is deleted)"
      style={{ flex: "none", background: "transparent", border: "1px solid rgba(58,214,255,0.3)", borderRadius: 10, color: state === "err" ? "#ff8a8a" : "var(--text-muted-2)",
               fontSize: 10.5, padding: "1px 7px", cursor: "pointer", lineHeight: "16px" }}>
      {state === "busy" ? "…" : state === "done" ? "✓ archived" : state === "err" ? "retry" : "Archive"}
    </button>
  );
}

export function AgentCard({ agent, onOpen, onReview, onReports, onReplies, onLeads, onLeadChanges, onTeam, onDoc, health, onMarket, onFantasy, onDocsFolder, onEmail, onComms, onDocuments, onMinimize, anim }: { agent: Agent; onOpen: () => void; onReview?: () => void; onReports?: () => void; onReplies?: () => void; onLeads?: () => void; onLeadChanges?: () => void; onTeam?: (tab: "now" | "today" | "later") => void; onDoc?: (w: "health" | "open" | "search" | "score" | "library" | "documents") => void; health?: { status: string; summary: string; seen?: boolean } | null; onMarket?: () => void; onFantasy?: () => void; onDocsFolder?: () => void; onEmail?: (id: string) => void; onComms?: () => void; onDocuments?: () => void; onMinimize?: () => void; anim?: string }) {
  // Short cards show more of what's inside (__OWNER__, Oct 22: too much empty space)
  // Only these 3 cards get the extra info (__OWNER__, Oct 22): Stockbroker, Coordinator, Ads Strategist
  const FILL = ["swing_trader", "executive_assistant", "ads_strategist"];
  const roomy = FILL.includes(agent.key);
  // Same amount of info on every card so they line up (__OWNER__, Oct 22): 3 items each; the 3 short cards add 1 recent result
  const SHOW = 3;
  const recent = (agent.history || []).filter((r) => r.result).slice(0, 1);
  const needsYou = agent.tasks.filter((t) => t.kind === "needs you").length;
  const videosWaiting = agent.tasks.filter((t) => t.draft_id && t.kind === "needs you").length;
  const videosApproved = agent.tasks.filter((t) => t.draft_id && t.kind === "scheduled").length;
  const reportsWaiting = agent.tasks.filter((t) => t.report_id && t.kind === "needs you").length;
  const repliesWaiting = Number(agent.stats.find((st) => st.label === "Waiting for your reply")?.value || 0);
  const [about, setAbout] = useState(false);
  // Oct 23: some items only show inside the card (e.g. today's calendar — that's in Today's Briefing)
  const faceTasks = agent.tasks.filter((t) => t.card !== false);
  return (
    <div
      className={`jv-card${anim ? " " + anim : ""}`}
      id={`jv-card-${agent.key}`}
      onClick={onOpen}
      style={{
        border: `1px solid ${agent.status === "working" ? "rgba(91,227,160,0.55)" : "var(--panel-border)"}`,
        background: "var(--panel-fill)",
        borderRadius: 8,
        padding: "14px 16px",
        display: "flex",
        flexDirection: "column",
        gap: 10,
        cursor: "pointer",
        minHeight: 0,
        overflow: "hidden",
        boxShadow: agent.status === "working" ? "0 0 18px rgba(91,227,160,0.12)" : undefined,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
        <span style={{ fontFamily: "var(--font-heading)", fontSize: 14, letterSpacing: 1.5, color: "var(--cyan)", fontWeight: 700 }}>
          {agent.title.toUpperCase()}
        </span>
        <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {agent.about && agent.about.length > 0 && (
            <button className="jv-info" title="What this agent does" onClick={(e) => { e.stopPropagation(); setAbout(true); }}
              style={{ width: 22, height: 22, borderRadius: 11, border: "1px solid rgba(58,214,255,0.35)", background: "transparent", color: "var(--text-muted-2)", fontSize: 12, fontFamily: "Georgia, serif", fontStyle: "italic", cursor: "pointer", padding: 0, lineHeight: "20px" }}>i</button>
          )}
          <StatusPill status={agent.status} />
          {onMinimize && <MinimizeButton onClick={onMinimize} label={agent.title} />}
        </span>
      </div>
      {about && createPortal(
        <div onClick={(e) => { e.stopPropagation(); setAbout(false); }} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.8)", zIndex: 160, display: "flex", alignItems: "center", justifyContent: "center", cursor: "default" }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: "min(520px, 92vw)", background: "rgba(6,20,26,0.98)", border: "1px solid var(--panel-border)", borderRadius: 10, padding: "18px 22px" }}>
            <div style={{ display: "flex", alignItems: "center", marginBottom: 12 }}>
              <span style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)" }}>{agent.title.toUpperCase()} · WHAT IT DOES</span>
              <span style={{ flex: 1 }} />
              <button onClick={() => setAbout(false)} style={{ background: "transparent", border: "1px solid rgba(58,214,255,0.4)", color: "var(--cyan)", borderRadius: 14, padding: "4px 10px", cursor: "pointer", fontSize: 12 }}>✕</button>
            </div>
            {agent.about!.map((line, i) => (
              <div key={i} style={{ display: "flex", gap: 10, fontSize: 13.5, color: "var(--text-bright-2)", lineHeight: 1.5, padding: "4px 0" }}>
                <span style={{ color: "var(--cyan)" }}>•</span><span>{line}</span>
              </div>
            ))}
          </div>
        </div>, document.body
      )}
      <div className="jv-card-role" style={{ fontSize: 12, color: "var(--text-muted-2)", lineHeight: 1.4 }}>{agent.role}</div>

      <div className="jv-card-last" style={{ fontSize: 12.5, color: "var(--text-bright-2)", lineHeight: 1.45 }}>
        {agent.status === "working" && agent.now ? (
          <>
            <span style={{ color: "#5be3a0" }}>Now: </span>
            {agent.now}
          </>
        ) : agent.last ? (
          <>
            <span style={{ color: "var(--text-muted-2)" }}>Last job ({agent.last.when}): </span>
            {agent.last.task}
          </>
        ) : (
          <span style={{ color: "var(--text-muted-2)" }}>No jobs yet.</span>
        )}
      </div>

      {agent.table && <MiniTable table={agent.table} />}

      {!agent.table && agent.stats.length > 0 && (
        <div style={{ display: "flex", gap: 18, flexWrap: "wrap" }}>
          {agent.stats.filter((s) => s.card !== false).map((s) => (
            <div key={s.label}>
              <div style={{ fontSize: 18, color: "var(--text-bright)", fontWeight: 700 }}>{s.value}</div>
              <div style={{ fontSize: 10, color: "var(--text-muted-2)", letterSpacing: 0.5 }}>{s.label}</div>
            </div>
          ))}
        </div>
      )}

      {faceTasks.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
          {faceTasks.slice(0, SHOW).map((t, i) => (
            <div key={i} title={t.email_id ? "Click to read the full email" : undefined}
              onClick={t.email_id && onEmail ? (e) => { e.stopPropagation(); onEmail(t.email_id!); } : undefined}
              style={{ fontSize: 12, color: "var(--text-body)", display: "flex", gap: 7, alignItems: "baseline", cursor: t.email_id && onEmail ? "pointer" : undefined }}>
              <span style={{ color: KIND_COLOR[t.kind] ?? "var(--cyan)" }}>•</span>
              <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", textDecoration: t.email_id && onEmail ? "underline dotted rgba(58,214,255,0.5)" : undefined }}>{t.text}</span>
              {t.email_id && <EmailArchiveChip id={t.email_id} />}
            </div>
          ))}
          {faceTasks.length > SHOW && <div style={{ fontSize: 11, color: "var(--text-muted-2)" }}>+{faceTasks.length - SHOW} more</div>}
        </div>
      )}

      {/* Oct 22: Coordinator — games on __OWNER__'s days, each with Yes (add to Apple Calendar) / No (remove) */}
      {agent.games && agent.games.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
          <div style={{ fontSize: 10, letterSpacing: 1.5, color: "var(--cyan)" }}>GAMES ON YOUR DAYS</div>
          {agent.games.slice(0, 3).map((g) => <GameRow key={g.key} g={g} />)}
          {agent.games.length > 3 && <div style={{ fontSize: 11, color: "var(--text-muted-2)" }}>+{agent.games.length - 3} more — click the card</div>}
        </div>
      )}

      {/* Oct 22: fill the empty space with what's inside the card — recent results and the schedule */}
      {roomy && !(agent.games && agent.games.length > 0) && recent.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <div style={{ fontSize: 10, letterSpacing: 1.5, color: "var(--cyan)" }}>LATEST RESULT</div>
          {recent.map((r, i) => (
            <div key={i} style={{ fontSize: 11.5, color: "var(--text-body)", lineHeight: 1.4 }}>
              <span style={{ color: "var(--text-muted-2)" }}>{r.when}: </span>
              <span style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{oneLine(r.result || r.task)}</span>
            </div>
          ))}
        </div>
      )}
      {false && roomy && agent.schedule.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
          <div style={{ fontSize: 10, letterSpacing: 1.5, color: "var(--cyan)" }}>SCHEDULE</div>
          {agent.schedule.slice(0, 4).map((x, i) => (
            <div key={i} style={{ fontSize: 11.5, color: "var(--text-muted-2)", display: "flex", gap: 6 }}><span>◷</span><span>{x}</span></div>
          ))}
        </div>
      )}

      {(videosWaiting > 0 || videosApproved > 0) && onReview && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onReview();
          }}
          style={{
            alignSelf: "flex-start",
            background: videosWaiting > 0 ? "rgba(255,176,32,0.12)" : "rgba(58,214,255,0.08)",
            border: `1px solid ${videosWaiting > 0 ? "rgba(255,176,32,0.6)" : "rgba(58,214,255,0.5)"}`,
            color: videosWaiting > 0 ? "#ffb020" : "var(--cyan)",
            borderRadius: 16,
            padding: "6px 14px",
            fontFamily: "var(--font-body)",
            fontSize: 12,
            cursor: "pointer",
          }}
        >
          {videosWaiting > 0
            ? `▶ Review ${videosWaiting} video${videosWaiting > 1 ? "s" : ""}`
            : `▶ Preview ${videosApproved} approved video${videosApproved > 1 ? "s" : ""}`}
        </button>
      )}

      {repliesWaiting > 0 && onReplies && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onReplies();
          }}
          style={{ alignSelf: "flex-start", background: "rgba(255,176,32,0.12)", border: "1px solid rgba(255,176,32,0.6)", color: "#ffb020", borderRadius: 16, padding: "6px 14px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" }}
        >
          ▶ {repliesWaiting} email{repliesWaiting > 1 ? "s" : ""} waiting for your reply
        </button>
      )}

      {onLeadChanges && agent.tasks.some((t) => t.leads_id) && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onLeadChanges();
          }}
          style={{ alignSelf: "flex-start", background: "rgba(255,176,32,0.12)", border: "1px solid rgba(255,176,32,0.6)", color: "#ffb020", borderRadius: 16, padding: "6px 14px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" }}
        >
          ▶ Review {agent.tasks.filter((t) => t.leads_id).length} change{agent.tasks.filter((t) => t.leads_id).length > 1 ? "s" : ""} to the Lead Tracker
        </button>
      )}

      {onFantasy && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onFantasy();
          }}
          style={{ alignSelf: "flex-start", background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16, padding: "6px 14px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" }}
        >
          {agent.stats.some((x) => x.value === "not connected") ? "▶ Connect Yahoo" : "▶ My lineup · advice · share text"}
        </button>
      )}

      {agent.key === "career_agent" && <CareerButtons agent={agent} onDocuments={onDocuments} />}

      {onComms && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onComms();
          }}
          style={{ alignSelf: "flex-start", background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16, padding: "6px 14px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" }}
        >
          ▶ Texting &amp; voicemail
        </button>
      )}

      {onDocsFolder && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onDocsFolder();
          }}
          style={{ alignSelf: "flex-start", background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16, padding: "6px 14px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" }}
        >
          ▶ Open my documents folder
        </button>
      )}

      {onMarket && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onMarket();
          }}
          style={{ alignSelf: "flex-start", background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16, padding: "6px 14px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" }}
        >
          ▶ Account graph, trades, rules & library
        </button>
      )}

      {(onTeam || onDoc) && (
        // Documenter: one tidy grid of equal buttons
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
          {onDoc && <button className="jv-card-btn" onClick={(e) => { e.stopPropagation(); onDoc("documents"); }}
            style={{ ...gridBtn, gridColumn: "1 / -1", background: "rgba(58,214,255,0.14)", color: "var(--cyan)", borderColor: "rgba(58,214,255,0.6)" }}>
            Documents: upload, convert, sign</button>}
          {onDoc && health && (() => {
            const c = health.seen ? "var(--text-muted-2)" : health.status === "problem" ? "#ff8a8a" : health.status === "warn" ? "#ffb020" : "#5be3a0";
            const bc = health.seen ? "rgba(58,214,255,0.3)" : health.status === "problem" ? "rgba(255,107,107,0.6)" : health.status === "warn" ? "rgba(255,176,32,0.55)" : "rgba(91,227,160,0.55)";
            return (
              <button className="jv-card-btn" onClick={(e) => { e.stopPropagation(); onDoc("health"); }} style={{ ...gridBtn, color: c, borderColor: bc }}>
                <span style={{ width: 8, height: 8, borderRadius: 4, background: "currentColor", boxShadow: health.seen ? "none" : "0 0 6px currentColor", flexShrink: 0 }} />
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>System health</span>
              </button>
            );
          })()}
          {onTeam && <button className="jv-card-btn" onClick={(e) => { e.stopPropagation(); onTeam("now"); }} style={gridBtn}>The team</button>}
          {onDoc && ([["open", "Open items"], ["search", "Search history"], ["score", "Weekly scorecard"], ["library", "Build overviews"]] as const).map(([k, label]) => (
            <button key={k} className="jv-card-btn" onClick={(e) => { e.stopPropagation(); onDoc(k); }} style={gridBtn}>{label}</button>
          ))}
        </div>
      )}

      {onLeads && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onLeads();
          }}
          style={{ alignSelf: "flex-start", background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16, padding: "6px 14px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" }}
        >
          ▶ View the Lead Tracker
        </button>
      )}

      {reportsWaiting > 0 && onReports && (
        <button className="jv-card-btn"
          onClick={(e) => {
            e.stopPropagation();
            onReports();
          }}
          style={{
            alignSelf: "flex-start",
            background: "rgba(255,176,32,0.12)",
            border: "1px solid rgba(255,176,32,0.6)",
            color: "#ffb020",
            borderRadius: 16,
            padding: "6px 14px",
            fontFamily: "var(--font-body)",
            fontSize: 12,
            cursor: "pointer",
          }}
        >
          ▶ Review {reportsWaiting} owner report{reportsWaiting > 1 ? "s" : ""}
        </button>
      )}

      <div style={{ marginTop: "auto", display: "flex", justifyContent: "space-between", fontSize: 10.5, color: "var(--text-muted)" }}>
        <span>{agent.schedule[0]}</span>
        <span>
          {needsYou > 0 ? <span style={{ color: "#ffb020" }}>{needsYou} need you · </span> : null}
          {agent.runs_today} job{agent.runs_today === 1 ? "" : "s"} today
        </span>
      </div>
    </div>
  );
}

// Numbers table (e.g. today's ads numbers per account). Negative money shows red.
export function MiniTable({ table, rows, title }: { table: AgentTable; rows?: string[][]; title?: string }) {
  const body = rows ?? table.rows;
  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, letterSpacing: 1.5, color: "var(--text-muted-2)", marginBottom: 4 }}>
        <span style={{ fontFamily: "var(--font-heading)", color: "var(--cyan)" }}>{title ?? table.title}</span>
        {table.updated && <span>updated {table.updated}</span>}
      </div>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12.5 }}>
        <thead>
          <tr>
            {table.columns.map((c, i) => (
              <th key={i} style={{ textAlign: i === 0 ? "left" : "right", fontWeight: 400, fontSize: 10.5, color: "var(--text-muted-2)", padding: "3px 4px", borderBottom: "1px solid rgba(58,214,255,0.2)" }}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {body.map((r, i) => (
            <tr key={i}>
              {r.map((cell, j) => (
                <td
                  key={j}
                  style={{
                    textAlign: j === 0 ? "left" : "right",
                    padding: "4px 4px",
                    color: cell.startsWith("-$") ? "#ff8a8a" : j === 0 ? "var(--text-body)" : "var(--text-bright)",
                    fontWeight: j === 0 ? 400 : 700,
                    whiteSpace: "nowrap",
                  }}
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const gridBtn: CSSProperties = {
  display: "flex", alignItems: "center", justifyContent: "center", gap: 8, height: 36, width: "100%",
  background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright-2)",
  borderRadius: 18, padding: "0 12px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer",
};


// Oct 22: one game with Yes / No. Yes → added to __OWNER__'s Apple Calendar with the Ticketmaster link; No → removed.
export function GameRow({ g, big = false }: { g: AgentGame; big?: boolean }) {
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const decide = async (e: React.MouseEvent, approve: boolean) => {
    e.stopPropagation();
    setBusy(true);
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/tickets/decide`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: g.key, approve }) })).json();
      setMsg(d.message || (approve ? "Added." : "Removed."));
    } catch {
      setMsg("Couldn't reach Jarvis.");
    }
    setBusy(false);
  };
  const small: CSSProperties = { fontSize: big ? 12 : 11, padding: big ? "4px 12px" : "2px 9px", borderRadius: 12, background: "transparent",
    cursor: "pointer", fontFamily: "var(--font-body)", flexShrink: 0 };
  if (msg) return <div style={{ fontSize: big ? 12.5 : 11.5, color: "var(--text-muted-2)" }} onClick={(e) => e.stopPropagation()}>{msg}</div>;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }} onClick={(e) => e.stopPropagation()}>
      <div style={{ flex: 1, minWidth: 0, fontSize: big ? 13 : 12, color: "var(--text-body)" }}>
        <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: big ? "normal" : "nowrap" }}>
          {g.favorite ? "★ " : ""}{g.url ? <a href={g.url} target="_blank" rel="noreferrer" style={{ color: "inherit" }}>{g.title}</a> : g.title}
        </div>
        <div style={{ fontSize: big ? 11.5 : 10.5, color: "var(--text-muted-2)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: big ? "normal" : "nowrap" }}>
          {g.when}{big && g.venue ? ` · ${g.venue}` : ""} · {g.price_text}
        </div>
      </div>
      <button disabled={busy} onClick={(e) => decide(e, true)} style={{ ...small, color: "#5be3a0", border: "1px solid rgba(91,227,160,0.6)" }}>Yes</button>
      <button disabled={busy} onClick={(e) => decide(e, false)} style={{ ...small, color: "#ff8a8a", border: "1px solid rgba(255,107,107,0.5)" }}>No</button>
    </div>
  );
}


// Oct 22: Career Agent — sign in to LinkedIn (__OWNER__ signs in himself), upload his resume, search now.
function CareerButtons({ agent }: { agent: Agent; onDocuments?: () => void }) {
  const [msg, setMsg] = useState("");
  const connected = !!agent.career?.linkedin;
  const post = async (e: React.MouseEvent, path: string) => {
    e.stopPropagation();
    setMsg("One moment…");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}${path}`, { method: "POST" })).json();
      setMsg(d.message || "Done.");
    } catch {
      setMsg("Couldn't reach Jarvis.");
    }
  };
  const b: CSSProperties = { background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16,
    padding: "6px 10px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" };
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }} onClick={(e) => e.stopPropagation()}>
      <button className="jv-card-btn" style={{ ...b, alignSelf: "flex-start", padding: "6px 14px" }} onClick={(e) => post(e, connected ? "/api/jobs/search-now" : "/api/jobs/linkedin-login")}>
        {connected ? "▶ Search LinkedIn now" : "▶ Sign in to LinkedIn"}
      </button>
      {msg && <div style={{ fontSize: 11.5, color: "var(--text-muted-2)" }}>{msg}</div>}
    </div>
  );
}

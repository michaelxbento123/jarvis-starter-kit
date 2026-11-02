import { useEffect, useState } from "react";
import type { SharedState } from "@shared/types";
import { JarvisOrb } from "../components/JarvisOrb";
import { CommandBar } from "../components/CommandBar";
import { ApprovalsBadge } from "../components/ApprovalsBadge";
import { DetailModal } from "../components/DetailModal";
import { useAgents } from "../agents/useAgents";
import { AgentCard } from "../agents/AgentCard";
import { CardDock, useHiddenCards } from "../agents/CardDock";
import { AgentDetail } from "../agents/AgentDetail";
import { VideoReviewer } from "../agents/VideoReviewer";
import { ReportReviewer } from "../agents/ReportReviewer";
import { LeadsViewer } from "../agents/LeadsViewer";
import { LeadsChanges } from "../agents/LeadsChanges";
import { TeamStatus } from "../agents/TeamStatus";
import { MarketWindow } from "../agents/MarketWindow";
import { FantasyWindow, EmailWindow, PhoneWindow, CommsWindow } from "../agents/DocWindows";
import { CalendarPanel } from "../agents/CalendarPanel";
import { NeedsYou, HealthWindow, OpenItems, HistorySearch, Scorecard, LibraryWindow, DocumentsWindow } from "../agents/DocWindows";
import type { NeedItem, Health } from "../agents/DocWindows";
import { BRIDGE_HTTP } from "../agents/useAgents";
import { IS_REMOTE } from "../bridgeUrl";
import type { TeamTab } from "../agents/TeamStatus";
import { ReplyReviewer } from "../agents/ReplyReviewer";
import { BriefingModal, useTodaysBriefing } from "../agents/Briefing";

interface Props {
  state: SharedState;
  onSubmit: (prompt: string) => void;
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
}

function useClock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(t);
  }, []);
  return now;
}

// Main screen: Jarvis on top, his team below — one card per agent with what
// it's doing, its workload and schedule. Click a card for the plain-English
// detail page (no raw data).
export function AgentsView({ state, onSubmit, onApprove, onReject }: Props) {
  const { agents, updated, error } = useAgents();
  const [openKey, setOpenKey] = useState<string | null>(null);
  const now = useClock();
  const open = agents.find((a) => a.key === openKey) ?? null;
  // Video review player: opened by Jarvis (state_patch video_review) or from the card.
  const [review, setReview] = useState<{ id: string | null } | null>(null);
  const vr = (state as SharedState & { video_review?: { open: boolean; draft_id: string | null; nonce: number } }).video_review;
  useEffect(() => {
    if (vr?.open) {
      setOpenKey(null);
      setReview({ id: vr.draft_id ?? null });
    }
  }, [vr?.nonce]); // eslint-disable-line react-hooks/exhaustive-deps

  // Emails waiting for your reply (Coordinator).
  const [replyView, setReplyView] = useState<{ key: string | null } | null>(null);

  // Owner reports reviewer (Ads Strategist).
  const [reportView, setReportView] = useState<{ id: string | null } | null>(null);
  const [leadsOpen, setLeadsOpen] = useState(false);
  // Leads window: also opened by Jarvis ("show me the leads") via state_patch leads_view.
  const lv = (state as SharedState & { leads_view?: { open: boolean; nonce: number } }).leads_view;
  useEffect(() => {
    if (lv?.open) {
      setOpenKey(null);
      setLeadsOpen(true);
    }
  }, [lv?.nonce]); // eslint-disable-line react-hooks/exhaustive-deps
  const [changesOpen, setChangesOpen] = useState(false);
  const [teamTab, setTeamTab] = useState<TeamTab | null>(null);
  const [docWin, setDocWin] = useState<"health" | "open" | "search" | "score" | "needs" | "library" | "documents" | null>(null);
  // Library window: also opened by Jarvis ("show me the build overview") via state_patch library_view.
  const [libDoc, setLibDoc] = useState<string | null>(null);
  const libv = (state as SharedState & { library_view?: { open: boolean; doc_id?: string; nonce: number } }).library_view;
  useEffect(() => {
    if (libv?.open) {
      setOpenKey(null);
      setLibDoc(libv.doc_id || null);
      setDocWin("library");
    }
  }, [libv?.nonce]); // eslint-disable-line react-hooks/exhaustive-deps
  const [marketOpen, setMarketOpen] = useState(false);
  const [marketTab, setMarketTab] = useState<"weekend" | undefined>(undefined);
  const [marketAcct, setMarketAcct] = useState<"long" | "swing">("swing");
  const [fantasyOpen, setFantasyOpen] = useState(false);
  const [emailId, setEmailId] = useState<string | null>(null);
  const [phoneOpen, setPhoneOpen] = useState(false);
  const [commsOpen, setCommsOpen] = useState(false);
  const [replyFull, setReplyFull] = useState(false);
  const [calFocus, setCalFocus] = useState<string | null>(null);
  // The phone-setup button only shows until your phone is set up (or if phone access stops working).
  const [phoneReady, setPhoneReady] = useState(true);
  useEffect(() => {
    if (IS_REMOTE) return;
    const check = () =>
      fetch(`${BRIDGE_HTTP}/api/phone/status`).then((r) => r.json())
        .then((p) => setPhoneReady(!!p.sharing_on && (p.other_devices || []).some((d: { os?: string }) => /ios|iphone/i.test(d.os || ""))))
        .catch(() => {});
    check();
    const t = window.setInterval(check, 300000);
    return () => window.clearInterval(t);
  }, []);
  const [needs, setNeeds] = useState(0);
  const [needsSig, setNeedsSig] = useState("");
  const [seen, setSeen] = useState<{ needs?: string; health?: string }>({});
  const [health, setHealth] = useState<Health | null>(null);
  const healthSig = health ? health.items.map((i) => i.level + i.text).join("|") : "";
  useEffect(() => {
    const poll = () => {
      fetch(`${BRIDGE_HTTP}/api/needs-you`).then((r) => r.json()).then((d) => {
        setNeeds(d.count || 0);
        setNeedsSig((Array.isArray(d.items) ? d.items : []).map((i: { text: string }) => i.text).sort().join("|"));
      }).catch(() => {});
      fetch(`${BRIDGE_HTTP}/api/ui/seen`).then((r) => r.json()).then((d) => setSeen(d || {})).catch(() => {});
      fetch(`${BRIDGE_HTTP}/api/health`).then((r) => r.json()).then((d) => setHealth(Array.isArray(d.items) ? d : null)).catch(() => {});
    };
    poll();
    const t = window.setInterval(poll, 30000);
    return () => window.clearInterval(t);
  }, []);
  // Once __OWNER__ opens Needs you / System health, those buttons stop looking like alerts — until something new shows up.
  useEffect(() => {
    const key = docWin === "needs" ? "needs" : docWin === "health" ? "health" : null;
    if (!key) return;
    const cur = key === "needs" ? needsSig : healthSig;
    const prev = (key === "needs" ? seen.needs : seen.health) || "";
    const sig = Array.from(new Set([...prev.split("|"), ...cur.split("|")].filter(Boolean))).slice(-80).join("|");   // remember everything seen
    setSeen((s) => ({ ...s, [key]: sig }));
    fetch(`${BRIDGE_HTTP}/api/ui/seen`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key, sig }) }).catch(() => {});
  }, [docWin]); // eslint-disable-line react-hooks/exhaustive-deps
  // "Seen" = every alert showing now was already there when you last opened it (numbers ignored, so "1 of 6 videos" → "2 of 6"
  // doesn't count as new, and an alert clearing up never re-lights the button). Only a genuinely new alert turns it red/yellow again.
  const norm = (x: string) => x.replace(/\d+/g, "#");
  const allSeen = (now: string, before?: string) => {
    if (!now) return false;
    const old = new Set((before || "").split("|").filter(Boolean).map(norm));
    return now.split("|").filter(Boolean).every((x) => old.has(norm(x)));
  };
  const needsSeen = needs > 0 && allSeen(needsSig, seen.needs);
  const healthSeen = !!health && health.status !== "ok" && allSeen(healthSig, seen.health);
  const openNeed = (it: NeedItem) => {
    setDocWin(null);
    if (it.open === "market") { setMarketTab("weekend"); setMarketOpen(true); return; }
    if (it.open === "url" && it.ref) window.open(`${BRIDGE_HTTP}${it.ref}`, "_blank");
    else if (it.open === "video") setReview({ id: it.ref });
    else if (it.open === "lead_changes") setChangesOpen(true);
    else if (it.open === "agent" && it.ref) setOpenKey(it.ref);
    else if (it.open === "reply") setReplyView({ key: it.ref });
    else if (it.open === "report") setReportView({ id: it.ref });
    else if (it.open === "health") setDocWin("health");
    else if (it.open === "open_items") setDocWin("open");
    else if (it.open === "fantasy") setFantasyOpen(true);
    else if (it.open === "comms") setCommsOpen(true);
    else if (it.open === "calendar") { setDocWin(null); if (tuck.hidden.includes("__calendar")) tuck.show("__calendar"); setCalFocus(it.ref || "__top"); }
  };
  const rr = (state as SharedState & { report_review?: { open: boolean; report_id?: string; nonce: number } }).report_review;
  useEffect(() => {
    if (rr?.open) {
      setOpenKey(null);
      setReportView({ id: rr.report_id ?? null });
    }
  }, [rr?.nonce]); // eslint-disable-line react-hooks/exhaustive-deps

  // 9:00 briefing: pops up when Jarvis presents it; reopen any time from the header.
  const [briefing, setBriefing] = useTodaysBriefing();
  const [showBriefing, setShowBriefing] = useState(false);
  const bp = (state as SharedState & { briefing?: { open: boolean; text: string; nonce: number } }).briefing;
  useEffect(() => {
    if (bp?.open && bp.text) {
      setBriefing(bp.text);
      setOpenKey(null);
      setShowBriefing(true);
    }
  }, [bp?.nonce]); // eslint-disable-line react-hooks/exhaustive-deps
  const working = agents.filter((a) => a.status === "working").length;
  // Oct 23: tuck cards away like minimising a window (remembered on this device)
  const tuck = useHiddenCards();
  const visible = agents.filter((a) => !tuck.hidden.includes(a.key));
  const dockItems = [
    ...agents.filter((a) => tuck.hidden.includes(a.key)).map((a) => ({
      key: a.key, title: a.title, working: a.status === "working",
      needs: a.tasks.filter((t) => t.kind === "needs you").length,
    })),
    ...(tuck.hidden.includes("__calendar") ? [{ key: "__calendar", title: "Team calendar" }] : []),
  ];

  return (
    <div
      className="jv-agents-root"
      style={{
        position: "relative",
        width: "100%",
        height: "100dvh",
        background: "radial-gradient(ellipse 800px 500px at 50% 10%, var(--bg-display-1) 0%, var(--bg-display-2) 55%, var(--bg-display-3) 100%)",
        overflowX: "hidden",
        overflowY: "auto",      // Oct 23: the whole page scrolls as one piece, so cards are never sliced at the top
        display: "flex",
        flexDirection: "column",
      }}
    >
      <div className="grid-overlay" style={{ opacity: 0.5 }} />

      <div
        className="jv-topbar"
        style={{
          height: 32,
          flex: "none",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 22px",
          fontFamily: "var(--font-body)",
          fontSize: 10,
          letterSpacing: 2,
          color: "var(--cyan)",
          opacity: 0.85,
          position: "relative",
        }}
      >
        <span>__ASSISTANT_UPPER__ // COMMAND CENTER</span>
        <span>
          {working > 0 ? `${working} AGENT${working > 1 ? "S" : ""} WORKING` : "ALL AGENTS IDLE"}
          {updated ? ` · UPDATED ${updated}` : ""}
        </span>
        <span>{now.toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</span>
      </div>

      <ApprovalsBadge approvals={state.pending_approvals} onApprove={onApprove} onReject={onReject} />

      {/* Jarvis + his latest reply, in full */}
      <div className="jv-hero" style={{ flex: "none", display: "flex", alignItems: "center", gap: 26, padding: "6px 32px 14px", position: "relative" }}>
        <div className="jv-orb" style={{ flex: "none", paddingBottom: 26, display: "flex", flexDirection: "column", alignItems: "center", gap: 8 }}>
          <JarvisOrb size={110} mode={state.jarvis_mode} />
        </div>
        <div className="jv-side" style={{ flex: "none", display: "flex", flexDirection: "column", gap: 8, alignItems: "flex-start", width: 170 }}>
          <div style={{ fontSize: 10.5, color: "var(--text-muted-2)", lineHeight: 1.5 }}>
            Team briefs Jarvis 8:00–8:55
            <br />
            <span style={{ color: "var(--text-accent)" }}>Your briefing: 9:00am</span>
          </div>
          {briefing && (
            <button
              onClick={() => setShowBriefing(true)}
              style={{
                background: "rgba(255,176,32,0.12)",
                border: "1px solid rgba(255,176,32,0.6)",
                color: "#ffb020",
                borderRadius: 16,
                padding: "6px 12px",
                fontFamily: "var(--font-body)",
                fontSize: 11.5,
                cursor: "pointer",
              }}
            >
              Today's briefing
            </button>
          )}
          <button
            onClick={() => setDocWin("needs")}
            style={{
              marginLeft: 8,
              background: needsSeen ? "rgba(58,214,255,0.04)" : needs ? "rgba(255,107,107,0.12)" : "rgba(91,227,160,0.08)",
              border: `1px solid ${needsSeen ? "rgba(58,214,255,0.25)" : needs ? "rgba(255,107,107,0.6)" : "rgba(91,227,160,0.5)"}`,
              color: needsSeen ? "var(--text-muted-2)" : needs ? "#ff8a8a" : "#5be3a0",
              borderRadius: 16,
              padding: "6px 12px",
              fontFamily: "var(--font-body)",
              fontSize: 11.5,
              cursor: "pointer",
            }}
          >
            {needs ? (needsSeen ? `Needs you · ${needs}` : `Needs you · ${needs}`) : "✓ Nothing needs you"}
          </button>
          {!IS_REMOTE && !phoneReady && (
            <button onClick={() => setPhoneOpen(true)}
              style={{ marginLeft: 8, background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.4)", color: "var(--cyan)", borderRadius: 16, padding: "6px 12px", fontFamily: "var(--font-body)", fontSize: 11.5, cursor: "pointer" }}>
              Jarvis on my phone
            </button>
          )}
        </div>
        <div
          className="jv-reply"
          style={{
            flex: 1,
            minWidth: 0,
            maxHeight: 128,
            overflowY: "auto",
            border: "1px solid rgba(58,214,255,0.25)",
            borderRadius: 8,
            background: "rgba(4,14,18,0.55)",
            padding: "12px 16px",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 6 }}>
            <div style={{ fontFamily: "var(--font-heading)", fontSize: 10, letterSpacing: 2, color: "var(--text-muted-2)" }}>__ASSISTANT_UPPER__'S LATEST REPLY</div>
            <div style={{ flex: 1 }} />
            {state.jarvis_mode !== "thinking" && (state.last_response || "").length > 260 && (
              <button onClick={() => setReplyFull(true)}
                style={{ background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 14, padding: "3px 11px", fontFamily: "var(--font-body)", fontSize: 11.5, cursor: "pointer", flexShrink: 0 }}>
                ▶ Open full reply
              </button>
            )}
          </div>
          <div style={{ fontSize: 13.5, color: "var(--text-bright-2)", lineHeight: 1.55, whiteSpace: "pre-wrap",
                        ...(state.jarvis_mode !== "thinking" && (state.last_response || "").length > 260
                          ? { display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical" as const, overflow: "hidden" } : {}) }}>
            {state.jarvis_mode === "thinking"
              ? "One moment, sir…"
              : state.last_response || "Good to see you, sir. Ask me anything, or click an agent to see what it's working on."}
          </div>
        </div>
      </div>

      {/* The team */}
      {/* Oct 23: the dock sits above the scrolling cards (pinned), so cards slide and fade out underneath it */}
      {dockItems.length > 0 && (
        <div className="jv-dock-wrap"><CardDock items={dockItems} onShow={tuck.show} onShowAll={tuck.showAll} /></div>
      )}
      <div className="jv-team" style={{ flex: "1 0 auto", padding: "16px 32px 140px", position: "relative" }}>
        {error && agents.length === 0 && (
          <div style={{ fontSize: 13, color: "#ffb020", padding: 12 }}>Can't load the agents yet — Jarvis may still be starting up.</div>
        )}
        <div className="jv-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))", gap: 16 }}>
          {visible.map((a) => (
            <AgentCard key={a.key} agent={a} onOpen={() => setOpenKey(a.key)}
              onMinimize={() => tuck.hide(a.key)} anim={tuck.anim(a.key)} onReview={a.key === "social_media_manager" ? () => setReview({ id: null }) : undefined}
              onReports={a.key === "ads_strategist" ? () => setReportView({ id: null }) : undefined}
              onReplies={a.key === "executive_assistant" ? () => setReplyView({ key: null }) : undefined}
              onLeads={a.key === "real_estate_analyst" ? () => setLeadsOpen(true) : undefined}
              onLeadChanges={a.key === "real_estate_analyst" ? () => setChangesOpen(true) : undefined}
              onTeam={a.key === "documentor" ? (t: TeamTab) => setTeamTab(t) : undefined}
              onDoc={a.key === "documentor" ? (w) => setDocWin(w) : undefined}
              onDocuments={a.key === "career_agent" ? () => setDocWin("documents") : undefined}
              onMarket={a.key === "market_analyst" || a.key === "swing_trader" ? () => { setMarketAcct(a.key === "swing_trader" ? "swing" : "long"); setMarketOpen(true); } : undefined}
              onFantasy={a.key === "fantasy_football" ? () => setFantasyOpen(true) : undefined}
              onEmail={a.key === "executive_assistant" ? (id) => setEmailId(id) : undefined}
              health={a.key === "documentor" && health ? { status: health.status, summary: health.summary, seen: healthSeen } : null}
            />
          ))}
        </div>
        {!tuck.hidden.includes("__calendar") && (
          <CalendarPanel focusId={calFocus === "__top" ? "__none" : calFocus} onFocused={() => setCalFocus(null)}
            onMinimize={() => tuck.hide("__calendar")} anim={tuck.anim("__calendar")} />
        )}
      </div>

      {/* Oct 23: the typing bar floats; the cards fade out underneath it (see .jv-team in tokens.css) */}
      <div className="jv-command-strip">
        <div className="jv-command">
          <CommandBar mode={state.jarvis_mode} lastResponse={state.last_response} onSubmit={onSubmit} scale={0.9} />
        </div>
      </div>

      {open && (
        <DetailModal title={open.title.toUpperCase()} onClose={() => setOpenKey(null)}>
          <AgentDetail
            agent={open}
            onEmail={(id) => setEmailId(id)}
            onAsk={(p) => {
              onSubmit(p);
              setOpenKey(null);
            }}
            onWatch={(id) => {
              setOpenKey(null);
              setReview({ id });
            }}
            onReport={(id) => {
              setOpenKey(null);
              setReportView({ id: id || null });
            }}
            onReply={(key) => {
              setOpenKey(null);
              setReplyView({ key });
            }}
            onLeadChanges={() => {
              setOpenKey(null);
              setChangesOpen(true);
            }}
          />
        </DetailModal>
      )}

      {showBriefing && briefing && <BriefingModal text={briefing} onClose={() => setShowBriefing(false)} />}

      {replyView && <ReplyReviewer startKey={replyView.key} onClose={() => setReplyView(null)} />}
      {leadsOpen && <LeadsViewer onClose={() => setLeadsOpen(false)} />}
      {changesOpen && <LeadsChanges onClose={() => setChangesOpen(false)} />}
      {teamTab && <TeamStatus start={teamTab} onClose={() => setTeamTab(null)} />}
      {marketOpen && <MarketWindow acct={marketAcct} initialTab={marketTab} onClose={() => { setMarketOpen(false); setMarketTab(undefined); }} />}
      {fantasyOpen && <FantasyWindow onClose={() => setFantasyOpen(false)} />}
      {emailId && <EmailWindow id={emailId} onClose={() => setEmailId(null)} />}
      {phoneOpen && <PhoneWindow onClose={() => setPhoneOpen(false)} />}
      {commsOpen && <CommsWindow onClose={() => setCommsOpen(false)} />}
      {replyFull && (
        <div onClick={() => setReplyFull(false)} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 150, display: "flex", alignItems: "center", justifyContent: "center" }}>
          <div className="jv-modal-box" onClick={(e) => e.stopPropagation()} style={{ width: "min(860px, 95vw)", maxHeight: "86vh", background: "rgba(6,20,26,0.97)", border: "1px solid var(--panel-border)", borderRadius: 10, display: "flex", flexDirection: "column", overflow: "hidden" }}>
            <div style={{ display: "flex", alignItems: "center", padding: "14px 20px", borderBottom: "1px solid var(--panel-border)" }}>
              <div style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)" }}>__ASSISTANT_UPPER__'S FULL REPLY</div>
              <div style={{ flex: 1 }} />
              <button className="jv-close" onClick={() => setReplyFull(false)} style={{ background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16, padding: "6px 13px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" }}>✕ Close</button>
            </div>
            <div style={{ overflow: "auto", padding: "18px 24px 26px", fontSize: 15, color: "var(--text-bright-2)", lineHeight: 1.65, whiteSpace: "pre-wrap" }}>{state.last_response}</div>
          </div>
        </div>
      )}
      {docWin === "needs" && <NeedsYou onClose={() => setDocWin(null)} onOpen={openNeed} />}
      {docWin === "health" && <HealthWindow onClose={() => setDocWin(null)} />}
      {docWin === "open" && <OpenItems onClose={() => setDocWin(null)} />}
      {docWin === "search" && <HistorySearch onClose={() => setDocWin(null)} />}
      {docWin === "score" && <Scorecard onClose={() => setDocWin(null)} />}
      {docWin === "documents" && <DocumentsWindow onClose={() => setDocWin(null)} />}
      {docWin === "library" && <LibraryWindow docId={libDoc} onClose={() => { setDocWin(null); setLibDoc(null); }} />}
      {reportView && <ReportReviewer startId={reportView.id} onClose={() => setReportView(null)} />}
      {review && <VideoReviewer startId={review.id} onClose={() => setReview(null)} onAsk={onSubmit} />}
    </div>
  );
}

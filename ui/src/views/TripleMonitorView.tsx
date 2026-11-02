import { useState, type CSSProperties } from "react";
import type { SharedState } from "@shared/types";
import { JarvisOrb } from "../components/JarvisOrb";
import { CommandBar } from "../components/CommandBar";
import { InboxPanel } from "../components/InboxPanel";
import { AdsPanel } from "../components/AdsPanel";
import { WebsitePanel } from "../components/WebsitePanel";
import { ApprovalsBadge } from "../components/ApprovalsBadge";
import { DetailModal } from "../components/DetailModal";
import { InsightsPanel } from "../components/InsightsPanel";

interface Props {
  state: SharedState;
  onSubmit: (prompt: string) => void;
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
}

const displayShell = (gradientPos: string): CSSProperties => ({
  position: "relative",
  flex: 1,
  minWidth: 0,
  background: `radial-gradient(ellipse 700px 400px at ${gradientPos}, var(--bg-display-1) 0%, var(--bg-display-2) 60%, var(--bg-display-3) 100%)`,
  border: "2px solid var(--bezel)",
  borderRadius: 8,
  overflow: "hidden",
  boxShadow: "0 0 0 1px rgba(58,214,255,0.12), 0 30px 60px rgba(0,0,0,0.6)",
});

function DisplayHeader({ left, right }: { left: string; right: string }) {
  return (
    <div
      style={{
        position: "absolute",
        top: 0,
        left: 0,
        right: 0,
        height: 34,
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        padding: "0 20px",
        fontFamily: "var(--font-body)",
        fontSize: 10,
        letterSpacing: 2,
        color: "var(--cyan)",
        opacity: 0.8,
      }}
    >
      <span>{left}</span>
      <span style={{ animation: "jarvis-blink 1.6s infinite" }}>{right}</span>
    </div>
  );
}

export function TripleMonitorView({ state, onSubmit, onApprove, onReject }: Props) {
  const [expanded, setExpanded] = useState<string | null>(null);

  return (
    <div style={{ display: "flex", gap: 56, padding: "24px 24px 0", height: "100vh", background: "#000305" }}>
      {/* Left display */}
      <div style={displayShell("50% 0%")}>
        <div className="grid-overlay" />
        <DisplayHeader left="COMMS" right="●" />
        <div style={{ position: "absolute", top: 2, right: 16 }}>
          <JarvisOrb size={30} mode="idle" showLabel={false} />
        </div>
        <div style={{ position: "absolute", top: 56, left: 32, right: 32 }}>
          <InboxPanel messages={state.inbox_messages} onExpand={() => setExpanded("inbox")} />
        </div>
        <div style={{ position: "absolute", bottom: 32, left: 32, right: 32 }}>
          <AdsPanel label="__ADS_MAIN_UPPER__" metrics={state.ads_accounts.main} corner="top-left" onExpand={() => setExpanded("ads_main")} />
        </div>
      </div>

      {/* Center display */}
      <div style={{ ...displayShell("50% 35%"), flex: 1.05 }}>
        <div className="grid-overlay" />
        <DisplayHeader left="SYSTEM // BOOTUP COMPLETE" right="● LIVE" />
        <span
          style={{
            position: "absolute",
            top: 0,
            right: 24,
            height: 34,
            display: "flex",
            alignItems: "center",
            fontFamily: "var(--font-body)",
            fontSize: 11,
            letterSpacing: 2,
            color: "var(--cyan)",
            opacity: 0.8,
          }}
        >
          {new Date().toLocaleString()}
        </span>
        <ApprovalsBadge approvals={state.pending_approvals} onApprove={onApprove} onReject={onReject} />
        <div style={{ position: "absolute", top: 150, left: "50%", transform: "translateX(-50%)" }}>
          <JarvisOrb size={440} mode={state.jarvis_mode} />
        </div>
        <div style={{ position: "absolute", bottom: 100, left: 60, right: 60, height: 260, overflow: "hidden" }}>
          <InsightsPanel views={state.dynamic_views} />
        </div>
        <div style={{ position: "absolute", bottom: 30, left: "50%", transform: "translateX(-50%)", width: "80%", maxWidth: 640 }}>
          <CommandBar mode={state.jarvis_mode} lastResponse={state.last_response} onSubmit={onSubmit} />
        </div>
      </div>

      {/* Right display */}
      <div style={displayShell("50% 0%")}>
        <div className="grid-overlay" />
        <DisplayHeader left="ANALYTICS" right="●" />
        <div style={{ position: "absolute", top: 2, right: 16 }}>
          <JarvisOrb size={30} mode="idle" showLabel={false} />
        </div>
        <div style={{ position: "absolute", top: 56, left: 32, right: 32 }}>
          <AdsPanel label="__ADS_BRAND_UPPER__" metrics={state.ads_accounts.brand} corner="bottom-left" onExpand={() => setExpanded("ads_brand")} />
        </div>
        <div style={{ position: "absolute", bottom: 32, left: 32, right: 32 }}>
          <WebsitePanel stats={state.website} onExpand={() => setExpanded("website")} />
        </div>
      </div>

      {expanded && (
        <DetailModal title={expanded.replace("_", " ").toUpperCase()} onClose={() => setExpanded(null)}>
          <pre style={{ fontSize: 12, color: "var(--text-body)", whiteSpace: "pre-wrap" }}>
            {JSON.stringify(pickDetail(state, expanded), null, 2)}
          </pre>
        </DetailModal>
      )}
    </div>
  );
}

function pickDetail(state: SharedState, key: string) {
  switch (key) {
    case "inbox":
      return state.inbox_messages;
    case "ads_main":
      return state.ads_accounts.main;
    case "ads_brand":
      return state.ads_accounts.brand;
    case "website":
      return state.website;
    default:
      return null;
  }
}

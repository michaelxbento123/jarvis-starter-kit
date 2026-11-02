import { useState } from "react";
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

export function LaptopView({ state, onSubmit, onApprove, onReject }: Props) {
  const [expanded, setExpanded] = useState<string | null>(null);
  const hasInsights = state.dynamic_views.length > 0;

  return (
    <div
      style={{
        position: "relative",
        width: "100%",
        height: "100vh",
        background: "radial-gradient(ellipse 800px 500px at 50% 20%, var(--bg-display-1) 0%, var(--bg-display-2) 55%, var(--bg-display-3) 100%)",
        overflow: "hidden",
      }}
    >
      <div className="grid-overlay" style={{ opacity: 0.6 }} />

      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          height: 32,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 22px",
          fontFamily: "var(--font-body)",
          fontSize: 10,
          letterSpacing: 2,
          color: "var(--cyan)",
          opacity: 0.8,
        }}
      >
        <span>SYSTEM // BOOTUP COMPLETE</span>
        <span style={{ animation: "jarvis-blink 1.6s infinite" }}>● LIVE</span>
        <span>{new Date().toLocaleString()}</span>
      </div>

      <ApprovalsBadge approvals={state.pending_approvals} onApprove={onApprove} onReject={onReject} />

      <div style={{ position: "absolute", top: 46, left: 0, right: 0, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <JarvisOrb size={150} mode={state.jarvis_mode} />
      </div>

      {/* Overlaying the Insights panel on top of SECOND ADS ACCOUNT/WEBSITE (the
          previous approach) turned out to be a real regression once it was
          made fully opaque to fix the ghosting: it completely hid both
          panels any time an insight was showing, with no indication they
          still existed — reported live as "completely missing sections."
          Reflowing into a 3rd row instead means nothing is ever hidden;
          the grid just gets a bit more compact while an insight is up.
          Row 2 is "auto" (sized to the insight's own content) rather than
          "1fr" so it doesn't eat space it doesn't need. */}
      <div
        style={{
          position: "absolute",
          top: 220,
          left: 32,
          right: 32,
          bottom: 96,
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gridTemplateRows: hasInsights ? "1fr auto 1fr" : "1fr 1fr",
          gap: 20,
        }}
      >
        <div style={{ gridColumn: "1 / 2", gridRow: "1 / 2" }}>
          <InboxPanel messages={state.inbox_messages} onExpand={() => setExpanded("inbox")} cut={12} />
        </div>
        <div style={{ gridColumn: "2 / 3", gridRow: "1 / 2" }}>
          <AdsPanel label="__ADS_MAIN_UPPER__" metrics={state.ads_accounts.main} corner="top-left" onExpand={() => setExpanded("ads_main")} cut={12} />
        </div>
        {hasInsights && (
          <div style={{ gridColumn: "1 / 3", gridRow: "2 / 3", minHeight: 0, maxHeight: 220 }}>
            <InsightsPanel views={state.dynamic_views} />
          </div>
        )}
        <div style={{ gridColumn: "1 / 2", gridRow: hasInsights ? "3 / 4" : "2 / 3" }}>
          <AdsPanel label="__ADS_BRAND_UPPER__" metrics={state.ads_accounts.brand} corner="bottom-left" onExpand={() => setExpanded("ads_brand")} cut={12} />
        </div>
        <div style={{ gridColumn: "2 / 3", gridRow: hasInsights ? "3 / 4" : "2 / 3" }}>
          <WebsitePanel stats={state.website} onExpand={() => setExpanded("website")} cut={12} />
        </div>
      </div>

      <div style={{ position: "absolute", bottom: 20, left: "50%", transform: "translateX(-50%)", width: "70%", maxWidth: 560 }}>
        <CommandBar mode={state.jarvis_mode} lastResponse={state.last_response} onSubmit={onSubmit} scale={0.85} />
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

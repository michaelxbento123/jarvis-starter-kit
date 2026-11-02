import { useEffect, useRef, useState } from "react";
import type { DynamicView } from "@shared/types";
import { DynamicViewRenderer } from "./charts/DynamicViewRenderer";

interface Props {
  views: DynamicView[]; // newest first, per shared/state_store.py's ordering
}

// Layered on top of the fixed panels rather than replacing them (see the
// comment atop hermes-plugins/jarvis/tools_insights.py for why) — this only
// renders when Jarvis has actually generated something, and auto-reopens
// on a fresh view even if the user dismissed a previous one.
export function InsightsPanel({ views }: Props) {
  const [dismissed, setDismissed] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const lastSeenId = useRef<string | null>(null);

  useEffect(() => {
    const newestId = views[0]?.id ?? null;
    if (newestId && newestId !== lastSeenId.current) {
      lastSeenId.current = newestId;
      setDismissed(false);
      setSelectedIndex(0);
    }
  }, [views]);

  if (dismissed || views.length === 0) return null;

  const view = views[Math.min(selectedIndex, views.length - 1)];

  return (
    <div
      style={{
        border: "1px solid var(--panel-border)",
        // Fully solid, unlike --panel-fill (rgba(...,0.55)) used by the
        // other panels — those sit directly on the app background with
        // nothing behind them, but this one overlays real panel content
        // underneath it, so any transparency here shows through as
        // ghosting/bleed-through rather than a clean covering surface.
        background: "#04141a",
        borderRadius: 10,
        boxShadow: "0 0 24px rgba(58,214,255,0.15)",
        display: "flex",
        flexDirection: "column",
        maxHeight: "100%",
        overflow: "hidden",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "10px 16px",
          borderBottom: "1px solid rgba(58,214,255,0.25)",
        }}
      >
        <span style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)", fontWeight: 700 }}>
          {view.title}
        </span>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {views.length > 1 && (
            <div style={{ display: "flex", gap: 5 }}>
              {views.map((v, i) => (
                <button
                  key={v.id}
                  onClick={() => setSelectedIndex(i)}
                  title={v.title}
                  style={{
                    width: 7,
                    height: 7,
                    borderRadius: "50%",
                    border: "none",
                    padding: 0,
                    cursor: "pointer",
                    background: i === selectedIndex ? "var(--cyan)" : "rgba(58,214,255,0.25)",
                  }}
                />
              ))}
            </div>
          )}
          <button
            onClick={() => setDismissed(true)}
            style={{ background: "transparent", border: "none", color: "var(--text-muted-2)", cursor: "pointer", fontSize: 14, lineHeight: 1 }}
          >
            ✕
          </button>
        </div>
      </div>
      <div style={{ padding: "14px 16px", overflow: "auto" }}>
        <DynamicViewRenderer view={view} />
      </div>
    </div>
  );
}

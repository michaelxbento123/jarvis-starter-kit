import type { ReactNode } from "react";

export type PanelCorner = "top-left" | "bottom-left" | "bottom-right";

const CLIP_PATHS: Record<PanelCorner, (cut: number) => string> = {
  "top-left": (c) => `polygon(${c}px 0, 100% 0, 100% 100%, 0 100%, 0 ${c}px)`,
  "bottom-left": (c) => `polygon(0 0, 100% 0, 100% 100%, ${c}px 100%, 0 calc(100% - ${c}px))`,
  "bottom-right": (c) => `polygon(0 0, 100% 0, 100% calc(100% - ${c}px), calc(100% - ${c}px) 100%, 0 100%)`,
};

interface Props {
  title: string;
  corner: PanelCorner;
  cut?: number;
  badge?: string;
  onClick?: () => void;
  children: ReactNode;
}

// The HUD panel shell used by every panel in docs/design/TripleMonitorView.dc.html
// and LaptopView.dc.html — angled "cut corner" via clip-path, cyan border/fill.
export function Panel({ title, corner, cut = 14, badge, onClick, children }: Props) {
  return (
    <div
      onClick={onClick}
      style={{
        border: "1px solid var(--panel-border)",
        background: "var(--panel-fill)",
        clipPath: CLIP_PATHS[corner](cut),
        display: "flex",
        flexDirection: "column",
        cursor: onClick ? "pointer" : undefined,
        height: "100%",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "12px 18px",
          borderBottom: "1px solid rgba(58,214,255,0.25)",
        }}
      >
        <span style={{ fontFamily: "var(--font-heading)", fontSize: 15, letterSpacing: 2, color: "var(--cyan)", fontWeight: 700 }}>
          {title}
        </span>
        {badge && <span style={{ fontFamily: "var(--font-body)", fontSize: 12, color: "var(--text-muted-2)" }}>{badge}</span>}
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>{children}</div>
    </div>
  );
}

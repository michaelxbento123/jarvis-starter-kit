import type { ReactNode } from "react";

export function DetailModal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div
      onClick={onClose}
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(1,3,4,0.75)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        zIndex: 100,
      }}
    >
      <div
        className="jv-modal-box" onClick={(e) => e.stopPropagation()}
        style={{
          width: "min(720px, 90vw)",
          maxHeight: "80vh",
          overflowY: "auto",
          background: "rgba(6,20,26,0.95)",
          border: "1px solid var(--panel-border)",
          borderRadius: 8,
          boxShadow: "0 0 40px rgba(58,214,255,0.2)",
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "14px 20px",
            borderBottom: "1px solid rgba(58,214,255,0.25)",
            position: "sticky",
            top: 0,
            background: "rgba(6,20,26,0.95)",
          }}
        >
          <span style={{ fontFamily: "var(--font-heading)", fontSize: 15, letterSpacing: 2, color: "var(--cyan)", fontWeight: 700 }}>
            {title}
          </span>
          <button
            className="jv-close"
            onClick={onClose}
            style={{ background: "transparent", border: "none", color: "var(--text-muted-2)", cursor: "pointer", fontSize: 16 }}
          >
            ✕
          </button>
        </div>
        <div style={{ padding: 20 }}>{children}</div>
      </div>
    </div>
  );
}

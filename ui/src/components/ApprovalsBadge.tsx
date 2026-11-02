import { useState } from "react";
import type { PendingApproval } from "@shared/types";

interface Props {
  approvals: PendingApproval[];
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
}

// The "pending suggestion" indicator build-spec Section 4 asks for, plus
// the same queue doubles as Gmail's send-confirmation surface (Section 3).
export function ApprovalsBadge({ approvals, onApprove, onReject }: Props) {
  const [open, setOpen] = useState(false);
  const pending = approvals.filter((a) => a.status === "pending");
  if (pending.length === 0) return null;

  return (
    <div style={{ position: "absolute", top: 12, right: 16, zIndex: 10 }}>
      <button
        onClick={() => setOpen((v) => !v)}
        style={{
          fontFamily: "var(--font-heading)",
          fontSize: 11,
          letterSpacing: 1.5,
          color: "#010304",
          background: "var(--cyan)",
          border: "none",
          borderRadius: 12,
          padding: "5px 12px",
          cursor: "pointer",
          boxShadow: "0 0 12px rgba(58,214,255,0.5)",
        }}
      >
        {pending.length} PENDING
      </button>

      {open && (
        <div
          style={{
            marginTop: 8,
            width: 340,
            background: "rgba(4,14,18,0.95)",
            border: "1px solid var(--panel-border)",
            borderRadius: 8,
            padding: 12,
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          {pending.map((a) => (
            <div key={a.id} style={{ borderBottom: "1px solid rgba(58,214,255,0.15)", paddingBottom: 10 }}>
              <div style={{ fontSize: 12, color: "var(--text-bright)", marginBottom: 8 }}>{a.summary}</div>
              <div style={{ display: "flex", gap: 8 }}>
                <ActionButton label="APPROVE" onClick={() => onApprove(a.id)} />
                <ActionButton label="REJECT" onClick={() => onReject(a.id)} muted />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function ActionButton({ label, onClick, muted }: { label: string; onClick: () => void; muted?: boolean }) {
  return (
    <button
      onClick={onClick}
      style={{
        fontFamily: "var(--font-heading)",
        fontSize: 10,
        letterSpacing: 1,
        color: muted ? "var(--text-muted-2)" : "var(--cyan)",
        background: "transparent",
        border: `1px solid ${muted ? "rgba(91,154,168,0.4)" : "rgba(58,214,255,0.4)"}`,
        borderRadius: 10,
        padding: "4px 10px",
        cursor: "pointer",
      }}
    >
      {label}
    </button>
  );
}

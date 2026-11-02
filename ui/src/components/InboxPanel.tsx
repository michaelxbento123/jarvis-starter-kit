import type { InboxMessage } from "@shared/types";
import { Panel } from "./Panel";

function timeAgo(unixSeconds: number): string {
  const diffMin = Math.max(0, Math.round((Date.now() / 1000 - unixSeconds) / 60));
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin} min ago`;
  const hr = Math.round(diffMin / 60);
  return `${hr} hr ago`;
}

export function InboxPanel({
  messages,
  onExpand,
  cut,
}: {
  messages: InboxMessage[];
  onExpand: () => void;
  cut?: number;
}) {
  const shown = messages.slice(0, 3);
  // Only show which account a message is from once there's more than one
  // connected — noise for the common single-inbox case, useful once you've
  // connected a second account via scripts/connect_gmail_account.py.
  const multiAccount = new Set(messages.map((m) => m.account_id)).size > 1;

  return (
    <Panel title="INBOX" corner="bottom-right" cut={cut} badge={`${messages.length} NEW`} onClick={onExpand}>
      <div style={{ padding: "14px 18px", display: "flex", flexDirection: "column", gap: 14 }}>
        {shown.length === 0 && <EmptyRow />}
        {shown.map((m) => (
          <div key={m.id} style={{ display: "flex", gap: 12, alignItems: "baseline" }}>
            <span
              style={{
                width: 7,
                height: 7,
                borderRadius: "50%",
                background: "var(--cyan)",
                boxShadow: "0 0 6px var(--cyan)",
                flex: "none",
              }}
            />
            <div>
              <div style={{ fontSize: 14, color: "var(--text-bright)", fontFamily: "var(--font-body)" }}>
                {m.sender} — {m.subject}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 3 }}>
                {multiAccount && <span style={{ color: "var(--text-muted-2)" }}>{m.account_id} · </span>}
                {timeAgo(m.received_at)}
              </div>
            </div>
          </div>
        ))}
      </div>
    </Panel>
  );
}

function EmptyRow() {
  return <div style={{ fontSize: 12, color: "var(--text-muted)" }}>No messages yet.</div>;
}

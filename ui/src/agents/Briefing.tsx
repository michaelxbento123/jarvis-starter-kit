import { useEffect, useState } from "react";
import { BRIDGE_HTTP } from "./useAgents";
import { DetailModal } from "../components/DetailModal";

// Today's 9:00am briefing: written after every agent briefs Jarvis 8:00–8:55.
export function useTodaysBriefing() {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    let stop = false;
    async function load() {
      try {
        const r = await fetch(`${BRIDGE_HTTP}/api/briefing/today`);
        const d = await r.json();
        if (!stop) setText(d.ready ? d.text : null);
      } catch {
        /* bridge starting up */
      }
    }
    load();
    const t = window.setInterval(load, 5 * 60 * 1000);
    return () => {
      stop = true;
      window.clearInterval(t);
    };
  }, []);
  return [text, setText] as const;
}

export function BriefingModal({ text, onClose }: { text: string; onClose: () => void }) {
  const [note, setNote] = useState("");
  const today = new Date().toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
  return (
    <DetailModal title={`9:00 BRIEFING · ${today.toUpperCase()}`} onClose={onClose}>
      <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginBottom: 14 }}>
        Every agent briefed Jarvis between 8:00 and 8:55. Here's the rundown.
      </div>
      <div style={{ fontSize: 14.5, color: "var(--text-bright-2)", lineHeight: 1.65, whiteSpace: "pre-wrap" }}>{text}</div>
      <div style={{ display: "flex", gap: 10, marginTop: 20, alignItems: "center" }}>
        <button
          onClick={async () => {
            setNote("Jarvis is reading it to you…");
            try {
              await fetch(`${BRIDGE_HTTP}/api/turn`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ prompt: "Read me today's briefing, sir-style, needs-you items first.", speak: true }),
              });
              setNote("");
            } catch {
              setNote("Couldn't reach Jarvis.");
            }
          }}
          style={{
            background: "rgba(58,214,255,0.1)",
            border: "1px solid rgba(58,214,255,0.55)",
            color: "var(--cyan)",
            borderRadius: 16,
            padding: "7px 16px",
            fontFamily: "var(--font-body)",
            fontSize: 12.5,
            cursor: "pointer",
          }}
        >
          Read it to me
        </button>
        {note && <span style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{note}</span>}
      </div>
    </DetailModal>
  );
}

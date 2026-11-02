import { useEffect, useRef, useState } from "react";
import type { JarvisMode } from "@shared/types";

interface Props {
  mode: JarvisMode;
  lastResponse: string;
  onSubmit: (prompt: string) => void;
  scale?: number;
}

// Always-visible text box: type and press Enter (or click Send). It used to be
// a label you had to click first, which nobody could find.
import { BRIDGE_HTTP, IS_REMOTE } from "../bridgeUrl";

// Small mic switch at the left of the bar: on = listening for "Hey Jarvis",
// off = the microphone is fully closed (the Mac's orange mic light goes out).
function MicToggle({ scale }: { scale: number }) {
  const [on, setOn] = useState<boolean | null>(null);
  const [available, setAvailable] = useState(true);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    fetch(`${BRIDGE_HTTP}/api/mic`)
      .then((r) => r.json())
      .then((d) => {
        setOn(!!d.on);
        setAvailable(d.available !== false);
      })
      .catch(() => setOn(null));
  }, []);
  if (on === null || !available) return null;
  const toggle = async () => {
    setBusy(true);
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/mic`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: !on }) })).json();
      setOn(!!d.on);
    } catch {
      /* keep current state */
    }
    setBusy(false);
  };
  const size = 18 * scale;
  return (
    <button
      onClick={toggle}
      disabled={busy}
      title={on ? "Microphone on — say “Hey Jarvis”. Click to turn off." : "Microphone off. Click to turn on."}
      aria-label={on ? "Turn microphone off" : "Turn microphone on"}
      style={{
        flex: "none",
        width: 30 * scale,
        height: 30 * scale,
        borderRadius: "50%",
        border: "none",
        background: "transparent",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        cursor: busy ? "default" : "pointer",
        opacity: busy ? 0.5 : on ? 0.9 : 0.4,
        transition: "opacity 0.2s",
        padding: 0,
      }}
    >
      <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={on ? "var(--cyan)" : "var(--text-muted-2)"} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <rect x="9" y="3" width="6" height="11" rx="3" />
        <path d="M5 11a7 7 0 0 0 14 0" />
        <path d="M12 18v3" />
        {!on && <path d="M4 4l16 16" />}
      </svg>
    </button>
  );
}

// On the phone: tap the mic to talk to Jarvis, tap again to send. The clip is transcribed on the Mac and the
// answer is spoken back on the phone (nothing plays out loud on the Mac).
const SILENT = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
function PhoneTalk({ scale }: { scale: number }) {
  const [state, setState] = useState<"idle" | "rec" | "send">("idle");
  const [note, setNote] = useState("");
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const player = useRef<HTMLAudioElement | null>(null);
  async function start() {
    setNote("");
    try {
      if (!player.current) player.current = new Audio();
      player.current.src = SILENT;                // unlocks playback on iPhone (must happen on a tap)
      player.current.play().catch(() => {});
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const type = ["audio/mp4", "audio/webm", "audio/ogg"].find((t) => (window.MediaRecorder as unknown as { isTypeSupported?: (t: string) => boolean })?.isTypeSupported?.(t));
      const r = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
      chunks.current = [];
      r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      r.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setState("send");
        const blob = new Blob(chunks.current, { type: r.mimeType || type || "audio/mp4" });
        const fd = new FormData();
        fd.append("audio", blob, "clip" + (blob.type.includes("webm") ? ".webm" : ".mp4"));
        try {
          const d = await (await fetch(`${BRIDGE_HTTP}/api/voice/phone`, { method: "POST", body: fd })).json();
          if (d.error) setNote(d.error);
          else {
            setNote(`You: “${d.transcript}”`);
            if (d.audio && player.current) {
              player.current.src = `${BRIDGE_HTTP}${d.audio}`;
              player.current.play().catch(() => {});
            }
          }
        } catch {
          setNote("Couldn't reach Jarvis.");
        }
        setState("idle");
      };
      rec.current = r;
      r.start();
      setState("rec");
    } catch {
      setNote("Allow the microphone for this page (Settings → Safari → Microphone) and try again.");
      setState("idle");
    }
  }
  const size = 30 * scale;
  return (
    <>
      <button
        onClick={() => (state === "rec" ? rec.current?.stop() : state === "idle" ? start() : undefined)}
        title={state === "rec" ? "Tap to send" : "Tap to talk to Jarvis"}
        style={{ width: size + 10, height: size + 10, borderRadius: (size + 10) / 2, flex: "none", padding: 0, cursor: "pointer",
                 border: `1px solid ${state === "rec" ? "#ff6b6b" : "rgba(58,214,255,0.6)"}`,
                 background: state === "rec" ? "rgba(255,107,107,0.2)" : "rgba(58,214,255,0.08)", color: state === "rec" ? "#ff6b6b" : "var(--cyan)", fontSize: 15 * scale }}>
        {state === "rec" ? "■" : state === "send" ? "…" : "Mic"}
      </button>
      {note && <div style={{ position: "absolute", bottom: "100%", left: 12, right: 12, marginBottom: 6, fontSize: 12, color: "var(--text-bright-2)", background: "rgba(4,14,18,0.92)", border: "1px solid rgba(58,214,255,0.3)", borderRadius: 10, padding: "6px 10px" }} onClick={() => setNote("")}>{note}</div>}
    </>
  );
}

export function CommandBar({ mode, onSubmit, scale = 1 }: Props) {
  const [draft, setDraft] = useState("");
  const badgeText = mode === "listening" ? "LISTENING" : mode === "speaking" ? "SPEAKING" : mode === "thinking" ? "THINKING" : "READY";
  const send = () => {
    const text = draft.trim();
    if (!text) return;
    onSubmit(text);
    setDraft("");
  };

  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 12 * scale,
        background: "rgba(4,14,18,0.92)",
        border: "1px solid rgba(58,214,255,0.6)",
        borderRadius: 26 * scale,
        padding: `${10 * scale}px ${12 * scale}px ${10 * scale}px ${10 * scale}px`,
        boxShadow: "0 0 24px rgba(58,214,255,0.18)",
        position: "relative",
      }}
    >
      {IS_REMOTE ? <PhoneTalk scale={scale} /> : <MicToggle scale={scale} />}
      <input
        autoFocus={!IS_REMOTE}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") send();
          else if (e.key === "Escape") setDraft("");
        }}
        placeholder={mode === "thinking" ? "Jarvis is working… you can type your next message" : "Type to Jarvis and press Enter…"}
        style={{
          flex: 1,
          minWidth: 0,
          background: "transparent",
          border: "none",
          outline: "none",
          fontFamily: "var(--font-body)",
          fontSize: 15 * scale,
          color: "var(--text-bright)",
          caretColor: "var(--cyan)",
        }}
      />
      <span
        className="jv-badge"
        style={{
          fontFamily: "var(--font-heading)",
          fontSize: 10 * scale,
          letterSpacing: 2,
          color: "var(--text-muted-2)",
          whiteSpace: "nowrap",
        }}
      >
        {badgeText}
      </span>
      <button
        onClick={send}
        disabled={!draft.trim()}
        style={{
          fontFamily: "var(--font-heading)",
          fontSize: 11 * scale,
          letterSpacing: 2,
          color: draft.trim() ? "#010304" : "var(--text-muted-2)",
          background: draft.trim() ? "var(--cyan)" : "transparent",
          border: "1px solid rgba(58,214,255,0.5)",
          borderRadius: 16 * scale,
          padding: `${7 * scale}px ${16 * scale}px`,
          cursor: draft.trim() ? "pointer" : "default",
          whiteSpace: "nowrap",
        }}
      >
        SEND
      </button>
    </div>
  );
}

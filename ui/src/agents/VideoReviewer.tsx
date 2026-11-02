import { useCallback, useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { BRIDGE_HTTP } from "./useAgents";

interface Video {
  id: string;
  title: string;
  caption: string;
  hashtags: string[];
  seconds: number;
  created: string;
  status: "pending_review" | "scheduled" | "revising";
  posts_at: string | null;
  why: string | null;
  note: string | null;
  pin_comment?: string | null;
  hook_text?: string | null;
}

// Full-screen review player: watch each draft, then Approve / Reject / Delete.
// Opened by Jarvis ("show me the videos") or from the Social Media Manager card.
export function VideoReviewer({ startId, onClose, onAsk }: { startId?: string | null; onClose: () => void; onAsk: (p: string) => void }) {
  const [videos, setVideos] = useState<Video[] | null>(null);
  const [idx, setIdx] = useState(0);
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const load = useCallback(async (keepId?: string | null) => {
    try {
      const r = await fetch(`${BRIDGE_HTTP}/api/social/review-queue`);
      const data = await r.json();
      const list: Video[] = data.videos ?? [];
      setVideos(list);
      const at = keepId ? list.findIndex((v) => v.id === keepId) : -1;
      setIdx(at >= 0 ? at : 0);
    } catch {
      setVideos([]);
      setNote("Couldn't reach Jarvis to load the videos.");
    }
  }, []);

  useEffect(() => {
    load(startId);
  }, [load, startId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const v = videos && videos.length ? videos[Math.min(idx, videos.length - 1)] : null;

  async function post(url: string, body: object) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return r.json();
  }

  async function act(kind: "approve" | "reject" | "delete" | "revise") {
    if (!v) return;
    setBusy(true);
    try {
      let d: { message?: string; error?: string } = {};
      if (kind === "approve") d = await post(`${BRIDGE_HTTP}/api/social/review/${v.id}`, { decision: "approve" });
      if (kind === "delete") d = await post(`${BRIDGE_HTTP}/api/social/delete/${v.id}`, {});
      if (kind === "revise") d = await post(`${BRIDGE_HTTP}/api/social/revise/${v.id}`, { note: feedback });
      if (kind === "reject") {
        // Throw it out entirely: save the note for future videos, delete it, and ask for a different one.
        await post(`${BRIDGE_HTTP}/api/social/review/${v.id}`, { decision: "reject", feedback });
        d = await post(`${BRIDGE_HTTP}/api/social/delete/${v.id}`, {});
        onAsk(
          `I threw out the video "${v.title}"${feedback.trim() ? ` because: ${feedback.trim()}` : ""}. Have the social media manager make a new video on a different topic, following my feedback.`,
        );
      }
      setNote(d.message || d.error || "");
      setFeedback("");
      setConfirmDelete(false);
      await load(kind === "revise" ? v.id : null);
    } catch {
      setNote("Couldn't reach Jarvis — try again.");
    }
    setBusy(false);
  }

  // While a video is being fixed, refresh every few seconds so the new one shows up on its own.
  const anyRevising = !!videos?.some((x) => x.status === "revising");
  useEffect(() => {
    if (!anyRevising) return;
    const t = window.setInterval(() => load(v?.status === "revising" ? null : v?.id ?? null), 5000);
    return () => window.clearInterval(t);
  }, [anyRevising, load, v?.id, v?.status]);

  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 150, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div
        className="jv-modal-box" onClick={(e) => e.stopPropagation()}
        style={{
          width: "min(1000px, 94vw)",
          height: "min(860px, 92vh)",
          background: "rgba(6,20,26,0.97)",
          border: "1px solid var(--panel-border)",
          borderRadius: 10,
          boxShadow: "0 0 50px rgba(58,214,255,0.2)",
          display: "flex",
          flexDirection: "column",
          overflow: "hidden",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 20px", borderBottom: "1px solid rgba(58,214,255,0.25)" }}>
          <span style={{ fontFamily: "var(--font-heading)", fontSize: 14, letterSpacing: 2, color: "var(--cyan)", fontWeight: 700 }}>
            VIDEO REVIEW {videos && videos.length > 0 ? `· ${Math.min(idx, videos.length - 1) + 1} OF ${videos.length}` : ""}
          </span>
          <button className="jv-close" onClick={onClose} style={{ background: "transparent", border: "none", color: "var(--text-muted-2)", cursor: "pointer", fontSize: 18 }}>
            ✕
          </button>
        </div>

        {videos === null ? (
          <div style={{ padding: 30, color: "var(--text-muted-2)" }}>Loading…</div>
        ) : !v ? (
          <div style={{ padding: 30, color: "var(--text-bright-2)", fontSize: 14 }}>
            No videos waiting for review right now.
            {note && <div style={{ marginTop: 10, color: "var(--text-muted-2)" }}>{note}</div>}
          </div>
        ) : (
          <div className="jv-vr-body" style={{ flex: 1, minHeight: 0, display: "flex", gap: 22, padding: 20 }}>
            {/* player */}
            <div className="jv-vr-player" style={{ flex: "none", height: "100%", aspectRatio: "9 / 16", maxWidth: "48%", background: "#000", borderRadius: 8, overflow: "hidden", position: "relative" }}>
              <video key={v.id} src={`${BRIDGE_HTTP}/api/social/video/${v.id}`} controls autoPlay playsInline style={{ width: "100%", height: "100%", objectFit: "contain", background: "#000" }} />
            </div>

            {/* details + actions */}
            <div className="jv-vr-details" style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 14, overflowY: "auto" }}>
              <div style={{ fontSize: 18, color: "var(--text-bright)", fontWeight: 700, lineHeight: 1.35 }}>{v.title}</div>
              <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>
                {v.seconds}s · made {v.created} ·{" "}
                {v.status === "scheduled" ? (
                  <span style={{ color: "#5be3a0" }}>approved — posts {v.posts_at}</span>
                ) : v.status === "revising" ? (
                  <span style={{ color: "var(--cyan)" }}>being fixed…</span>
                ) : (
                  <span style={{ color: "#ffb020" }}>waiting for you</span>
                )}
              </div>
              <div>
                <div style={label}>CAPTION</div>
                <div style={{ fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.5, whiteSpace: "pre-wrap" }}>{v.caption}</div>
                <div style={{ fontSize: 12, color: "var(--text-accent)", marginTop: 6 }}>{v.hashtags.map((h) => (h.startsWith("#") ? h : `#${h}`)).join(" ")}</div>
              </div>
              {v.pin_comment && (
                <div>
                  <div style={label}>COMMENT TO PIN AFTER IT POSTS</div>
                  <div style={{ fontSize: 12.5, color: "var(--text-bright-2)", lineHeight: 1.5 }}>{v.pin_comment}</div>
                  <button
                    onClick={() => { try { void navigator.clipboard?.writeText(v.pin_comment || ""); } catch { /* ignore */ } }}
                    style={{ ...btn, marginTop: 6, fontSize: 12, padding: "5px 10px" }}
                  >
                    Copy comment
                  </button>
                </div>
              )}
              {v.why && (
                <div>
                  <div style={label}>WHY THIS TOPIC</div>
                  <div style={{ fontSize: 12.5, color: "var(--text-body)", lineHeight: 1.5 }}>{v.why}</div>
                </div>
              )}

              <div style={{ marginTop: "auto", display: "flex", flexDirection: "column", gap: 10 }}>
                {v.status === "pending_review" && (
                  <button disabled={busy} onClick={() => act("approve")} style={{ ...btn, background: "rgba(91,227,160,0.15)", color: "#5be3a0", borderColor: "rgba(91,227,160,0.7)", fontSize: 14, padding: "10px" }}>
                    ✓ Approve — post at the next slot
                  </button>
                )}
                {v.status === "revising" && (
                  <div style={{ border: "1px solid rgba(58,214,255,0.4)", borderRadius: 8, padding: "10px 12px", fontSize: 12.5, color: "var(--text-bright-2)", lineHeight: 1.5 }}>
                    Fixing this video with your note:
                    <div style={{ color: "var(--text-accent)", margin: "4px 0" }}>“{v.note}”</div>
                    The new version takes a few minutes and will replace this one here automatically.
                  </div>
                )}
                {v.status === "pending_review" && (
                  <>
                    <textarea
                      value={feedback}
                      onChange={(e) => setFeedback(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && feedback.trim()) act("revise");
                      }}
                      placeholder="What should change? e.g. “make the hook more surprising” or “captions bigger”"
                      rows={3}
                      style={{
                        background: "rgba(4,14,18,0.8)",
                        border: "1px solid rgba(58,214,255,0.35)",
                        borderRadius: 8,
                        padding: "8px 12px",
                        color: "var(--text-bright)",
                        fontFamily: "var(--font-body)",
                        fontSize: 12.5,
                        outline: "none",
                        resize: "none",
                      }}
                    />
                    <button
                      disabled={busy || !feedback.trim()}
                      onClick={() => act("revise")}
                      style={{ ...btn, background: feedback.trim() ? "rgba(58,214,255,0.18)" : "transparent", fontSize: 13.5, padding: "9px", opacity: feedback.trim() ? 1 : 0.5 }}
                    >
                      ✎ Send note — fix this video
                    </button>
                    <button disabled={busy} onClick={() => act("reject")} style={{ ...btn, color: "#ffb020", borderColor: "rgba(255,176,32,0.6)" }}>
                      ✕ Throw it out — make a different video
                    </button>
                  </>
                )}
                {!confirmDelete ? (
                  <button disabled={busy} onClick={() => setConfirmDelete(true)} style={{ ...btn, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.45)" }}>
                    Delete this video
                  </button>
                ) : (
                  <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <span style={{ fontSize: 12, color: "#ff8a8a", flex: 1 }}>Delete “{v.title}”{v.status === "scheduled" ? " and cancel its post" : ""}?</span>
                    <button disabled={busy} onClick={() => act("delete")} style={{ ...btn, background: "rgba(255,107,107,0.2)", color: "#ff8a8a", borderColor: "rgba(255,107,107,0.7)" }}>
                      Yes, delete
                    </button>
                    <button onClick={() => setConfirmDelete(false)} style={btn}>
                      Keep
                    </button>
                  </div>
                )}
                {note && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{note}</div>}
                <div style={{ display: "flex", justifyContent: "space-between", marginTop: 4 }}>
                  <button disabled={idx <= 0} onClick={() => { setIdx(idx - 1); setNote(""); setConfirmDelete(false); }} style={{ ...btn, opacity: idx <= 0 ? 0.4 : 1 }}>
                    ← Previous
                  </button>
                  <button disabled={idx >= videos.length - 1} onClick={() => { setIdx(idx + 1); setNote(""); setConfirmDelete(false); }} style={{ ...btn, opacity: idx >= videos.length - 1 ? 0.4 : 1 }}>
                    Next →
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

const label: CSSProperties = { fontFamily: "var(--font-heading)", fontSize: 10, letterSpacing: 2, color: "var(--cyan)", marginBottom: 5 };
const btn: CSSProperties = {
  background: "rgba(58,214,255,0.08)",
  border: "1px solid rgba(58,214,255,0.5)",
  color: "var(--cyan)",
  borderRadius: 18,
  padding: "7px 14px",
  fontFamily: "var(--font-body)",
  fontSize: 12.5,
  cursor: "pointer",
};

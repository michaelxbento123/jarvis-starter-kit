import { useCallback, useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { BRIDGE_HTTP } from "./useAgents";

interface Item {
  key: string;
  provider: "gmail" | "mailbox";
  account: string;
  id: string;
  thread_id: string | null;
  from: string;
  subject: string;
  date: string;
  snippet: string;
}
interface Draft {
  text: string;
  to: string;
  subject: string;
  draft_id: string | null;
}

// Emails from people you know that you've read but not answered. Preview each
// one and decide: reply (Jarvis drafts it in your mail app, never sends), no
// reply needed, or remind me tomorrow.
function attUrl(it: Item, ref: string) {
  return `${BRIDGE_HTTP}/api/inbox/attachment?provider=${it.provider}&account=${encodeURIComponent(it.account)}&id=${encodeURIComponent(it.id)}&ref=${encodeURIComponent(ref)}`;
}

export function ReplyReviewer({ startKey, onClose }: { startKey?: string | null; onClose: () => void }) {
  const [items, setItems] = useState<Item[] | null>(null);
  const [idx, setIdx] = useState(0);
  const [body, setBody] = useState<string>("");
  const [atts, setAtts] = useState<{ name: string; type: string; size: number; ref: string }[]>([]);
  const [big, setBig] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [current, setCurrent] = useState<Item | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (keep?: string | null) => {
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/inbox/awaiting`)).json();
      const list: Item[] = d.items ?? [];
      setItems(list);
      const at = keep ? list.findIndex((x) => x.key === keep) : -1;
      setIdx(at >= 0 ? at : 0);
    } catch {
      setItems([]);
      setMsg("Couldn't reach Jarvis.");
    }
  }, []);

  useEffect(() => {
    load(startKey);
  }, [load, startKey]);

  const it = current ?? (items && items.length ? items[Math.min(idx, items.length - 1)] : null);

  useEffect(() => {
    if (!it) return;
    let stop = false;
    setBody("Loading the email…");
    setAtts([]);
    setBig(null);
    fetch(`${BRIDGE_HTTP}/api/inbox/message?provider=${it.provider}&account=${encodeURIComponent(it.account)}&id=${encodeURIComponent(it.id)}`)
      .then((r) => r.json())
      .then((d) => {
        if (stop) return;
        setBody(d.ok ? d.body || it.snippet : `Couldn't open it (${d.error}). Preview: ${it.snippet}`);
        setAtts(d.ok ? d.attachments || [] : []);
      })
      .catch(() => !stop && setBody(it.snippet));
    return () => {
      stop = true;
    };
  }, [it?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  async function decide(decision: "skip" | "later") {
    if (!it) return;
    setBusy(true);
    const d = await (await fetch(`${BRIDGE_HTTP}/api/inbox/decide`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: it.key, decision }) })).json();
    setMsg(d.message || "");
    next();
    setBusy(false);
  }

  async function writeReply() {
    if (!it) return;
    setBusy(true);
    setMsg(draft ? "Rewriting the draft…" : "Writing your reply…");
    try {
      const d = await (
        await fetch(`${BRIDGE_HTTP}/api/inbox/draft-reply`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ key: it.key, provider: it.provider, account: it.account, id: it.id, thread_id: it.thread_id, note, draft_id: draft?.draft_id }),
        })
      ).json();
      if (d.ok) {
        setCurrent(it); // keep this email on screen while you look at the draft
        setDraft({ text: d.text, to: d.to, subject: d.subject, draft_id: d.draft_id });
        setNote("");
      }
      setMsg(d.message || "");
    } catch {
      setMsg("Couldn't reach Jarvis — try again.");
    }
    setBusy(false);
  }

  function next() {
    setDraft(null);
    setCurrent(null);
    setNote("");
    load(null);
  }

  const name = (s: string) => (s.split("<")[0].replace(/"/g, "").trim() || s);

  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 150, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div className="jv-modal-box" onClick={(e) => e.stopPropagation()} style={{ width: "min(900px, 94vw)", height: "min(880px, 92vh)", background: "rgba(6,20,26,0.97)", border: "1px solid var(--panel-border)", borderRadius: 10, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 20px", borderBottom: "1px solid rgba(58,214,255,0.25)" }}>
          <span style={{ fontFamily: "var(--font-heading)", fontSize: 14, letterSpacing: 2, color: "var(--cyan)", fontWeight: 700 }}>
            WAITING FOR YOUR REPLY {items && items.length > 0 && !current ? `· ${Math.min(idx, items.length - 1) + 1} OF ${items.length}` : ""}
          </span>
          <button className="jv-close" onClick={onClose} style={{ background: "transparent", border: "none", color: "var(--text-muted-2)", cursor: "pointer", fontSize: 18 }}>✕</button>
        </div>

        {items === null ? (
          <div style={{ padding: 30, color: "var(--text-muted-2)" }}>Loading…</div>
        ) : !it ? (
          <div style={{ padding: 30, color: "var(--text-bright-2)", fontSize: 14, lineHeight: 1.6 }}>
            You're all caught up — nothing from people you know is waiting on a reply.
            {msg && <div style={{ marginTop: 10, color: "var(--text-muted-2)" }}>{msg}</div>}
          </div>
        ) : (
          <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", padding: "16px 22px", gap: 12 }}>
            <div>
              <div style={{ fontSize: 16, color: "var(--text-bright)", fontWeight: 700 }}>{name(it.from)}</div>
              <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 3 }}>
                {it.subject} · {it.date.replace(/ [+-]\d{4}.*$/, "")} · {it.account}
              </div>
            </div>
            <div style={{ flex: draft ? "0 1 40%" : 1, minHeight: 80, overflowY: "auto", background: "rgba(234,252,255,0.04)", border: "1px solid rgba(58,214,255,0.2)", borderRadius: 8, padding: "14px 18px", fontSize: 14, color: "var(--text-bright-2)", lineHeight: 1.6, whiteSpace: "pre-wrap" }}>
              {body}
              {atts.length > 0 && (
                <div style={{ marginTop: 14 }}>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
                    {atts.filter((a) => a.type.startsWith("image/")).map((a) => {
                      const src = attUrl(it, a.ref);
                      return (
                        <img
                          key={a.ref}
                          src={src}
                          alt={a.name}
                          title={`${a.name} — click to enlarge`}
                          onClick={() => setBig(big === src ? null : src)}
                          style={{ maxHeight: 220, maxWidth: "100%", borderRadius: 6, border: "1px solid rgba(58,214,255,0.25)", cursor: "zoom-in", background: "#fff" }}
                        />
                      );
                    })}
                  </div>
                  {atts.filter((a) => !a.type.startsWith("image/")).map((a) => (
                    <div key={a.ref} style={{ marginTop: 8, fontSize: 13 }}>
                      Attachment:{" "}
                      <a href={attUrl(it, a.ref)} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)" }}>
                        {a.name}
                      </a>{" "}
                      <span style={{ color: "var(--text-muted-2)", fontSize: 11 }}>({Math.max(1, Math.round(a.size / 1024))} KB — click to open)</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
            {big && (
              <div onClick={() => setBig(null)} style={{ position: "fixed", inset: 0, zIndex: 200, background: "rgba(0,0,0,0.9)", display: "flex", alignItems: "center", justifyContent: "center", cursor: "zoom-out" }}>
                <img src={big} alt="" style={{ maxWidth: "92vw", maxHeight: "92vh", borderRadius: 6, background: "#fff" }} />
              </div>
            )}

            {draft && (
              <div style={{ flex: "1 1 auto", minHeight: 80, overflowY: "auto", border: "1px solid rgba(91,227,160,0.45)", borderRadius: 8, padding: "12px 16px" }}>
                <div style={{ fontSize: 11, letterSpacing: 1.5, color: "#5be3a0", marginBottom: 6 }}>YOUR DRAFT REPLY — SAVED IN YOUR DRAFTS, NOT SENT</div>
                <div style={{ fontSize: 14, color: "var(--text-bright)", lineHeight: 1.6, whiteSpace: "pre-wrap" }}>{draft.text}</div>
              </div>
            )}

            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (!busy) writeReply();
                }
              }}
              placeholder={draft ? "Want it changed? e.g. “shorter”, “say I'm free Friday”" : "Optional: what should the reply say? e.g. “tell him yes, Friday works”"}
              rows={2}
              style={inputStyle}
            />
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: -6 }}>Press Enter to send your note (Shift+Enter for a new line).</div>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <button disabled={busy} onClick={writeReply} style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)", background: "rgba(91,227,160,0.1)" }}>
                {draft ? (note.trim() ? "✎ Rewrite with my note" : "✎ Rewrite the draft") : note.trim() ? "Send note — draft my reply" : "Reply — draft it for me"}
              </button>
              {draft ? (
                <button disabled={busy} onClick={next} style={btn}>Done — next email →</button>
              ) : (
                <>
                  <button disabled={busy} onClick={() => decide("skip")} style={btn}>No reply needed</button>
                  <button disabled={busy} onClick={() => decide("later")} style={btn}>Remind me tomorrow</button>
                </>
              )}
            </div>
            {msg && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{msg}</div>}
            {!draft && items.length > 1 && (
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <button disabled={idx <= 0} onClick={() => { setIdx(idx - 1); setMsg(""); }} style={{ ...btn, opacity: idx <= 0 ? 0.4 : 1 }}>← Previous</button>
                <button disabled={idx >= items.length - 1} onClick={() => { setIdx(idx + 1); setMsg(""); }} style={{ ...btn, opacity: idx >= items.length - 1 ? 0.4 : 1 }}>Next →</button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

const btn: CSSProperties = { background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 18, padding: "8px 14px", fontFamily: "var(--font-body)", fontSize: 12.5, cursor: "pointer" };
const inputStyle: CSSProperties = { background: "rgba(4,14,18,0.8)", border: "1px solid rgba(58,214,255,0.35)", borderRadius: 8, padding: "8px 12px", color: "var(--text-bright)", fontFamily: "var(--font-body)", fontSize: 12.5, outline: "none", resize: "none" };

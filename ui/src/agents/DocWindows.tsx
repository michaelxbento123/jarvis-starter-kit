import { useCallback, useEffect, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { BRIDGE_HTTP } from "./useAgents";
import { IS_REMOTE } from "../bridgeUrl";

// Fetch JSON, refusing error responses (e.g. a 404 while Jarvis is still running an older version).
async function getJson(url: string) {
  const r = await fetch(`${BRIDGE_HTTP}${url}`);
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}
const RESTART = "Jarvis needs a restart to load this window (close the Jarvis window and Terminal, then double-click Jarvis on your Desktop).";

// Shared frame for the Documenter's windows.
function Frame({ title, onClose, children, right, width = 900 }: { title: string; onClose: () => void; children: ReactNode; right?: ReactNode; width?: number }) {
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 150, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div className="jv-modal-box" onClick={(e) => e.stopPropagation()} style={{ width: `min(${width}px, 95vw)`, height: "86vh", background: "rgba(6,20,26,0.97)", border: "1px solid var(--panel-border)", borderRadius: 10, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "14px 20px", borderBottom: "1px solid var(--panel-border)" }}>
          <div style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)" }}>{title}</div>
          <div style={{ flex: 1 }} />
          {right}
          <button className="jv-close" onClick={onClose} style={btn}>✕ Close</button>
        </div>
        <div style={{ flex: 1, overflow: "auto", padding: "16px 22px 24px" }}>{children}</div>
      </div>
    </div>
  );
}

// ---------------- Needs you ----------------
export interface NeedItem { agent: string; text: string; open: string; ref: string | null }

export function NeedsYou({ onClose, onOpen }: { onClose: () => void; onOpen: (it: NeedItem) => void }) {
  const [items, setItems] = useState<NeedItem[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    getJson("/api/needs-you").then((d) => setItems(Array.isArray(d.items) ? d.items : [])).catch(() => { setErr(RESTART); setItems([]); });
  }, []);
  const groups: Record<string, NeedItem[]> = {};
  (items || []).forEach((i) => (groups[i.agent] = [...(groups[i.agent] || []), i]));
  return (
    <Frame title={`NEEDS YOU${items ? ` · ${items.length}` : ""}`} onClose={onClose} width={820}>
      {err && <Muted>{err}</Muted>}
      {!items && <Muted>Loading…</Muted>}
      {items && items.length === 0 && !err && <div style={{ fontSize: 14, color: "#5be3a0" }}>Nothing is waiting on you right now. ✓</div>}
      {Object.entries(groups).map(([agent, list]) => (
        <div key={agent} style={{ marginBottom: 18 }}>
          <H>{agent.toUpperCase()} · {list.length}</H>
          {list.map((it, i) => (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 12, padding: "7px 0", borderBottom: "1px solid rgba(58,214,255,0.08)" }}>
              <div style={{ flex: 1, fontSize: 13, color: it.text.startsWith("Problem") ? "#ff8a8a" : "var(--text-bright-2)" }}>{it.text}</div>
              <button style={{ ...btn, color: "#ffb020", borderColor: "rgba(255,176,32,0.6)" }} onClick={() => onOpen(it)}>Open ▶</button>
            </div>
          ))}
        </div>
      ))}
    </Frame>
  );
}

// ---------------- System health ----------------
interface HealthItem { level: "problem" | "warn"; area: string; text: string; fix: string; action: string | null }
export interface Health { checked: string; status: "ok" | "warn" | "problem"; summary: string; items: HealthItem[] }
export const healthColor = (s?: string) => (s === "problem" ? "#ff6b6b" : s === "warn" ? "#ffb020" : "#5be3a0");

export function HealthWindow({ onClose }: { onClose: () => void }) {
  const [h, setH] = useState<Health | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback((keepMsg?: boolean) => {
    setBusy(true);
    if (!keepMsg) setMsg("");
    getJson(keepMsg === undefined ? "/api/health?fresh=1" : "/api/health?fresh=1")
      .then((d) => (Array.isArray(d.items) ? setH(d) : setMsg(RESTART)))
      .catch(() => setMsg(RESTART))
      .finally(() => setBusy(false));
  }, []);
  useEffect(() => load(), [load]);
  async function fix(action: string) {
    setMsg("Working on it…");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/health/fix/${action}`, { method: "POST" })).json();
      setMsg(d.message);
    } catch {
      setMsg("Couldn't reach Jarvis.");
    }
    load(true);
  }
  return (
    <Frame title="SYSTEM HEALTH" onClose={onClose} right={<button style={{ ...btn, opacity: busy ? 0.6 : 1 }} disabled={busy} onClick={() => load()}>{busy ? "Checking…" : "↻ Check again"}</button>}>
      {!h && <Muted>{msg || "Checking…"}</Muted>}
      {h && (
        <>
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 16 }}>
            <span style={{ width: 12, height: 12, borderRadius: 6, background: healthColor(h.status), boxShadow: `0 0 10px ${healthColor(h.status)}` }} />
            <span style={{ fontSize: 15, color: "var(--text-bright)" }}>{h.summary}</span>
            <span style={{ fontSize: 11, color: "var(--text-muted)" }}>checked {h.checked}</span>
          </div>
          {msg && <div style={{ fontSize: 13, color: "var(--cyan)", marginBottom: 12 }}>{msg}</div>}
          {h.items.map((i, n) => (
            <div key={n} style={{ border: `1px solid ${i.level === "problem" ? "rgba(255,107,107,0.45)" : "rgba(255,176,32,0.35)"}`, borderRadius: 8, padding: "10px 14px", marginBottom: 10 }}>
              <div style={{ fontSize: 11, letterSpacing: 1, color: healthColor(i.level), marginBottom: 4 }}>{i.level === "problem" ? "PROBLEM" : "GOOD TO KNOW"} · {i.area.toUpperCase()}</div>
              <div style={{ fontSize: 13.5, color: "var(--text-bright)" }}>{i.text}</div>
              {i.fix && <div style={{ fontSize: 12.5, color: "var(--text-muted-2)", marginTop: 4 }}>Fix: {i.fix}</div>}
              {i.action === "add_found_leads" && (
                <button style={{ ...btn, marginTop: 8, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} onClick={() => fix("add_found_leads")}>✓ Add them now (the Lead Tracker must be closed)</button>
              )}
            </div>
          ))}
        </>
      )}
    </Frame>
  );
}

// ---------------- Open items ----------------
interface OpenItem { id: string; text: string; due: string | null; source: string; added: string; done: string | null; done_note?: string }

export function OpenItems({ onClose }: { onClose: () => void }) {
  const [d, setD] = useState<{ open: OpenItem[]; done: OpenItem[] } | null>(null);
  const [err, setErr] = useState("");
  const [text, setText] = useState("");
  const [due, setDue] = useState("");
  const load = useCallback(() => {
    getJson("/api/open-items").then((x) => (Array.isArray(x.open) ? setD(x) : setErr(RESTART))).catch(() => setErr(RESTART));
  }, []);
  useEffect(load, [load]);
  const post = async (url: string, body: object) => {
    await fetch(`${BRIDGE_HTTP}${url}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    load();
  };
  return (
    <Frame title="OPEN ITEMS" onClose={onClose} width={860}>
      <div style={{ display: "flex", gap: 8, marginBottom: 18 }}>
        <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && text.trim()) { post("/api/open-items", { text, due }); setText(""); setDue(""); } }} placeholder="Add something to remember or follow up on…" style={{ ...inp, flex: 1 }} />
        <input type="date" value={due} onChange={(e) => setDue(e.target.value)} style={inp} />
        <button style={btn} onClick={() => { if (text.trim()) { post("/api/open-items", { text, due }); setText(""); setDue(""); } }}>+ Add</button>
      </div>
      {err && <div style={{ marginBottom: 12 }}><Muted>{err}</Muted></div>}
      <H>OPEN · {d?.open.length ?? 0}</H>
      {d?.open.length === 0 && <Muted>Nothing open. ✓</Muted>}
      {d?.open.map((i) => (
        <div key={i.id} style={{ display: "flex", alignItems: "center", gap: 12, padding: "8px 0", borderBottom: "1px solid rgba(58,214,255,0.08)" }}>
          <button title="Mark done" style={{ ...btn, padding: "3px 9px", color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} onClick={() => post(`/api/open-items/${i.id}`, { done: true })}>✓</button>
          <div style={{ flex: 1, fontSize: 13, color: "var(--text-bright-2)" }}>
            {i.text}
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>added {i.added} · {i.source}</div>
          </div>
          <span style={{ fontSize: 11.5, color: "var(--text-muted-2)" }}>due</span>
          <input type="date" defaultValue={/^\d{4}-\d{2}-\d{2}$/.test(i.due || "") ? i.due! : ""} onChange={(e) => post(`/api/open-items/${i.id}`, { due: e.target.value })} style={inp} />
          {i.due && !/^\d{4}-\d{2}-\d{2}$/.test(i.due) && <span style={{ fontSize: 11.5, color: "#ffb020" }}>{i.due}</span>}
        </div>
      ))}
      {d && d.done.length > 0 && (
        <div style={{ marginTop: 22 }}>
          <H>RECENTLY DONE</H>
          {d.done.map((i) => (
            <div key={i.id} style={{ fontSize: 12.5, color: "var(--text-muted-2)", padding: "4px 0" }}>
              ✓ {i.text} <span style={{ color: "var(--text-muted)" }}>— {i.done}{i.done_note ? ` · ${i.done_note}` : ""}</span>
            </div>
          ))}
        </div>
      )}
    </Frame>
  );
}

// ---------------- Search history ----------------
interface Hit { when: string; source: string; text: string; detail: string }

export function HistorySearch({ onClose }: { onClose: () => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  async function go() {
    if (!q.trim()) return;
    setBusy(true);
    try {
      const d = await getJson(`/api/history/search?q=${encodeURIComponent(q)}`);
      setHits(Array.isArray(d.results) ? d.results : []);
    } catch {
      setHits([]);
      setErr(RESTART);
    }
    setBusy(false);
  }
  return (
    <Frame title="SEARCH THE HISTORY" onClose={onClose}>
      <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go()} placeholder='e.g. "Smith", "shark video", "invoice", "budget"' style={{ ...inp, flex: 1 }} />
        <button style={btn} onClick={go}>{busy ? "…" : "Search"}</button>
      </div>
      <Muted>Searches everything the team has recorded: agent jobs and answers, journals and briefings, research, posted videos, the Lead Tracker changes, calendar changes, your decisions and open items.</Muted>
      <div style={{ marginTop: 14 }}>
        {err && <Muted>{err}</Muted>}
        {hits && hits.length === 0 && !err && <Muted>Nothing found.</Muted>}
        {hits?.map((h, i) => (
          <div key={i} onClick={() => setOpen(open === i ? null : i)} style={{ padding: "8px 0", borderBottom: "1px solid rgba(58,214,255,0.08)", cursor: h.detail ? "pointer" : "default" }}>
            <div style={{ display: "flex", gap: 12, fontSize: 13 }}>
              <span style={{ width: 120, flexShrink: 0, color: "var(--text-muted-2)" }}>{h.when}</span>
              <span style={{ width: 150, flexShrink: 0, color: "var(--cyan)" }}>{h.source}</span>
              <span style={{ color: "var(--text-bright-2)" }}>{h.text}</span>
            </div>
            {open === i && h.detail && <div style={{ margin: "6px 0 4px 282px", fontSize: 12.5, color: "var(--text-muted-2)", whiteSpace: "pre-wrap", lineHeight: 1.5 }}>{h.detail}</div>}
          </div>
        ))}
      </div>
    </Frame>
  );
}

// ---------------- Weekly scorecard ----------------
interface AdsWeek { week: string; cost: number; sales: number; clicks: number; cost_per_sale: number | null }
interface Score {
  weeks: string[]; videos_posted: number[]; tiktok_views: number[]; youtube_views: number[]; leads_added: number[]; agent_jobs: number[];
  ads: Record<string, { business: string; weeks?: AdsWeek[]; error?: string }>; ads_updated?: string; note: string;
}

function Bars({ title, labels, values, color, fmt = (v: number) => v.toLocaleString() }: { title: string; labels: string[]; values: (number | null)[]; color: string; fmt?: (v: number) => string }) {
  const max = Math.max(1, ...values.map((v) => v ?? 0));
  const W = 360, H = 120, bw = W / values.length;
  return (
    <div style={{ border: "1px solid rgba(58,214,255,0.15)", borderRadius: 8, padding: "12px 14px" }}>
      <div style={{ fontSize: 12, color: "var(--text-bright)", marginBottom: 8 }}>{title}</div>
      <svg width="100%" viewBox={`0 0 ${W} ${H + 30}`} role="img" aria-label={title}>
        {values.map((v, i) => {
          const h = v ? (v / max) * H : 0;
          return (
            <g key={i}>
              <rect x={i * bw + bw * 0.18} y={H - h} width={bw * 0.64} height={Math.max(h, v ? 1 : 0)} rx={2} fill={color} opacity={i === values.length - 1 ? 1 : 0.7}>
                <title>{`${labels[i]}: ${v == null ? "—" : fmt(v)}`}</title>
              </rect>
              <text x={i * bw + bw / 2} y={H - h - 4} textAnchor="middle" fontSize="9.5" fill="var(--text-bright-2)">{v == null ? "" : fmt(v)}</text>
              <text x={i * bw + bw / 2} y={H + 16} textAnchor="middle" fontSize="9" fill="var(--text-muted-2)">{labels[i]}</text>
            </g>
          );
        })}
        <line x1={0} y1={H} x2={W} y2={H} stroke="rgba(58,214,255,0.25)" />
      </svg>
    </div>
  );
}

export function Scorecard({ onClose }: { onClose: () => void }) {
  const [s, setS] = useState<Score | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    getJson("/api/scorecard").then((d) => (Array.isArray(d.weeks) ? setS(d) : setErr(RESTART))).catch(() => setErr(RESTART));
  }, []);
  const wk = (w: string) => { const d = new Date(w + "T12:00:00"); return d.toLocaleDateString(undefined, { month: "short", day: "numeric" }); };
  return (
    <Frame title="WEEKLY SCORECARD · LAST 8 WEEKS" onClose={onClose} width={1120}>
      {!s && <Muted>{err || "Loading…"}</Muted>}
      {s && (
        <>
          <Muted>Each bar is one week (Monday–Sunday); the brightest bar is this week so far. Hover a bar for the exact number. {s.note}</Muted>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(330px, 1fr))", gap: 14, marginTop: 14 }}>
            <Bars title="Videos posted" labels={s.weeks} values={s.videos_posted} color="#3ad6ff" />
            <Bars title="TikTok views" labels={s.weeks} values={s.tiktok_views} color="#3ad6ff" />
            <Bars title="YouTube views" labels={s.weeks} values={s.youtube_views} color="#3ad6ff" />
            <Bars title="Leads added to the Lead Tracker" labels={s.weeks} values={s.leads_added} color="#5be3a0" />
            {Object.entries(s.ads).map(([k, a]) =>
              a.error || !a.weeks ? (
                <div key={k} style={{ border: "1px solid rgba(58,214,255,0.15)", borderRadius: 8, padding: 14, fontSize: 12.5, color: "var(--text-muted-2)" }}>{a.business}: Google Ads weekly numbers not available yet{a.error ? ` (${a.error})` : ""}.</div>
              ) : (
                <Bars key={k} title={`${a.business} · Google Ads cost per sale`} labels={a.weeks.map((w) => wk(w.week))} values={a.weeks.map((w) => w.cost_per_sale)} color="#ffb020" fmt={(v) => `$${v.toFixed(0)}`} />
              ),
            )}
            {Object.entries(s.ads).map(([k, a]) =>
              a.weeks ? <Bars key={k + "s"} title={`${a.business} · Google Ads sales`} labels={a.weeks.map((w) => wk(w.week))} values={a.weeks.map((w) => w.sales)} color="#ffb020" /> : null,
            )}
            <Bars title="Jobs the team did" labels={s.weeks} values={s.agent_jobs} color="#9a8cff" />
          </div>
          {!s.ads_updated && <div style={{ marginTop: 12 }}><Muted>Google Ads weekly numbers load within a few minutes of Jarvis starting.</Muted></div>}
        </>
      )}
    </Frame>
  );
}

function H({ children }: { children: ReactNode }) {
  return <div style={{ fontFamily: "var(--font-heading)", fontSize: 11, letterSpacing: 1.5, color: "var(--cyan)", margin: "4px 0 8px" }}>{children}</div>;
}
function Muted({ children }: { children: ReactNode }) {
  return <div style={{ fontSize: 12.5, color: "var(--text-muted-2)", lineHeight: 1.5 }}>{children}</div>;
}
const btn: CSSProperties = { background: "rgba(58,214,255,0.08)", border: "1px solid rgba(58,214,255,0.5)", color: "var(--cyan)", borderRadius: 16, padding: "6px 13px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" };
const inp: CSSProperties = { background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright)", borderRadius: 14, padding: "7px 12px", fontFamily: "var(--font-body)", fontSize: 12.5, colorScheme: "dark" };

// ---------------- Fantasy Football: connect Yahoo, advice, put to sleep ----------------
interface FfRec { ts: string; kind: string; summary: string; full: string; co_manager_text?: string }
interface FfData { status: { connected: boolean; step?: string; league?: string; team?: string; message?: string; mode?: string; needs_login?: boolean; last_update?: string }; asleep: boolean; recommendations: FfRec[]; redirect: string }

export function FantasyWindow({ onClose, onChanged }: { onClose: () => void; onChanged?: () => void }) {
  const [d, setD] = useState<FfData | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [cid, setCid] = useState("");
  const [sec, setSec] = useState("");
  const [pasted, setPasted] = useState("");
  const [open, setOpen] = useState<number | null>(0);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<"lineup" | "advice">("lineup");
  const load = useCallback(() => {
    getJson("/api/fantasy").then((x) => (x && x.status ? setD(x) : setErr(RESTART))).catch(() => setErr(RESTART));
  }, []);
  useEffect(() => load(), [load]);
  useEffect(() => {
    if (!d || d.status.connected && !d.status.needs_login) return;
    const t = window.setInterval(load, 4000);
    return () => window.clearInterval(t);
  }, [d, load]);
  async function post(path: string, body?: object) {
    setBusy(true);
    try {
      const r = await fetch(`${BRIDGE_HTTP}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
      const x = await r.json();
      if (x.message) setMsg(x.message);
      return x;
    } catch {
      setMsg("Couldn't reach Jarvis.");
      return {};
    } finally {
      setBusy(false);
      load();
    }
  }
  const field: CSSProperties = { width: "100%", background: "rgba(0,0,0,0.35)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright)", borderRadius: 6, padding: "8px 10px", fontSize: 13, fontFamily: "var(--font-body)", marginTop: 4 };
  const step = (n: number, title: string, body: ReactNode, doneNow = false) => (
    <div style={{ border: `1px solid ${doneNow ? "rgba(91,227,160,0.45)" : "rgba(58,214,255,0.25)"}`, borderRadius: 8, padding: "10px 14px", marginBottom: 10 }}>
      <div style={{ fontSize: 13, color: doneNow ? "#5be3a0" : "var(--cyan)", marginBottom: 6 }}>{doneNow ? "✓" : `Step ${n}`} · {title}</div>
      <div style={{ fontSize: 12.5, color: "var(--text-bright-2)", lineHeight: 1.6 }}>{body}</div>
    </div>
  );
  const s = d?.status;
  return (
    <Frame title="FANTASY FOOTBALL" onClose={onClose} width={860}
      right={d && !d.asleep ? <button style={{ ...btn, color: "#ffb020", borderColor: "rgba(255,176,32,0.6)" }} disabled={busy}
        onClick={async () => { await post("/api/agents/fantasy_football/sleep", { asleep: true }); onChanged?.(); }}>Season over — put to sleep</button> : null}>
      {err && <Muted>{err}</Muted>}
      {!d && !err && <Muted>Loading…</Muted>}
      {msg && <div style={{ fontSize: 13, color: "var(--cyan)", marginBottom: 12 }}>{msg}</div>}
      {d && d.asleep && (
        <div>
          <Muted>The Fantasy Football agent is asleep (card hidden, schedule paused).</Muted>
          <button style={{ ...btn, marginTop: 12, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} disabled={busy}
            onClick={async () => { await post("/api/agents/fantasy_football/sleep", { asleep: false }); onChanged?.(); }}>Wake it up for the new season</button>
        </div>
      )}
      {d && !d.asleep && s && (s.step === "web_login" || s.needs_login) && (
        <div style={{ border: "1px solid rgba(58,214,255,0.3)", borderRadius: 8, padding: "12px 16px", marginBottom: 14, fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.65 }}>
          <div style={{ color: "var(--cyan)", marginBottom: 6 }}>{s.needs_login ? "Yahoo signed Jarvis out — sign in again (one minute)" : "Connect your Yahoo league (one time, about a minute)"}</div>
          1. Click the button below{IS_REMOTE ? " (do this at your Mac — the window opens there)" : ""}. A browser window opens on your Mac — it's Jarvis's own browser, not your Chrome.
          <br />2. Sign in to Yahoo the way you normally do (email, password, any code Yahoo sends you).
          <br />3. That's it — the window closes by itself once it finds your team, and your lineup appears here. Jarvis never sees your password; it only keeps you signed in, like a browser does.
          <div><button style={{ ...btn, marginTop: 10, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} disabled={busy} onClick={() => post("/api/fantasy/web-login")}>Sign in to Yahoo</button></div>
          <div style={{ marginTop: 6 }}><Muted>This screen updates by itself when you're done.</Muted></div>
        </div>
      )}
      {d && !d.asleep && s && !s.connected && s.step !== "web_login" && (
        <>
          <H>CONNECT YOUR YAHOO LEAGUE (ONE TIME, ABOUT 5 MINUTES)</H>
          {step(1, "Create your free Yahoo key", <>
            Open <b>developer.yahoo.com/apps/create</b> in your browser and sign in with the Yahoo account that has your league. Fill in:
            <br />• <b>Application Name:</b> Jarvis
            <br />• <b>Application Type:</b> Installed Application
            <br />• <b>Redirect URI(s):</b> <b>{d.redirect}</b>
            <br />• <b>API Permissions:</b> check <b>Fantasy Sports</b> (leave <b>Read</b> selected)
            <br />Click <b>Create App</b>. The next page shows a <b>Client ID</b> and a <b>Client Secret</b>.
          </>, s.step === "signin")}
          {s.step === "keys" && step(2, "Paste the two keys here", <>
            Client ID<input style={field} value={cid} onChange={(e) => setCid(e.target.value)} placeholder="long code from Yahoo" />
            <div style={{ height: 8 }} />Client Secret<input style={field} value={sec} onChange={(e) => setSec(e.target.value)} placeholder="shorter code from Yahoo" />
            <button style={{ ...btn, marginTop: 10 }} disabled={busy || !cid || !sec} onClick={() => post("/api/fantasy/keys", { client_id: cid, client_secret: sec })}>Save keys</button>
          </>)}
          {s.step === "signin" && step(3, "Sign in to Yahoo and allow Jarvis to read your league", <>
            Click the button, sign in if asked, and click <b>Agree</b>. Your browser then goes to a page that <b>won't load</b> (“can't connect to localhost”) — that's expected.
            <br /><button style={{ ...btn, margin: "8px 0" }} disabled={busy} onClick={async () => { const x = await post("/api/fantasy/signin"); if (IS_REMOTE && x.url) window.location.href = x.url; }}>Sign in to Yahoo</button>
            <br />Click the address bar on that page, copy the whole address (it starts with https://localhost:8080/?code=…), paste it here and click Finish. Do it within a few minutes.
            <input style={field} value={pasted} onChange={(e) => setPasted(e.target.value)} placeholder="https://localhost:8080/?code=..." />
            <button style={{ ...btn, marginTop: 10, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} disabled={busy || !pasted} onClick={() => post("/api/fantasy/finish", { pasted })}>Finish connecting</button>
            <div style={{ marginTop: 8 }}><button style={{ ...btn, fontSize: 11 }} onClick={() => post("/api/fantasy/keys", { client_id: "", client_secret: "" })}>Start over with new keys</button></div>
          </>)}
        </>
      )}
      {d && !d.asleep && s?.connected && (
        <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
          {(["lineup", "advice"] as const).map((t) => (
            <button key={t} onClick={() => setTab(t)} style={{ ...btn, ...(tab === t ? { background: "rgba(58,214,255,0.2)" } : {}) }}>{t === "lineup" ? "My lineup" : "Advice"}</button>
          ))}
        </div>
      )}
      {d && !d.asleep && s?.connected && tab === "lineup" && <LineupView />}
      {d && !d.asleep && s?.connected && tab === "advice" && (
        <>
          <div style={{ fontSize: 13, color: "#5be3a0", marginBottom: 6 }}>✓ Connected: {s.team} · {s.league}{s.last_update ? ` · last read from Yahoo ${s.last_update.slice(5)}` : ""}</div>
          <Muted>Read-only — the agent recommends; you make every move in the Yahoo app. Ask Jarvis anything about your team any time.</Muted>
          <H>LATEST ADVICE</H>
          {d.recommendations.length === 0 && <Muted>No advice yet — the first check runs at the next scheduled time (Tue 7pm, Thu 4pm, Sun 11am), or ask Jarvis now.</Muted>}
          {d.recommendations.map((r, i) => (
            <div key={i} style={{ borderBottom: "1px solid rgba(58,214,255,0.1)", padding: "8px 0" }}>
              <div onClick={() => setOpen(open === i ? null : i)} style={{ cursor: "pointer", fontSize: 13, color: "var(--text-bright)" }}>
                <span style={{ color: "var(--text-muted-2)", marginRight: 10 }}>{r.ts.slice(5)}</span>{r.summary}
              </div>
              {open === i && (
                <div style={{ marginTop: 8, fontSize: 12.5, color: "var(--text-bright-2)", whiteSpace: "pre-wrap", lineHeight: 1.55 }}>
                  {r.full}
                  {r.co_manager_text && (
                    <div style={{ marginTop: 10, padding: "8px 10px", border: "1px dashed rgba(58,214,255,0.35)", borderRadius: 6 }}>
                      <div style={{ fontSize: 11, color: "var(--cyan)", marginBottom: 4 }}>FOR YOUR CO-MANAGER</div>
                      {r.co_manager_text}
                      <div><button style={{ ...btn, marginTop: 8, fontSize: 11 }} onClick={() => { navigator.clipboard?.writeText(r.co_manager_text || ""); setMsg("Copied — paste it into your text to your co-manager."); }}>Copy</button></div>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </>
      )}
    </Frame>
  );
}


interface LuPlayer {
  name: string; team: string; position: string; slot: string; headshot?: string | null; projected?: number | null; opponent?: string | null;
  points?: number | null; season_points?: number | null; game?: string; status?: string; status_note?: string; injury_note?: string; bye?: string | null;
  snap_last?: number | null; snap_avg?: number | null; snap_trend?: string; targets_avg?: number; carries_avg?: number; practice?: string | null;
}
interface LuTeam { team: string; points?: string | null; projected?: string | null; win_probability?: number | null; logo?: string | null }
interface Lineup {
  connected: boolean; error?: string; week: number; current_week: number; scoring: string; team: string; league: string;
  me?: LuTeam | null; opponent?: LuTeam | null; starters_projected: number; starters: LuPlayer[]; bench: LuPlayer[]; ir: LuPlayer[]; note: string;
  updated?: string; stale_warning?: string; record?: string; rank?: string;
}

const STATUS_COLOR: Record<string, string> = { Q: "#ffb020", Questionable: "#ffb020", D: "#ff8a5b", Doubtful: "#ff8a5b", O: "#ff6b6b", Out: "#ff6b6b", IR: "#ff6b6b", PUP: "#ff6b6b", SUSP: "#ff6b6b", NA: "#ff6b6b" };

function Headshot({ p }: { p: LuPlayer }) {
  const [bad, setBad] = useState(false);
  const initials = p.name.split(" ").map((x) => x[0]).slice(0, 2).join("");
  return (
    <div style={{ width: 46, height: 46, borderRadius: 23, overflow: "hidden", flexShrink: 0, background: "rgba(58,214,255,0.12)", border: "1px solid rgba(58,214,255,0.35)", display: "flex", alignItems: "center", justifyContent: "center" }}>
      {p.headshot && !bad ? <img src={p.headshot} alt="" onError={() => setBad(true)} style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: "top" }} />
        : <span style={{ fontSize: 13, color: "var(--cyan)" }}>{initials}</span>}
    </div>
  );
}

function PlayerRow({ p }: { p: LuPlayer }) {
  const st = p.status || "";
  const col = STATUS_COLOR[st] || (st ? "#ffb020" : "");
  const usage = [p.targets_avg ? `${p.targets_avg} tgt` : "", p.carries_avg ? `${p.carries_avg} car` : ""].filter(Boolean).join(" · ");
  const cell: CSSProperties = { width: 74, textAlign: "right", fontSize: 13 };
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 12, padding: "8px 4px", borderBottom: "1px solid rgba(58,214,255,0.08)" }}>
      <div style={{ width: 52, fontSize: 11, letterSpacing: 1, color: p.slot === "BN" ? "var(--text-muted-2)" : "var(--cyan)", fontWeight: 700 }}>{p.slot === "W/R/T" ? "FLEX" : p.slot}</div>
      <Headshot p={p} />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 14, color: "var(--text-bright)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          {p.name} {st && <span title={p.status_note || p.injury_note} style={{ fontSize: 10.5, color: col, border: `1px solid ${col}`, borderRadius: 4, padding: "0 4px", marginLeft: 4 }}>{st}</span>}
        </div>
        <div style={{ fontSize: 11.5, color: "var(--text-muted-2)" }}>
          {p.position} · {p.team}{p.opponent ? (p.opponent === "Bye" ? " · BYE this week" : ` ${/^(@|vs)/.test(p.opponent) ? p.opponent : "vs " + p.opponent}`) : ""}{p.game ? ` · ${p.game}` : ""}{p.bye ? ` · bye wk ${p.bye}` : ""}{p.injury_note ? ` · ${p.injury_note}` : ""}{p.practice ? ` · practice: ${p.practice}` : ""}
        </div>
      </div>
      <div className="lu-hide-sm" style={{ ...cell, width: 110, color: "var(--text-bright-2)", fontSize: 12 }}>
        {p.snap_last != null ? <>{p.snap_last}% snaps<div style={{ fontSize: 10.5, color: "var(--text-muted-2)" }}>{p.snap_trend || ""}</div></> : <span style={{ color: "var(--text-muted-2)" }}>—</span>}
      </div>
      <div className="lu-hide-sm" style={{ ...cell, width: 96, fontSize: 12, color: "var(--text-bright-2)" }}>{usage || <span style={{ color: "var(--text-muted-2)" }}>—</span>}</div>
      <div className="lu-hide-sm" style={{ ...cell, color: "var(--text-muted-2)" }}>{p.season_points != null ? p.season_points.toFixed(1) : "—"}</div>
      <div style={{ ...cell, color: "#ffb020" }}>{p.projected != null ? p.projected.toFixed(1) : "—"}</div>
      <div style={{ ...cell, color: "var(--text-bright)", fontWeight: 700 }}>{p.points != null ? p.points.toFixed(1) : "—"}</div>
    </div>
  );
}

function LineupView() {
  const [week, setWeek] = useState(0);
  const [lu, setLu] = useState<Lineup | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    setLoading(true);
    getJson(`/api/fantasy/lineup${week ? `?week=${week}` : ""}`)
      .then((x) => { if (x && (x.starters || x.error)) { setLu(x); setErr(x.error || ""); } else setErr(RESTART); })
      .catch(() => setErr(RESTART))
      .finally(() => setLoading(false));
  }, [week, tick]);
  const w = lu?.week || 0;
  const head: CSSProperties = { width: 74, textAlign: "right", fontSize: 10.5, letterSpacing: 1, color: "var(--text-muted-2)" };
  const team = (t: LuTeam | null | undefined, mine: boolean) => t && (
    <div style={{ flex: 1, textAlign: mine ? "left" : "right" }}>
      <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{mine ? "YOU" : "OPPONENT"}</div>
      <div style={{ fontSize: 15, color: "var(--text-bright)" }}>{t.team}</div>
      <div style={{ fontSize: 26, fontWeight: 700, color: mine ? "var(--cyan)" : "var(--text-bright-2)" }}>{t.points ?? "0"}</div>
      <div style={{ fontSize: 11.5, color: "#ffb020" }}>Yahoo projects {t.projected ?? "—"}{t.win_probability != null ? ` · ${Math.round(Number(t.win_probability) * 100)}% to win` : ""}</div>
    </div>
  );
  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
        <button style={btn} disabled={loading || w <= 1} onClick={() => setWeek(w - 1)}>◀</button>
        <div style={{ fontSize: 14, color: "var(--text-bright)" }}>Week {w || "…"}{lu && w === lu.current_week ? " (this week)" : ""}</div>
        <button style={btn} disabled={loading || !w} onClick={() => setWeek(w + 1)}>▶</button>
        {loading && <span style={{ fontSize: 12, color: "var(--text-muted-2)" }}>Loading…</span>}
        <div style={{ flex: 1 }} />
        {lu && <span style={{ fontSize: 11.5, color: "var(--text-muted-2)" }}>{lu.record ? `${lu.record}${lu.rank ? ` · ${lu.rank}` : ""} · ` : ""}{lu.updated ? `updated ${lu.updated.slice(11)}` : ""}</span>}
        <button style={btn} disabled={loading} onClick={async () => { setLoading(true); await fetch(`${BRIDGE_HTTP}/api/fantasy/refresh`, { method: "POST" }).catch(() => {}); setWeek((x) => x); setTick((t) => t + 1); }}>↻ Refresh now</button>
      </div>
      {err && <div style={{ fontSize: 13, color: "#ffb020", lineHeight: 1.6 }}>{err.replace(/^YahooError: /, "")}</div>}
      {lu?.stale_warning && <div style={{ fontSize: 12.5, color: "#ffb020", marginBottom: 8 }}>Showing the last saved lineup — {lu.stale_warning}</div>}
      {lu && lu.starters && (
        <>
          {(lu.me || lu.opponent) && (
            <div style={{ display: "flex", alignItems: "center", gap: 16, padding: "12px 16px", border: "1px solid rgba(58,214,255,0.25)", borderRadius: 8, marginBottom: 14 }}>
              {team(lu.me, true)}<div style={{ fontSize: 13, color: "var(--text-muted-2)" }}>vs</div>{team(lu.opponent, false)}
            </div>
          )}
          <div style={{ display: "flex", gap: 12, padding: "0 4px 6px", borderBottom: "1px solid rgba(58,214,255,0.2)" }}>
            <div style={{ width: 52 }} /><div style={{ width: 46 }} /><div style={{ flex: 1, fontSize: 10.5, letterSpacing: 1, color: "var(--text-muted-2)" }}>STARTERS</div>
            <div className="lu-hide-sm" style={{ ...head, width: 110 }}>SNAPS (LAST)</div><div className="lu-hide-sm" style={{ ...head, width: 96 }}>USAGE (AVG)</div>
            <div className="lu-hide-sm" style={head}>SEASON</div><div style={{ ...head, color: "#ffb020" }}>PROJ</div><div style={head}>PTS</div>
          </div>
          {lu.starters.map((p, i) => <PlayerRow key={"s" + i} p={p} />)}
          <div style={{ textAlign: "right", fontSize: 12, color: "#ffb020", padding: "6px 4px" }}>Starters projected: {lu.starters_projected}</div>
          <H>BENCH</H>
          {lu.bench.map((p, i) => <PlayerRow key={"b" + i} p={p} />)}
          {lu.ir.length > 0 && <><H>INJURED RESERVE</H>{lu.ir.map((p, i) => <PlayerRow key={"i" + i} p={p} />)}</>}
          <div style={{ marginTop: 12 }}><Muted>{lu.note} Snaps and usage: last 3 games (nflverse). Headshots: Yahoo.</Muted></div>
        </>
      )}
    </div>
  );
}


// ---------------- One email, in full (from the Coordinator card) ----------------
interface FullEmail { error?: string; from_name: string; from_address: string; to_inbox: string; subject: string; date: string; body: string; attachments: string[] }
// Oct 24: __OWNER__'s own buttons on an email — archive it, hide it from the card, or reply (Jarvis drafts it in his voice,
// or he writes it himself), then save as a draft or send. Sending only happens when he taps Send AND confirms.
export function EmailActions({ id, onDone, startOpen = false }: { id: string; onDone?: (msg: string, removed: boolean) => void; startOpen?: boolean }) {
  const [mode, setMode] = useState<"none" | "reply">(startOpen ? "reply" : "none");
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [draftId, setDraftId] = useState<string | null>(null);
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [confirm, setConfirm] = useState(false);
  const post = async (path: string, body: object) => (await fetch(`${BRIDGE_HTTP}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  const run = async (label: string, path: string, body: object, after?: (d: { ok?: boolean; message?: string; text?: string; draft_id?: string; to?: string }) => void) => {
    setBusy(label); setMsg("");
    try { const d = await post(path, body); setMsg(d.message || ""); after && after(d); }
    catch { setMsg("Couldn't reach Jarvis."); }
    setBusy("");
  };
  const b: CSSProperties = { ...btn, fontSize: 12.5, padding: "6px 12px" };
  const area: CSSProperties = { width: "100%", boxSizing: "border-box", minHeight: 150, resize: "vertical", background: "rgba(0,0,0,0.25)", border: "1px solid rgba(58,214,255,0.3)",
    borderRadius: 8, color: "var(--text-bright)", padding: "10px 12px", fontFamily: "var(--font-body)", fontSize: 13.5, lineHeight: 1.55 };
  return (
    <div onClick={(e) => e.stopPropagation()} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button disabled={!!busy} style={{ ...b, color: "#5be3a0", borderColor: "rgba(91,227,160,0.55)" }} onClick={() => setMode(mode === "reply" ? "none" : "reply")}>↩ Reply</button>
        <button disabled={!!busy} style={b} onClick={() => run("archive", "/api/email/archive", { id }, (d) => d.ok && onDone && onDone(d.message || "Archived.", true))}>
          {busy === "archive" ? "Archiving…" : "Archive"}</button>
        <button disabled={!!busy} style={{ ...b, color: "var(--text-muted-2)", borderColor: "rgba(91,154,168,0.4)" }} onClick={() => run("hide", "/api/email/hide", { id }, (d) => d.ok && onDone && onDone(d.message || "Hidden.", true))}>
          Hide from card</button>
      </div>
      {mode === "reply" && (
        <div style={{ border: "1px solid rgba(58,214,255,0.2)", borderRadius: 10, padding: "10px 12px", display: "flex", flexDirection: "column", gap: 8, background: "rgba(4,14,18,0.5)" }}>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Anything it should say? (optional)"
              style={{ ...area, minHeight: 0, flex: "1 1 220px", padding: "8px 10px", fontSize: 13 }} />
            <button disabled={!!busy} style={{ ...b, color: "var(--cyan)" }} onClick={() => run("draft", "/api/email/draft", { id, note, draft_id: draftId }, (d) => {
              if (d.ok) { setText(d.text || ""); setDraftId(d.draft_id || null); setTo(d.to || ""); }
            })}>{busy === "draft" ? "Writing it… (about 10 seconds)" : text ? "Rewrite it" : "Draft it for me"}</button>
          </div>
          <textarea style={area} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Write your reply here — or tap “Draft it for me” and edit what it writes." />
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <button disabled={!!busy || !text.trim()} style={b} onClick={() => run("save", "/api/email/save-draft", { id, text, draft_id: draftId }, (d) => d.ok && setDraftId(d.draft_id || draftId))}>
              {busy === "save" ? "Saving…" : "Save as draft"}</button>
            {!confirm && <button disabled={!!busy || !text.trim()} style={{ ...b, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} onClick={() => setConfirm(true)}>Send</button>}
            {confirm && (
              <span style={{ display: "inline-flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <span style={{ fontSize: 12.5, color: "#ffb020" }}>Send this reply{to ? ` to ${to}` : ""}?</span>
                <button disabled={!!busy} style={{ ...b, color: "#5be3a0", borderColor: "rgba(91,227,160,0.7)", background: "rgba(91,227,160,0.12)" }}
                  onClick={() => { setConfirm(false); run("send", "/api/email/send", { id, text, draft_id: draftId }, (d) => d.ok && onDone && onDone(d.message || "Sent.", true)); }}>
                  {busy === "send" ? "Sending…" : "Yes, send it"}</button>
                <button style={b} onClick={() => setConfirm(false)}>Cancel</button>
              </span>
            )}
          </div>
        </div>
      )}
      {msg && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{msg}</div>}
    </div>
  );
}

export function EmailWindow({ id, onClose }: { id: string; onClose: () => void }) {
  const [m, setM] = useState<FullEmail | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    getJson(`/api/email/${encodeURIComponent(id)}`).then((x) => (x && (x.subject !== undefined || x.error) ? (x.error ? setErr(x.error) : setM(x)) : setErr(RESTART))).catch(() => setErr(RESTART));
  }, [id]);
  return (
    <Frame title="EMAIL" onClose={onClose} width={820}>
      {err && <Muted>{err}</Muted>}
      {!m && !err && <Muted>Opening…</Muted>}
      {m && (
        <>
          <div style={{ fontSize: 18, color: "var(--text-bright)", marginBottom: 10 }}>{m.subject || "(no subject)"}</div>
          <div style={{ fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.7 }}>
            <div><span style={{ color: "var(--text-muted-2)" }}>From: </span>{m.from_name}{m.from_address && m.from_address !== m.from_name ? <span style={{ color: "var(--cyan)" }}> &lt;{m.from_address}&gt;</span> : null}</div>
            <div><span style={{ color: "var(--text-muted-2)" }}>To your inbox: </span>{m.to_inbox}</div>
            {m.date && <div><span style={{ color: "var(--text-muted-2)" }}>Date: </span>{m.date}</div>}
            {m.attachments.length > 0 && <div><span style={{ color: "var(--text-muted-2)" }}>Attachments: </span>{m.attachments.join(", ")}</div>}
          </div>
          <div style={{ marginTop: 14, padding: "14px 16px", border: "1px solid rgba(58,214,255,0.18)", borderRadius: 8, fontSize: 13.5, color: "var(--text-body)", whiteSpace: "pre-wrap", lineHeight: 1.6, wordBreak: "break-word" }}>{m.body || "(empty)"}</div>
          <div style={{ marginTop: 12 }}><EmailActions id={id} onDone={(_m, removed) => { if (removed) setTimeout(onClose, 1200); }} /></div>
        </>
      )}
    </Frame>
  );
}

// ---------------- Jarvis on your phone (Tailscale) ----------------
interface PhoneStatus { tailscale_installed: boolean; dashboard_built: boolean; cli_missing?: boolean; signed_in?: boolean; state?: string; computer_name?: string;
  other_devices?: { name: string; os: string; online: boolean }[]; phone_url?: string; sharing_on?: boolean; enable_link?: string }
export function PhoneWindow({ onClose }: { onClose: () => void }) {
  const [p, setP] = useState<PhoneStatus | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const load = useCallback(() => {
    getJson("/api/phone/status").then((x) => (x && "tailscale_installed" in x ? setP(x) : setErr(RESTART))).catch(() => setErr(RESTART));
  }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 5000); return () => window.clearInterval(t); }, [load]);
  const phones = (p?.other_devices || []).filter((d) => /ios|iphone/i.test(d.os || ""));
  const ok = (b: boolean | undefined) => <span style={{ color: b ? "#5be3a0" : "#ffb020", marginRight: 8 }}>{b ? "✓" : "○"}</span>;
  return (
    <Frame title="__ASSISTANT_UPPER__ ON YOUR PHONE" onClose={onClose} width={760}>
      {err && <Muted>{err}</Muted>}
      {!p && !err && <Muted>Checking…</Muted>}
      {msg && <div style={{ fontSize: 13, color: "var(--cyan)", marginBottom: 10 }}>{msg}</div>}
      {p && (
        <div style={{ fontSize: 13.5, color: "var(--text-bright-2)", lineHeight: 1.9 }}>
          <div>{ok(p.tailscale_installed)}Tailscale installed on this Mac</div>
          {p.tailscale_installed && p.cli_missing && (
            <div style={{ margin: "6px 0 10px", padding: "10px 12px", border: "1px solid rgba(255,176,32,0.5)", borderRadius: 8, lineHeight: 1.6, fontSize: 13 }}>
              One more Tailscale setting so Jarvis can talk to it: click the <b>Tailscale icon</b> in the menu bar at the top of your screen →
              <b> Settings</b> → find <b>"Command Line Interface"</b> (or "CLI integration") → click <b>Install</b> / <b>Install Now</b> and enter your Mac password.
              This screen updates by itself afterward.
            </div>
          )}
          <div>{ok(!!p.signed_in)}Signed in to Tailscale on this Mac{p.computer_name ? ` (${p.computer_name})` : ""}</div>
          <div>{ok(phones.length > 0)}iPhone added{phones.length ? `: ${phones.map((d) => d.name + (d.online ? " (online)" : " (offline)")).join(", ")}` : " — install Tailscale on your iPhone and sign in with the same account"}</div>
          <div>{ok(!!p.sharing_on)}Jarvis shared privately with your devices
            {!p.sharing_on && p.signed_in && <button style={{ ...btn, marginLeft: 10 }} onClick={async () => { const r = await fetch(`${BRIDGE_HTTP}/api/phone/share`, { method: "POST" }); setMsg((await r.json()).message); }}>Turn on</button>}
          </div>
          <div>{ok(p.dashboard_built)}Phone version of the dashboard ready</div>
          {p.enable_link && !p.sharing_on && (
            <div style={{ marginTop: 10, padding: "10px 12px", border: "1px solid rgba(255,176,32,0.5)", borderRadius: 8, lineHeight: 1.6 }}>
              Tailscale needs a one-time OK to share Jarvis securely. Open this link on this Mac, sign in, and click <b>Enable</b>:
              <div style={{ wordBreak: "break-all", color: "var(--cyan)", marginTop: 4 }}>{p.enable_link}</div>
            </div>
          )}
          {p.phone_url && p.sharing_on && (
            <div style={{ marginTop: 14, padding: "12px 14px", border: "1px solid rgba(91,227,160,0.5)", borderRadius: 8, lineHeight: 1.7 }}>
              <div style={{ color: "#5be3a0", marginBottom: 4 }}>Ready. On your iPhone, open Safari and go to:</div>
              <div style={{ fontSize: 15, color: "var(--text-bright)", wordBreak: "break-all" }}>{p.phone_url}</div>
              <button style={{ ...btn, marginTop: 8 }} onClick={() => { navigator.clipboard?.writeText(p.phone_url || ""); setMsg("Copied — paste it into a text to yourself, then tap it on your phone."); }}>Copy link</button>
              <div style={{ marginTop: 8, fontSize: 12.5, color: "var(--text-muted-2)" }}>Then tap the Share button (square with the arrow) → <b>Add to Home Screen</b> → Add. Jarvis gets its own icon.</div>
            </div>
          )}
        </div>
      )}
    </Frame>
  );
}

// ---------------- Texting Jarvis (iMessage) + Jarvis answers missed calls (voicemail) ----------------
interface CommsStatus {
  imessage: { messages_db: boolean; full_disk_access: boolean; problem: string; owner_saved: boolean; reply_to: string | null;
    app_needing_access: string; python_path: string; ready: boolean; messages_account: { ok: boolean; account?: string; error?: string } };
  voicemail: { configured: boolean; number: string | null; webhook: string | null; status_webhook: string | null; public_on: boolean;
    enable_link: string | null; messages: { id: string; at: string; name: string; number: string; business: string; message: string; caller_id: string; heard: boolean }[] };
}

export function CommsWindow({ onClose }: { onClose: () => void }) {
  const [s, setS] = useState<CommsStatus | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [phone, setPhone] = useState("");
  const [emails, setEmails] = useState("");
  const [sid, setSid] = useState("");
  const [token, setToken] = useState("");
  const [tw, setTw] = useState("");
  const load = useCallback(() => {
    getJson("/api/comms/status").then((x) => (x && x.imessage ? setS(x) : setErr(RESTART))).catch(() => setErr(RESTART));
  }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 6000); return () => window.clearInterval(t); }, [load]);
  const post = async (url: string, body?: unknown) => {
    const r = await fetch(`${BRIDGE_HTTP}${url}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    return r.json();
  };
  const ok = (b: boolean | undefined) => <span style={{ color: b ? "#5be3a0" : "#ffb020", marginRight: 8 }}>{b ? "✓" : "○"}</span>;
  const box: CSSProperties = { margin: "6px 0 12px", padding: "10px 12px", border: "1px solid rgba(255,176,32,0.5)", borderRadius: 8, lineHeight: 1.6, fontSize: 13 };
  const h: CSSProperties = { fontFamily: "var(--font-heading)", fontSize: 12, letterSpacing: 2, color: "var(--cyan)", margin: "6px 0 8px" };
  const im = s?.imessage, vm = s?.voicemail;
  const acctOk = !!im?.messages_account?.ok;
  return (
    <Frame title="TEXTING & VOICEMAIL" onClose={onClose} width={820}>
      {err && <Muted>{err}</Muted>}
      {!s && !err && <Muted>Checking…</Muted>}
      {msg && <div style={{ fontSize: 13, color: "var(--cyan)", marginBottom: 10 }}>{msg}</div>}
      {im && vm && (
        <div style={{ fontSize: 13.5, color: "var(--text-bright-2)", lineHeight: 1.9 }}>
          <div style={h}>TEXT __ASSISTANT_UPPER__ FROM YOUR IPHONE</div>
          <div>{ok(acctOk)}Messages app on this Mac signed in with Jarvis's Apple ID{acctOk && im.messages_account.account ? ` (${im.messages_account.account})` : ""}</div>
          {!acctOk && (
            <div style={box}>
              {im.messages_account.error === "needs_automation_ok"
                ? <>Your Mac asked whether Jarvis may control <b>Messages</b> — click <b>OK</b>. If you clicked "Don't Allow": System Settings → Privacy &amp; Security → <b>Automation</b> → under <b>Terminal</b>, turn on <b>Messages</b>.</>
                : <>Open the <b>Messages</b> app on this Mac → menu <b>Messages → Settings</b> → <b>iMessage</b> → <b>Sign Out</b> of your own Apple ID → sign in with <b>Jarvis's new Apple ID</b>.</>}
            </div>
          )}
          <div>{ok(im.full_disk_access)}Jarvis allowed to read new texts (Full Disk Access)</div>
          {!im.full_disk_access && (
            <div style={box}>
              Apple menu  → <b>System Settings</b> → <b>Privacy &amp; Security</b> → <b>Full Disk Access</b> → turn on <b>Terminal</b>
              (if Terminal isn't in the list, click <b>+</b>, open Applications → Utilities → Terminal). Then restart Jarvis.
              <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 4 }}>Still not working after a restart? Also add this file with the + button (press Command+Shift+G and paste it): {im.python_path}</div>
            </div>
          )}
          <div>{ok(im.owner_saved)}Your iPhone number saved (only you can give Jarvis orders by text){im.reply_to ? `: ${im.reply_to}` : ""}</div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "4px 0 6px" }}>
            <input style={{ ...inp, width: 190 }} placeholder="Your iPhone number" value={phone} onChange={(e) => setPhone(e.target.value)} />
            <input style={{ ...inp, width: 260 }} placeholder="Your own Apple ID email (optional)" value={emails} onChange={(e) => setEmails(e.target.value)} />
            <button style={btn} onClick={async () => { const r = await post("/api/comms/imessage/owner", { phone, emails }); setMsg(r.ok ? "Saved." : r.message); load(); }}>Save</button>
            {im.ready && acctOk && <button style={btn} onClick={async () => { setMsg("Sending…"); const r = await post("/api/comms/imessage/test"); setMsg(r.message); }}>Send me a test text</button>}
          </div>
          {im.ready && acctOk && <div style={{ fontSize: 12.5, color: "#5be3a0" }}>Ready — text Jarvis's Apple ID from your iPhone (save it as a contact named "Jarvis").</div>}

          <div style={{ ...h, marginTop: 18 }}>__ASSISTANT_UPPER__ ANSWERS YOUR MISSED CALLS</div>
          <div>{ok(vm.configured)}Twilio connected{vm.number ? ` — Jarvis's line: ${vm.number}` : ""}</div>
          {!vm.configured && (
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "4px 0 6px" }}>
              <input style={{ ...inp, width: 260 }} placeholder="Account SID (starts with AC)" value={sid} onChange={(e) => setSid(e.target.value)} />
              <input style={{ ...inp, width: 260 }} type="password" placeholder="Auth Token" value={token} onChange={(e) => setToken(e.target.value)} />
              <input style={{ ...inp, width: 170 }} placeholder="Twilio phone number" value={tw} onChange={(e) => setTw(e.target.value)} />
              <button style={btn} onClick={async () => { setMsg("Saving…"); const r = await post("/api/comms/voicemail/setup", { sid, token, number: tw }); setMsg(r.message); if (r.ok) { setToken(""); } load(); }}>Save</button>
            </div>
          )}
          {vm.configured && <div>{ok(vm.public_on)}Voicemail line open to Twilio (only the voicemail part — the rest of Jarvis stays private)
            {!vm.public_on && <button style={{ ...btn, marginLeft: 10 }} onClick={async () => { const r = await post("/api/comms/voicemail/restart-line"); setMsg(r.enable_link ? "Open the link below to give Tailscale the OK." : "Turning it on… check again in a few seconds."); load(); }}>Turn on</button>}
          </div>}
          {vm.configured && !vm.public_on && vm.enable_link && (
            <div style={box}>Tailscale needs a one-time OK for the public voicemail line. Open this link on this Mac, sign in, and click <b>Enable</b>, then click <b>Turn on</b> above:
              <div style={{ wordBreak: "break-all", color: "var(--cyan)" }}>{vm.enable_link}</div></div>
          )}
          {vm.configured && vm.webhook && (
            <div style={{ margin: "8px 0", padding: "10px 12px", border: "1px solid rgba(58,214,255,0.4)", borderRadius: 8, lineHeight: 1.7, fontSize: 13 }}>
              In Twilio: <b>Phone Numbers → Manage → Active numbers</b> → click your number → <b>Voice Configuration</b>:
              <div>"A call comes in" → <b>Webhook</b>, <b>HTTP POST</b>, URL: <span style={{ color: "var(--text-bright)", wordBreak: "break-all" }}>{vm.webhook}</span>
                <button style={{ ...btn, marginLeft: 8 }} onClick={() => { navigator.clipboard?.writeText(vm.webhook || ""); setMsg("Copied the call link."); }}>Copy</button></div>
              <div>"Call status changes" → URL: <span style={{ color: "var(--text-bright)", wordBreak: "break-all" }}>{vm.status_webhook}</span>
                <button style={{ ...btn, marginLeft: 8 }} onClick={() => { navigator.clipboard?.writeText(vm.status_webhook || ""); setMsg("Copied the status link."); }}>Copy</button></div>
              Then click <b>Save configuration</b> at the bottom.
            </div>
          )}
          <div style={{ ...h, marginTop: 14 }}>MESSAGES __ASSISTANT_UPPER__ TOOK</div>
          {vm.messages.length === 0 && <Muted>No messages yet.</Muted>}
          {vm.messages.map((m) => (
            <div key={m.id + m.at} style={{ padding: "8px 10px", borderBottom: "1px solid rgba(58,214,255,0.12)", opacity: m.heard ? 0.6 : 1, lineHeight: 1.5 }}>
              <div><b>{m.name || "Unknown caller"}</b>{m.business ? ` · ${m.business}` : ""} · <span style={{ color: "var(--cyan)" }}>{m.number || m.caller_id || "no number"}</span> <span style={{ fontSize: 12, color: "var(--text-muted-2)" }}>· {m.at}</span></div>
              <div style={{ fontSize: 13 }}>{m.message}</div>
              {!m.heard && <button style={{ ...btn, marginTop: 4, fontSize: 11 }} onClick={async () => { await post("/api/comms/voicemail/heard", { id: m.id }); load(); }}>Mark as done</button>}
            </div>
          ))}
        </div>
      )}
    </Frame>
  );
}

// ---------------- Library (the Documenter's inventory, e.g. the JARVIS Build Overview) ----------------
interface LibItem { id: string; title: string; updated: string; formats: string[]; source?: string }

export function LibraryWindow({ onClose, docId }: { onClose: () => void; docId?: string | null }) {
  const [items, setItems] = useState<LibItem[] | null>(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(docId || null);
  useEffect(() => {
    getJson("/api/library").then((d) => {
      const rows: LibItem[] = Array.isArray(d.items) ? d.items : [];
      setItems(rows);
      if (!docId && rows.length === 1) setOpen(rows[0].id);
    }).catch(() => setErr(RESTART));
  }, [docId]);
  const cur = items?.find((i) => i.id === open) || null;
  const link = (fmt: string, dl = false) => `${BRIDGE_HTTP}/api/library/${encodeURIComponent(cur?.id || "")}/${fmt}${dl ? "?download=1" : ""}`;
  const right = cur ? (
    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
      {items && items.length > 1 && <button style={btn} onClick={() => setOpen(null)}>‹ All documents</button>}
      {cur.formats.includes("pdf") && <a style={{ ...btn, textDecoration: "none" }} href={link("pdf")} target="_blank" rel="noreferrer">PDF</a>}
      {cur.formats.includes("docx") && <a style={{ ...btn, textDecoration: "none" }} href={link("docx", true)} target="_blank" rel="noreferrer">Word</a>}
    </div>
  ) : undefined;
  return (
    <Frame title={cur ? cur.title.toUpperCase() : "LIBRARY"} onClose={onClose} width={1100} right={right}>
      {!items && <Muted>{err || "Loading…"}</Muted>}
      {items && !cur && (
        items.length === 0 ? <Muted>No documents in the library yet.</Muted> : (
          <div style={{ display: "grid", gap: 10 }}>
            {items.map((i) => (
              <button key={i.id} onClick={() => setOpen(i.id)} style={{ ...btn, borderRadius: 8, textAlign: "left", padding: "12px 14px", fontSize: 14 }}>
                {i.title}<div style={{ fontSize: 11.5, color: "var(--text-muted-2)", marginTop: 4 }}>Updated {i.updated}</div>
              </button>
            ))}
          </div>
        )
      )}
      {cur && (
        <>
          <Muted>Updated {cur.updated}. Ask Jarvis “email the build overview to …” to get a Gmail draft with it attached.</Muted>
          <iframe title={cur.title} src={link("html")} style={{ width: "100%", height: "calc(86vh - 150px)", border: "1px solid rgba(58,214,255,0.2)", borderRadius: 8, background: "#fff", marginTop: 10 }} />
        </>
      )}
    </Frame>
  );
}

// ---------------- Documents (upload, convert, clean up, combine, sign) ----------------
interface DocFile { file: string; name: string; ext: string; kb: number; modified: string; preview: boolean }

export function DocumentsWindow({ onClose }: { onClose: () => void }) {
  const [files, setFiles] = useState<DocFile[] | null>(null);
  const [sigReady, setSigReady] = useState(true);
  const [sel, setSel] = useState<string[]>([]);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [view, setView] = useState<string | null>(null);
  const [signPreview, setSignPreview] = useState<string | null>(null);
  const load = () => getJson("/api/docs/list").then((d) => { setFiles(Array.isArray(d.files) ? d.files : []); setSigReady(!!d.signature_ready); }).catch(() => setMsg(RESTART));
  useEffect(() => { load(); }, []);
  const url = (f: string, dl = false) => `${BRIDGE_HTTP}/api/docs/file?path=${encodeURIComponent(f)}${dl ? "&download=1" : ""}`;
  async function upload(list: FileList | null) {
    if (!list || !list.length) return;
    const fd = new FormData();
    Array.from(list).forEach((f) => fd.append("files", f, f.name));
    setBusy("Uploading…");
    try {
      const r = await (await fetch(`${BRIDGE_HTTP}/api/docs/upload`, { method: "POST", body: fd })).json();
      setMsg(r.message || "");
      if (r.saved) setSel(r.saved);
    } catch { setMsg("Upload failed — is Jarvis running?"); }
    setBusy("");
    load();
  }
  async function act(action: string, extra: Record<string, unknown> = {}) {
    setBusy("Working on it…"); setMsg("");
    try {
      const r = await (await fetch(`${BRIDGE_HTTP}/api/docs/action`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, files: sel, ...extra }) })).json();
      setMsg(r.message || "");
      if (r.ok && action === "sign" && r.made?.[0]) setSignPreview(r.made[0]);
      if (r.ok && action === "confirm_sign") setSignPreview(null);
      if (r.ok && r.made?.length && action !== "sign") setSel(r.made);
    } catch { setMsg("That didn't work — is Jarvis running?"); }
    setBusy("");
    load();
  }
  const toggle = (f: string) => setSel((s) => (s.includes(f) ? s.filter((x) => x !== f) : [...s, f]));
  const one = sel.length === 1;
  const actBtn = (label: string, a: string, ok: boolean, extra?: Record<string, unknown>) => (
    <button style={{ ...btn, opacity: ok && !busy ? 1 : 0.4 }} disabled={!ok || !!busy} onClick={() => act(a, extra)}>{label}</button>
  );
  return (
    <Frame title="DOCUMENTS" onClose={onClose} width={1000}>
      <Muted>Upload files from this Mac or your phone, tick them, then tap what you want. Every result is a NEW copy — your originals are never changed, and nothing is ever sent anywhere. Files are in your Jarvis folder → documents. For anything else (fill in a form, write a letter, combine in a set order), just ask Jarvis.</Muted>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", margin: "12px 0" }}>
        <label style={{ ...btn, background: "rgba(58,214,255,0.18)", color: "var(--cyan)" }}>
          ＋ Upload files
          <input type="file" multiple style={{ display: "none" }} onChange={(e) => { upload(e.target.files); e.currentTarget.value = ""; }}
            accept=".pdf,.doc,.docx,.rtf,.odt,.txt,.xls,.xlsx,.csv,.ppt,.pptx,.pages,.png,.jpg,.jpeg,.heic,.tif,.tiff,image/*" />
        </label>
        {actBtn("Make PDF", "pdf", sel.length > 0)}
        {actBtn("Make Word", "word", sel.length > 0)}
        {actBtn("Clean up formatting", "clean", sel.length > 0)}
        {actBtn(`Combine ${sel.length > 1 ? sel.length + " " : ""}into one PDF`, "combine", sel.length > 1)}
        {actBtn("Sign it", "sign", one && sigReady)}
        {sel.length > 0 && <button style={btn} onClick={() => setSel([])}>Clear selection</button>}
      </div>
      {!sigReady && <div style={{ fontSize: 12.5, color: "#ffb020", marginBottom: 8 }}>No signature saved yet — put a photo of your signature in your Jarvis folder → documents → signature and ask Jarvis to set it up.</div>}
      {(busy || msg) && <div style={{ fontSize: 13, color: busy ? "var(--cyan)" : "#5be3a0", marginBottom: 8 }}>{busy || msg}</div>}
      {signPreview && (
        <div style={{ border: "1px solid rgba(255,176,32,0.5)", borderRadius: 8, padding: 12, marginBottom: 12 }}>
          <div style={{ fontSize: 13.5, color: "var(--text-bright)", marginBottom: 8 }}>Check where your signature landed. If it looks right, save it. If not, tell Jarvis what to change (e.g. “move the signature a bit higher” or “sign page 2, bottom left”).</div>
          <iframe title="Signed preview" src={url(signPreview)} style={{ width: "100%", height: "52vh", border: "1px solid rgba(58,214,255,0.2)", borderRadius: 6, background: "#fff" }} />
          <div style={{ display: "flex", gap: 8, marginTop: 8, flexWrap: "wrap" }}>
            <button style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} disabled={!!busy} onClick={() => { setSel([signPreview]); act("confirm_sign", { files: [signPreview] }); }}>✓ Looks good — save signed copy</button>
            <a style={{ ...btn, textDecoration: "none" }} href={url(signPreview)} target="_blank" rel="noreferrer">Open full size</a>
          </div>
        </div>
      )}
      {view && (
        <div style={{ marginBottom: 12 }}>
          <div style={{ display: "flex", gap: 8, marginBottom: 6 }}>
            <button style={btn} onClick={() => setView(null)}>✕ Close preview</button>
            <a style={{ ...btn, textDecoration: "none" }} href={url(view, true)} target="_blank" rel="noreferrer">Download</a>
          </div>
          <iframe title="Preview" src={url(view)} style={{ width: "100%", height: "55vh", border: "1px solid rgba(58,214,255,0.2)", borderRadius: 6, background: "#fff" }} />
        </div>
      )}
      {!files && <Muted>Loading…</Muted>}
      {files && files.length === 0 && <Muted>No documents yet — tap “Upload files”.</Muted>}
      {files && files.map((f) => (
        <div key={f.file} style={{ display: "flex", alignItems: "center", gap: 10, padding: "7px 0", borderBottom: "1px solid rgba(58,214,255,0.08)", fontSize: 13 }}>
          <input type="checkbox" checked={sel.includes(f.file)} onChange={() => toggle(f.file)} style={{ width: 18, height: 18, accentColor: "#3ad6ff", flexShrink: 0 }} />
          <span onClick={() => toggle(f.file)} style={{ flex: 1, minWidth: 0, cursor: "pointer", color: "var(--text-bright)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {f.name}{f.preview && <span style={{ color: "#ffb020", fontSize: 11 }}> · waiting for your OK</span>}
          </span>
          <span style={{ color: "var(--text-muted-2)", fontSize: 11.5, whiteSpace: "nowrap" }}>{f.ext.toUpperCase()} · {f.kb} KB · {f.modified.slice(5)}</span>
          {["pdf", "png", "jpg", "jpeg", "gif", "txt"].includes(f.ext) && <button style={btn} onClick={() => setView(f.file)}>View</button>}
          <a style={{ ...btn, textDecoration: "none" }} href={url(f.file, true)} target="_blank" rel="noreferrer">Download</a>
        </div>
      ))}
    </Frame>
  );
}

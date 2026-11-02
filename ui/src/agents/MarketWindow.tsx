import { useCallback, useEffect, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { BRIDGE_HTTP } from "./useAgents";

interface Point { ts: string; account_pct: number; spy_pct: number | null; equity: number }
interface Holding { ticker: string; value: number; entry: number; stop: number; target: number; horizon: string; opened: string }
interface Src { title?: string; url?: string; date?: string }
interface Trade {
  id: string; ticker: string; action: string; when: string; size: number; price: number; status: string;
  closed?: string; exit?: number; pnl?: number | null; pnl_pct?: number | null; shares?: number; now_price?: number | null; price_as_of?: string; reason?: string; thesis: string; strategy: string; sources: Src[]; library: string; lesson?: string | null; fake_sources?: number;
}
const TRADE_COLS = "minmax(90px,1fr) minmax(120px,1.3fr) minmax(130px,1.3fr) minmax(80px,0.8fr) minmax(120px,1.2fr) minmax(110px,1fr)";
interface Rule { key: string; label: string; value: unknown; suggested: boolean }
interface Grad { ready: boolean; checks: { rule: string; now: string; ok: boolean }[]; note: string }
interface BookRead { title?: string; author?: string; year?: number; status?: string; sections_done?: number; sections_total?: number; lessons?: number; principles?: number; finished?: string; note?: string; summary?: string }
interface Lib { files: { file: string; passages: number; studied: number; problem?: string; read?: BookRead }[]; folder: string }
interface Pf {
  profit?: { total: number; pct: number; closed: number; open: number; closed_trades: number; wins: number; open_trades: number; as_of?: string; first_trade?: string | null };
  start_cash: number; equity: number; cash: number; return_pct: number; spy_return_pct: number | null; started: string;
  series: Point[]; holdings: Holding[]; trades: Trade[]; rules: Rule[]; rules_approved: boolean; mode: string; graduation: Grad; library: Lib;
  orders?: { ticker: string; side: string; trigger: number; stop: number; target: number; size?: number; placed?: string; expires?: string; thesis?: string; sources?: { title?: string; url: string }[] }[];
  watchlist?: string[]; decisions?: { when: string; answer: string }[]; trade_count?: number; last_trade?: string | null;
}

const TABS = [["overview", "Account"], ["learned", "What it's learned"], ["weekend", "Weekend work"], ["trades", "Trades & sources"], ["rules", "Money rules"], ["library", "Training library"]] as const;
type Tab = (typeof TABS)[number][0];
const money = (v: number) => { const d = Math.abs(v) < 1000 ? 2 : 0; return `$${v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d })}`; };   // cents matter on a $100 account
const pct = (v: number | null | undefined) => (v == null ? "—" : `${v >= 0 ? "+" : ""}${v.toFixed(Math.abs(v) < 1 ? 2 : 1)}%`);

// Colors validated with the dataviz palette checker on the dark surface (lightness band, colorblind separation, contrast).
const C_ACCT = "#3ad6ff";   // the Stockbroker: bright blue, thick solid line
const C_SPY = "#ffa726";    // S&P 500 (comparison only): orange, thin dashed line
type Range = "day" | "week" | "all";
const tsDate = (ts: string) => new Date(ts.replace(" ", "T"));
const fmtTs = (ts: string) => tsDate(ts).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const fmtDay = (ts: string) => tsDate(ts).toLocaleDateString(undefined, { month: "short", day: "numeric" });
const signMoney = (v: number) => `${v >= 0 ? "+" : "−"}$${Math.abs(v).toLocaleString(undefined, { maximumFractionDigits: 2, minimumFractionDigits: Math.abs(v) < 100 ? 2 : 0 })}`;

function niceTicks(lo: number, hi: number, n = 4): number[] {
  const span = hi - lo || 1;
  const raw = span / n;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((x) => x >= raw) || raw;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(2));
  return out;
}

export function MoneyChart({ series, start, trades }: { series: Point[]; start: number; trades: Trade[] }) {
  const [range, setRange] = useState<Range>("all");
  const [hover, setHover] = useState<number | null>(null);
  const [mark, setMark] = useState<{ x: number; y: number; text: string } | null>(null);
  const [table, setTable] = useState(false);
  if (series.length < 2) {
    return <Muted>The graph starts filling in once the market is open — Jarvis records the account value every 30 minutes during trading hours.</Muted>;
  }
  const last = tsDate(series[series.length - 1].ts).getTime();
  const cut = range === "day" ? last - 24 * 3600e3 : range === "week" ? last - 7 * 24 * 3600e3 : 0;
  let pts = series.filter((p) => tsDate(p.ts).getTime() >= cut);
  if (pts.length < 2) pts = series.slice(-2);
  const acct = pts.map((p) => p.equity);
  const spy = pts.map((p) => (p.spy_pct == null ? null : start * (1 + p.spy_pct / 100)));
  const all = [...acct, ...(spy.filter((v) => v != null) as number[]), start];
  let lo = Math.min(...all), hi = Math.max(...all);
  const pad = Math.max((hi - lo) * 0.12, 5);
  lo -= pad; hi += pad;
  // Oct 22: phone-friendly — a narrower drawing on small screens so the labels stay readable
  const narrow = typeof window !== "undefined" && window.innerWidth < 700;
  const W = narrow ? 440 : 900, H = narrow ? 270 : 330, L = narrow ? 74 : 70, R = narrow ? 118 : 170, T = 16, B = 40;
  const x = (i: number) => L + (i / (pts.length - 1)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const line = (vals: (number | null)[]) => vals.map((v, i) => (v == null ? "" : `${i === 0 || vals[i - 1] == null ? "M" : "L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`)).join(" ");
  const yt = niceTicks(lo, hi);
  const nX = Math.min(6, pts.length);
  const xt = Array.from({ length: nX }, (_, k) => Math.round((k / (nX - 1)) * (pts.length - 1)));
  const lastA = acct[acct.length - 1], lastS = spy[spy.length - 1];
  const nearest = (ts: string) => {
    const t = tsDate(ts).getTime();
    let best = -1, bd = Infinity;
    pts.forEach((p, i) => { const d = Math.abs(tsDate(p.ts).getTime() - t); if (d < bd) { bd = d; best = i; } });
    return bd < 6 * 3600e3 ? best : -1;
  };
  const marks: { i: number; text: string }[] = [];
  trades.forEach((t) => {
    const i = nearest(t.when);
    if (i >= 0) marks.push({ i, text: `${t.action === "BUY" ? "Bought" : "Shorted"} ${t.ticker} — ${money(t.size)} at $${t.price} (${t.when.slice(5)})` });
    if (t.closed) {
      const j = nearest(t.closed);
      if (j >= 0) marks.push({ i: j, text: `Sold ${t.ticker} at $${t.exit} → ${signMoney(t.pnl ?? 0)} (${t.closed.slice(5)})` });
    }
  });
  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    const i = Math.round(((px - L) / (W - L - R)) * (pts.length - 1));
    setHover(i >= 0 && i < pts.length ? i : null);
  };
  const h = hover != null ? pts[hover] : null;
  const labelY = (v: number, other: number | null, top: boolean) => {
    const yy = y(v), yo = other == null ? null : y(other);
    if (yo != null && Math.abs(yy - yo) < 18) return yy + (yy < yo || (yy === yo && top) ? -9 : 9);
    return yy;
  };
  return (
    <div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 8 }}>
        {([["day", "Last day"], ["week", "Last week"], ["all", "Since the start"]] as const).map(([k, lab]) => (
          <button key={k} onClick={() => setRange(k)} style={{ ...pill, ...(range === k ? pillOn : {}) }}>{lab}</button>
        ))}
        <div style={{ flex: 1 }} />
        <span style={{ fontSize: 12.5, color: "var(--text-bright-2)", display: "flex", gap: 14 }}>
          <span><span style={{ display: "inline-block", width: 22, height: 4, borderRadius: 2, background: C_ACCT, verticalAlign: "middle", marginRight: 6 }} /><b style={{ color: C_ACCT }}>Your Stockbroker</b></span>
          <span><span style={{ display: "inline-block", width: 22, borderTop: `2px dashed ${C_SPY}`, verticalAlign: "middle", marginRight: 6 }} /><span style={{ color: C_SPY }}>S&amp;P 500 (same $, just to compare)</span></span>
          <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 5, background: "#fff", verticalAlign: "middle", marginRight: 6 }} />A trade</span>
        </span>
        <button onClick={() => setTable(!table)} style={pill}>{table ? "Show graph" : "Show as table"}</button>
      </div>
      {table ? (
        <div style={{ fontSize: 13, maxHeight: 330, overflow: "auto" }}>
          {[...pts].reverse().map((p, i) => (
            <div key={i} style={{ display: "flex", gap: 16, padding: "4px 0", borderBottom: "1px solid rgba(58,214,255,0.08)" }}>
              <span style={{ width: 160, color: "var(--text-muted-2)" }}>{fmtTs(p.ts)}</span>
              <span style={{ width: 120, color: "var(--text-bright)" }}>{money(p.equity)}</span>
              <span style={{ width: 120, color: "var(--text-bright-2)" }}>{signMoney(p.equity - start)}</span>
              <span style={{ color: "var(--text-muted-2)" }}>S&amp;P 500: {p.spy_pct == null ? "—" : pct(p.spy_pct)}</span>
            </div>
          ))}
        </div>
      ) : (
        <div style={{ position: "relative" }}>
          <svg width="100%" viewBox={`0 0 ${W} ${H}`} onMouseMove={onMove} onMouseLeave={() => { setHover(null); setMark(null); }} style={{ display: "block", cursor: "crosshair" }}
            role="img" aria-label="Practice account value in dollars compared with the same money in the S&P 500">
            {yt.map((t) => (
              <g key={t}>
                <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="rgba(58,214,255,0.10)" />
                <text x={L - 10} y={y(t) + 4} fontSize="13" fill="var(--text-muted-2)" textAnchor="end">{money(t)}</text>
              </g>
            ))}
            <line x1={L} x2={W - R} y1={y(start)} y2={y(start)} stroke="rgba(255,255,255,0.35)" strokeDasharray="4 4" />
            <text x={L + 6} y={y(start) - 6} fontSize="12" fill="var(--text-muted-2)">started with {money(start)}</text>
            {xt.map((i, k) => {
              const lab = range === "day" ? tsDate(pts[i].ts).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : fmtDay(pts[i].ts);
              const prev = k > 0 ? (range === "day" ? tsDate(pts[xt[k - 1]].ts).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) : fmtDay(pts[xt[k - 1]].ts)) : null;
              return lab === prev ? null : <text key={i} x={x(i)} y={H - 12} fontSize="13" fill="var(--text-muted-2)" textAnchor="middle">{lab}</text>;
            })}
            <path d={line(spy)} fill="none" stroke={C_SPY} strokeWidth={1.6} strokeDasharray="5 5" strokeLinejoin="round" opacity={0.85} />
            <path d={line(acct)} fill="none" stroke={C_ACCT} strokeWidth={3.5} strokeLinejoin="round" />
            <circle cx={x(pts.length - 1)} cy={y(lastA)} r={4} fill={C_ACCT} />
            <text x={W - R + 10} y={labelY(lastA, lastS, true) + 4} fontSize="13" fontWeight={700} fill={C_ACCT}>{narrow ? "You" : "Stockbroker"} {money(lastA)}</text>
            {lastS != null && <text x={W - R + 10} y={labelY(lastS, lastA, false) + 4} fontSize="13" fill={C_SPY}>{narrow ? "S&P" : "S&P 500"} {money(lastS)}</text>}
            {h && (
              <g pointerEvents="none">
                <line x1={x(hover!)} x2={x(hover!)} y1={T} y2={H - B} stroke="rgba(255,255,255,0.35)" />
                <circle cx={x(hover!)} cy={y(h.equity)} r={5} fill={C_ACCT} stroke="#06141a" strokeWidth={2} />
                {spy[hover!] != null && <circle cx={x(hover!)} cy={y(spy[hover!] as number)} r={5} fill={C_SPY} stroke="#06141a" strokeWidth={2} />}
              </g>
            )}
            {marks.map((m, k) => (
              <g key={k} onMouseEnter={() => setMark({ x: x(m.i), y: y(acct[m.i]), text: m.text })} onMouseLeave={() => setMark(null)} style={{ cursor: "pointer" }}>
                <circle cx={x(m.i)} cy={y(acct[m.i])} r={12} fill="transparent" />
                <circle cx={x(m.i)} cy={y(acct[m.i])} r={5} fill="#ffffff" stroke="#06141a" strokeWidth={2} />
              </g>
            ))}
          </svg>
          {(mark || h) && (
            <div style={{ position: "absolute", top: 8, left: `${((mark ? mark.x : x(hover!)) / W) * 100}%`, transform: `translateX(${(mark ? mark.x : x(hover!)) > W * 0.6 ? "-105%" : "8px"})`,
                          background: "rgba(4,14,18,0.96)", border: "1px solid rgba(58,214,255,0.4)", borderRadius: 8, padding: "8px 11px", fontSize: 12.5, lineHeight: 1.6, pointerEvents: "none", whiteSpace: "nowrap", color: "var(--text-bright-2)" }}>
              {mark ? mark.text : h && (
                <>
                  <div style={{ color: "var(--text-muted-2)" }}>{fmtTs(h.ts)}</div>
                  <div><span style={{ color: C_ACCT }}>●</span> <b style={{ color: C_ACCT }}>Your Stockbroker:</b> <b style={{ color: "var(--text-bright)" }}>{money(h.equity)}</b> ({signMoney(h.equity - start)})</div>
                  {spy[hover!] != null && <div><span style={{ color: C_SPY }}>●</span> <span style={{ color: C_SPY }}>S&amp;P 500 (comparison):</span> <b style={{ color: "var(--text-bright)" }}>{money(spy[hover!] as number)}</b> ({pct(h.spy_pct)})</div>}
                </>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function MarketWindow({ onClose, initialTab, acct = "swing" }: { onClose: () => void; initialTab?: Tab; acct?: "long" | "swing" }) {
  const [tab, setTab] = useState<Tab>(initialTab || "overview");
  const [d, setD] = useState<Pf | null>(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(async () => {
    try {
      const r = await fetch(`${BRIDGE_HTTP}/api/market/portfolio?acct=${acct}`);
      const x = r.ok ? await r.json() : null;
      if (!x || !Array.isArray(x.series)) throw new Error();
      setD(x);
      setErr("");
    } catch {
      setErr("Jarvis needs a restart to load this window (close the Jarvis window and Terminal, then double-click Jarvis on your Desktop).");
    }
  }, [acct]);
  useEffect(() => {
    load();
    const t = window.setInterval(load, 60000);
    return () => window.clearInterval(t);
  }, [load]);
  async function approve() {
    const r = await (await fetch(`${BRIDGE_HTTP}/api/market/rules/approve`, { method: "POST" })).json();
    setMsg(r.message);
    load();
  }
  const total = d ? d.cash + d.holdings.reduce((s, h) => s + h.value, 0) : 0;

  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.88)", zIndex: 150, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div className="jv-modal-box" onClick={(e) => e.stopPropagation()} style={{ width: "min(1100px, 95vw)", height: "90vh", background: "rgba(6,20,26,0.97)", border: "1px solid var(--panel-border)", borderRadius: 10, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "14px 20px", borderBottom: "1px solid var(--panel-border)", flexWrap: "wrap" }}>
          <div style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)", marginRight: 8 }}>{acct === "swing" ? "STOCKBROKER" : "LONG-TERM INVESTOR"} · PRACTICE MONEY</div>
          {TABS.map(([k, label]) => (
            <button key={k} onClick={() => setTab(k)} style={{ ...pill, ...(tab === k ? pillOn : {}) }}>{label}</button>
          ))}
          <div style={{ flex: 1 }} />
          <button className="jv-close" onClick={onClose} style={pill}>✕</button>
        </div>
        <div style={{ flex: 1, overflow: "auto", padding: "16px 22px 24px" }}>
          {err && <Muted>{err}</Muted>}
          {!d && !err && <Muted>Loading…</Muted>}

          {d && tab === "overview" && (
            <>
              {d.profit && (() => {
                const p = d.profit;
                const sm = (v: number) => `${v >= 0 ? "+" : "−"}$${Math.abs(v).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
                const col = (v: number) => (v > 0 ? "#5be3a0" : v < 0 ? "#ff8a8a" : "var(--text-bright)");
                return (
                  <div style={{ border: "1px solid rgba(58,214,255,0.3)", borderRadius: 10, padding: "14px 18px", marginBottom: 16, background: "rgba(58,214,255,0.05)" }}>
                    <div style={{ fontSize: 12, letterSpacing: 1.5, color: "var(--text-muted-2)" }}>PROFIT SO FAR (PRACTICE MONEY)</div>
                    <div style={{ fontSize: 34, fontWeight: 700, color: col(p.total), margin: "4px 0" }}>{sm(p.total)} <span style={{ fontSize: 18 }}>({p.pct >= 0 ? "+" : ""}{p.pct.toFixed(2)}%)</span></div>
                    <div style={{ fontSize: 13.5, color: "var(--text-bright-2)", lineHeight: 1.6 }}>
                      Locked in from {p.closed_trades} finished trade{p.closed_trades === 1 ? "" : "s"}: <b style={{ color: col(p.closed) }}>{sm(p.closed)}</b>
                      {p.closed_trades ? ` (${p.wins} won, ${p.closed_trades - p.wins} lost)` : ""} · Open trades right now ({p.open_trades}): <b style={{ color: col(p.open) }}>{sm(p.open)}</b>
                    </div>
                    <div style={{ fontSize: 11.5, color: "var(--text-muted-2)", marginTop: 4 }}>
                      Practice money so far: {money(d.start_cash)} of fake money ($100 to start + $100 on the 1st of every month){p.first_trade ? `; first trade ${p.first_trade}` : ""}. Prices as of {p.as_of || "the last check"} (updated every few minutes while the market is open).
                    </div>
                  </div>
                );
              })()}
              <div style={{ display: "flex", gap: 28, flexWrap: "wrap", marginBottom: 14 }}>
                <Stat label="Account value" value={money(d.equity)} />
                <Stat label={`Return since ${d.started}`} value={pct(d.return_pct)} color={d.return_pct >= 0 ? "#5be3a0" : "#ff8a8a"} />
                <Stat label="S&P 500 same time (just to compare)" value={pct(d.spy_return_pct)} color={C_SPY} />
                <Stat label="Cash" value={money(d.cash)} />
                <Stat label="Holdings" value={String(d.holdings.length)} />
              </div>
              <div style={{ fontSize: 15, color: "var(--text-bright-2)", lineHeight: 1.6, margin: "4px 0 6px" }}>
                Your practice account is worth <b style={{ color: "var(--text-bright)" }}>{money(d.equity)}</b> —{" "}
                <b style={{ color: d.equity >= d.start_cash ? "#5be3a0" : "#ff8a8a" }}>{d.equity >= d.start_cash ? "up" : "down"} {signMoney(d.equity - d.start_cash).replace(/^[+−]/, "")}</b> on the {money(d.start_cash)} of practice money it has had since {d.started}.
                {d.spy_return_pct != null && (() => {
                  const spyNow = d.start_cash * (1 + d.spy_return_pct / 100);
                  const diff = d.equity - spyNow;
                  return <> The same {money(d.start_cash)} in the S&amp;P 500 would be {money(spyNow)}, so the Stockbroker is <b style={{ color: diff >= 0 ? "#5be3a0" : "#ffb020" }}>{diff >= 0 ? "ahead of" : "behind"} the market by {signMoney(diff).replace(/^[+−]/, "")}</b>.</>;
                })()}
              </div>
              <H>ACCOUNT VALUE — HOVER OVER THE GRAPH FOR EXACT NUMBERS</H>
              <MoneyChart series={d.series} start={d.start_cash} trades={d.trades} />
              <div style={{ fontSize: 13, color: "var(--text-bright-2)", margin: "8px 0 2px" }}>
                Trades so far: <b style={{ color: "var(--text-bright)" }}>{d.trade_count ?? d.trades.length}</b>
                {d.last_trade ? <> · last trade {d.last_trade}</> : <> · no trades yet</>} · full list in “Trades &amp; sources”
              </div>
              <H>WHAT IT'S WAITING TO DO (STANDING ORDERS)</H>
              {(d.orders || []).length === 0 ? <Muted>No standing orders right now.</Muted> : (d.orders || []).map((o, i) => (
                <div key={i} style={{ padding: "6px 0", borderBottom: "1px solid rgba(58,214,255,0.08)", fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.5 }}>
                  <b style={{ color: "var(--text-bright)" }}>{o.side === "short" ? "Bet against" : "Buy"} {o.ticker}</b>{" "}
                  if it {o.side === "short" ? "drops below" : "rises above"} <b>{money(o.trigger)}</b>
                  {o.size ? <> with {money(o.size)}</> : null} · stop {money(o.stop)} · target {money(o.target)}
                  <span style={{ color: "var(--text-muted-2)" }}> · placed {o.placed}{o.expires ? `, expires ${o.expires}` : ""}</span>
                  {o.thesis && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>Why: {o.thesis}</div>}
                  {(o.sources || []).length > 0 && <div style={{ fontSize: 11.5 }}>{(o.sources || []).map((s2, j) => <a key={j} href={s2.url} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)", marginRight: 10 }}>{s2.title || "source"}</a>)}</div>}
                </div>
              ))}
              <H>WHAT IT'S WATCHING</H>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {(d.watchlist || []).length === 0 ? <Muted>Nothing on its watchlist yet.</Muted> : (d.watchlist || []).map((w) => (
                  <span key={w} style={{ fontSize: 12, padding: "3px 10px", borderRadius: 12, border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright)" }}>{w}</span>
                ))}
              </div>
              <H>ITS LATEST DECISIONS</H>
              {(d.decisions || []).length === 0 ? <Muted>No sessions yet.</Muted> : (d.decisions || []).map((x, i) => (
                <div key={i} style={{ padding: "6px 0", borderBottom: "1px solid rgba(58,214,255,0.08)", fontSize: 12.5, color: "var(--text-bright-2)", lineHeight: 1.5 }}>
                  <span style={{ color: "var(--text-muted-2)", marginRight: 8 }}>{x.when}</span>{x.answer.replace(/[#*_`>]/g, "")}
                </div>
              ))}
              <H>WHERE THE MONEY IS NOW</H>
              {[...d.holdings.map((h) => ({ name: h.ticker, value: h.value, note: `${h.horizon} · stop ${h.stop} · target ${h.target}` })), { name: "Cash", value: d.cash, note: "not invested" }].map((r) => (
                <div key={r.name} style={{ display: "flex", alignItems: "center", gap: 10, padding: "4px 0", fontSize: 12.5 }}>
                  <span style={{ width: 70, color: "var(--text-bright)" }}>{r.name}</span>
                  <div style={{ flex: 1, background: "rgba(58,214,255,0.08)", borderRadius: 3, height: 14 }}>
                    <div style={{ width: `${total ? (r.value / total) * 100 : 0}%`, height: "100%", borderRadius: 3, background: r.name === "Cash" ? "rgba(255,255,255,0.25)" : "#3ad6ff" }} />
                  </div>
                  <span style={{ width: 150, textAlign: "right", color: "var(--text-bright-2)" }}>{money(r.value)} · {total ? ((r.value / total) * 100).toFixed(0) : 0}%</span>
                  <span style={{ width: 230, color: "var(--text-muted-2)", fontSize: 11.5 }}>{r.note}</span>
                </div>
              ))}
              <H>READY FOR REAL MONEY?</H>
              {d.graduation.checks.map((c) => (
                <div key={c.rule} style={{ fontSize: 12.5, padding: "3px 0", color: c.ok ? "#5be3a0" : "var(--text-bright-2)" }}>
                  {c.ok ? "✓" : "○"} {c.rule} <span style={{ color: "var(--text-muted-2)" }}>— now: {c.now}</span>
                </div>
              ))}
              <div style={{ marginTop: 6 }}><Muted>{d.graduation.ready ? "All checks passed. " : "Not yet — practice money only. "}{d.graduation.note}</Muted></div>
            </>
          )}

          {tab === "learned" && <Learned acct={acct} />}
          {tab === "weekend" && <Weekend acct={acct} />}

          {d && tab === "trades" && (
            <>
              <Muted>Every trade, newest first. Profit/loss for open trades uses the latest price check (every 30 minutes while the market is open). Tap a trade to see why it was made, its sources and the lesson learned.</Muted>
              {d.trades.length === 0 && <div style={{ marginTop: 12 }}><Muted>No practice trades yet.</Muted></div>}
              {d.trades.length > 0 && (() => {
                const done = d.trades.filter((t) => t.status === "closed");
                const openT = d.trades.filter((t) => t.status === "open");
                const sum = (xs: Trade[]) => xs.reduce((s2, t) => s2 + (t.pnl ?? 0), 0);
                const col = (v: number) => (v > 0 ? "#5be3a0" : v < 0 ? "#ff8a8a" : "var(--text-bright)");
                const sm = (v: number) => `${v >= 0 ? "+" : "−"}$${Math.abs(v).toFixed(2)}`;
                return (
                  <div style={{ display: "flex", gap: 26, flexWrap: "wrap", margin: "12px 0 6px", fontSize: 13.5, color: "var(--text-bright-2)" }}>
                    <span>Finished trades: <b style={{ color: col(sum(done)) }}>{sm(sum(done))}</b> ({done.length})</span>
                    <span>Open trades right now: <b style={{ color: col(sum(openT)) }}>{sm(sum(openT))}</b> ({openT.length})</span>
                    <span>Total: <b style={{ color: col(sum(done) + sum(openT)) }}>{sm(sum(done) + sum(openT))}</b></span>
                  </div>
                );
              })()}
              {d.trades.length > 0 && (
                <div className="jv-mk-head" style={{ display: "grid", gridTemplateColumns: TRADE_COLS, gap: 10, fontSize: 11, letterSpacing: 1, color: "var(--text-muted-2)", padding: "10px 0 6px", borderBottom: "1px solid rgba(58,214,255,0.25)" }}>
                  <span>STOCK</span><span>WHAT IT DID</span><span>SHARES × PRICE PAID</span><span>AMOUNT SPENT</span><span>PRICE NOW / SOLD AT</span><span>PROFIT / LOSS</span>
                </div>
              )}
              {d.trades.map((t) => (
                <div key={t.id} onClick={() => setOpen(open === t.id ? null : t.id)} style={{ borderBottom: "1px solid rgba(58,214,255,0.1)", padding: "9px 0", cursor: "pointer" }}>
                  <div style={{ display: "grid", gridTemplateColumns: TRADE_COLS, gap: 10, fontSize: 13, alignItems: "center" }}>
                    <span><b style={{ color: "var(--text-bright)", fontSize: 14 }}>{t.ticker}</b><div style={{ fontSize: 11, color: "var(--text-muted-2)" }}>{t.when}</div></span>
                    <span style={{ color: t.action === "BUY" ? "#5be3a0" : "#ff8a8a" }}>{t.action === "BUY" ? "Bought (bet it goes up)" : "Shorted (bet it goes down)"}</span>
                    <span style={{ color: "var(--text-bright-2)" }}>{t.shares != null ? `${t.shares < 10 ? t.shares.toFixed(3) : t.shares.toFixed(2)} × ` : ""}${t.price.toFixed(2)}</span>
                    <span style={{ color: "var(--text-bright)" }}>{money(t.size)}</span>
                    <span style={{ color: "var(--text-bright-2)" }}>
                      {t.status === "open" ? (t.now_price != null ? <>${t.now_price.toFixed(2)} <span style={{ color: "var(--cyan)", fontSize: 11 }}>· still open</span></> : <span style={{ color: "var(--cyan)" }}>still open</span>)
                        : <>${(t.exit ?? 0).toFixed(2)} <span style={{ color: "var(--text-muted-2)", fontSize: 11 }}>· sold {t.closed?.slice(5)}</span></>}
                    </span>
                    <span style={{ fontWeight: 700, fontSize: 14, color: t.pnl == null ? "var(--text-muted-2)" : t.pnl > 0 ? "#5be3a0" : t.pnl < 0 ? "#ff8a8a" : "var(--text-bright)" }}>
                      {t.pnl == null ? "—" : `${t.pnl >= 0 ? "+" : "−"}$${Math.abs(t.pnl).toFixed(2)}`}
                      {t.pnl_pct != null && <span style={{ fontSize: 11, fontWeight: 400 }}> ({t.pnl_pct >= 0 ? "+" : ""}{t.pnl_pct.toFixed(2)}%)</span>}
                    </span>
                  </div>
                  {open === t.id && (
                    <div style={{ margin: "8px 0 4px 0", padding: "8px 12px", background: "rgba(58,214,255,0.04)", borderRadius: 6, fontSize: 12.5, color: "var(--text-bright-2)", lineHeight: 1.55 }}>
                      {t.status === "closed" && t.reason && <div><b>Why it was closed:</b> {t.reason}</div>}
                      {t.strategy && <div><b>Strategy:</b> {t.strategy}</div>}
                      <div><b>Why:</b> {t.thesis || "—"}</div>
                      {t.library && <div><b>Your library material followed:</b> {t.library}</div>}
                      <div style={{ marginTop: 4 }}><b>Sources:</b></div>
                      {(t.fake_sources ?? 0) > 0 && <div style={{ color: "#ffb020" }}>The analyst listed {t.fake_sources} made-up source{(t.fake_sources ?? 0) > 1 ? "s" : ""} for this trade (hidden). Fixed Oct 21: it can no longer open a trade without real sources.</div>}
                      {t.sources.length === 0 ? <div style={{ color: "var(--text-muted-2)" }}>none recorded</div> : t.sources.map((s, i) => (
                        <div key={i}>• {s.url ? <a href={s.url} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)" }}>{s.title || s.url}</a> : s.title}{s.date ? <span style={{ color: "var(--text-muted-2)" }}> — {s.date}</span> : null}</div>
                      ))}
                      {t.status === "closed" && <div style={{ marginTop: 4 }}><b>Lesson:</b> {t.lesson || <span style={{ color: "var(--text-muted-2)" }}>written at the next study session (4:30pm weekdays)</span>}</div>}
                    </div>
                  )}
                </div>
              ))}
            </>
          )}

          {d && tab === "rules" && (
            <>
              <Muted>
                These are hard limits built into the code: any trade that breaks one is refused automatically. Mode: <b style={{ color: "var(--cyan)" }}>{d.mode === "practice" ? "PRACTICE MONEY ONLY" : d.mode}</b>.
                {" "}Rules marked <span style={{ color: "#ffb020" }}>suggested</span> are cautious defaults until you confirm them. To change any rule, tell Claude (or Jarvis) the new value.
              </Muted>
              <div style={{ marginTop: 12 }}>
                {d.rules.map((r) => (
                  <div key={r.key} style={{ display: "flex", gap: 12, padding: "7px 0", borderBottom: "1px solid rgba(58,214,255,0.08)", fontSize: 13 }}>
                    <span style={{ flex: 1, color: "var(--text-bright-2)" }}>{r.label}</span>
                    <span style={{ width: 380, color: "var(--text-bright)" }}>{fmtRule(r.value)}</span>
                    <span style={{ width: 90, fontSize: 11, color: r.suggested ? "#ffb020" : "#5be3a0" }}>{r.suggested ? "suggested" : "confirmed"}</span>
                  </div>
                ))}
              </div>
              <div style={{ marginTop: 14, display: "flex", alignItems: "center", gap: 12 }}>
                {d.rules_approved ? <span style={{ color: "#5be3a0", fontSize: 13 }}>✓ You approved these rules.</span> : (
                  <button onClick={approve} style={{ ...pill, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }}>✓ Approve these rules as shown</button>
                )}
                {msg && <span style={{ fontSize: 12.5, color: "var(--cyan)" }}>{msg}</span>}
              </div>
            </>
          )}

          {d && tab === "library" && (
            <>
              <Muted>
                Drop books (PDF), Word files, notes, strategies or a links.txt file (one web address per line) into the folder <b style={{ color: "var(--text-bright)" }}>your Jarvis folder → market_library</b>.
                Each book is read cover to cover in the background as soon as it's added; the lessons and core principles go into the analyst's playbook ("What it's learned" tab) and it checks them before every trade. Your money rules always win over anything in the library.
              </Muted>
              <div style={{ marginTop: 12 }}>
                {d.library.files.length === 0 && <Muted>The library is empty so far.</Muted>}
                {d.library.files.map((f) => (
                  <div key={f.file} style={{ display: "flex", gap: 12, padding: "6px 0", fontSize: 13, borderBottom: "1px solid rgba(58,214,255,0.08)" }}>
                    <span style={{ flex: 1, color: "var(--text-bright-2)" }}>
                      {f.read?.title ? <><b style={{ color: "var(--text-bright)" }}>{f.read.title}</b>{f.read.author ? ` — ${f.read.author}${f.read.year ? ` (${f.read.year})` : ""}` : ""}</> : f.file}
                    </span>
                    <span style={{ width: 380, color: f.problem ? "#ff8a8a" : f.read?.status === "finished" ? "#5be3a0" : "var(--text-muted-2)" }}>
                      {f.problem ? f.problem : f.read
                        ? (f.read.status === "finished"
                          ? `✓ Read cover to cover (${f.read.finished?.slice(0, 10)}) · ${f.read.lessons} lessons · ${f.read.principles} core principles`
                          : `Reading: ${f.read.sections_done ?? 0} of ${f.read.sections_total ?? "?"} sections`)
                        : "Waiting to be read (starts within a minute)"}
                      {f.read?.note && <div style={{ color: "#ffb020", fontSize: 11.5 }}>{f.read.note}</div>}
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function fmtRule(v: unknown): string {
  if (v === null || v === undefined) return "not set yet";
  if (typeof v === "boolean") return v ? "allowed" : "not allowed";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "none";
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    if ("profitable_months_in_a_row" in o) return `${o.profitable_months_in_a_row} profitable months in a row · ${o.min_closed_trades}+ trades · a lesson for every trade · never down more than ${o.max_drawdown_pct}% from its high`;
    if ("no_approval_after_profitable_real_months" in o) return `every trade at first; no approval needed after ${o.no_approval_after_profitable_real_months} profitable real-money months in a row (you can always turn approval back on)`;
    if ("day" in o && "swing" in o) return Object.values(o).every((x) => x == null) ? "the analyst decides" : Object.entries(o).map(([k, x]) => `${k}: ${x ?? "any"}%`).join(", ");
    return Object.entries(o).map(([k, x]) => `${k}: ${x ?? "any"}`).join(", ");
  }
  return String(v);
}
function Stat({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div>
      <div style={{ fontSize: 22, fontWeight: 700, color: color || "var(--text-bright)" }}>{value}</div>
      <div style={{ fontSize: 11, color: "var(--text-muted-2)" }}>{label}</div>
    </div>
  );
}
interface WkNote { file: string; date: string; kind: string; title: string; content: string }
interface WkProp { id: string; rule: string; label: string; old: unknown; new: unknown; why: string; proposed: string }

function Weekend({ acct }: { acct: string }) {
  const [d, setD] = useState<{ notes: WkNote[]; proposals: WkProp[] } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const load = useCallback(() => {
    fetch(`${BRIDGE_HTTP}/api/market/weekend?acct=${acct}`).then((r) => r.json()).then((x) => { setD(x); if (x.notes?.[0] && open === null) setOpen(x.notes[0].file); })
      .catch(() => setMsg("Jarvis needs a restart to load this tab."));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  async function decide(id: string, approve: boolean) {
    const r = await (await fetch(`${BRIDGE_HTTP}/api/market/rules/proposal`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, approve }) })).json();
    setMsg(r.message || "");
    load();
  }
  const show = (v: unknown) => (typeof v === "boolean" ? (v ? "Yes" : "No") : String(v));
  if (!d) return <Muted>{msg || "Loading…"}</Muted>;
  return (
    <>
      <Muted>{acct === "swing"
        ? "Weekends: Saturday — trade review + mistake log (9am), money-rules check-up (11:30am), backtesting (2pm), a strategy test from your books (4pm). Sunday — book study (11am), big-picture market check (1pm), week-ahead calendar (4pm), Monday game plan (6pm). Crypto practice at noon both days."
        : "Weekends: Saturday — review of its holdings + mistakes (10am), money-rules check-up (11am). Sunday — book study (10am), research on 2-3 companies to own (2:30pm)."}</Muted>
      {d.proposals.length > 0 && (
        <>
          <H>MONEY-RULE SUGGESTIONS — YOUR CALL</H>
          {d.proposals.map((p) => (
            <div key={p.id} style={{ border: "1px solid rgba(255,176,32,0.45)", borderRadius: 8, padding: "10px 14px", marginBottom: 8 }}>
              <div style={{ fontSize: 14, color: "var(--text-bright)" }}>{p.label}: <b>{show(p.old)}</b> → <b style={{ color: "#ffb020" }}>{show(p.new)}</b></div>
              <div style={{ fontSize: 12.5, color: "var(--text-bright-2)", margin: "4px 0 8px", lineHeight: 1.5 }}>{p.why}</div>
              <button style={{ ...pill, color: "#5be3a0", borderColor: "rgba(91,227,160,0.55)", marginRight: 8 }} onClick={() => decide(p.id, true)}>Approve change</button>
              <button style={pill} onClick={() => decide(p.id, false)}>Keep current rule</button>
            </div>
          ))}
        </>
      )}
      {msg && <div style={{ fontSize: 12.5, color: "#5be3a0", margin: "6px 0" }}>{msg}</div>}
      <H>WEEKEND WRITE-UPS</H>
      {d.notes.length === 0 && <Muted>Nothing yet — the first weekend sessions run this Saturday at 9am.</Muted>}
      {d.notes.map((n) => (
        <div key={n.file} style={{ borderBottom: "1px solid rgba(58,214,255,0.12)", padding: "8px 0" }}>
          <button onClick={() => setOpen(open === n.file ? null : n.file)} style={{ ...pill, border: "none", background: "transparent", padding: 0, textAlign: "left", fontSize: 13.5, color: "var(--text-bright)" }}>
            {open === n.file ? "▾" : "▸"} {n.date} · {n.title}
          </button>
          {open === n.file && <div style={{ whiteSpace: "pre-wrap", fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.6, marginTop: 8 }}>{n.content.replace(/^# .*\n+/, "")}</div>}
        </div>
      ))}
    </>
  );
}

function H({ children }: { children: ReactNode }) {
  return <div style={{ fontFamily: "var(--font-heading)", fontSize: 11, letterSpacing: 1.5, color: "var(--cyan)", margin: "18px 0 8px" }}>{children}</div>;
}
function Muted({ children }: { children: ReactNode }) {
  return <div style={{ fontSize: 12.5, color: "var(--text-muted-2)", lineHeight: 1.5 }}>{children}</div>;
}
const pill: CSSProperties = { background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright-2)", borderRadius: 16, padding: "6px 13px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" };
const pillOn: CSSProperties = { background: "rgba(58,214,255,0.18)", borderColor: "var(--cyan)", color: "var(--cyan)" };

interface Lesson { day: string; topic: string; text: string; source: string; url: string | null; facts?: string }
interface Book { title: string; author: string; year: number | null; status: string; sections_done: number; sections_total: number;
  finished: string | null; principles: string[] | null; summary?: string | null; note?: string; lessons_count: number }
const GROUPS = [
  ["news", "FROM THE NEWS", "What current market news means for trading going forward. Saved at the 4:30pm study session on weekdays."],
  ["hands_on", "FROM ITS OWN TRADING (HANDS-ON)", "What it learned placing and managing its own practice trades. “What actually happened” comes straight from the trade records."],
  ["strategy", "FROM STRATEGY STUDY", "Trading methods it studied from reputable sources — one topic each weekday."],
  ["library", "FROM YOUR TRAINING LIBRARY", "Lessons from the books and files you put in your Jarvis folder → market_library."],
] as const;

function Learned({ acct }: { acct: string }) {
  const [g, setG] = useState<Record<string, Lesson[]> | null>(null);
  const [books, setBooks] = useState<Book[]>([]);
  const [openBook, setOpenBook] = useState<string | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    const load = () => fetch(`${BRIDGE_HTTP}/api/market/lessons?acct=${acct}`).then((r) => r.json())
      .then((x) => { if (x && x.groups) { setG(x.groups); setBooks(Array.isArray(x.books) ? x.books : []); } else setErr("restart"); })
      .catch(() => setErr("restart"));
    load();
    const t = window.setInterval(load, 20000);   // reading progress updates live
    return () => window.clearInterval(t);
  }, []);
  if (err) return <Muted>Jarvis needs a restart to load this tab.</Muted>;
  if (!g) return <Muted>Loading…</Muted>;
  return (
    <>
      <Muted>These are the notes the Market Analyst reads before every trade decision. Your money rules always win over anything here.</Muted>
      <H>BOOKS IT HAS READ · {books.filter((b) => b.status === "finished").length} of {books.length}</H>
      <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginBottom: 6 }}>From your Jarvis folder → market_library. It reads each book cover to cover, writes down the lessons in its own words, and keeps the book's core principles. Click a book to see them.</div>
      {books.length === 0 && <Muted>No books yet.</Muted>}
      {books.map((b) => {
        const pctDone = b.sections_total ? Math.round((b.sections_done / b.sections_total) * 100) : 0;
        const open = openBook === b.title;
        return (
          <div key={b.title} style={{ borderBottom: "1px solid rgba(58,214,255,0.08)", padding: "8px 0" }}>
            <div onClick={() => setOpenBook(open ? null : b.title)} style={{ display: "flex", alignItems: "center", gap: 12, cursor: "pointer", flexWrap: "wrap" }}>
              <span style={{ fontSize: 14, color: "var(--text-bright)", fontWeight: 700 }}>{b.title}</span>
              <span style={{ fontSize: 12.5, color: "var(--text-muted-2)" }}>{b.author}{b.year ? ` (${b.year})` : ""}</span>
              <div style={{ flex: 1 }} />
              {b.status === "finished"
                ? <span style={{ fontSize: 12.5, color: "#5be3a0" }}>✓ Read · {(b.principles || []).length} core principles · {b.lessons_count} notes</span>
                : <span style={{ fontSize: 12.5, color: "var(--cyan)", display: "flex", alignItems: "center", gap: 8 }}>
                    {b.status === "waiting" ? "Waiting to start" : b.status === "distilling" ? "Writing its summary…" : `Reading · part ${b.sections_done} of ${b.sections_total}`}
                    <span style={{ width: 90, height: 6, borderRadius: 3, background: "rgba(58,214,255,0.12)", display: "inline-block" }}>
                      <span style={{ width: `${pctDone}%`, height: "100%", borderRadius: 3, background: "#3ad6ff", display: "block" }} />
                    </span>
                  </span>}
            </div>
            {b.note && <div style={{ fontSize: 12, color: "#ffb020", marginTop: 3 }}>{b.note}</div>}
            {open && (
              <div style={{ margin: "8px 0 4px 4px", fontSize: 13.5, lineHeight: 1.6, color: "var(--text-bright-2)" }}>
                {b.summary && <div style={{ marginBottom: 6, color: "var(--text-bright)" }}>{b.summary}</div>}
                {(b.principles || []).length === 0
                  ? <Muted>The core principles appear here when it finishes the book.</Muted>
                  : (b.principles || []).map((p, i) => <div key={i}>{i + 1}. {p}</div>)}
              </div>
            )}
          </div>
        );
      })}
      {GROUPS.map(([k, title, about]) => (
        <div key={k}>
          <H>{title} · {(g[k] || []).length}</H>
          <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginBottom: 6 }}>{about}</div>
          {(g[k] || []).length === 0 && <Muted>Nothing yet{k === "news" ? " — starting with today's 4:30pm study session it saves what each day's news means for trading." : k === "hands_on" ? " — lessons are added after each trading session and when trades close." : "."}</Muted>}
          {(g[k] || []).map((l, i) => (
            <div key={i} style={{ padding: "8px 0", borderBottom: "1px solid rgba(58,214,255,0.08)", fontSize: 13.5, lineHeight: 1.55 }}>
              <div style={{ fontSize: 11.5, color: "var(--text-muted-2)" }}>{l.day} · {l.topic}</div>
              {l.facts && <div style={{ color: "var(--text-bright)" }}><b>What actually happened:</b> {l.facts}</div>}
              <div style={{ color: "var(--text-bright-2)" }}>{l.facts ? <b>Its takeaway: </b> : null}{l.text}</div>
              {(l.source || l.url) && (
                <div style={{ fontSize: 12 }}>
                  Source: {l.url ? <a href={l.url} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)" }}>{l.source || l.url}</a> : <span style={{ color: "var(--text-muted-2)" }}>{l.source}</span>}
                </div>
              )}
            </div>
          ))}
        </div>
      ))}
    </>
  );
}

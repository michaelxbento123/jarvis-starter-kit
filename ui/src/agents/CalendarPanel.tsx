import { useCallback, useEffect, useRef, useState } from "react";
import { MinimizeButton, MaximizeButton } from "./CardDock";
import { createPortal } from "react-dom";
import type { CSSProperties } from "react";
import { BRIDGE_HTTP } from "./useAgents";

interface Ev {
  kind: "routine" | "task"; id?: string; start: string; agent: string; agent_name: string; title: string;
  all_day?: boolean; empty?: boolean; past?: boolean; repeat?: string; status?: string; result?: string | null;
  rid?: string | null; skipped?: boolean;
}
interface Cal { start: string; days: number; events: Ev[]; agents: Record<string, string>; now: string }

const SHORT: Record<string, string> = {
  executive_assistant: "Coordinator", ads_strategist: "Ads", social_media_manager: "Social", real_estate_analyst: "Real estate",
  market_analyst: "Long-term", swing_trader: "Stockbroker", research_analyst: "Research", documentor: "Documenter", career_agent: "Career", fantasy_football: "Fantasy", jarvis: "Jarvis", me: "Me",
};
const DOT: Record<string, string> = {
  executive_assistant: "#3ad6ff", ads_strategist: "#ffb020", social_media_manager: "#ff6fb5", real_estate_analyst: "#5be3a0",
  market_analyst: "#a78bfa", swing_trader: "#22d3ee", research_analyst: "#7dd3fc", documentor: "#cbd5e1", career_agent: "#34d399", fantasy_football: "#f97316", jarvis: "#e2e8f0", me: "#facc15",
};
const AGENT_ORDER = ["me", "executive_assistant", "ads_strategist", "social_media_manager", "real_estate_analyst", "swing_trader",
  "documentor", "career_agent", "fantasy_football", "jarvis"];
const pad = (n: number) => String(n).padStart(2, "0");
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parse = (s: string) => new Date(s.replace(" ", "T"));
const fmtTime = (s: string) => { const d = parse(s); const h = d.getHours(); return `${h % 12 || 12}:${pad(d.getMinutes())}${h < 12 ? "a" : "p"}`; };
const dayLabel = (s: string) => parse(s + " 00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });

export function CalendarPanel({ focusId, onFocused, onMinimize, anim }: { focusId?: string | null; onFocused?: () => void; onMinimize?: () => void; anim?: string }) {
  const [start, setStart] = useState(() => ymd(new Date()));
  // Oct 23: full screen, like a browser window (Esc or the same button shrinks it back)
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!full) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") setFull(false); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [full]);
  const [cal, setCal] = useState<Cal | null>(null);
  const [err, setErr] = useState("");
  const [who, setWho] = useState("all");
  const [mineOnly, setMineOnly] = useState(false);
  const [showEmpty, setShowEmpty] = useState(true);
  const [sel, setSel] = useState<Ev | null>(null);
  const [msg, setMsg] = useState("");
  const now = new Date();
  const nextHour = new Date(now.getTime() + 60 * 60 * 1000);
  const [title, setTitle] = useState("");
  const [agent, setAgent] = useState("me");
  const [date, setDate] = useState(ymd(now));
  const [time, setTime] = useState(`${pad(nextHour.getHours())}:00`);
  const [repeat, setRepeat] = useState("none");
  const boxRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(() => {
    fetch(`${BRIDGE_HTTP}/api/calendar?start=${start}&days=7`).then((r) => r.json())
      .then((x) => { if (x && Array.isArray(x.events)) { setCal(x); setErr(""); } else setErr("Jarvis needs a restart to load the calendar."); })
      .catch(() => setErr("Jarvis needs a restart to load the calendar."));
  }, [start]);
  useEffect(() => { load(); const t = window.setInterval(load, 60000); return () => window.clearInterval(t); }, [load]);
  useEffect(() => {
    if (!focusId || !cal) return;
    boxRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    const ev = cal.events.find((e) => e.id === focusId);
    if (ev) setSel(ev);
    onFocused?.();
  }, [focusId, cal]); // eslint-disable-line react-hooks/exhaustive-deps

  async function post(url: string, body: unknown, method = "POST") {
    const r = await fetch(`${BRIDGE_HTTP}${url}`, { method, headers: { "Content-Type": "application/json" }, body: method === "DELETE" ? undefined : JSON.stringify(body) });
    return r.json();
  }
  async function add() {
    if (!title.trim()) { setMsg("Type what needs to be done first."); return; }
    const r = await post("/api/calendar/task", { title, agent, when: `${date} ${time}`, repeat });
    if (r.ok) { setMsg(`Added for ${cal?.agents[agent] || agent}: “${r.task.title}” — ${dayLabel(r.task.when.slice(0, 10))} at ${fmtTime(r.task.when)}${repeat !== "none" ? `, repeats ${repeat}` : ""}.`); setTitle(""); load(); }
    else setMsg(r.message || "Couldn't add it.");
  }
  const shift = (days: number) => { const d = parse(start + " 00:00"); d.setDate(d.getDate() + days); setStart(ymd(d)); };

  const days = Array.from({ length: 7 }, (_, i) => { const d = parse(start + " 00:00"); d.setDate(d.getDate() + i); return ymd(d); });
  const narrow = typeof window !== "undefined" && window.innerWidth < 760;
  const [phoneDay, setPhoneDay] = useState(0);
  const shownDays = narrow ? [days[Math.min(phoneDay, 6)]] : days;
  const visible = (cal?.events || []).filter((e) => (who === "all" || e.agent === who) && (!mineOnly || e.kind === "task") && (showEmpty || !e.empty));
  const today = ymd(now);

  const panel = (
    <div ref={boxRef} id="jv-calendar" className={`jv-calendar${anim ? " " + anim : ""}${full ? " jv-cal-full" : ""}`} style={{ marginTop: 26, border: "1px solid var(--panel-border)", borderRadius: 10, background: "rgba(4,14,18,0.55)", padding: "16px 18px 18px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 12 }}>
        <div className="jv-cal-title" style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: 2, color: "var(--cyan)", marginRight: 6 }}>TEAM CALENDAR</div>
        <span className="jv-cal-min">
          {onMinimize && <MinimizeButton onClick={() => { setFull(false); onMinimize(); }} label="Team calendar" />}
          <MaximizeButton full={full} onClick={() => setFull(!full)} label="Team calendar" />
        </span>
        <button style={pill} onClick={() => (narrow ? (phoneDay > 0 ? setPhoneDay(phoneDay - 1) : (shift(-7), setPhoneDay(6))) : shift(-7))}>◀</button>
        <button style={{ ...pill, ...(start === today && (!narrow || phoneDay === 0) ? pillOn : {}) }} onClick={() => { setStart(today); setPhoneDay(0); }}>{narrow ? "Today" : "This week"}</button>
        <button style={pill} onClick={() => (narrow ? (phoneDay < 6 ? setPhoneDay(phoneDay + 1) : (shift(7), setPhoneDay(0))) : shift(7))}>▶</button>
        <span style={{ fontSize: 12.5, color: "var(--text-bright-2)" }}>
          {narrow ? dayLabel(days[Math.min(phoneDay, 6)]) : `${dayLabel(days[0])} – ${dayLabel(days[6])}`}
        </span>
        <div style={{ flex: 1 }} />
        <select value={who} onChange={(e) => setWho(e.target.value)} style={inp}>
          <option value="all">All agents</option>
          {AGENT_ORDER.map((k) => <option key={k} value={k}>{cal?.agents[k] || SHORT[k]}</option>)}
        </select>
        <label style={chk}><input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} /> Only tasks I added</label>
        <label style={chk}><input type="checkbox" checked={showEmpty} onChange={(e) => setShowEmpty(e.target.checked)} /> Show open posting times</label>
      </div>

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginBottom: 6 }}>
        <input value={title} onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()}
          placeholder="Add to the calendar — e.g. “Check NVDA earnings news”" style={{ ...inp, flex: "1 1 260px", minWidth: 200 }} />
        <select value={agent} onChange={(e) => setAgent(e.target.value)} style={inp} title="Whose job is it?">
          {AGENT_ORDER.map((k) => <option key={k} value={k}>{cal?.agents[k] || SHORT[k]}</option>)}
        </select>
        <input type="date" value={date} onChange={(e) => setDate(e.target.value)} style={inp} />
        <input type="time" value={time} onChange={(e) => setTime(e.target.value)} style={inp} />
        <select value={repeat} onChange={(e) => setRepeat(e.target.value)} style={inp}>
          <option value="none">Once</option><option value="daily">Every day</option><option value="weekdays">Weekdays</option>
          <option value="weekly">Every week</option><option value="monthly">Every month</option>
        </select>
        <button onClick={add} style={{ ...pill, ...pillOn }}>＋ Add</button>
      </div>
      {msg && <div style={{ fontSize: 12.5, color: "var(--cyan)", margin: "2px 0 8px" }}>{msg}</div>}
      <div style={{ fontSize: 11.5, color: "var(--text-muted-2)", marginBottom: 10 }}>
        At that time the agent does it (following all your usual rules) and the result appears here — click any item. “Me” items show up in Needs you as reminders. You can also just ask Jarvis: “have the market analyst check NVDA every Friday at 3pm.”
      </div>

      {err && <div style={{ fontSize: 13.5, color: "#ffb020", padding: "10px 0" }}>{err} (Close the Terminal window running Jarvis and double-click Start Jarvis.command.)</div>}
      {cal && <WeekGrid days={shownDays} events={visible} today={today} onPick={setSel} />}
      {sel && <Detail ev={sel} agents={cal?.agents || {}} onClose={() => setSel(null)} onChanged={() => { setSel(null); load(); }} post={post} />}
    </div>
  );
  // full screen sits on top of everything (outside the dashboard's fading scroll area)
  return full ? createPortal(panel, document.body) : panel;
}

function Dot({ a }: { a: string }) {
  return <span style={{ display: "inline-block", width: 7, height: 7, borderRadius: 4, background: DOT[a] || "#94a3b8", flexShrink: 0 }} />;
}

function Detail({ ev, agents, onClose, onChanged, post }: { ev: Ev; agents: Record<string, string>; onClose: () => void; onChanged: () => void;
  post: (url: string, body: unknown, method?: string) => Promise<{ ok?: boolean; message?: string }> }) {
  const [agent, setAgent] = useState(ev.agent);
  const [when, setWhen] = useState(ev.start.replace(" ", "T"));
  const [note, setNote] = useState("");
  const isTask = ev.kind === "task" && ev.id;
  return (
    <div onClick={onClose} style={{ position: "fixed", inset: 0, background: "rgba(1,3,4,0.85)", zIndex: 160, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <div className="jv-modal-box" onClick={(e) => e.stopPropagation()} style={{ width: "min(640px, 94vw)", maxHeight: "84vh", overflow: "auto", background: "rgba(6,20,26,0.98)", border: "1px solid var(--panel-border)", borderRadius: 10, padding: "16px 20px 20px" }}>
        <div style={{ display: "flex", alignItems: "center", marginBottom: 10 }}>
          <div style={{ fontFamily: "var(--font-heading)", fontSize: 12, letterSpacing: 2, color: "var(--cyan)" }}>{isTask ? "CALENDAR TASK" : "BUILT-IN JOB"}</div>
          <div style={{ flex: 1 }} />
          <button className="jv-close" onClick={onClose} style={pill}>✕ Close</button>
        </div>
        <div style={{ fontSize: 15, color: "var(--text-bright)", lineHeight: 1.5, marginBottom: 6 }}>{ev.title}</div>
        <div style={{ fontSize: 12.5, color: "var(--text-muted-2)", marginBottom: 12 }}>
          <Dot a={ev.agent} /> {ev.agent_name} · {dayLabel(ev.start.slice(0, 10))} at {fmtTime(ev.start)}
          {ev.repeat && ev.repeat !== "none" ? ` · repeats ${ev.repeat}` : ""}{ev.status ? ` · ${ev.status === "reminding" ? "reminder showing" : ev.status}` : ""}
        </div>
        {ev.result && (
          <div style={{ marginBottom: 14 }}>
            <div style={{ fontSize: 11, letterSpacing: 1.5, color: "var(--cyan)", marginBottom: 4 }}>RESULT</div>
            <div style={{ fontSize: 13.5, color: "var(--text-bright-2)", lineHeight: 1.6, whiteSpace: "pre-wrap" }}>{ev.result}</div>
          </div>
        )}
        {!isTask && (
          <div>
            <div style={{ fontSize: 12.5, color: "var(--text-muted-2)", marginBottom: 10 }}>
              {ev.skipped ? "Skipped — this job won't run on this day. It runs again as normal on other days."
                : "Part of Jarvis's built-in schedule. You can skip it for this one day; it stays on every other day."}
            </div>
            {ev.rid && !ev.past && (
              <button style={ev.skipped ? pill : { ...pill, color: "#ffb020", borderColor: "rgba(255,176,32,0.6)" }}
                onClick={async () => {
                  const r = await post("/api/calendar/skip", { rid: ev.rid, day: ev.start.slice(0, 10), skip: !ev.skipped });
                  if (r.ok) onChanged(); else setNote(r.message || "Couldn't change it.");
                }}>
                {ev.skipped ? "↺ Undo skip (run it this day)" : `Skip this day (${dayLabel(ev.start.slice(0, 10))})`}
              </button>
            )}
            {ev.rid && ev.past && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>This time has already passed.</div>}
          </div>
        )}
        {isTask && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <select value={agent} onChange={(e) => setAgent(e.target.value)} style={inp}>
              {Object.entries(agents).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} style={inp} />
            <button style={pill} onClick={async () => { const r = await post(`/api/calendar/task/${ev.id}`, { agent, when: when.replace("T", " ") }); r.ok ? onChanged() : setNote(r.message || ""); }}>Save changes</button>
            {ev.status !== "done" && <button style={pill} onClick={async () => { await post(`/api/calendar/task/${ev.id}`, { status: "done" }); onChanged(); }}>✓ Mark done</button>}
            <button style={{ ...pill, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.5)" }} onClick={async () => { await post(`/api/calendar/task/${ev.id}`, {}, "DELETE"); onChanged(); }}>Remove{ev.repeat && ev.repeat !== "none" ? " (all repeats)" : ""}</button>
          </div>
        )}
        {note && <div style={{ fontSize: 12.5, color: "#ffb020", marginTop: 8 }}>{note}</div>}
      </div>
    </div>
  );
}

const pill: CSSProperties = { background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright-2)", borderRadius: 16, padding: "6px 12px", fontFamily: "var(--font-body)", fontSize: 12, cursor: "pointer" };
const pillOn: CSSProperties = { background: "rgba(58,214,255,0.18)", borderColor: "var(--cyan)", color: "var(--cyan)" };
const inp: CSSProperties = { background: "rgba(58,214,255,0.06)", border: "1px solid rgba(58,214,255,0.35)", color: "var(--text-bright)", borderRadius: 14, padding: "7px 10px", fontFamily: "var(--font-body)", fontSize: 12.5, colorScheme: "dark" };
const chk: CSSProperties = { fontSize: 12, color: "var(--text-bright-2)", display: "flex", alignItems: "center", gap: 5, cursor: "pointer" };

// ---------------- week grid (like a real calendar: hours down the side, days across) ----------------
const HOUR_PX = 46;
const SLOT_MIN = 30;   // each job is drawn as a 30-minute block

function WeekGrid({ days, events, today, onPick }: { days: string[]; events: Ev[]; today: string; onPick: (e: Ev) => void }) {
  const scroller = useRef<HTMLDivElement | null>(null);
  const [nowTick, setNowTick] = useState(Date.now());
  useEffect(() => { const t = window.setInterval(() => setNowTick(Date.now()), 60000); return () => window.clearInterval(t); }, []);
  const timedAll = events.filter((e) => !e.all_day && days.includes(e.start.slice(0, 10)));
  const firstH = Math.max(0, Math.min(6, ...timedAll.map((e) => parse(e.start).getHours())));
  const lastH = Math.min(24, Math.max(22, ...timedAll.map((e) => parse(e.start).getHours() + 1)));
  const hours = Array.from({ length: lastH - firstH }, (_, i) => firstH + i);
  const top = (min: number) => ((min - firstH * 60) / 60) * HOUR_PX;
  const label = (h: number) => (h === 0 ? "12 AM" : h < 12 ? `${h} AM` : h === 12 ? "12 PM" : `${h - 12} PM`);
  const now = new Date(nowTick);
  const nowMin = now.getHours() * 60 + now.getMinutes();
  return (
    <div style={{ border: "1px solid rgba(58,214,255,0.18)", borderRadius: 8, overflow: "hidden" }}>
      {/* day headers + all-day row */}
      <div style={{ display: "grid", gridTemplateColumns: `58px repeat(${days.length}, 1fr)`, borderBottom: "1px solid rgba(58,214,255,0.25)", background: "rgba(6,20,26,0.9)" }}>
        <div />
        {days.map((d) => {
          const dt = parse(d + " 00:00");
          const isToday = d === today;
          const allDay = isToday ? events.filter((e) => e.all_day && e.start.slice(0, 10) === d) : [];   // shown once, not on every day
          return (
            <div key={d} style={{ padding: "8px 6px 6px", borderLeft: "1px solid rgba(58,214,255,0.12)", minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "baseline", gap: 6 }}>
                <span style={{ fontSize: 11, letterSpacing: 1, color: isToday ? "var(--cyan)" : "var(--text-muted-2)" }}>{dt.toLocaleDateString(undefined, { weekday: "short" }).toUpperCase()}</span>
                <span style={{ fontSize: 20, fontWeight: 700, color: isToday ? "#06141a" : "var(--text-bright)", background: isToday ? "var(--cyan)" : "transparent", borderRadius: 14, padding: isToday ? "0 7px" : 0, lineHeight: "28px" }}>{dt.getDate()}</span>
              </div>
              {allDay.map((e, i) => (
                <div key={i} onClick={() => onPick(e)} title={`${e.agent_name}: ${e.title}`} style={{ fontSize: 10, color: "var(--text-muted-2)", marginTop: 3, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", cursor: "pointer", textDecoration: e.skipped ? "line-through" : "none" }}>
                  <Dot a={e.agent} /> {e.title.replace(/^All day:\s*/, "")}
                </div>
              ))}
            </div>
          );
        })}
      </div>
      {/* time grid */}
      <div ref={scroller} style={{ position: "relative" }}>
        <div style={{ display: "grid", gridTemplateColumns: `58px repeat(${days.length}, 1fr)`, position: "relative" }}>
          <div>
            {hours.map((h) => (
              <div key={h} style={{ height: HOUR_PX, fontSize: 10.5, color: "var(--text-muted-2)", textAlign: "right", paddingRight: 8, paddingTop: 2 }}>{label(h)}</div>
            ))}
          </div>
          {days.map((d) => {
            const dayEvs = events.filter((e) => !e.all_day && e.start.slice(0, 10) === d)
              .map((e) => { const t = parse(e.start); return { e, m: t.getHours() * 60 + t.getMinutes() }; })
              .sort((x, y) => x.m - y.m);
            // side-by-side lanes for jobs at overlapping times
            const placed: { e: Ev; m: number; lane: number; lanes: number }[] = [];
            let cluster: { e: Ev; m: number; lane: number; lanes: number }[] = [];
            let clusterEnd = -1;
            const flush = () => { const n = Math.max(1, ...cluster.map((c) => c.lane + 1)); cluster.forEach((c) => (c.lanes = n)); placed.push(...cluster); cluster = []; };
            for (const x of dayEvs) {
              if (x.m >= clusterEnd && cluster.length) flush();
              const used = new Set(cluster.filter((c) => c.m + SLOT_MIN > x.m).map((c) => c.lane));
              let lane = 0; while (used.has(lane)) lane++;
              cluster.push({ ...x, lane, lanes: 1 });
              clusterEnd = Math.max(clusterEnd, x.m + SLOT_MIN);
            }
            if (cluster.length) flush();
            const isToday = d === today;
            return (
              <div key={d} style={{ position: "relative", borderLeft: "1px solid rgba(58,214,255,0.12)", background: isToday ? "rgba(58,214,255,0.035)" : "transparent", minWidth: 0 }}>
                {hours.map((h) => <div key={h} style={{ height: HOUR_PX, borderTop: "1px solid rgba(58,214,255,0.08)" }} />)}
                {placed.map(({ e, m, lane, lanes }, i) => {
                  const color = DOT[e.agent] || "#94a3b8";
                  return (
                    <button key={i} onClick={() => onPick(e)} title={`${fmtTime(e.start)} · ${e.agent_name}\n${e.title}`}
                      style={{ position: "absolute", top: top(m) + 1, height: (SLOT_MIN / 60) * HOUR_PX - 2,
                               left: `calc(${(lane / lanes) * 100}% + 2px)`, width: `calc(${100 / lanes}% - 4px)`,
                               background: e.empty ? "transparent" : `${color}${e.kind === "task" ? "40" : "26"}`,
                               border: e.empty ? `1px dashed ${color}66` : "none", borderLeft: `3px solid ${color}`, borderRadius: 4,
                               padding: "1px 4px", textAlign: "left", cursor: "pointer", overflow: "hidden", opacity: e.skipped ? 0.4 : e.past && e.status !== "failed" ? 0.55 : 1,
                               textDecoration: e.skipped ? "line-through" : "none",
                               color: "var(--text-bright)", fontFamily: "var(--font-body)", fontSize: 10.5, lineHeight: 1.25, zIndex: 1 }}>
                      <div style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", fontWeight: e.kind === "task" ? 700 : 400 }}>
                        <span style={{ color: "var(--text-muted-2)" }}>{fmtTime(e.start)} </span>
                        {e.skipped ? "Skipped: " : ""}{e.status === "done" ? "✓ " : e.status === "failed" ? "✗ " : ""}{e.repeat && e.repeat !== "none" ? "↻ " : ""}{e.title}
                      </div>
                    </button>
                  );
                })}
                {isToday && nowMin >= firstH * 60 && nowMin < lastH * 60 && <div style={{ position: "absolute", left: 0, right: 0, top: top(nowMin), height: 2, background: "#ff5c5c", zIndex: 2 }}>
                  <div style={{ position: "absolute", left: -4, top: -3, width: 8, height: 8, borderRadius: 4, background: "#ff5c5c" }} />
                </div>}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

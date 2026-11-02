import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import type { CSSProperties, ReactNode, MouseEvent as RMouseEvent } from "react";
import type { JobFitCheck, Agent } from "./useAgents";
import { BRIDGE_HTTP } from "./useAgents";
import { GameRow, MiniTable, StatusPill } from "./AgentCard";
import { MoneyChart } from "./MarketWindow";
import { EmailActions } from "./DocWindows";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div style={{ marginBottom: 20 }}>
      <div style={{ fontFamily: "var(--font-heading)", fontSize: 11, letterSpacing: 2, color: "var(--cyan)", marginBottom: 8 }}>{title}</div>
      {children}
    </div>
  );
}

const ACTION_NAMES: Record<string, string> = {
  ads_fix_policy_text: "Fixed an ad's wording",
  watchlist: "Updated the watchlist",
  real_estate_owner_lookup: "Looked up a property owner",
  email_tidy: "Tidied the inbox",
  paper_open: "Opened a paper trade",
  paper_close: "Closed a paper trade",
  social_make_video: "Made a video draft",
  research_save: "Filed a research report",
  open_item_add: "Added an open item",
  open_item_done: "Closed an open item",
  journal_note: "Wrote a journal note",
  journal_weekly_save: "Saved the weekly summary",
};

export function AgentDetail({ agent, onAsk, onWatch, onReport, onReply, onLeadChanges, onEmail }: { agent: Agent; onAsk: (prompt: string) => void; onWatch?: (draftId: string) => void; onReport?: (reportId: string) => void; onReply?: (key: string) => void; onLeadChanges?: () => void; onEmail?: (id: string) => void }) {
  const [openRun, setOpenRun] = useState<number | null>(0);
  const [goneJobs, setGoneJobs] = useState<Record<string, string>>({});
  const [jobNote, setJobNote] = useState("");   // Oct 24: jobs marked applied / not interested here
  const jobDone = (id: string, msg: string) => {
    setGoneJobs((g) => ({ ...g, [id]: "__hide__" }));          // gone from view right away (Oct 24)
    setJobNote(`✓ ${msg} Removed from your list.`);
    setTimeout(() => setJobNote(""), 3600);
  };
  const [goneMail, setGoneMail] = useState<string[]>([]);            // Oct 24: emails archived / hidden / replied to here
  const [mailMsg, setMailMsg] = useState<Record<string, string>>({});
  const [fitMsg, setFitMsg] = useState("");                 // Oct 24: "I applied" / "Not interested" on reviewed jobs
  const [fitGone, setFitGone] = useState<string[]>([]);
  const [deep, setDeep] = useState<string | null>(null);
  const [adsMsg, setAdsMsg] = useState("");
  async function loadDeep() {
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/ads/deep-dive`)).json();
      setDeep(d.ready ? d.text : "No deep dive yet — the first one runs Friday at 10am, or ask Jarvis for one now.");
    } catch {
      setDeep("Couldn't reach Jarvis.");
    }
  }
  async function refreshProfit() {
    setAdsMsg("Pulling the last 30 days from Google Ads…");
    try {
      await fetch(`${BRIDGE_HTTP}/api/ads/refresh-profit`, { method: "POST" });
      setAdsMsg("Updated — the numbers above refresh within a few seconds.");
    } catch {
      setAdsMsg("Couldn't reach Jarvis.");
    }
  }
  const [scanMsg, setScanMsg] = useState("");
  async function runScan() {
    setScanMsg("Starting…");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/leads/scan`, { method: "POST" })).json();
      setScanMsg(d.message || "Started.");
    } catch {
      setScanMsg("Couldn't reach Jarvis.");
    }
  }
  const body = { fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.55 };

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 6 }}>
        <StatusPill status={agent.status} />
        <span style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{agent.role}</span>
      </div>
      <div style={{ display: "flex", gap: 10, margin: "14px 0 22px" }}>
        <button onClick={() => onAsk(`Ask the ${agent.title} for a quick status update: what it's working on and anything that needs me.`)} style={btn}>
          Ask for an update
        </button>
        {agent.key === "real_estate_analyst" && (
          <button onClick={runScan} style={btn}>
            Run property scan now
          </button>
        )}
      </div>
      {scanMsg && agent.key === "real_estate_analyst" && <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: -14, marginBottom: 18 }}>{scanMsg}</div>}
      <div style={{ display: "none" }}>
      </div>

      {agent.status === "working" && agent.now && (
        <Section title="WORKING ON NOW">
          <div style={body}>{agent.now}</div>
        </Section>
      )}

      {agent.table && (
        <Section title="NUMBERS">
          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            <MiniTable table={agent.table} />
            {agent.table.today && <MiniTable table={{ ...agent.table, updated: "" }} rows={agent.table.today} title="TODAY SO FAR" />}
            {Object.entries(agent.table.history).map(([name, rows]) => (
              <MiniTable key={name} table={{ ...agent.table!, columns: ["Day", "Cost", "Sales", "CPC"], updated: "" }} rows={rows} title={name.toUpperCase()} />
            ))}
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{agent.table.note}</div>
          </div>
        </Section>
      )}

      {agent.stats.length > 0 && (
        <Section title="AT A GLANCE">
          <div style={{ display: "flex", gap: 26, flexWrap: "wrap" }}>
            {agent.stats.map((s) => (
              <div key={s.label}>
                <div style={{ fontSize: 22, color: "var(--text-bright)", fontWeight: 700 }}>{s.value}</div>
                <div style={{ fontSize: 11, color: "var(--text-muted-2)" }}>{s.label}</div>
              </div>
            ))}
          </div>
        </Section>
      )}

      {agent.games && agent.games.length > 0 && (
        <Section title="GAMES ON YOUR DAYS — YES ADDS IT TO YOUR CALENDAR, NO REMOVES IT">
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {agent.games.map((g) => <GameRow key={g.key} g={g} big />)}
          </div>
        </Section>
      )}

      {agent.key === "social_media_manager" && <SocialMonthly />}
      {agent.key === "swing_trader" && <StockbrokerAccount />}

      {agent.key === "career_agent" && (
        <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11, color: "var(--text-muted-2)", marginBottom: 12 }}>
          <span style={{ width: 8, height: 8, borderRadius: 4, background: agent.career?.linkedin ? "#5be3a0" : "#ff6b6b",
            boxShadow: `0 0 6px ${agent.career?.linkedin ? "#5be3a0" : "#ff6b6b"}` }} />
          {agent.career?.linkedin ? "LinkedIn connected" : "LinkedIn not connected — tap “Sign in to LinkedIn” on the card"}
        </div>
      )}
      {agent.key === "career_agent" && <CareerTools />}

      {agent.career && (
        <>
          <NewJobs jobs={agent.career.new || []} />
          <Section title="JOBS REVIEWED — FIT FROM THE DESCRIPTION">
            {fitMsg && <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginBottom: 6 }}>{fitMsg}</div>}
            {agent.career.fits.filter((j) => !fitGone.includes(j.id || "")).length === 0 ? <div style={{ ...body, color: "var(--text-muted-2)" }}>None reviewed yet.</div> :
              agent.career.fits.filter((j) => !fitGone.includes(j.id || "")).map((j, i) => (
                <div key={j.id || i} style={{ padding: "5px 0", borderBottom: "1px solid rgba(58,214,255,0.08)" }}>
                  <div style={body}>
                    <span style={{ fontSize: 10, textTransform: "uppercase", marginRight: 8, color: j.fit === "strong" ? "#5be3a0" : j.fit === "good" ? "var(--cyan)" : "#ffb020" }}>{j.fit} fit</span>
                    {j.status === "ready" && <span style={{ fontSize: 10, letterSpacing: 1, marginRight: 8, color: "#5be3a0", border: "1px solid #5be3a0", borderRadius: 9, padding: "0 6px" }}>READY TO SUBMIT</span>}
                    {j.link ? <a href={j.link} target="_blank" rel="noreferrer" style={{ color: "inherit" }}>{j.title}</a> : j.title} — {j.company}{j.location ? ` · ${j.location}` : ""}<WorkPill t={j.work_type} />
                  </div>
                  {j.id ? <JobFit jobId={j.id} fit={j.fit} why={j.why} fc={j.fitcheck} />
                    : j.why && <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 2 }}>{j.why}</div>}
                  {j.id && <ReviewedJobButtons id={j.id} link={j.link} preparing={j.preparing} files={j.files} company={j.company}
                    status={j.status} hasResume={j.has_resume} savedTo={j.saved_to} pages={j.resume_pages} />}
                  {j.id && <div style={{ marginTop: 4 }}><JobActions id={j.id} onDone={(m) => { setFitMsg(m); setFitGone((g) => [...g, j.id as string]); }} /></div>}
                </div>
              ))}
          </Section>
          <Section title={`JOBS YOU APPLIED TO (${agent.career.applied.length})`}>
            {agent.career.applied.length === 0 ? <div style={{ ...body, color: "var(--text-muted-2)" }}>None logged yet.</div> :
              agent.career.applied.map((a, i) => (
                <div key={i} style={{ ...body, padding: "4px 0", display: "flex", gap: 10 }}>
                  <span style={{ minWidth: 84, color: "var(--text-muted-2)", fontSize: 12 }}>{a.applied}</span>
                  <span style={{ flex: 1 }}>{a.link ? <a href={a.link} target="_blank" rel="noreferrer" style={{ color: "inherit" }}>{a.title}</a> : a.title} — {a.company}</span>
                  <span style={{ fontSize: 11, textTransform: "uppercase", color: a.status === "interview" || a.status === "offer" ? "#5be3a0" : a.status === "rejected" ? "#ff8a8a" : "var(--text-muted-2)" }}>{a.status}</span>
                </div>
              ))}
          </Section>
        </>
      )}

      <Section title="WORKLOAD">
        {jobNote && <div className="jv-gone-note" style={{ padding: "4px 0 6px", fontSize: 12.5, color: "#5be3a0" }}>{jobNote}</div>}
        {agent.tasks.length === 0 ? (
          <div style={{ ...body, color: "var(--text-muted-2)" }}>Nothing waiting right now.</div>
        ) : (
          agent.tasks.filter((t) => !(t.job_id && goneJobs[t.job_id] === "__hide__")).map((t, i) => t.job_id && goneJobs[t.job_id] ? (
            <div key={`job-${t.job_id}`} className="jv-gone-note" style={{ padding: "6px 0 6px 84px", fontSize: 12, color: "#5be3a0" }}>
              ✓ {goneJobs[t.job_id]} Removed from your list.
            </div>
          ) : (
            <div key={t.job_id || t.email_id || t.leads_id || t.cal_id || `${i}-${t.text}`} style={{ padding: "4px 0" }}>
              <div style={{ ...body, display: "flex", gap: 10 }}>
                <span style={{ fontSize: 10, color: t.kind === "needs you" ? "#ffb020" : "var(--text-muted-2)", minWidth: 74, paddingTop: 3, textTransform: "uppercase" }}>
                  {t.kind}
                </span>
                <span>{t.text}<WorkPill t={t.work_type} /></span>
              </div>
              {t.detail && <div className="jv-indent" style={{ marginLeft: 84, fontSize: 11, color: "var(--text-muted-2)" }}>{t.detail}</div>}
              {t.leads_id && !onLeadChanges && <LeadsDecision id={t.leads_id} />}
              {t.leads_all && onLeadChanges && (
                <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6 }}>
                  <button style={{ ...btn, color: "#ffb020", borderColor: "rgba(255,176,32,0.6)" }} onClick={onLeadChanges}>
                    ▶ See the changes side by side (before → after)
                  </button>
                </div>
              )}
              {t.job_id && (t.fit || t.fitcheck) && (
                <div className="jv-indent" style={{ marginLeft: 84 }}><JobFit jobId={t.job_id} fit={t.fit} why={t.fit_why} fc={t.fitcheck} /></div>
              )}
              {t.job_id && (
                <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6 }}>
                  {t.link && <a href={t.link} target="_blank" rel="noreferrer" style={{ ...btn, display: "inline-block", textDecoration: "none", marginBottom: 2, marginRight: 8 }}>▶ Open the job on LinkedIn</a>}
                  <DownloadBoth jobId={t.job_id} files={(t.files || []).filter((f) => f.rel) as { name: string; rel: string }[]}
                    name={t.company || (t.text.match(/ at (.+)$/)?.[1] || "Job").replace(/…$/, "")} />
                </div>
              )}
              {t.job_id && <LeadsDecision id={t.job_id} url="/api/jobs/decide" yes="✓ I applied" no="✕ Not interested" onDone={(m) => jobDone(t.job_id as string, m)} />}
              {t.job_id && <div className="jv-indent" style={{ marginLeft: 84 }}><DocNotes jobId={t.job_id} /></div>}
              {t.cal_id && (t.cal_kind === "delete"
                ? <LeadsDecision id={t.cal_id} url="/api/calendar/decide" yes="✓ Yes, delete it" no="✕ Keep it" />
                : <LeadsDecision id={t.cal_id} url="/api/calendar/decide" yes="✓ Add to calendar" no="✕ Skip" />)}
              {t.email_id && (
                <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6, display: "flex", flexDirection: "column", gap: 6 }}>
                  {onEmail && <div><button style={btn} onClick={() => onEmail(t.email_id!)}>▶ Read the full email</button></div>}
                  {goneMail.includes(t.email_id) ? <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{mailMsg[t.email_id] || "Done."}</div>
                    : <EmailActions id={t.email_id} onDone={(m, removed) => { setMailMsg((x) => ({ ...x, [t.email_id!]: m })); if (removed) setGoneMail((g) => [...g, t.email_id!]); }} />}
                </div>
              )}
              {t.reply_key && onReply && (
                <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6 }}>
                  <button style={btn} onClick={() => onReply(t.reply_key!)}>
                    ▶ Read &amp; decide
                  </button>
                </div>
              )}
              {t.doc === "deep_dive" && (
                <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6 }}>
                  <button style={btn} onClick={loadDeep}>
                    ▶ Read
                  </button>
                </div>
              )}
              {t.report_id && onReport && (
                <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6 }}>
                  <button style={btn} onClick={() => onReport(t.report_id!)}>
                    ▶ Read &amp; review
                  </button>
                </div>
              )}
              {t.draft_id && onWatch && (
                <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6 }}>
                  <button style={btn} onClick={() => onWatch(t.draft_id!)}>
                    {t.kind === "scheduled" ? "▶ Preview" : "▶ Watch & review"}
                  </button>
                </div>
              )}
            </div>
          ))
        )}
      </Section>

      {agent.key === "ads_strategist" && (
        <Section title="TOOLS">
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button style={btn} onClick={refreshProfit}>
              ↻ Refresh numbers now
            </button>
            <button style={btn} onClick={loadDeep}>
              Read latest deep dive
            </button>
            {onReport && (
              <button style={btn} onClick={() => onReport("")}>
                Open owner reports
              </button>
            )}
            <button style={btn} onClick={() => onAsk("Ask the ads strategist for a wasted-spend audit on both accounts, with the negative keyword list and steps.")}>
              Run a wasted-spend audit
            </button>
            <button style={btn} onClick={() => onAsk("Ask the ads strategist to check conversion tracking health on both accounts and tell me if the numbers can be trusted.")}>
              Check tracking
            </button>
          </div>
          {adsMsg && <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 8 }}>{adsMsg}</div>}
          {deep && (
            <div style={{ marginTop: 12, maxHeight: 420, overflowY: "auto", border: "1px solid rgba(58,214,255,0.2)", borderRadius: 8, padding: "12px 14px", fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.6, whiteSpace: "pre-wrap" }}>
              {deep}
            </div>
          )}
        </Section>
      )}

      <Section title="SCHEDULE">
        {agent.schedule.map((s) => (
          <div key={s} style={{ ...body, padding: "2px 0" }}>• {s}</div>
        ))}
      </Section>

      <Section title="RECENT JOBS">
        {agent.history.length === 0 && <div style={{ ...body, color: "var(--text-muted-2)" }}>No jobs yet.</div>}
        {agent.history.map((r, i) => (
          <div key={i} style={{ borderTop: "1px solid rgba(58,214,255,0.15)", padding: "10px 0" }}>
            <div onClick={() => setOpenRun(openRun === i ? null : i)} style={{ cursor: "pointer", display: "flex", gap: 12 }}>
              <span style={{ fontSize: 11, color: "var(--text-muted-2)", minWidth: 86 }}>{r.when}</span>
              <span style={{ ...body, flex: 1 }}>{r.task}</span>
              <span style={{ color: "var(--text-muted-2)" }}>{openRun === i ? "▾" : "▸"}</span>
            </div>
            {openRun === i && (
              <div style={{ marginTop: 10, marginLeft: 98 }}>
                {r.actions.length > 0 && (
                  <div style={{ fontSize: 12, color: "#5be3a0", marginBottom: 8 }}>
                    Did: {r.actions.map((a) => ACTION_NAMES[a] ?? a.replace(/_/g, " ")).join(", ")}
                  </div>
                )}
                <div style={{ ...body, whiteSpace: "pre-wrap", color: "var(--text-body)" }}>{r.result || "(no answer recorded)"}</div>
                <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 6 }}>
                  {r.at}
                  {r.seconds ? ` · took ${Math.round(r.seconds)}s` : ""}
                </div>
              </div>
            )}
          </div>
        ))}
      </Section>
    </div>
  );
}

const btn: CSSProperties = {
  background: "rgba(58,214,255,0.08)",
  border: "1px solid rgba(58,214,255,0.5)",
  color: "var(--cyan)",
  borderRadius: 16,
  padding: "6px 14px",
  fontFamily: "var(--font-body)",
  fontSize: 12,
  cursor: "pointer",
};


// Approve / reject a change or removal the Real Estate Analyst proposed for the Lead Tracker.
function LeadsDecision({ id, url = "/api/leads/decide", yes = "✓ Approve", no = "✕ Reject", onDone }: { id: string; url?: string; yes?: string; no?: string; onDone?: (msg: string) => void }) {
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const decide = async (approve: boolean) => {
    setBusy(true);
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}${url}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, approve }) })).json();
      if (onDone && d.ok !== false) { onDone(d.message || "Done."); setBusy(false); return; }
      setMsg(d.message || "");
    } catch {
      setMsg("Couldn't reach Jarvis.");
    }
    setBusy(false);
  };
  if (msg) return <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6, fontSize: 12, color: "var(--text-muted-2)" }}>{msg}</div>;
  return (
    <div className="jv-indent" style={{ marginLeft: 84, marginTop: 6, display: "flex", gap: 8 }}>
      <button disabled={busy} style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} onClick={() => decide(true)}>
        {yes}
      </button>
      <button disabled={busy} style={{ ...btn, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.5)" }} onClick={() => decide(false)}>
        {no}
      </button>
    </div>
  );
}


// Oct 22: Career Agent — upload a new resume; paste a job description to get CompanyName_Resume.pdf / CompanyName_CoverLetter.pdf
interface CustomRow { id: string; company: string; title?: string; want: string; status: string; started?: string; resume_rel?: string | null; cover_rel?: string | null; note?: string; link?: string; applied?: boolean }
// Oct 24: one button for a job's resume + cover letter. On the Mac both are saved straight into Downloads; on the phone
// one .zip with both (a page can only start one download per tap). Small links underneath still get either file alone.
// Oct 24: a reviewed job keeps its useful buttons — open it on LinkedIn, and have the Career Agent make that job's
// resume + cover letter. The job stays right here: when they're made, the download button appears in its place.
function ReviewedJobButtons({ id, link, preparing, files, company, status, hasResume, pages }: { id: string; link?: string; preparing?: boolean;
  files?: { name: string; rel: string }[]; company?: string; status?: string; hasResume?: boolean; savedTo?: string[]; pages?: number }) {
  const [started, setStarted] = useState("");
  const b: CSSProperties = { ...btn, display: "inline-block", textDecoration: "none", marginBottom: 2, marginRight: 8 };
  const pdfs = (files || []).length >= 2;
  const make = async () => {
    setStarted("Starting…");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/prepare`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id }) })).json();
      setStarted(d.message || (d.ok ? "Working on it." : "Couldn't start it."));
    } catch { setStarted("Couldn't reach Jarvis."); }
  };
  const working = status !== "ready" && (preparing || (started && started !== "Couldn't reach Jarvis."));
  const note: CSSProperties = { fontSize: 12, marginTop: 2, lineHeight: 1.45 };
  return (
    <div style={{ marginTop: 6 }}>
      {link && <a href={link} target="_blank" rel="noreferrer" style={b}>▶ Open the job on LinkedIn</a>}
      {status === "ready" && pdfs && <DownloadBoth files={files as { name: string; rel: string }[]} name={company || "Job"} jobId={id} />}
      {status === "ready" && pdfs && (pages || 0) > 1 && <div style={{ ...note, color: "#ffb020" }}>Heads up: this resume came out {pages} pages. Preview it before downloading, or ask the Career Agent to shorten it to one page.</div>}
      {status === "ready" && !pdfs && <div style={{ ...note, color: "#ffb020" }}>Resume + cover letter written — finishing the PDFs now (about a minute). The Preview and Download buttons appear here.</div>}
      {status !== "ready" && !working && (
        <>
          {hasResume && <div style={{ ...note, color: "#ffb020" }}>The resume is made — the cover letter didn't finish. Tap “Write my cover letter” and Jarvis writes one from your real resume (about 30 seconds).</div>}
          <button onClick={make} style={{ ...b, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }}>{hasResume ? "Write my cover letter" : "Make my resume + cover letter"}</button>
        </>
      )}
      {working && <div style={{ ...note, color: "#ffb020" }}>{started && started !== "Starting…" ? started : "Making your resume + cover letter… (about a minute; jobs go one at a time)"}</div>}
    </div>
  );
}
// Oct 24: remote is __OWNER__'s preference — every job shows a small Remote / Hybrid / On-site tag (remote ones come first)
function WorkPill({ t }: { t?: string }) {
  if (!t) return null;
  const c = t === "remote" ? "#5be3a0" : t === "hybrid" ? "var(--cyan)" : "var(--text-muted-2)";
  const label = t === "remote" ? "Remote" : t === "hybrid" ? "Hybrid" : "On-site";
  return <span style={{ display: "inline-block", fontSize: 10.5, letterSpacing: 0.6, color: c, border: `1px solid ${c}`, borderRadius: 9,
    padding: "0 7px", marginLeft: 8, lineHeight: "17px", verticalAlign: "1px", whiteSpace: "nowrap", opacity: t === "on-site" ? 0.8 : 1 }}>{label}</span>;
}
function DownloadBoth({ files, name, jobId }: { files: { name: string; rel: string }[]; name: string; jobId?: string }) {
  const [msg, setMsg] = useState("");
  const [preview, setPreview] = useState<number | null>(null);
  const url = (rel: string, dl = true) => `${BRIDGE_HTTP}/api/docs/file?path=${encodeURIComponent(rel)}${dl ? "&download=1" : ""}`;
  const btnS: CSSProperties = { ...btn, display: "inline-block", textDecoration: "none", marginBottom: 2, marginRight: 8 };
  if (files.length === 0) return null;
  const zip = `${BRIDGE_HTTP}/api/docs/zip?paths=${encodeURIComponent(files.map((f) => f.rel).join("|"))}&name=${encodeURIComponent(name + " - Resume and Cover Letter")}`;
  const label = (f: { name: string }) => /cover/i.test(f.name) ? "cover letter" : /resume/i.test(f.name) ? "resume" : f.name;
  // Oct 24: on the Mac, Download MOVES both PDFs into Downloads → Resume/CoverLetters (one copy) and shows them in
  // Finder. On the phone, one .zip with both is downloaded to the phone.
  const download = async (e?: RMouseEvent) => {
    e?.preventDefault();
    setMsg("Saving…");
    try {
      const d = jobId
        ? await (await fetch(`${BRIDGE_HTTP}/api/jobs/deliver`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: jobId }) })).json()
        : await (await fetch(`${BRIDGE_HTTP}/api/docs/save-to-downloads`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ files: files.map((f) => f.rel) }) })).json();
      if (d.local) { setMsg(d.ok ? `✓ ${d.message}` : d.message || "Couldn't save them."); return; }
    } catch { /* fall through to the .zip */ }
    setMsg("");
    window.location.href = zip;
  };
  const viewer = preview !== null && createPortal(
    <div onClick={() => setPreview(null)} style={{ position: "fixed", inset: 0, zIndex: 9999, background: "rgba(0,8,12,0.82)", display: "flex",
      alignItems: "center", justifyContent: "center", padding: "max(12px, env(safe-area-inset-top)) 12px 12px" }}>
      <div onClick={(e) => e.stopPropagation()} style={{ width: "min(900px, 100%)", height: "min(92vh, 1200px)", display: "flex", flexDirection: "column",
        background: "#04141a", border: "1px solid rgba(58,214,255,0.35)", borderRadius: 12, overflow: "hidden" }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", padding: "10px 12px", borderBottom: "1px solid rgba(58,214,255,0.2)" }}>
          {files.map((f, i) => (
            <button key={f.rel} onClick={() => setPreview(i)} style={{ ...btn, padding: "6px 12px", fontSize: 12.5,
              color: i === preview ? "#04141a" : "var(--cyan)", background: i === preview ? "var(--cyan)" : undefined }}>{label(f)[0].toUpperCase() + label(f).slice(1)}</button>
          ))}
          <span style={{ flex: 1 }} />
          <button onClick={() => download()} style={{ ...btn, padding: "6px 12px", fontSize: 12.5, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }}>Download to Resume/CoverLetters</button>
          <button onClick={() => setPreview(null)} aria-label="Close" style={{ ...btn, padding: "6px 12px", fontSize: 12.5 }}>✕</button>
        </div>
        {msg && <div style={{ padding: "6px 12px", fontSize: 12, color: msg.startsWith("✓") ? "#5be3a0" : "var(--text-muted-2)" }}>{msg}</div>}
        <iframe title={files[preview].name} src={url(files[preview].rel, false)} style={{ flex: 1, width: "100%", border: 0, background: "#fff" }} />
      </div>
    </div>, document.body);
  return (
    <span style={{ display: "inline-flex", flexDirection: "column", alignItems: "flex-start", marginRight: 8 }}>
      <span>
        <button onClick={() => setPreview(0)} style={btnS}>Preview resume + cover letter</button>
        <a href={zip} onClick={download} style={{ ...btnS, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }}>Download to Resume/CoverLetters</a>
      </span>
      <span style={{ fontSize: 11.5, color: msg.startsWith("✓") ? "#5be3a0" : "var(--text-muted-2)", margin: "2px 0 0 4px" }}>
        {msg || <>{name}: {files.map((f, i) => <span key={f.rel}>{i > 0 && " · "}{f.name}</span>)}</>}
      </span>
      {viewer}
    </span>
  );
}
// Oct 24: result of checking a pasted job against __OWNER__'s resume (before any resume / cover letter is made)
interface FitItem { item: string; evidence?: string; note?: string; gap?: string; required?: boolean }
type FitCount = { met: number; partly?: number; total: number; required_met: number; required_partly?: number; required_total: number };
// Oct 24 (v4): left = what you fully have; right = your gaps — partly-met items (with what's lacking) and anything
// completely missing. The headline count always matches these lists.
function FitLists({ met, partly, missing, gap }: { met?: FitItem[]; partly?: FitItem[]; missing?: FitItem[]; gap: number }) {
  const row: CSSProperties = { display: "flex", gap: 8, fontSize: 12.5, lineHeight: 1.45, color: "var(--text-bright-2)", padding: "3px 0" };
  const muted: CSSProperties = { color: "var(--text-muted-2)" };
  const req = (m: FitItem) => m.required ? " (required)" : " (preferred)";
  const quote = (m: FitItem) => m.evidence ? <div style={{ ...muted, fontStyle: "italic", fontSize: 12 }}>Resume: “{m.evidence}”</div> : null;
  const head = (t: string, c: string) => <div style={{ fontSize: 10.5, letterSpacing: 1.5, color: c, margin: "4px 0 2px" }}>{t}</div>;
  const p = partly || [], x = missing || [], m = met || [];
  return (
    <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginTop: gap }}>
      <div style={{ flex: "1 1 240px", minWidth: 0 }}>
        {head(`✓ YOU HAVE (${m.length})`, "#5be3a0")}
        {m.length === 0 && <div style={{ ...row, ...muted }}>None of these fully.</div>}
        {m.map((it, i) => <div key={i} className="jv-fit-row" style={row}><span style={{ color: "#5be3a0" }}>✓</span>
          <div style={{ minWidth: 0 }}>{it.item}{req(it)}{it.note && <span style={muted}> — {it.note}</span>}{quote(it)}</div></div>)}
      </div>
      <div style={{ flex: "1 1 240px", minWidth: 0 }}>
        {head(`◐ PARTLY — YOUR GAPS (${p.length})`, "#ffb020")}
        {p.length === 0 && <div style={{ ...row, ...muted }}>None.</div>}
        {p.map((it, i) => <div key={i} className="jv-fit-row" style={row}><span style={{ color: "#ffb020" }}>◐</span>
          <div style={{ minWidth: 0 }}>{it.item}{req(it)}
            {it.gap && <div style={{ color: "#ffb020", fontSize: 12 }}>Lacking: {it.gap}</div>}
            {it.note && <div style={{ ...muted, fontSize: 12 }}>What you do have: {it.note}</div>}
            {quote(it)}</div></div>)}
        {head(`✗ MISSING (${x.length})`, "#ff8a8a")}
        {x.length === 0 && <div style={{ ...row, ...muted }}>Nothing completely missing.</div>}
        {x.map((it, i) => <div key={i} className="jv-fit-row" style={row}><span style={{ color: "#ff8a8a" }}>✗</span><span>{it.item}{req(it)}</span></div>)}
      </div>
    </div>
  );
}
function fitCountText(c: FitCount) {
  const missing = c.total - c.met - (c.partly || 0);
  return <>Of {c.total} key requirements: <b style={{ color: "#5be3a0" }}>{c.met} fully</b> · <b style={{ color: "#ffb020" }}>{c.partly || 0} partly</b> · <b style={{ color: "#ff8a8a" }}>{missing} missing</b>
    {c.required_total ? <> (required ones: {c.required_met} fully{c.required_partly ? `, ${c.required_partly} partly` : ""} of {c.required_total})</> : null}</>;
}
interface FitCheck { id: string; company: string; title?: string; link?: string; checked: string; verdict: "strong" | "good" | "maybe" | "weak";
  summary: string; chance: string; advice: string; experience?: string; met: FitItem[]; partly?: FitItem[]; missing: FitItem[];
  count: FitCount; v?: number }
const VERDICT: Record<string, { label: string; color: string; bg: string }> = {
  strong: { label: "STRONG MATCH", color: "#5be3a0", bg: "rgba(91,227,160,0.12)" },
  good: { label: "GOOD MATCH", color: "#3ad6ff", bg: "rgba(58,214,255,0.12)" },
  maybe: { label: "MAYBE", color: "#ffb020", bg: "rgba(255,176,32,0.12)" },
  weak: { label: "WEAK MATCH", color: "#ff8a8a", bg: "rgba(255,107,107,0.12)" },
};
// Oct 24: how well __OWNER__ fits a job the Career Agent found / prepared (the same detailed check as "Check a job")
function JobFit({ jobId, fit, why, fc }: { jobId: string; fit?: string; why?: string; fc?: JobFitCheck | null }) {
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState("");
  const v = VERDICT[(fc?.verdict || fit || "") as string];
  const run = async () => {
    setMsg("Checking against your resume… (about 20 seconds)");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/fit-check-job`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: jobId }) })).json();
      setMsg(d.ok ? "Done — updating…" : d.message || "Couldn't check it.");
    } catch { setMsg("Couldn't reach Jarvis."); }
  };
  return (
    <div style={{ margin: "6px 0 2px", padding: "8px 10px", borderRadius: 8, background: "rgba(4,14,18,0.45)", border: `1px solid ${v ? v.color + "44" : "rgba(58,214,255,0.15)"}` }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        {v && <span style={{ fontSize: 10.5, letterSpacing: 1.3, fontWeight: 700, color: v.color, background: v.bg, border: `1px solid ${v.color}88`, borderRadius: 10, padding: "2px 8px" }}>{v.label}</span>}
        {fc?.count ? (
          <span style={{ fontSize: 12.5, color: "var(--text-bright)" }}>{fitCountText(fc.count)}</span>
        ) : <span style={{ fontSize: 12, color: "var(--text-muted-2)" }}>Quick rating only — detailed check coming</span>}
      </div>
      {(fc?.summary || why) && <div style={{ fontSize: 12.5, color: "var(--text-bright-2)", lineHeight: 1.5, marginTop: 4 }}>{fc?.summary || why}</div>}
      {fc?.chance && <div style={{ fontSize: 12, color: "var(--text-muted-2)", lineHeight: 1.45, marginTop: 2 }}>{fc.chance}</div>}
      {fc ? (
        <>
          <button onClick={() => setOpen(!open)} style={{ background: "transparent", border: "none", color: "var(--cyan)", fontSize: 12, padding: "4px 0 0", cursor: "pointer" }}>
            {open ? "▾ Hide the details" : "▸ What you have and your gaps"}
          </button>
          {!(fc.v && fc.v >= 2) && <button onClick={run} style={{ background: "transparent", border: "none", color: "var(--cyan)", fontSize: 12, padding: "4px 0 0 12px", cursor: "pointer" }}>↻ Re-check with the full resume</button>}
          {open && <FitLists met={fc.met} partly={fc.partly} missing={fc.missing} gap={4} />}
        </>
      ) : (
        <button onClick={run} style={{ ...btn, fontSize: 12, padding: "4px 10px", marginTop: 6 }}>✓ Check my fit in detail now</button>
      )}
      {msg && <div style={{ fontSize: 11.5, color: "var(--text-muted-2)", marginTop: 4 }}>{msg}</div>}
    </div>
  );
}

function FitCard({ c, onDecide }: { c: FitCheck; onDecide: (id: string, action: "continue" | "delete", want: string) => void }) {
  const [want, setWant] = useState("both");
  const [open, setOpen] = useState(typeof window === "undefined" || window.innerWidth >= 760);   // phone: details start folded
  const v = VERDICT[c.verdict] || VERDICT.maybe;
  const good = c.verdict === "strong" || c.verdict === "good";
  return (
    <div style={{ border: `1px solid ${v.color}55`, background: "rgba(4,14,18,0.55)", borderRadius: 10, padding: "12px 14px", marginTop: 4 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <span style={{ fontSize: 11, letterSpacing: 1.5, fontWeight: 700, color: v.color, background: v.bg, border: `1px solid ${v.color}88`, borderRadius: 12, padding: "3px 10px" }}>{v.label}</span>
        <span style={{ fontSize: 14, color: "var(--text-bright)", fontWeight: 600, flex: "1 1 200px" }}>{c.company}{c.title ? ` — ${c.title}` : ""}</span>
      </div>
      <div style={{ fontSize: 13, color: "var(--text-bright)", marginTop: 8 }}>
        {fitCountText(c.count)}.
      </div>
      {c.summary && <div style={{ fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.55, marginTop: 6 }}>{c.summary}</div>}
      {c.chance && <div style={{ fontSize: 12.5, color: "var(--text-muted-2)", lineHeight: 1.5, marginTop: 4 }}>{c.chance}</div>}
      <button onClick={() => setOpen(!open)} style={{ background: "transparent", border: "none", color: "var(--cyan)", fontSize: 12, padding: "6px 0", cursor: "pointer" }}>
        {open ? "▾ Hide the details" : "▸ What you have and your gaps"}
      </button>
      {open && <FitLists met={c.met} partly={c.partly} missing={c.missing} gap={0} />}
      {c.advice && <div style={{ fontSize: 12.5, color: "var(--text-bright-2)", marginTop: 8, lineHeight: 1.5 }}><span style={{ color: "var(--cyan)" }}>Tip: </span>{c.advice}</div>}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 10 }}>
        <select value={want} onChange={(e) => setWant(e.target.value)} style={{ background: "rgba(0,0,0,0.25)", border: "1px solid rgba(58,214,255,0.3)", borderRadius: 6,
          color: "var(--text-bright)", padding: "8px 10px", fontFamily: "var(--font-body)", fontSize: 13 }}>
          <option value="both">Resume + cover letter</option>
          <option value="resume">Custom resume only</option>
          <option value="cover">Cover letter only</option>
        </select>
        <button className="jv-card-btn" onClick={() => onDecide(c.id, "continue", want)}
          style={{ ...btn, color: good ? "#5be3a0" : "#ffb020", borderColor: good ? "rgba(91,227,160,0.6)" : "rgba(255,176,32,0.6)" }}>
          {good ? "✓ Make my resume + cover letter" : "Continue anyway"}
        </button>
        <button className="jv-card-btn" onClick={() => onDecide(c.id, "delete", want)}
          style={{ ...btn, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.5)" }}>
          ✕ Not a fit — delete
        </button>
      </div>
      <div style={{ fontSize: 11, color: "var(--text-muted-2)", marginTop: 6 }}>Checked {c.checked}{c.link ? <> · <a href={c.link} target="_blank" rel="noreferrer" style={{ color: "var(--cyan)" }}>open the posting</a></> : null}</div>
    </div>
  );
}

function CareerTools() {
  const body = { fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.55 };
  const [rows, setRows] = useState<CustomRow[]>([]);
  const [base, setBase] = useState<string | null>(null);
  const [company, setCompany] = useState("");
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [link, setLink] = useState("");
  const [msg, setMsg] = useState("");
  const [upMsg, setUpMsg] = useState("");
  const [checks, setChecks] = useState<FitCheck[]>([]);
  const [checking, setChecking] = useState(false);
  const load = async () => {
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/custom`)).json();
      setRows(d.rows || []);
      setBase(d.base_resume || null);
      const c = await (await fetch(`${BRIDGE_HTTP}/api/jobs/fit-checks`)).json();
      setChecks(c.rows || []);
    } catch { /* bridge restarting */ }
  };
  useEffect(() => {
    load();
    const t = setInterval(load, 8000);
    return () => clearInterval(t);
  }, []);
  const upload = async (f: File | undefined) => {
    if (!f) return;
    setUpMsg("Uploading…");
    const fd = new FormData();
    fd.append("file", f);
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/resume`, { method: "POST", body: fd })).json();
      setUpMsg(d.message || "");
      load();
    } catch { setUpMsg("Couldn't reach Jarvis."); }
  };
  // Oct 24: check the job against the resume first; __OWNER__ then continues or deletes
  const checkFit = async () => {
    setMsg(""); setChecking(true);
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/fit-check`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ company, title, description: desc, link }) })).json();
      if (d.ok) { setDesc(""); setTitle(""); setCompany(""); setLink(""); load(); }
      else setMsg(d.message || "Couldn't check that job.");
    } catch { setMsg("Couldn't reach Jarvis."); }
    setChecking(false);
  };
  const decide = async (id: string, action: "continue" | "delete", want: string) => {
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/fit-check/decide`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, action, want }) })).json();
      setMsg(d.message || "");
      load();
    } catch { setMsg("Couldn't reach Jarvis."); }
  };
  const input: CSSProperties = { width: "100%", boxSizing: "border-box", background: "rgba(0,0,0,0.25)", border: "1px solid rgba(58,214,255,0.3)",
    borderRadius: 6, color: "var(--text-bright)", padding: "8px 10px", fontFamily: "var(--font-body)", fontSize: 13 };
  return (
    <>
      <Section title="YOUR RESUME">
        <div style={{ ...body, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <span>{base ? `Using: ${base}` : "No resume yet."}</span>
          <label style={{ ...btn, cursor: "pointer" }}>
            Upload new resume
            <input type="file" accept=".pdf,.doc,.docx" style={{ display: "none" }} onChange={(e) => upload(e.target.files?.[0])} />
          </label>
        </div>
        {upMsg && <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 6 }}>{upMsg}</div>}
      </Section>
      <Section title="CHECK A JOB">
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ fontSize: 12.5, color: "var(--text-muted-2)", lineHeight: 1.5 }}>
            Paste a job and I'll compare it with your resume first. Then you decide: make your tailored resume + cover letter, or delete it.
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input style={{ ...input, flex: "1 1 180px" }} placeholder="Company name" value={company} onChange={(e) => setCompany(e.target.value)} />
            <input style={{ ...input, flex: "1 1 180px" }} placeholder="Job title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <input style={input} placeholder="Link to the posting (optional)" value={link} onChange={(e) => setLink(e.target.value)} />
          <textarea style={{ ...input, minHeight: 140, resize: "vertical" }} placeholder="Paste the full job description here" value={desc} onChange={(e) => setDesc(e.target.value)} />
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <button className="jv-card-btn" disabled={checking} style={{ ...btn, color: "var(--cyan)", borderColor: "rgba(58,214,255,0.6)", opacity: checking ? 0.6 : 1 }} onClick={checkFit}>
              {checking ? "Checking against your resume… (about 20 seconds)" : "✓ Check my fit"}
            </button>
          </div>
          {msg && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{msg}</div>}
          {checks.map((c) => <FitCard key={c.id} c={c} onDecide={decide} />)}
        </div>
      </Section>
      <Section title="YOUR CUSTOM RESUMES + COVER LETTERS">
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {rows.length === 0 && <div style={{ fontSize: 12.5, color: "var(--text-muted-2)" }}>None yet — check a job above and tap “Make my resume + cover letter”.</div>}
          {rows.map((r) => (
            <div key={r.id} style={{ padding: "6px 0", borderTop: "1px solid rgba(58,214,255,0.08)" }}>
              <div style={{ ...body, display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
                <span style={{ flex: "1 1 160px" }}>{r.company}{r.title ? ` — ${r.title}` : ""}</span>
                {r.status === "working" && <span style={{ fontSize: 12, color: "#ffb020" }}>Working… (about 2 min)</span>}
                {r.status === "failed" && <span style={{ fontSize: 12, color: "#ff8a8a" }}>Didn't finish — try again</span>}
                <DownloadBoth name={r.company} jobId={r.id} files={[r.resume_rel, r.cover_rel].filter(Boolean).map((x) => ({ rel: x as string, name: (x as string).split("/").pop() || "" }))} />
              </div>
              {r.status !== "working" && r.note && <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 3 }}>{r.note}</div>}
              {r.status !== "working" && (r.resume_rel || r.cover_rel) && <DocNotes jobId={r.id} />}
              {/* Oct 24: keep the job's link here until __OWNER__ removes the row */}
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 6 }}>
                {r.link && <a href={r.link} target="_blank" rel="noreferrer" style={{ ...btn, display: "inline-block", textDecoration: "none" }}>▶ Open the job posting</a>}
                {/* Oct 25: log a pasted job as applied — it joins "Jobs you applied to"; the row stays until Remove */}
                {r.applied
                  ? <span style={{ fontSize: 12, color: "#5be3a0", border: "1px solid rgba(91,227,160,0.55)", borderRadius: 9, padding: "4px 10px", alignSelf: "center" }}>Applied — in your applied list</span>
                  : r.status !== "working" && <button style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} onClick={async () => {
                      try {
                        const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/decide`, { method: "POST", headers: { "Content-Type": "application/json" },
                          body: JSON.stringify({ id: r.id, approve: true }) })).json();
                        if (d.ok !== false) setRows((x) => x.map((y) => y.id === r.id ? { ...y, applied: true } : y));
                      } catch { /* ignore */ }
                    }}>✓ I applied to this</button>}
                <button style={{ ...btn, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.5)" }} onClick={async () => {
                  try {
                    await fetch(`${BRIDGE_HTTP}/api/jobs/custom/hide`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: r.id }) });
                    setRows((x) => x.filter((y) => y.id !== r.id));
                  } catch { /* ignore */ }
                }}>✕ Remove from view</button>
              </div>
            </div>
          ))}
        </div>
      </Section>
    </>
  );
}


// Oct 22: month-by-month TikTok + YouTube views and followers (official platform numbers)
interface MonthRow { month: string; label: string; so_far: boolean; views: Record<string, number | null>; followers: Record<string, number | null>; followers_gained: Record<string, number | null> }
const PCOL: Record<string, string> = { tiktok: "#3ad6ff", youtube: "#ff6b6b" };
const PNAME: Record<string, string> = { tiktok: "TikTok", youtube: "YouTube" };
function MonthBars({ rows, pick, title }: { rows: MonthRow[]; pick: (r: MonthRow, p: string) => number | null; title: string }) {
  const narrow = typeof window !== "undefined" && window.innerWidth < 700;   // phone: narrower drawing, readable text
  const W = narrow ? 360 : 640, H = narrow ? 200 : 210, L = narrow ? 40 : 48, B = 34, T = 16;
  const vals = rows.flatMap((r) => ["tiktok", "youtube"].map((p) => pick(r, p) ?? 0));
  const max = Math.max(1, ...vals);
  const step = (W - L - 10) / Math.max(rows.length, 1);
  const bw = Math.min(46, step / 2.6);
  const y = (v: number) => T + (H - T - B) * (1 - v / max);
  const fmt = (v: number) => v >= 10000 ? `${(v / 1000).toFixed(v >= 100000 ? 0 : 1)}k` : v.toLocaleString();
  return (
    <div style={{ marginBottom: 14 }}>
      <div style={{ fontSize: 12, color: "var(--text-bright-2)", marginBottom: 4 }}>{title}</div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", maxWidth: W, height: "auto" }}>
        {Array.from(new Set([0, Math.round(max / 2), max])).map((v) => (
          <g key={v}>
            <line x1={L} x2={W - 6} y1={y(v)} y2={y(v)} stroke="rgba(58,214,255,0.12)" />
            <text x={L - 6} y={y(v) + 4} fill="var(--text-muted-2)" fontSize={11} textAnchor="end">{fmt(v)}</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const cx = L + step * i + step / 2;
          return (
            <g key={r.month}>
              {["tiktok", "youtube"].map((p, j) => {
                const v = pick(r, p);
                const x = cx + (j === 0 ? -bw - 2 : 2);
                return (
                  <g key={p}>
                    <rect x={x} y={y(v ?? 0)} width={bw} height={Math.max(0, H - B - y(v ?? 0))} rx={3} fill={PCOL[p]} opacity={r.so_far ? 0.65 : 0.95}>
                      <title>{`${PNAME[p]} · ${r.label}${r.so_far ? " (so far)" : ""}: ${v == null ? "not known" : v.toLocaleString()}`}</title>
                    </rect>
                    <text x={x + bw / 2} y={y(v ?? 0) - 4} fill="var(--text-bright)" fontSize={11} textAnchor="middle">{v == null ? "—" : fmt(v)}</text>
                  </g>
                );
              })}
              <text x={cx} y={H - 12} fill="var(--text-muted-2)" fontSize={12} textAnchor="middle">{r.label}{r.so_far ? " (so far)" : ""}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
function SocialMonthly() {
  const [d, setD] = useState<{ months: MonthRow[]; note?: string; updated?: string } | null>(null);
  useEffect(() => {
    fetch(`${BRIDGE_HTTP}/api/social/monthly`).then((r) => r.json()).then(setD).catch(() => setD({ months: [], note: "Couldn't reach Jarvis." }));
  }, []);
  const rows = d?.months || [];
  return (
    <Section title="MONTH BY MONTH — TIKTOK VS YOUTUBE">
      <div style={{ display: "flex", gap: 16, fontSize: 12, marginBottom: 8 }}>
        {["tiktok", "youtube"].map((p) => <span key={p}><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 2, background: PCOL[p], marginRight: 6 }} />{PNAME[p]}</span>)}
      </div>
      {rows.length === 0 ? <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>{d?.note || "Loading…"}</div> : (
        <>
          <MonthBars rows={rows} title="Views gained each month" pick={(r, p) => r.views[p]} />
          <MonthBars rows={rows} title="Followers at the end of each month (YouTube = subscribers)" pick={(r, p) => r.followers[p]} />
          <div style={{ fontSize: 12.5, color: "var(--text-bright-2)" }}>
            {rows.map((r) => (
              <div key={r.month} style={{ padding: "3px 0" }}>
                <b style={{ color: "var(--text-bright)" }}>{r.label}{r.so_far ? " (so far)" : ""}:</b>{" "}
                {["tiktok", "youtube"].map((p) => `${PNAME[p]} ${r.views[p] == null ? "—" : r.views[p]!.toLocaleString()} views, ${r.followers[p] == null ? "—" : r.followers[p]!.toLocaleString()} followers${r.followers_gained[p] ? ` (+${r.followers_gained[p]!.toLocaleString()})` : ""}`).join(" · ")}
              </div>
            ))}
          </div>
          <div style={{ fontSize: 11, color: "var(--text-muted-2)", marginTop: 6 }}>{d?.note} Updated {d?.updated}. Hover a bar for the exact number.</div>
        </>
      )}
    </Section>
  );
}


// Oct 22: jobs found on LinkedIn that the agent hasn't rated yet — open any of them, or have the agent rate them now
// Oct 24: on every found / reviewed job — "I applied" (logs it with today's date) or "Not interested" (it goes away)
function JobActions({ id, onDone }: { id: string; onDone: (msg: string) => void }) {
  const [busy, setBusy] = useState(false);
  const act = async (approve: boolean) => {
    setBusy(true);
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/decide`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, approve }) })).json();
      if (d.ok === false) { onDone(d.message || "Couldn't update that job."); setBusy(false); return; }
      onDone(d.message || (approve ? "Logged as applied." : "Removed."));
    } catch { onDone("Couldn't reach Jarvis."); setBusy(false); }
  };
  const small: CSSProperties = { ...btn, fontSize: 12, padding: "5px 11px", opacity: busy ? 0.5 : 1 };
  return (
    <span className="jv-job-actions" style={{ display: "inline-flex", gap: 6, flexWrap: "wrap" }}>
      <button disabled={busy} onClick={() => act(true)} style={{ ...small, color: "#5be3a0", borderColor: "rgba(91,227,160,0.55)" }}>✓ I applied</button>
      <button disabled={busy} onClick={() => act(false)} style={{ ...small, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.45)" }}>✕ Not interested</button>
    </span>
  );
}

function NewJobs({ jobs }: { jobs: { id: string; title?: string; company?: string; location?: string; link?: string; found?: string; big?: boolean; group?: string; work_type?: string }[] }) {
  const [msg, setMsg] = useState("");
  const [gone, setGone] = useState<string[]>([]);
  const body = { fontSize: 13, color: "var(--text-bright-2)", lineHeight: 1.55 };
  const shown = jobs.filter((j) => !gone.includes(j.id));
  const review = async () => {
    setMsg("One moment…");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/review-now`, { method: "POST" })).json();
      setMsg(d.message || "");
    } catch { setMsg("Couldn't reach Jarvis."); }
  };
  return (
    <Section title={`NEW JOBS FOUND ON LINKEDIN (${shown.length}) — NOT RATED YET`}>
      {shown.length === 0 ? <div style={{ ...body, color: "var(--text-muted-2)" }}>None waiting. New jobs come in every morning at 7:15 (or tap Search LinkedIn now).</div> : (
        <>
          <div style={{ ...body, color: "var(--text-muted-2)", marginBottom: 8 }}>
            The Career Agent rates these every morning at 8:40 (strong / good / maybe / weak, with reasons). Tap a job to open it on LinkedIn, or have it rate them now.
          </div>
          <button style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)", marginBottom: 8 }} onClick={review}>▶ Rate these jobs now</button>
          {msg && <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginBottom: 6 }}>{msg}</div>}
          {shown.map((j) => (
            <div key={j.id} style={{ ...body, padding: "6px 0", borderBottom: "1px solid rgba(58,214,255,0.08)" }}>
              <div>
                {j.big ? "★ " : ""}{j.link ? <a href={j.link} target="_blank" rel="noreferrer" style={{ color: "inherit" }}>{j.title}</a> : j.title}
                <span style={{ color: "var(--text-muted-2)" }}>{j.company ? ` — ${j.company}` : ""}{j.location ? ` · ${j.location}` : ""}{j.group ? ` · ${j.group}` : ""}</span><WorkPill t={j.work_type} />
              </div>
              <div style={{ marginTop: 4 }}><JobActions id={j.id} onDone={(m) => { setMsg(m); setGone((g) => [...g, j.id]); }} /></div>
            </div>
          ))}
        </>
      )}
    </Section>
  );
}


// Oct 22: notes on a resume / cover letter — remake it with __OWNER__'s notes, or scrap it and start over
function DocNotes({ jobId }: { jobId: string }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [what, setWhat] = useState("both");
  const [msg, setMsg] = useState("");
  const [rev, setRev] = useState<{ status?: string; finished?: string; answer?: string } | null>(null);
  const load = () => fetch(`${BRIDGE_HTTP}/api/jobs/revisions`).then((r) => r.json()).then((d) => setRev(d[jobId] || null)).catch(() => {});
  useEffect(() => {
    load();
    const t = setInterval(load, 8000);
    return () => clearInterval(t);
  }, [jobId]);
  const send = async (mode: "revise" | "scrap") => {
    setMsg("Sending…");
    try {
      const d = await (await fetch(`${BRIDGE_HTTP}/api/jobs/revise`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: jobId, note, mode, what }) })).json();
      setMsg(d.message || "");
      if (d.ok) { setNote(""); load(); }
    } catch { setMsg("Couldn't reach Jarvis."); }
  };
  const input: CSSProperties = { width: "100%", boxSizing: "border-box", background: "rgba(0,0,0,0.25)", border: "1px solid rgba(58,214,255,0.3)",
    borderRadius: 6, color: "var(--text-bright)", padding: "8px 10px", fontFamily: "var(--font-body)", fontSize: 13 };
  const working = rev?.status === "working";
  return (
    <div style={{ marginTop: 6 }}>
      {working && <div style={{ fontSize: 12, color: "#ffb020" }}>Remaking it… (about 2 minutes — the download buttons update when it's done)</div>}
      {!working && rev?.status === "done" && <div style={{ fontSize: 12, color: "#5be3a0" }}>Remade {rev.finished?.slice(5)} ✓ — the download buttons have the new version{rev.answer ? `: ${rev.answer.replace(/[#*_`>]/g, "").slice(0, 200)}` : ""}</div>}
      {!working && rev?.status === "failed" && <div style={{ fontSize: 12, color: "#ff8a8a" }}>The remake didn't finish — try again.</div>}
      {!open ? (
        <button style={{ ...btn, marginTop: 4 }} onClick={() => setOpen(true)} disabled={working}>✎ Notes · remake · scrap</button>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 4 }}>
          <textarea style={{ ...input, minHeight: 80, resize: "vertical" }} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="What should change? e.g. “Lead with the Microsoft GCC migration, shorten the summary, cover letter less formal”" />
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <select style={{ ...input, width: "auto" }} value={what} onChange={(e) => setWhat(e.target.value)}>
              <option value="both">Resume + cover letter</option>
              <option value="resume">Resume only</option>
              <option value="cover">Cover letter only</option>
            </select>
            <button style={{ ...btn, color: "#5be3a0", borderColor: "rgba(91,227,160,0.6)" }} disabled={working} onClick={() => send("revise")}>Remake with my notes</button>
            <button style={{ ...btn, color: "#ff8a8a", borderColor: "rgba(255,107,107,0.5)" }} disabled={working} onClick={() => send("scrap")}>Scrap &amp; start over</button>
            <button style={btn} onClick={() => setOpen(false)}>Close</button>
          </div>
        </div>
      )}
      {msg && <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 4 }}>{msg}</div>}
    </div>
  );
}


// Oct 22: the Stockbroker's account in plain words + the graph, right inside the card
function StockbrokerAccount() {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [d, setD] = useState<any>(null);
  useEffect(() => {
    fetch(`${BRIDGE_HTTP}/api/market/portfolio?acct=swing`).then((r) => r.json()).then(setD).catch(() => setD(null));
  }, []);
  const m = (v: number) => `$${(v ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const body = { fontSize: 14, color: "var(--text-bright-2)", lineHeight: 1.6 };
  if (!d) return <Section title="THE ACCOUNT"><div style={{ ...body, color: "var(--text-muted-2)" }}>Loading…</div></Section>;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const invested = (d.holdings || []).reduce((s: number, h: any) => s + (h.value || 0), 0);
  const profit = d.equity - d.start_cash;
  const col = profit > 0 ? "#5be3a0" : profit < 0 ? "#ff8a8a" : "var(--text-bright)";
  return (
    <Section title="THE ACCOUNT — IN PLAIN WORDS">
      <div style={body}>
        {/* Oct 24: lead with what the account is WORTH (cash + investments), so lower cash isn't read as a loss */}
        You've given it <b style={{ color: "var(--text-bright)" }}>{m(d.start_cash)}</b> of <b>fake practice money</b> ($100 to start, plus $100 more on the 1st of every month).
        {" "}It's worth <b style={{ color: "var(--text-bright)" }}>{m(d.equity)}</b> right now:
        {" "}<b style={{ color: "var(--text-bright)" }}>{m(d.cash)}</b> in cash plus <b style={{ color: "var(--text-bright)" }}>{m(invested)}</b> invested in
        {" "}{(d.holdings || []).length === 0 ? "nothing" : (d.holdings || []).map((h: { ticker?: string }) => h.ticker).join(" and ")}.
        {" "}That's {profit > 0 ? "a profit" : profit < 0 ? "a loss" : "no change"} of <b style={{ color: col }}>{profit >= 0 ? "+" : "−"}{m(Math.abs(profit))}</b>
        {" "}({d.trade_count ?? (d.trades || []).length} trade{(d.trade_count ?? 0) === 1 ? "" : "s"} so far{d.last_trade ? `, last one ${d.last_trade}` : ""}).
        {invested > 0 && <> The cash is lower than {m(d.start_cash)} only because {m(invested)} of it is being used for those investments, not because it was lost.</>}
        {(d.orders || []).length > 0 && <> It's waiting to place {(d.orders || []).length} trade{(d.orders || []).length === 1 ? "" : "s"} the moment the price is right (standing orders below).</>}
      </div>
      <div style={{ marginTop: 10 }}>
        <MoneyChart series={d.series || []} start={d.start_cash} trades={d.trades || []} />
      </div>
      {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
      {(d.orders || []).map((o: any, i: number) => (
        <div key={i} style={{ ...body, fontSize: 13, padding: "6px 0", borderTop: "1px solid rgba(58,214,255,0.08)" }}>
          <b style={{ color: "var(--text-bright)" }}>Standing order:</b> {o.side === "short" ? "bet against" : "buy"} {o.ticker} with {m(o.size || 0)} if it {o.side === "short" ? "drops below" : "rises above"} {m(o.trigger)} · stop {m(o.stop)} · target {m(o.target)} · until {o.expires}
          {o.thesis && <div style={{ fontSize: 12, color: "var(--text-muted-2)" }}>Why: {o.thesis}</div>}
        </div>
      ))}
      <div style={{ fontSize: 12, color: "var(--text-muted-2)", marginTop: 6 }}>Every trade with its reasons, what it's learned, its rules and books: close this and tap “Account graph, trades, rules &amp; library” on the card.</div>
    </Section>
  );
}

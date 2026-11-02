import { useEffect, useState } from "react";

import { BRIDGE_HTTP } from "../bridgeUrl";
export { BRIDGE_HTTP };

export interface AgentStat { label: string; value: string; card?: boolean }
export interface AgentTask { text: string; kind: string; draft_id?: string; report_id?: string; doc?: string; reply_key?: string; leads_id?: string; cal_id?: string; cal_kind?: string; detail?: string; job_id?: string; link?: string; files?: { name: string; rel: string }[]; leads_all?: boolean; email_id?: string; card?: boolean;
  fit?: string; fit_why?: string; fitcheck?: JobFitCheck | null; company?: string; work_type?: string }
export interface JobFitCheck { verdict: string; summary?: string; chance?: string; advice?: string; met?: { item: string; evidence?: string; note?: string; required?: boolean }[]; partly?: { item: string; evidence?: string; note?: string; required?: boolean }[]; missing?: { item: string; required?: boolean }[]; count?: { met: number; partly?: number; total: number; required_met: number; required_partly?: number; required_total: number }; checked?: string; v?: number }
export interface AgentGame { key: string; title: string; when: string; venue?: string; price_text: string; url?: string; favorite?: boolean }
export interface AgentRun { when: string; at: string; task: string; result: string; actions: string[]; seconds?: number }
export interface AgentTable {
  title: string;
  columns: string[];
  rows: string[][];
  today?: string[][];
  history: Record<string, string[][]>;
  updated: string;
  note: string;
}
export interface Agent {
  table?: AgentTable | null;
  key: string;
  title: string;
  role: string;
  schedule: string[];
  status: "working" | "idle";
  now: string | null;
  runs_today: number;
  last: { when: string; task: string; result: string } | null;
  stats: AgentStat[];
  tasks: AgentTask[];
  about?: string[];
  history: AgentRun[];
  games?: AgentGame[] | null;
  career?: { linkedin?: boolean; new?: { id: string; title?: string; company?: string; location?: string; link?: string; found?: string; big?: boolean; group?: string; work_type?: string }[]; applied: { company?: string; title?: string; applied?: string; status?: string; link?: string; source?: string }[];
             fits: { id?: string; fitcheck?: JobFitCheck | null; title?: string; company?: string; location?: string; fit?: string; why?: string; link?: string; work_type?: string; preparing?: boolean; status?: string; files?: { name: string; rel: string }[]; has_resume?: boolean; resume_pages?: number; saved_to?: string[] }[] } | null;
}

// Polls the bridge's /api/agents (cheap, file reads only). Faster while
// anyone is working so the "Working" badges feel live.
export function useAgents() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [updated, setUpdated] = useState<string>("");
  const [error, setError] = useState(false);

  useEffect(() => {
    let timer: number | undefined;
    let stopped = false;
    async function load() {
      let busy = false;
      try {
        const r = await fetch(`${BRIDGE_HTTP}/api/agents`);
        const data = await r.json();
        if (!stopped) {
          setAgents(data.agents ?? []);
          setUpdated(data.updated ?? "");
          setError(false);
          busy = (data.agents ?? []).some((a: Agent) => a.status === "working");
        }
      } catch {
        if (!stopped) setError(true);
      }
      if (!stopped) timer = window.setTimeout(load, busy ? 3000 : 10000);
    }
    load();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, []);

  return { agents, updated, error };
}

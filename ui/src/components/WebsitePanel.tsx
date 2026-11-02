import type { WebsiteStats } from "@shared/types";
import { Panel } from "./Panel";
import { TrendLine } from "./Sparkline";

export function WebsitePanel({
  stats,
  onExpand,
  cut,
}: {
  stats: WebsiteStats;
  onExpand: () => void;
  cut?: number;
}) {
  return (
    <Panel title="WEBSITE" corner="bottom-right" cut={cut} badge="TODAY" onClick={onExpand}>
      <div style={{ padding: "16px 18px", display: "flex", gap: 26 }}>
        <Stat label="VISITORS" value={stats.visitors.toLocaleString()} />
        <Stat label="ORDERS" value={stats.orders.toLocaleString()} />
        <Stat label="CONV." value={`${(stats.conversion_rate * 100).toFixed(1)}%`} />
      </div>
      <TrendLine values={stats.trend.length ? stats.trend : [0]} />
    </Panel>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div style={{ fontSize: 10, color: "var(--text-muted)", letterSpacing: 1 }}>{label}</div>
      <div style={{ fontSize: 26, color: "var(--text-bright)", fontFamily: "var(--font-body)" }}>{value}</div>
    </div>
  );
}

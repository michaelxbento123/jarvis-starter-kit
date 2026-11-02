import type { AdsAccountMetrics } from "@shared/types";
import { Panel, type PanelCorner } from "./Panel";
import { TrendBars } from "./Sparkline";

const STAT_LABEL_STYLE = { fontSize: 10, color: "var(--text-muted)", letterSpacing: 1 } as const;
const STAT_VALUE_STYLE = { fontSize: 22, color: "var(--text-bright)", fontFamily: "var(--font-body)" } as const;

export function AdsPanel({
  label,
  metrics,
  corner,
  cut,
  onExpand,
}: {
  label: string;
  metrics: AdsAccountMetrics;
  corner: PanelCorner;
  cut?: number;
  onExpand: () => void;
}) {
  return (
    <Panel title={label} corner={corner} cut={cut} badge="MTD" onClick={onExpand}>
      <div style={{ padding: "16px 18px", display: "grid", gridTemplateColumns: "1fr 1fr", gap: "14px 18px" }}>
        <Stat label="SPEND" value={`$${metrics.spend.toLocaleString()}`} />
        <Stat label="CONV." value={metrics.conversions.toLocaleString()} />
        <Stat label="CTR" value={`${(metrics.ctr * 100).toFixed(1)}%`} />
        <Stat label="CPA" value={`$${metrics.cpa.toFixed(2)}`} />
      </div>
      <TrendBars values={metrics.trend.length ? metrics.trend : [0]} />
    </Panel>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div style={STAT_LABEL_STYLE}>{label}</div>
      <div style={STAT_VALUE_STYLE}>{value}</div>
    </div>
  );
}

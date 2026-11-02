import type { StatGridData } from "@shared/types";

export function StatGrid({ data }: { data: StatGridData }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(110px, 1fr))", gap: 16 }}>
      {data.stats.map((s, i) => (
        <div key={i}>
          <div style={{ fontSize: 10, color: "var(--text-muted)", letterSpacing: 1 }}>{s.label}</div>
          <div style={{ fontSize: 22, color: "var(--text-bright)", fontFamily: "var(--font-body)" }}>{s.value}</div>
        </div>
      ))}
    </div>
  );
}

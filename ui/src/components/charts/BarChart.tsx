import type { BarLineData } from "@shared/types";
import { colorForIndex } from "./palette";

export function BarChart({ data }: { data: BarLineData }) {
  const max = Math.max(1, ...data.series.flatMap((s) => s.values));

  return (
    <div>
      <div style={{ display: "flex", alignItems: "flex-end", gap: 18, height: 100, padding: "8px 4px" }}>
        {data.x_labels.map((label, i) => (
          <div key={i} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 6 }}>
            <div style={{ display: "flex", alignItems: "flex-end", gap: 3, height: 76, width: "100%", justifyContent: "center" }}>
              {data.series.map((s, si) => (
                <div
                  key={si}
                  title={`${s.label}: ${s.values[i]}`}
                  style={{
                    width: `${Math.max(8, 60 / data.series.length)}px`,
                    height: `${Math.max(2, (s.values[i] / max) * 100)}%`,
                    background: colorForIndex(si),
                    borderRadius: "2px 2px 0 0",
                  }}
                />
              ))}
            </div>
            <span style={{ fontSize: 10, color: "var(--text-muted)", fontFamily: "var(--font-body)" }}>{label}</span>
          </div>
        ))}
      </div>
      {data.series.length > 1 && <Legend series={data.series.map((s) => s.label)} />}
    </div>
  );
}

export function Legend({ series }: { series: string[] }) {
  return (
    <div style={{ display: "flex", gap: 14, flexWrap: "wrap", padding: "4px 4px 0" }}>
      {series.map((label, i) => (
        <div key={i} style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <span style={{ width: 8, height: 8, borderRadius: 2, background: colorForIndex(i) }} />
          <span style={{ fontSize: 11, color: "var(--text-muted-2)", fontFamily: "var(--font-body)" }}>{label}</span>
        </div>
      ))}
    </div>
  );
}

import type { BarLineData } from "@shared/types";
import { colorForIndex } from "./palette";
import { Legend } from "./BarChart";

const WIDTH = 480;
const HEIGHT = 100;

export function LineChart({ data }: { data: BarLineData }) {
  const allValues = data.series.flatMap((s) => s.values);
  const max = Math.max(1, ...allValues);
  const min = Math.min(0, ...allValues);
  const range = max - min || 1;
  const step = data.x_labels.length > 1 ? WIDTH / (data.x_labels.length - 1) : WIDTH;

  const pointsFor = (values: number[]) =>
    values
      .map((v, i) => {
        const x = i * step;
        const y = HEIGHT - ((v - min) / range) * (HEIGHT - 16) - 8;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");

  return (
    <div>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} style={{ width: "100%", height: HEIGHT, display: "block" }}>
        {data.series.map((s, si) => (
          <polyline key={si} points={pointsFor(s.values)} fill="none" stroke={colorForIndex(si)} strokeWidth={2} />
        ))}
      </svg>
      <div style={{ display: "flex", justifyContent: "space-between", padding: "0 4px" }}>
        {data.x_labels.map((label, i) => (
          <span key={i} style={{ fontSize: 10, color: "var(--text-muted)", fontFamily: "var(--font-body)" }}>
            {label}
          </span>
        ))}
      </div>
      {data.series.length > 1 && <Legend series={data.series.map((s) => s.label)} />}
    </div>
  );
}

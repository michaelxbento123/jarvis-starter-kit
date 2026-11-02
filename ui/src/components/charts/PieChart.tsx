import type { PieData } from "@shared/types";
import { colorForIndex } from "./palette";

const SIZE = 100;
const RADIUS = SIZE / 2;
const STROKE = 16;

export function PieChart({ data }: { data: PieData }) {
  const total = data.slices.reduce((sum, s) => sum + s.value, 0) || 1;
  const circumference = 2 * Math.PI * (RADIUS - STROKE / 2);

  let offset = 0;
  const segments = data.slices.map((s, i) => {
    const fraction = s.value / total;
    const dash = fraction * circumference;
    const seg = { dash, gap: circumference - dash, offset, color: colorForIndex(i) };
    offset -= dash;
    return seg;
  });

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 24 }}>
      <svg width={SIZE} height={SIZE} viewBox={`0 0 ${SIZE} ${SIZE}`}>
        <g transform={`rotate(-90 ${RADIUS} ${RADIUS})`}>
          {segments.map((seg, i) => (
            <circle
              key={i}
              cx={RADIUS}
              cy={RADIUS}
              r={RADIUS - STROKE / 2}
              fill="none"
              stroke={seg.color}
              strokeWidth={STROKE}
              strokeDasharray={`${seg.dash} ${seg.gap}`}
              strokeDashoffset={seg.offset}
            />
          ))}
        </g>
      </svg>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {data.slices.map((s, i) => (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span style={{ width: 10, height: 10, borderRadius: "50%", background: colorForIndex(i), flex: "none" }} />
            <span style={{ fontSize: 12, color: "var(--text-bright)", fontFamily: "var(--font-body)" }}>
              {s.label} — {((s.value / total) * 100).toFixed(0)}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

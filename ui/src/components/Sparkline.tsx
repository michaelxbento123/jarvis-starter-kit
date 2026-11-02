export function TrendBars({ values, height = 40 }: { values: number[]; height?: number }) {
  const max = Math.max(1, ...values);
  return (
    <div style={{ display: "flex", alignItems: "end", gap: 5, height, padding: "0 18px 16px" }}>
      {values.map((v, i) => {
        const pct = Math.max(0.08, v / max);
        const isLast = i === values.length - 1;
        return (
          <div
            key={i}
            style={{
              width: 10,
              height: `${pct * 100}%`,
              background: isLast ? "var(--cyan)" : `rgba(58,214,255,${0.3 + pct * 0.3})`,
            }}
          />
        );
      })}
    </div>
  );
}

export function TrendLine({ values, width = 340, height = 40 }: { values: number[]; width?: number; height?: number }) {
  const max = Math.max(1, ...values);
  const min = Math.min(0, ...values);
  const range = max - min || 1;
  const step = values.length > 1 ? width / (values.length - 1) : width;
  const points = values
    .map((v, i) => {
      const x = i * step;
      const y = height - ((v - min) / range) * (height - 6) - 2;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", height: height + 4, display: "block", padding: "0 10px 12px" }}>
      <polyline points={points} fill="none" stroke="var(--cyan)" strokeWidth="1.5" />
    </svg>
  );
}

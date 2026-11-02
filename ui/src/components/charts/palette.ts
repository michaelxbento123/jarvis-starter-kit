// Shared multi-series color cycle for the AI-generated charts — the rest
// of the UI is deliberately monochrome cyan, so "more colors" here means
// varying opacity/brightness within that same family rather than
// introducing new hues that would clash with the HUD aesthetic.
export const SERIES_COLORS = [
  "#3ad6ff", // full cyan
  "#9be9ff", // bright accent
  "rgba(58,214,255,0.55)",
  "rgba(159,235,255,0.4)",
  "#5b9aa8", // muted teal
  "rgba(58,214,255,0.25)",
];

export function colorForIndex(i: number): string {
  return SERIES_COLORS[i % SERIES_COLORS.length];
}

import type { DynamicView } from "@shared/types";
import { BarChart } from "./BarChart";
import { LineChart } from "./LineChart";
import { DataTable } from "./DataTable";
import { StatGrid } from "./StatGrid";
import { PieChart } from "./PieChart";

// Exhaustive switch on DynamicView's discriminated union — if a new `kind`
// is ever added to shared/types.ts without a case here, this fails to
// compile (the `never` assignment below) instead of silently rendering
// nothing at runtime.
export function DynamicViewRenderer({ view }: { view: DynamicView }) {
  switch (view.kind) {
    case "bar":
      return <BarChart data={view.data} />;
    case "line":
      return <LineChart data={view.data} />;
    case "table":
      return <DataTable data={view.data} />;
    case "stat_grid":
      return <StatGrid data={view.data} />;
    case "pie":
      return <PieChart data={view.data} />;
    default: {
      const _exhaustive: never = view;
      return _exhaustive;
    }
  }
}

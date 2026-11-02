import type { TableData } from "@shared/types";

export function DataTable({ data }: { data: TableData }) {
  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontFamily: "var(--font-body)", fontSize: 12 }}>
        <thead>
          <tr>
            {data.columns.map((col, i) => (
              <th
                key={i}
                style={{
                  textAlign: "left",
                  padding: "6px 12px",
                  color: "var(--cyan)",
                  fontFamily: "var(--font-heading)",
                  fontSize: 11,
                  letterSpacing: 1,
                  borderBottom: "1px solid rgba(58,214,255,0.25)",
                  whiteSpace: "nowrap",
                }}
              >
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((row, ri) => (
            <tr key={ri}>
              {row.map((cell, ci) => (
                <td
                  key={ci}
                  style={{
                    padding: "6px 12px",
                    color: "var(--text-bright)",
                    borderBottom: "1px solid rgba(58,214,255,0.08)",
                    whiteSpace: "nowrap",
                  }}
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

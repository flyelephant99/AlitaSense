"use client";

import { MaskCell, isMaskedValue } from "./MaskCell";

interface ResultTableProps {
  columns: string[];
  rows: Record<string, string | null>[];
}

export default function ResultTable({ columns, rows }: ResultTableProps) {
  if (rows.length === 0) {
    return (
      <div
        className="rounded-[10px] border px-4 py-3 text-[13.5px]"
        style={{
          borderColor: "var(--border-base)",
          background: "rgba(127,127,127,0.04)",
          color: "var(--text-tertiary)",
        }}
      >
        查询返回 0 行
      </div>
    );
  }

  return (
    <div
      className="rounded-[10px] overflow-hidden border text-[13.5px]"
      style={{ borderColor: "var(--border-base)" }}
    >
      <table className="w-full border-collapse">
        <thead>
          <tr style={{ background: "rgba(127,127,127,0.04)" }}>
            {columns.map((c) => (
              <th
                key={c}
                className="px-4 py-[11px] text-left text-[11.5px] font-medium tracking-wide uppercase border-b"
                style={{
                  color: "var(--text-tertiary)",
                  borderColor: "var(--border-base)",
                }}
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, idx) => (
            <tr
              key={idx}
              className="transition-colors hover:bg-[rgba(127,127,127,0.03)]"
              style={{
                borderTop: idx === 0 ? "none" : "1px solid var(--border-faint)",
              }}
            >
              {columns.map((c) => {
                const v = row[c];
                if (isMaskedValue(v)) {
                  return (
                    <td key={c} className="px-4 py-3 align-top">
                      <MaskCell value={v} />
                    </td>
                  );
                }
                return (
                  <td
                    key={c}
                    className="px-4 py-3 align-top"
                    style={{
                      color: "var(--text-primary)",
                      fontFamily: _isMonoValue(v) ? "var(--font-jetbrains), monospace" : undefined,
                    }}
                  >
                    {v ?? <span style={{ color: "var(--text-faint)" }}>—</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function _isMonoValue(v: string | null | undefined): boolean {
  if (!v) return false;
  // 数字、IRI、单位的混合 → 用 mono 字体显示
  return /^[\d.,\s%]+$/.test(v) || /^https?:\/\//.test(v) || /^[A-Z]{3}$/.test(v);
}

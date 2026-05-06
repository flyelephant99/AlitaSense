"use client";

import { Fragment } from "react";

export interface PathNode {
  name: string;
  pid?: string;       // 内部 ID（短显示）
  isTerminal?: boolean;
}

export interface PathEdge {
  ratio?: string;     // "67%"
  label?: string;     // 自定义 edge 文字（覆盖 ratio）
}

interface PathVizProps {
  nodes: PathNode[];
  edges?: PathEdge[];
}

/**
 * 渲染股权穿透 / 投资链路等多跳路径（mockup §状态② 路径可视化）。
 *
 * 入参形态简单：节点列表 + 边列表（节点数 - 1 条）。
 * 视觉：极光渐变节点卡 + 紫色箭头 + 末端节点 emerald glow。
 */
export default function PathViz({ nodes, edges = [] }: PathVizProps) {
  if (nodes.length === 0) return null;

  return (
    <div
      className="mt-[14px] rounded-[10px] border p-[18px] overflow-x-auto"
      style={{
        background: "rgba(127,127,127,0.02)",
        borderColor: "var(--border-base)",
      }}
    >
      <div className="flex items-center gap-2" style={{ minWidth: "max-content" }}>
        {nodes.map((n, i) => (
          <Fragment key={i}>
            <PathNodeView node={n} terminal={i === nodes.length - 1 && n.isTerminal !== false} />
            {i < nodes.length - 1 && <PathEdgeView edge={edges[i]} />}
          </Fragment>
        ))}
      </div>
    </div>
  );
}

function PathNodeView({ node, terminal }: { node: PathNode; terminal: boolean }) {
  if (terminal) {
    return (
      <div
        className="px-3 py-[10px] rounded-[10px] border-2"
        style={{
          minWidth: "130px",
          background: "linear-gradient(135deg, rgba(52,211,153,0.10), rgba(77,214,255,0.06))",
          borderColor: "#34D399",
          boxShadow: "0 0 24px rgba(52,211,153,0.30)",
        }}
      >
        <div className="text-[13px] font-semibold" style={{ color: "#34D399" }}>
          ⭐ {node.name}
        </div>
        {node.pid && (
          <div
            className="text-[10px] mt-[2px]"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "#34D399", opacity: 0.7 }}
          >
            {node.pid}
          </div>
        )}
      </div>
    );
  }

  return (
    <div
      className="px-3 py-[10px] rounded-[10px] border"
      style={{
        minWidth: "130px",
        background: "linear-gradient(135deg, rgba(139,92,246,0.10), rgba(77,214,255,0.06))",
        borderColor: "rgba(139,92,246,0.25)",
      }}
    >
      <div className="text-[13px] font-medium" style={{ color: "var(--text-primary)" }}>
        {node.name}
      </div>
      {node.pid && (
        <div
          className="text-[10px] mt-[2px]"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
        >
          {node.pid}
        </div>
      )}
    </div>
  );
}

function PathEdgeView({ edge }: { edge: PathEdge | undefined }) {
  return (
    <div
      className="text-center"
      style={{
        minWidth: "80px",
        fontFamily: "var(--font-jetbrains), monospace",
        fontSize: "11px",
        color: "var(--text-tertiary)",
      }}
    >
      {edge?.label && <div>{edge.label}</div>}
      {edge?.ratio && (
        <div>
          持股 <span style={{ color: "#4DD6FF", fontWeight: 500 }}>{edge.ratio}</span>
        </div>
      )}
      <div className="text-[18px] leading-none mt-1" style={{ color: "#8B5CF6" }}>
        →
      </div>
    </div>
  );
}

// =============================================================================
// 启发式：从 ChatResponse 检测是否是路径查询（Q025/Q026/Q027 类）
// =============================================================================

/**
 * 检测 result 列名/数据是否含路径结构。
 * v1 简单启发式：
 *   - columns 含 "path" / "share_chain" / "intermediate_companies" 等关键词
 *   - 或仅 1 行且含 multi-step 字符串
 *
 * 返回 PathNode[] 即可可视化；返回 null → fallback 到 ResultTable。
 */
export function tryParsePathResponse(
  columns: string[],
  rows: Record<string, string | null>[],
): { nodes: PathNode[]; edges: PathEdge[] } | null {
  if (rows.length === 0) return null;

  // 启发式 A：单行，列名含 "path" 关键词
  const pathCol = columns.find(
    (c) => /path|share[_-]?chain|chain|trail/i.test(c),
  );
  if (pathCol && rows.length === 1) {
    const raw = rows[0][pathCol];
    if (raw && (raw.includes("→") || raw.includes("->") || raw.includes(" - "))) {
      const parts = raw.split(/→|->|\s-\s/).map((s) => s.trim()).filter(Boolean);
      if (parts.length >= 2) {
        return {
          nodes: parts.map((name, i) => ({
            name,
            isTerminal: i === parts.length - 1,
          })),
          edges: [],
        };
      }
    }
  }

  return null;
}

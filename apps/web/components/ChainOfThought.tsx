"use client";

import type { ChainStep } from "@/lib/api";

interface ChainOfThoughtProps {
  chain: ChainStep[];
  totalMs: number;
  llmTokens: { in: number; out: number };
}

const KIND_COLOR: Record<string, string> = {
  INTENT: "#4DD6FF",
  ALIGN: "#8B5CF6",
  OBAC: "#FB7185",
  DERIVED: "#E879F9",
  GENERATE: "#34D399",
  VALIDATE: "#34D399",
  REWRITE: "#FBBF24",
  EXEC: "#34D399",
  BIND: "#4DD6FF",
};

const KIND_TAG_BG: Record<string, string> = {
  INTENT: "rgba(77,214,255,0.10)",
  ALIGN: "rgba(139,92,246,0.10)",
  OBAC: "rgba(251,113,133,0.10)",
  DERIVED: "rgba(232,121,249,0.10)",
  GENERATE: "rgba(52,211,153,0.10)",
  VALIDATE: "rgba(52,211,153,0.10)",
  REWRITE: "rgba(251,191,36,0.10)",
  EXEC: "rgba(52,211,153,0.10)",
  BIND: "rgba(77,214,255,0.10)",
};

export default function ChainOfThought({ chain, totalMs, llmTokens }: ChainOfThoughtProps) {
  return (
    <div>
      {/* Header 卡 */}
      <div
        className="flex items-center justify-between px-4 py-3 rounded-[10px] border mb-[18px]"
        style={{
          background: "rgba(127,127,127,0.025)",
          borderColor: "var(--border-base)",
        }}
      >
        <span
          className="text-[11px] tracking-wider uppercase"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
        >
          CHAIN OF THOUGHT
        </span>
        <div className="flex gap-[18px]">
          <Stat num={chain.length} label="steps" />
          <Stat num={`${totalMs}ms`} label="total" />
          <Stat num={`${llmTokens.in} / ${llmTokens.out}`} label="tok in/out" />
        </div>
      </div>

      {/* Timeline */}
      <div className="relative">
        <div
          className="absolute left-[18px] top-2 bottom-2 w-[2px]"
          style={{
            background:
              "linear-gradient(180deg, rgba(139,92,246,0.3), rgba(77,214,255,0.15) 50%, rgba(52,211,153,0.2) 100%)",
          }}
        />

        {chain.map((step) => (
          <Step key={step.step_no} step={step} />
        ))}
      </div>
    </div>
  );
}

function Step({ step }: { step: ChainStep }) {
  const color = KIND_COLOR[step.kind] ?? "#A8B0C2";
  const tagBg = KIND_TAG_BG[step.kind] ?? "rgba(127,127,127,0.10)";

  return (
    <div className="relative pl-14 mb-[14px] last:mb-0">
      {/* 圆点 */}
      <div
        className="absolute left-0 top-0 w-[38px] h-[38px] rounded-full grid place-items-center text-sm border-2 z-10"
        style={{
          background: `radial-gradient(circle, ${tagBg.replace("0.10", "0.18")}, var(--bg-elev) 80%)`,
          borderColor: color,
          color,
          boxShadow: `0 0 12px ${color}55`,
        }}
      >
        {circled(step.step_no)}
      </div>

      <div
        className="rounded-[10px] border px-4 py-3 transition-colors"
        style={{
          background: "var(--bg-card)",
          borderColor: "var(--border-base)",
        }}
      >
        <div className="flex items-baseline gap-[10px] flex-wrap">
          <span
            className="text-[10px] tracking-wider"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-faint)" }}
          >
            STEP {String(step.step_no).padStart(2, "0")}
          </span>
          <span
            className="text-[10px] px-2 py-[2px] rounded tracking-wide"
            style={{
              fontFamily: "var(--font-jetbrains), monospace",
              background: tagBg,
              color,
            }}
          >
            {step.kind}
          </span>
          <span
            className="font-semibold text-[14px]"
            style={{ fontFamily: "var(--font-space-grotesk), sans-serif", color: "var(--text-primary)" }}
          >
            {step.title}
          </span>
          <span
            className="ml-auto text-[11px]"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
          >
            <b style={{ color: "#4DD6FF", fontWeight: 500 }}>{step.elapsed_ms}ms</b>
          </span>
        </div>

        <div className="mt-[6px] text-[13px] leading-snug" style={{ color: "var(--text-secondary)" }}>
          {step.summary}
        </div>

        {Object.keys(step.detail).length > 0 && <DetailRows detail={step.detail} />}
      </div>
    </div>
  );
}

const _KEY_LABELS: Record<string, string> = {
  bypass: "权限模式",
  scope_mode: "访问范围",
  permission_verb: "权限谓词",
  agent_iri: "Agent IRI",
  masked_predicates: "脱敏字段",
  mask_token: "脱敏符号",
  user: "用户名",
  user_role: "角色",
  user_display_name: "显示名",
  intent: "意图分类",
};

const _FIELD_LABELS: Record<string, (v: unknown) => { text: string; color: string }> = {
  bypass: (v) =>
    v === true
      ? { text: "管理员直通（跳过权限检查）", color: "#FBBF24" }
      : { text: "权限规则已注入", color: "#34D399" },
  scope_mode: (v) => {
    if (v === "all_predicates") return { text: "全字段模式（管理员）", color: "#FBBF24" };
    if (v === "deny_list") return { text: "字段黑名单模式（仅脱敏）", color: "#4DD6FF" };
    return { text: String(v), color: "var(--text-primary)" };
  },
  masked_predicates: (v) => {
    const arr = Array.isArray(v) ? v as string[] : [];
    if (arr.length === 0) return { text: "无（全字段可见）", color: "#34D399" };
    const names = arr.map((iri) => iri.split(/[/#]/).pop() ?? iri);
    return { text: `${arr.length} 个：${names.join("、")}`, color: "#FB7185" };
  },
  intent: (v) => {
    if (v === "DATA") return { text: "DATA（数据查询）", color: "#34D399" };
    if (v === "CHAT") return { text: "CHAT（对话回答）", color: "#4DD6FF" };
    return { text: String(v), color: "var(--text-primary)" };
  },
};

function _renderValue(key: string, v: unknown): string {
  const handler = _FIELD_LABELS[key];
  if (handler) return handler(v).text;
  if (v == null) return "(null)";
  if (Array.isArray(v)) return v.length === 0 ? "[]" : JSON.stringify(v);
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function _valueColor(key: string, v: unknown): string {
  const handler = _FIELD_LABELS[key];
  if (handler) return handler(v).color;
  if (v === true || (typeof v === "string" && v.includes("✓"))) return "#34D399";
  if (v === false || (typeof v === "string" && v.includes("✗"))) return "#FB7185";
  if (key.includes("iri") || key.includes("model")) return "#8B5CF6";
  return "var(--text-primary)";
}

function DetailRows({ detail }: { detail: Record<string, unknown> }) {
  // 抽代码块单独 pre 显示
  const codeKeys = ["sparql", "sql", "patched_sparql", "obac_pattern_preview"] as const;
  const codeEntries = codeKeys
    .map((k) => [k, detail[k]] as const)
    .filter(([, v]) => typeof v === "string" && (v as string).trim().length > 0) as [string, string][];
  // 隐藏空字符串字段和空数组
  const otherEntries = Object.entries(detail).filter(([k, v]) => {
    if (codeKeys.includes(k as (typeof codeKeys)[number])) return false;
    if (v === "" || v === null || v === undefined) return false;
    if (Array.isArray(v) && v.length === 0 && k !== "masked_predicates") return false;
    return true;
  });

  return (
    <div className="mt-[10px] pt-[10px] border-t border-dashed text-[12.5px]" style={{ borderColor: "var(--border-faint)" }}>
      {otherEntries.map(([k, v]) => (
        <div key={k} className="grid grid-cols-[130px_1fr] gap-3 py-1">
          <span
            className="text-[11px] tracking-wide"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
          >
            {_KEY_LABELS[k] ?? k}
          </span>
          <span
            className="text-[12px] break-all"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: _valueColor(k, v) }}
          >
            {_renderValue(k, v)}
          </span>
        </div>
      ))}

      {codeEntries.map(([k, v]) => (
        <div key={k} className="mt-[10px]">
          <div
            className="text-[10px] tracking-wider uppercase mb-1"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
          >
            {k === "patched_sparql" ? "注入后 SPARQL" : k === "obac_pattern_preview" ? "OBAC 注入片段" : k}
          </div>
          <pre>{v}</pre>
        </div>
      ))}
    </div>
  );
}

function Stat({ num, label }: { num: number | string; label: string }) {
  return (
    <span>
      <span style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-primary)", fontWeight: 600 }}>{num}</span>
      <span
        className="ml-[6px] text-[11px]"
        style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
      >
        {label}
      </span>
    </span>
  );
}

function circled(n: number): string {
  // ① ② ③ ... 圆圈数字
  const map = ["", "①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨", "⑩"];
  return map[n] ?? String(n);
}

"use client";

/** 后端 patch_sparql 默认 mask token；可视为前端识别的硬约定。 */
const MASK_PATTERN = /^[●·*]{2,}$/;

/** 判断单元格值是否是 OBAC 脱敏后的 mask 标记。 */
export function isMaskedValue(v: string | null | undefined): boolean {
  if (!v) return false;
  return MASK_PATTERN.test(v.trim());
}

interface MaskCellProps {
  value: string | null | undefined;
  /** 触发 hover 时显示的提示，默认 "OBAC canView 拒绝"。 */
  reason?: string;
}

/**
 * 渲染一个 OBAC 脱敏单元格：
 *   ●●●●  [canView 拒绝]
 *
 * 配色与 mockup §10.2 OBAC 步骤的 rose tone 一致。
 */
export function MaskCell({ value, reason }: MaskCellProps) {
  return (
    <span
      className="inline-flex items-center gap-2"
      title={reason ?? "OBAC canView 拒绝 · 当前角色无此字段访问权"}
    >
      <span
        className="font-mono tracking-[0.2em]"
        style={{ color: "var(--text-faint)" }}
      >
        {value || "●●●●"}
      </span>
      <span
        className="px-2 py-[2px] rounded-full text-[10.5px] inline-flex items-center gap-1"
        style={{
          background: "rgba(251,113,133,0.10)",
          color: "#FB7185",
          border: "1px solid rgba(251,113,133,0.25)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        <span className="inline-block w-[5px] h-[5px] rounded-full" style={{ background: "#FB7185" }} />
        canView 拒绝
      </span>
    </span>
  );
}

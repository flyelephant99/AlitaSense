"use client";

import { useEffect, useState } from "react";

import { type HealthResponse, health } from "@/lib/api";

import UserSwitcher from "./UserSwitcher";

export default function TopBar() {
  const [info, setInfo] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    health()
      .then((h) => {
        if (mounted) {
          setInfo(h);
          setLoading(false);
        }
      })
      .catch(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, []);

  return (
    <header
      className="h-[52px] sticky top-0 z-40 px-7 flex items-center gap-[14px] border-b backdrop-blur-[20px]"
      style={{
        background: "rgba(6,7,13,0.80)",
        borderColor: "var(--border-faint)",
      }}
    >
      <div className="flex flex-col leading-tight">
        <div
          className="text-[11px] tracking-wide"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
        >
          问数 · 当前会话
        </div>
        <div className="text-sm font-semibold mt-[3px]" style={{ color: "var(--text-primary)" }}>
          蓝象基础信息查询
        </div>
      </div>

      <div className="ml-auto flex items-center gap-3">
        <StatusChip
          label={loading ? "..." : info?.ontop ?? "unknown"}
          tone={info?.ontop === "online" ? "good" : info ? "warn" : "muted"}
          prefix="ONTOP"
        />
        <StatusChip
          label={info?.llm ?? "—"}
          tone="info"
          prefix="LLM"
          dotColor="#E879F9"
        />
        <UserSwitcher />
      </div>
    </header>
  );
}

function StatusChip({
  label,
  tone,
  prefix,
  dotColor,
}: {
  label: string;
  tone: "good" | "warn" | "muted" | "info";
  prefix: string;
  dotColor?: string;
}) {
  const dot = dotColor ?? (tone === "good" ? "#34D399" : tone === "warn" ? "#FB7185" : "#6B7385");
  return (
    <div
      className="inline-flex items-center gap-2 px-3 py-[6px] rounded-full"
      style={{
        background: "rgba(77,214,255,0.06)",
        border: "1px solid rgba(77,214,255,0.15)",
        fontFamily: "var(--font-jetbrains), monospace",
        fontSize: "11px",
        color: "var(--text-secondary)",
      }}
    >
      <span
        className={tone === "good" ? "animate-pulse-dot" : ""}
        style={{
          width: "6px",
          height: "6px",
          borderRadius: "50%",
          background: dot,
          boxShadow: `0 0 8px ${dot}`,
        }}
      />
      <span>
        {prefix} · {label}
      </span>
    </div>
  );
}


"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { getTheme, initThemeFromStorage, type Theme, toggleTheme } from "@/lib/theme";
import { emitSampleClick, emitNewChat } from "@/lib/api";

const NAV_ITEMS = [
  // ── Reference UI（v1 工商域演示，对外不开放，仅供内部观察）──
  { label: "问数",       icon: ChatIcon,     href: "/",          group: "ref" },
  { label: "本体",       icon: NetworkIcon,  href: "/ontology",  group: "ref" },
  { label: "智能数据管道", icon: PipelineIcon, href: "/pipeline",  group: "ref" },
  // ── 平台能力（对外开放给智能体调用）──
  { label: "权限",       icon: ShieldIcon,   href: "/admin",    group: "platform" },
  { label: "数据源",     icon: DatabaseIcon, href: "/sources",  group: "platform" },
  { label: "设置",       icon: SettingsIcon, href: "/settings", group: "platform" },
];

const HISTORY_ITEMS = [
  "蓝象基础信息查询",
  "阿里巴巴股权穿透",
  "华为高管核查",
  "字节跳动招投标记录",
  "比亚迪 top3 股东",
];

const SAMPLE_ITEMS = [
  "注册资本超 1 亿的科技公司有哪些?",
  "蓝象的最终控股母公司是谁?",
  "蓝象与阿里之间的最短股权路径?",
  "检测对外投资中的循环持股",
];

export default function Sidebar() {
  const [theme, setTheme] = useState<Theme>("dark");
  const pathname = usePathname();

  useEffect(() => {
    initThemeFromStorage();
    setTheme(getTheme());
  }, []);

  const handleToggleTheme = () => {
    setTheme(toggleTheme());
  };

  return (
    <aside
      className="w-60 flex-shrink-0 flex flex-col sticky top-0 h-screen z-10 border-r"
      style={{
        background: "var(--bg-side)",
        borderColor: "var(--border-faint)",
        backdropFilter: "blur(20px)",
        WebkitBackdropFilter: "blur(20px)",
      }}
    >
      {/* Brand */}
      <a href="#" className="flex items-center gap-3 px-[18px] py-4 border-b" style={{ borderColor: "var(--border-faint)" }}>
        <div
          className="w-[34px] h-[34px] rounded-[9px] grid place-items-center font-black text-base text-white relative"
          style={{
            background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
            boxShadow: "0 0 40px rgba(139,92,246,0.35)",
            fontFamily: "var(--font-noto-serif-sc), serif",
          }}
        >
          A
          <span
            className="absolute -inset-[2px] rounded-[11px] -z-10 blur-[10px]"
            style={{
              background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
              opacity: 0.3,
            }}
          />
        </div>
        <div className="flex flex-col leading-tight">
          <div
            className="font-semibold text-[15px] tracking-wide"
            style={{ fontFamily: "var(--font-noto-serif-sc), serif", color: "var(--text-primary)" }}
          >
            AlitaSense
          </div>
          <div
            className="text-[10px] tracking-widest mt-[3px]"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
          >
            SEMANTIC · ASK · DATA
          </div>
        </div>
      </a>

      {/* + 新对话 */}
      <button
        onClick={emitNewChat}
        className="mx-3 mt-[14px] mb-[6px] py-[10px] px-[14px] rounded-[10px] text-white font-semibold text-[13px] flex items-center justify-center gap-2 transition-all hover:-translate-y-px"
        style={{
          background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
          boxShadow: "0 0 0 1px rgba(255,255,255,0.10) inset, 0 8px 22px rgba(139,92,246,0.30)",
        }}
      >
        <PlusIcon />
        <span>新对话</span>
      </button>

      {/* Reference UI · 工商域演示 */}
      <div className="px-2 pt-[14px] pb-[6px]">
        <div
          className="px-[10px] pb-2 text-[10px] tracking-widest uppercase flex items-center gap-1.5"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
        >
          <span>参考实现 · 工商域</span>
          <span title="仅 v1 演示用。底座对外能力请走 MCP /sources /admin"
                style={{ opacity: 0.5, cursor: "help" }}>ⓘ</span>
        </div>
        <nav className="flex flex-col gap-[2px]">
          {NAV_ITEMS.filter((it) => it.group === "ref").map((item) => {
            const active = item.href === "/"
              ? pathname === "/"
              : pathname.startsWith(item.href);
            return <NavLink key={item.label} {...item} active={active} />;
          })}
        </nav>
      </div>

      {/* 平台能力 · 对外开放 */}
      <div className="px-2 pt-[10px] pb-[6px]">
        <div
          className="px-[10px] pb-2 text-[10px] tracking-widest uppercase"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
        >
          平台
        </div>
        <nav className="flex flex-col gap-[2px]">
          {NAV_ITEMS.filter((it) => it.group === "platform").map((item) => {
            const active = pathname.startsWith(item.href);
            return <NavLink key={item.label} {...item} active={active} />;
          })}
        </nav>
      </div>

      {/* 最近会话 + 示例题 */}
      <div className="px-2 pt-[14px] pb-0">
        <div
          className="px-[10px] pb-2 text-[10px] tracking-widest uppercase"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
        >
          最近会话
        </div>
      </div>
      <div className="flex-1 overflow-y-auto px-2 pb-2">
        {HISTORY_ITEMS.map((it, i) => (
          <button
            key={it}
            className="w-full text-left px-[10px] py-2 mb-[2px] rounded-[7px] text-[12.5px] truncate transition-colors"
            style={{
              color: i === 0 ? "var(--text-primary)" : "var(--text-tertiary)",
              background: i === 0 ? "rgba(77,214,255,0.06)" : "transparent",
              border: i === 0 ? "1px solid rgba(77,214,255,0.18)" : "1px solid transparent",
            }}
          >
            {it}
          </button>
        ))}

        <div
          className="px-[2px] mt-[14px] pb-2 text-[10px] tracking-widest uppercase"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
        >
          示例题
        </div>
        {SAMPLE_ITEMS.map((it) => (
          <button
            key={it}
            onClick={() => emitSampleClick(it)}
            className="w-full text-left px-[10px] py-2 mb-[2px] rounded-[7px] text-[11.5px] truncate hover:opacity-100 transition-colors"
            style={{ color: "var(--text-faint)" }}
          >
            {it}
          </button>
        ))}
      </div>

      {/* 底部主题切换 + 版本 */}
      <div
        className="p-3 border-t flex items-center justify-between gap-2"
        style={{ borderColor: "var(--border-faint)" }}
      >
        <button
          onClick={handleToggleTheme}
          className="flex-1 flex items-center justify-between px-3 py-[7px] rounded-lg text-[11.5px] font-medium transition-all"
          style={{
            background: "rgba(127,127,127,0.06)",
            border: "1px solid var(--border-faint)",
            color: "var(--text-secondary)",
          }}
        >
          <span>{theme === "dark" ? "暗黑模式" : "明亮模式"}</span>
          <span className="flex items-center gap-1">
            <MoonIcon active={theme === "dark"} />
            <SunIcon active={theme === "light"} />
          </span>
        </button>
        <span
          className="px-2 py-1 rounded-full text-[10px] tracking-wider"
          style={{
            fontFamily: "var(--font-jetbrains), monospace",
            color: "var(--text-faint)",
            background: "rgba(127,127,127,0.05)",
          }}
        >
          v1.0
        </span>
      </div>
    </aside>
  );
}

interface NavLinkProps {
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  active: boolean;
  href: string;
}

function NavLink({ label, icon: Icon, active, href }: NavLinkProps) {
  return (
    <Link
      href={href}
      className="relative flex items-center gap-[11px] px-3 py-[9px] rounded-lg text-[13px] transition-all hover:translate-x-[2px]"
      style={{
        color: active ? "#4DD6FF" : "var(--text-secondary)",
        background: active
          ? "linear-gradient(90deg, rgba(77,214,255,0.10), rgba(139,92,246,0.06))"
          : "transparent",
        border: active ? "1px solid rgba(139,92,246,0.20)" : "1px solid transparent",
      }}
    >
      {active && (
        <span
          className="absolute left-[-1px] top-[6px] bottom-[6px] w-[2px] rounded-sm"
          style={{
            background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
            boxShadow: "0 0 8px rgba(139,92,246,0.6)",
          }}
        />
      )}
      <Icon className="w-4 h-4 flex-shrink-0" />
      <span>{label}</span>
    </Link>
  );
}

/* ============================ Icons ============================ */

function PlusIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <line x1="12" y1="5" x2="12" y2="19" />
      <line x1="5" y1="12" x2="19" y2="12" />
    </svg>
  );
}

function ChatIcon({ className = "" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
      <circle cx="12" cy="10" r="0.5" fill="currentColor" />
      <circle cx="8" cy="10" r="0.5" fill="currentColor" />
      <circle cx="16" cy="10" r="0.5" fill="currentColor" />
    </svg>
  );
}

function NetworkIcon({ className = "" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="3" />
      <circle cx="5" cy="5" r="2" />
      <circle cx="19" cy="5" r="2" />
      <circle cx="5" cy="19" r="2" />
      <circle cx="19" cy="19" r="2" />
      <line x1="6.5" y1="6.5" x2="10" y2="10" />
      <line x1="17.5" y1="6.5" x2="14" y2="10" />
      <line x1="6.5" y1="17.5" x2="10" y2="14" />
      <line x1="17.5" y1="17.5" x2="14" y2="14" />
    </svg>
  );
}

function ShieldIcon({ className = "" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
    </svg>
  );
}

function PipelineIcon({ className = "" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="2" y="3" width="6" height="5" rx="1" />
      <rect x="16" y="3" width="6" height="5" rx="1" />
      <rect x="9" y="16" width="6" height="5" rx="1" />
      <path d="M5 8v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8" />
      <line x1="12" y1="13" x2="12" y2="16" />
    </svg>
  );
}

function DatabaseIcon({ className = "" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <ellipse cx="12" cy="5" rx="9" ry="3" />
      <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
      <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" />
    </svg>
  );
}

function SettingsIcon({ className = "" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  );
}

function MoonIcon({ active }: { active: boolean }) {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ color: active ? "#4DD6FF" : "var(--text-tertiary)" }}>
      <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
    </svg>
  );
}

function SunIcon({ active }: { active: boolean }) {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ color: active ? "#4DD6FF" : "var(--text-tertiary)" }}>
      <circle cx="12" cy="12" r="5" />
      <line x1="12" y1="1" x2="12" y2="3" />
      <line x1="12" y1="21" x2="12" y2="23" />
      <line x1="4.22" y1="4.22" x2="5.64" y2="5.64" />
      <line x1="18.36" y1="18.36" x2="19.78" y2="19.78" />
      <line x1="1" y1="12" x2="3" y2="12" />
      <line x1="21" y1="12" x2="23" y2="12" />
      <line x1="4.22" y1="19.78" x2="5.64" y2="18.36" />
      <line x1="18.36" y1="5.64" x2="19.78" y2="4.22" />
    </svg>
  );
}

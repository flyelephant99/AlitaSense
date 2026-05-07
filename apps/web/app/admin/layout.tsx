"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Shield, Users, Building2, BookOpen, RefreshCw } from "lucide-react";
import { adminApi, type ReloadResult } from "../../lib/api";

const NAV = [
  { href: "/admin/users", label: "用户管理", icon: Users },
  { href: "/admin/roles", label: "角色权限", icon: Shield },
  { href: "/admin/departments", label: "部门管理", icon: Building2 },
  { href: "/admin/rules", label: "SWRL 规则", icon: BookOpen },
];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [reloading, setReloading] = useState(false);
  const [reloadMsg, setReloadMsg] = useState<string | null>(null);

  async function handleReload() {
    setReloading(true);
    setReloadMsg(null);
    try {
      const r: ReloadResult = await adminApi.reload();
      setReloadMsg(`已重载：${r.users} 用户 / ${r.roles} 角色 / ${r.rules} 规则`);
    } catch (e) {
      setReloadMsg(`重载失败：${e}`);
    } finally {
      setReloading(false);
      setTimeout(() => setReloadMsg(null), 4000);
    }
  }

  return (
    <div className="min-h-screen flex flex-col" style={{ background: "var(--bg-base)" }}>
      {/* top bar */}
      <header
        className="flex items-center justify-between px-6 py-3 border-b"
        style={{ borderColor: "var(--border)", background: "var(--bg-surface)" }}
      >
        <div className="flex items-center gap-3">
          <Link href="/" className="text-sm opacity-50 hover:opacity-100 transition-opacity">
            ← 返回问数
          </Link>
          <span className="opacity-20">|</span>
          <span className="font-semibold text-sm" style={{ color: "var(--accent)" }}>
            AlitaSense 管理后台
          </span>
        </div>
        <button
          onClick={handleReload}
          disabled={reloading}
          className="flex items-center gap-2 px-3 py-1.5 rounded text-xs font-medium transition-all"
          style={{
            background: "var(--bg-elevated)",
            color: reloading ? "var(--text-muted)" : "var(--text-primary)",
            border: "1px solid var(--border)",
          }}
        >
          <RefreshCw size={13} className={reloading ? "animate-spin" : ""} />
          {reloading ? "重载中…" : "热重载配置"}
        </button>
      </header>

      {reloadMsg && (
        <div
          className="px-6 py-2 text-xs"
          style={{ background: "var(--bg-elevated)", color: "var(--accent)" }}
        >
          {reloadMsg}
        </div>
      )}

      <div className="flex flex-1">
        {/* sidebar */}
        <nav
          className="w-48 shrink-0 border-r p-4 flex flex-col gap-1"
          style={{ borderColor: "var(--border)", background: "var(--bg-surface)" }}
        >
          {NAV.map(({ href, label, icon: Icon }) => {
            const active = pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                className="flex items-center gap-2 px-3 py-2 rounded text-sm transition-all"
                style={{
                  background: active ? "var(--bg-elevated)" : "transparent",
                  color: active ? "var(--accent)" : "var(--text-secondary)",
                  fontWeight: active ? 600 : 400,
                }}
              >
                <Icon size={15} />
                {label}
              </Link>
            );
          })}
        </nav>

        {/* content */}
        <main className="flex-1 p-6 overflow-auto">{children}</main>
      </div>
    </div>
  );
}

"use client";

import { useEffect, useRef, useState } from "react";

import {
  type User,
  getCurrentUser,
  listUsers,
  setCurrentUser,
} from "@/lib/api";

export default function UserSwitcher() {
  const [users, setUsers] = useState<User[]>([]);
  const [currentUsername, setCurrentUsername] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const dropdownRef = useRef<HTMLDivElement>(null);

  // 加载用户列表
  useEffect(() => {
    let mounted = true;
    listUsers()
      .then((r) => {
        if (!mounted) return;
        setUsers(r.users);
        // 优先 localStorage 已存的；否则用后端给的 current_user / default
        const saved = getCurrentUser();
        const initial = saved ?? r.current_user ?? r.default_username;
        setCurrentUsername(initial);
        setLoading(false);
      })
      .catch(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, []);

  // 关闭：点外部
  useEffect(() => {
    if (!open) return;
    const onClickOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener("mousedown", onClickOutside);
    return () => window.removeEventListener("mousedown", onClickOutside);
  }, [open]);

  const handleSelect = (username: string) => {
    setCurrentUsername(username);
    setCurrentUser(username);
    setOpen(false);
  };

  const current = users.find((u) => u.username === currentUsername);

  if (loading) {
    return (
      <div
        className="px-3 py-[5px] rounded-full text-[12.5px]"
        style={{
          background: "rgba(127,127,127,0.05)",
          border: "1px solid var(--border-base)",
          color: "var(--text-tertiary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        加载用户...
      </div>
    );
  }

  if (users.length === 0) {
    return (
      <div
        className="px-3 py-[5px] rounded-full text-[12.5px]"
        style={{
          background: "rgba(251,113,133,0.06)",
          border: "1px solid rgba(251,113,133,0.20)",
          color: "var(--rose, #FB7185)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        OBAC 未配置
      </div>
    );
  }

  return (
    <div ref={dropdownRef} style={{ position: "relative" }}>
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-[10px] px-3 py-[5px] rounded-full transition-all hover:opacity-95"
        style={{
          background: "rgba(127,127,127,0.05)",
          border: "1px solid var(--border-base)",
        }}
      >
        <Avatar initial={current?.initial ?? "?"} />
        <span className="text-[12.5px] font-medium" style={{ color: "var(--text-primary)" }}>
          {current?.username ?? "—"}
        </span>
        <RolePill role={current?.role ?? ""} />
        <span className="text-[11px]" style={{ color: "var(--text-tertiary)" }}>
          ▾
        </span>
      </button>

      {open && (
        <div
          className="absolute right-0 top-[calc(100%+6px)] z-50 w-[300px] rounded-xl overflow-hidden"
          style={{
            background: "var(--bg-card)",
            border: "1px solid var(--border-base)",
            boxShadow: "0 12px 40px rgba(0,0,0,0.4)",
            backdropFilter: "blur(20px)",
          }}
        >
          <div
            className="px-4 py-2 text-[10px] tracking-wider uppercase"
            style={{
              fontFamily: "var(--font-jetbrains), monospace",
              color: "var(--text-tertiary)",
              borderBottom: "1px solid var(--border-faint)",
            }}
          >
            切换身份 · OBAC 立即生效
          </div>

          {users.map((u) => {
            const active = u.username === currentUsername;
            return (
              <button
                key={u.username}
                onClick={() => handleSelect(u.username)}
                className="w-full flex items-start gap-3 px-4 py-3 text-left transition-colors"
                style={{
                  background: active ? "rgba(77,214,255,0.06)" : "transparent",
                  borderBottom: "1px solid var(--border-faint)",
                }}
              >
                <Avatar initial={u.initial} />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span
                      className="text-[13px] font-semibold"
                      style={{ color: "var(--text-primary)" }}
                    >
                      {u.display_name}
                    </span>
                    <RolePill role={u.role} />
                    {u.is_default && (
                      <span
                        className="text-[10px] px-[5px] py-px rounded"
                        style={{
                          fontFamily: "var(--font-jetbrains), monospace",
                          background: "rgba(52,211,153,0.10)",
                          color: "#34D399",
                        }}
                      >
                        default
                      </span>
                    )}
                  </div>
                  <div
                    className="text-[11px] mt-1 leading-snug"
                    style={{ color: "var(--text-tertiary)" }}
                  >
                    {u.description}
                  </div>
                  <div
                    className="text-[10px] mt-[3px]"
                    style={{
                      fontFamily: "var(--font-jetbrains), monospace",
                      color: "var(--text-faint)",
                    }}
                  >
                    {u.username}
                  </div>
                </div>
                {active && (
                  <span
                    className="text-[12px] mt-1"
                    style={{ color: "#4DD6FF" }}
                  >
                    ✓
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Avatar({ initial }: { initial: string }) {
  return (
    <div
      className="w-6 h-6 rounded-full grid place-items-center text-[10px] font-bold text-white flex-shrink-0"
      style={{ background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)" }}
    >
      {initial}
    </div>
  );
}

function RolePill({ role }: { role: string }) {
  if (!role) return null;
  return (
    <span
      className="px-[6px] py-[2px] rounded text-[10px] tracking-wide"
      style={{
        fontFamily: "var(--font-jetbrains), monospace",
        color: "#8B5CF6",
        background: "rgba(139,92,246,0.12)",
      }}
    >
      {role}
    </span>
  );
}

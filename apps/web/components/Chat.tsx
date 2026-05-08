"use client";

import { useEffect, useRef, useState } from "react";

import { type ApiError, type ChatResponse, chat, onUserChange, onSampleClick, onNewChat } from "@/lib/api";

import AgentReply from "./AgentReply";
import { ErrorBubble, ThinkingBubble, UserBubble } from "./MessageBubble";

type Message =
  | { role: "user"; text: string; id: string }
  | { role: "assistant"; response: ChatResponse; id: string }
  | { role: "error"; kind: string; message: string; detail?: Record<string, unknown> | null; id: string }
  | { role: "thinking"; id: string }
  | { role: "user_switch"; username: string; id: string };

const SUGGESTS = ["最大股东?", "融资历史", "股权穿透", "行政处罚", "招投标记录", "担保关系", "对外投资"];

export default function Chat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  // 滚到底
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  // 监听 user 切换 → 在消息流插入 banner
  useEffect(() => {
    const off = onUserChange((u) => {
      if (!u) return;
      setMessages((prev) => [
        ...prev,
        { role: "user_switch", username: u, id: `s-${Date.now()}` },
      ]);
    });
    return off;
  }, []);

  // 监听侧边栏示例题点击
  useEffect(() => {
    const off = onSampleClick((text) => send(text));
    return off;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 监听新对话
  useEffect(() => {
    const off = onNewChat(() => setMessages([]));
    return off;
  }, []);

  const send = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || busy) return;

    const uid = `u-${Date.now()}`;
    const tid = `t-${Date.now()}`;
    setMessages((prev) => [...prev, { role: "user", text: trimmed, id: uid }, { role: "thinking", id: tid }]);
    setDraft("");
    setBusy(true);

    try {
      const resp = await chat({ question: trimmed });
      setMessages((prev) =>
        prev
          .filter((m) => m.id !== tid)
          .concat({ role: "assistant", response: resp, id: `a-${Date.now()}` }),
      );
    } catch (e) {
      const err = e as ApiError;
      setMessages((prev) =>
        prev
          .filter((m) => m.id !== tid)
          .concat({
            role: "error",
            kind: err.kind ?? "Error",
            message: err.error ?? String(e),
            detail: err.detail,
            id: `e-${Date.now()}`,
          }),
      );
    } finally {
      setBusy(false);
    }
  };

  const handleKey = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(draft);
    }
  };

  return (
    <div className="flex-1 flex flex-col bg-[var(--bg-void)] min-w-0">
      {/* 消息流 */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-9 pt-7">
        <div className="max-w-[1100px] mx-auto">
          {messages.length === 0 && <EmptyHero onSampleClick={(s) => send(s)} />}
          {messages.map((m) => {
            if (m.role === "user") return <UserBubble key={m.id} text={m.text} />;
            if (m.role === "thinking") return <ThinkingBubble key={m.id} />;
            if (m.role === "error") return <ErrorBubble key={m.id} kind={m.kind} message={m.message} detail={m.detail} />;
            if (m.role === "user_switch") return <UserSwitchBanner key={m.id} username={m.username} />;
            return <AgentReply key={m.id} response={m.response} />;
          })}
        </div>
      </div>

      {/* 输入区 sticky */}
      <div
        className="sticky bottom-0 z-40 px-9 pt-[22px] pb-[26px]"
        style={{
          background: "linear-gradient(180deg, transparent, var(--bg-void) 30%, var(--bg-void))",
          backdropFilter: "blur(20px)",
          WebkitBackdropFilter: "blur(20px)",
        }}
      >
        <div className="max-w-[1100px] mx-auto">
          <div className="flex flex-wrap gap-2 mb-3">
            {SUGGESTS.map((s) => (
              <button
                key={s}
                onClick={() => setDraft((d) => (d ? d : s))}
                className="px-3 py-[5px] rounded-full text-xs transition-all hover:opacity-100"
                style={{
                  background: "rgba(127,127,127,0.04)",
                  border: "1px solid var(--border-faint)",
                  color: "var(--text-secondary)",
                }}
              >
                {s}
              </button>
            ))}
          </div>

          <div
            className="flex items-end gap-[14px] py-[18px] px-5 rounded-2xl border transition-all"
            style={{
              background: "var(--bg-glass)",
              borderColor: "var(--border-base)",
              backdropFilter: "blur(20px)",
            }}
          >
            <div
              className="w-[34px] h-[34px] rounded-[9px] grid place-items-center text-white font-bold flex-shrink-0 text-[15px]"
              style={{
                background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
                boxShadow: "0 0 40px rgba(139,92,246,0.35)",
              }}
            >
              ⌘
            </div>
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={handleKey}
              rows={1}
              placeholder="问蓝象工商数据任何问题，例如：「蓝象的注册资本是多少？」"
              disabled={busy}
              className="flex-1 bg-transparent outline-none resize-none text-[14.5px] leading-snug py-[2px]"
              style={{ color: "var(--text-primary)" }}
            />
            <button
              onClick={() => send(draft)}
              disabled={!draft.trim() || busy}
              className="text-white px-[18px] py-[10px] rounded-[10px] font-semibold text-[13px] flex items-center gap-2 transition-transform hover:scale-105 disabled:opacity-50 disabled:hover:scale-100"
              style={{
                background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
                boxShadow: "0 0 0 1px rgba(255,255,255,0.10) inset, 0 4px 16px rgba(139,92,246,0.4)",
              }}
            >
              <span>{busy ? "查询中" : "发送"}</span>
              <SendIcon />
            </button>
          </div>

          <div
            className="mt-[10px] text-[10.5px] flex items-center justify-between"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-faint)" }}
          >
            <span>本体: <b style={{ color: "var(--text-tertiary)" }}>蓝象工商数据 0503</b> · LLM: <b style={{ color: "var(--text-tertiary)" }}>GPT 5.4</b></span>
            <span>结果可能含 LLM 不确定性，请以 思维链 引用为准</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function UserSwitchBanner({ username }: { username: string }) {
  return (
    <div
      className="my-3 flex items-center gap-2 px-4 py-[10px] rounded-[10px] text-[12.5px]"
      style={{
        background: "rgba(77,214,255,0.05)",
        border: "1px solid rgba(77,214,255,0.20)",
        color: "var(--text-secondary)",
      }}
    >
      <span style={{ color: "#4DD6FF" }}>●</span>
      <span>
        当前用户已切换到 <b style={{ color: "#4DD6FF", fontFamily: "var(--font-jetbrains), monospace" }}>{username}</b>
        ，后续查询将按其权限范围执行
      </span>
    </div>
  );
}

function SendIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
      <path d="M22 2 11 13" />
      <path d="M22 2l-7 20-4-9-9-4 20-7z" />
    </svg>
  );
}

function EmptyHero({ onSampleClick }: { onSampleClick: (s: string) => void }) {
  const examples = [
    "蓝象的注册资本是多少？",
    "蓝象的法定代表人是谁？",
    "比亚迪当前持股最高的前 3 名股东？",
  ];
  return (
    <div className="flex flex-col items-center justify-center min-h-[400px] py-12">
      <div
        className="text-[44px] font-black text-transparent bg-clip-text mb-3"
        style={{
          backgroundImage: "linear-gradient(135deg, #F0F3FA 0%, #A8B0C2 100%)",
          fontFamily: "var(--font-noto-serif-sc), serif",
          WebkitBackgroundClip: "text",
        }}
      >
        蓝象工商数据 · 智能问数
      </div>
      <p className="text-sm mb-8" style={{ color: "var(--text-tertiary)" }}>
        OWL 2 QL 本体驱动 · 自然语言 → SPARQL → 结果，全链路可追溯
      </p>
      <div className="flex flex-col gap-2 w-full max-w-md">
        {examples.map((q) => (
          <button
            key={q}
            onClick={() => onSampleClick(q)}
            className="text-left px-4 py-3 rounded-xl text-[13.5px] transition-all hover:translate-x-1"
            style={{
              background: "rgba(127,127,127,0.04)",
              border: "1px solid var(--border-faint)",
              color: "var(--text-secondary)",
            }}
          >
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}

"use client";

import { useState } from "react";

import type { ChatResponse } from "@/lib/api";

import ChainOfThought from "./ChainOfThought";
import PathViz, { tryParsePathResponse } from "./PathViz";
import ResultTable from "./ResultTable";

type Tab = "answer" | "chain";

export default function AgentReply({ response }: { response: ChatResponse }) {
  const [tab, setTab] = useState<Tab>("answer");

  return (
    <div className="flex gap-[14px] my-[14px] mb-7">
      {/* 头像 */}
      <div
        className="w-[38px] h-[38px] rounded-[10px] grid place-items-center text-white font-bold flex-shrink-0 mt-[2px] relative"
        style={{
          background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
          boxShadow: "0 0 40px rgba(139,92,246,0.35)",
        }}
      >
        A
        <span
          className="absolute -inset-[2px] rounded-[12px] -z-10 blur-[10px]"
          style={{
            background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
            opacity: 0.25,
          }}
        />
      </div>

      <div className="flex-1 min-w-0">
        <div
          className="rounded-2xl border overflow-hidden"
          style={{
            background: "var(--bg-glass)",
            borderColor: "var(--border-base)",
            backdropFilter: "blur(20px)",
            WebkitBackdropFilter: "blur(20px)",
          }}
        >
          {/* Tabs */}
          <div
            className="flex items-center px-[18px] gap-1 border-b"
            style={{
              borderColor: "var(--border-base)",
              background: "rgba(127,127,127,0.025)",
            }}
          >
            <TabButton active={tab === "answer"} onClick={() => setTab("answer")}>
              答案
            </TabButton>
            <TabButton active={tab === "chain"} onClick={() => setTab("chain")}>
              思维链 <span className="ml-2 text-[10px] px-[6px] py-px rounded-full" style={{
                fontFamily: "var(--font-jetbrains), monospace",
                background: tab === "chain" ? "rgba(139,92,246,0.15)" : "rgba(127,127,127,0.08)",
                color: tab === "chain" ? "#8B5CF6" : "var(--text-tertiary)",
              }}>{response.chain.length} 步</span>
            </TabButton>
            <div
              className="ml-auto pr-[6px] text-[11px] tracking-wide"
              style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
            >
              耗时 <b style={{ color: "#4DD6FF", fontWeight: 500 }}>{response.total_ms}ms</b>
              {response.answer ? " · 对话" : ` · ${response.row_count} 行`}
            </div>
          </div>

          {/* Tab content */}
          <div className="px-6 py-[22px]">
            {tab === "answer" ? (
              <AnswerView response={response} />
            ) : (
              <ChainOfThought
                chain={response.chain}
                totalMs={response.total_ms}
                llmTokens={{
                  in: response.llm_usage.prompt_tokens,
                  out: response.llm_usage.completion_tokens,
                }}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      className="relative px-[18px] py-3 text-[13px] font-medium transition-colors flex items-center gap-2"
      onClick={onClick}
      style={{
        color: active ? "var(--text-primary)" : "var(--text-tertiary)",
      }}
    >
      {children}
      {active && (
        <span
          className="absolute left-[14px] right-[14px] -bottom-px h-[2px] rounded-sm"
          style={{
            background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
            boxShadow: "0 0 8px rgba(139,92,246,0.5)",
          }}
        />
      )}
    </button>
  );
}

function AnswerView({ response }: { response: ChatResponse }) {
  if (response.answer) {
    return (
      <p className="text-[14.5px] leading-relaxed whitespace-pre-wrap" style={{ color: "var(--text-primary)" }}>
        {response.answer}
      </p>
    );
  }

  const path = tryParsePathResponse(response.columns, response.table);

  return (
    <div>
      <p className="text-[14.5px] leading-relaxed mb-4" style={{ color: "var(--text-primary)" }}>
        共找到 <b style={{ color: "#4DD6FF" }}>{response.row_count}</b> 行结果
        ，<b style={{ color: "#4DD6FF" }}>{response.columns.length}</b> 列。
      </p>
      {path && <PathViz nodes={path.nodes} edges={path.edges} />}
      <ResultTable columns={response.columns} rows={response.table} />
    </div>
  );
}

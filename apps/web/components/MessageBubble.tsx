"use client";

interface UserBubbleProps {
  text: string;
}

export function UserBubble({ text }: UserBubbleProps) {
  return (
    <div className="flex justify-end my-[18px]">
      <div
        className="max-w-[80%] py-[14px] px-5 text-[14.5px] leading-relaxed"
        style={{
          background: "linear-gradient(135deg, rgba(77,214,255,0.14), rgba(139,92,246,0.14))",
          border: "1px solid rgba(139,92,246,0.25)",
          borderRadius: "18px 18px 4px 18px",
          color: "var(--text-primary)",
          backdropFilter: "blur(10px)",
          WebkitBackdropFilter: "blur(10px)",
        }}
      >
        {text}
      </div>
    </div>
  );
}

interface ErrorBubbleProps {
  kind: string;
  message: string;
  detail?: Record<string, unknown> | null;
}

export function ErrorBubble({ kind, message, detail }: ErrorBubbleProps) {
  return (
    <div className="flex gap-[14px] my-[14px] mb-7">
      <div
        className="w-[38px] h-[38px] rounded-[10px] grid place-items-center text-white font-bold flex-shrink-0 mt-[2px]"
        style={{
          background: "linear-gradient(135deg, #FB7185, #f97316)",
          boxShadow: "0 0 20px rgba(251,113,133,0.4)",
        }}
      >
        ✗
      </div>
      <div className="flex-1 min-w-0">
        <div
          className="rounded-2xl px-5 py-4"
          style={{
            background: "rgba(251,113,133,0.06)",
            border: "1px solid rgba(251,113,133,0.30)",
          }}
        >
          <div
            className="text-[11px] tracking-wide uppercase flex items-center gap-2 mb-2"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "#FB7185" }}
          >
            <span className="animate-pulse-dot" style={{ width: 6, height: 6, borderRadius: "50%", background: "#FB7185", boxShadow: "0 0 8px #FB7185" }} />
            <span>{kind}</span>
          </div>
          <div className="text-[14px] leading-relaxed" style={{ color: "var(--text-primary)" }}>
            {message}
          </div>
          {detail && Object.keys(detail).length > 0 && (
            <pre
              className="mt-3 text-[11.5px]"
              style={{ background: "var(--bg-code)", color: "#F0F3FA" }}
            >
              {JSON.stringify(detail, null, 2)}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}

export function ThinkingBubble() {
  return (
    <div className="flex gap-[14px] my-[14px] mb-7">
      <div
        className="w-[38px] h-[38px] rounded-[10px] grid place-items-center text-white font-bold flex-shrink-0 mt-[2px]"
        style={{
          background: "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
          boxShadow: "0 0 40px rgba(139,92,246,0.35)",
        }}
      >
        A
      </div>
      <div className="flex-1 flex items-center gap-2 text-[13px]" style={{ color: "var(--text-secondary)" }}>
        <span className="inline-flex gap-1">
          <span className="animate-pulse-dot" style={{ width: 6, height: 6, borderRadius: "50%", background: "#8B5CF6" }} />
          <span className="animate-pulse-dot" style={{ width: 6, height: 6, borderRadius: "50%", background: "#4DD6FF", animationDelay: "0.15s" }} />
          <span className="animate-pulse-dot" style={{ width: 6, height: 6, borderRadius: "50%", background: "#E879F9", animationDelay: "0.3s" }} />
        </span>
        <span>思考中...</span>
      </div>
    </div>
  );
}

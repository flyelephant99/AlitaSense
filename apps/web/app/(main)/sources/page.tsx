"use client";

import { useEffect, useMemo, useState } from "react";
import {
  createSource,
  deleteSource,
  listSources,
  testSourceById,
  testSourceConfig,
  updateSource,
  type DataSource,
  type DataSourceCreate,
  type DataSourceUpdate,
  type SourceTestResult,
} from "@/lib/api";

type Mode = "list" | "new" | "edit";

interface FormState {
  name: string;
  kind: "mysql" | "postgresql";
  host: string;
  port: number;
  database: string;
  user: string;
  password: string;
  ssl: boolean;
  charset: string;
  timezone: string;
  is_default: boolean;
  description: string;
}

const EMPTY_FORM: FormState = {
  name: "",
  kind: "mysql",
  host: "",
  port: 3306,
  database: "",
  user: "",
  password: "",
  ssl: false,
  charset: "utf8mb4",
  timezone: "Asia/Shanghai",
  is_default: false,
  description: "",
};

export default function SourcesPage() {
  const [sources, setSources] = useState<DataSource[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("list");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [testResults, setTestResults] = useState<Record<string, SourceTestResult>>({});
  const [busy, setBusy] = useState(false);

  const refresh = async () => {
    try {
      const list = await listSources();
      setSources(list);
    } catch (e) {
      setError(String(e));
    }
  };

  useEffect(() => {
    setLoading(true);
    refresh().finally(() => setLoading(false));
  }, []);

  const startNew = () => {
    setForm({ ...EMPTY_FORM });
    setEditingId(null);
    setMode("new");
  };

  const startEdit = (s: DataSource) => {
    setForm({
      name: s.name,
      kind: s.kind,
      host: s.host,
      port: s.port,
      database: s.database,
      user: s.user,
      password: "",
      ssl: s.ssl,
      charset: s.charset,
      timezone: s.timezone,
      is_default: s.is_default,
      description: s.description,
    });
    setEditingId(s.id);
    setMode("edit");
  };

  const cancel = () => {
    setMode("list");
    setEditingId(null);
    setForm(EMPTY_FORM);
  };

  const save = async () => {
    setBusy(true);
    try {
      if (mode === "new") {
        await createSource(form as DataSourceCreate);
      } else if (mode === "edit" && editingId) {
        const upd: DataSourceUpdate = { ...form };
        // password "" means keep existing
        if (form.password === "") delete upd.password;
        await updateSource(editingId, upd);
      }
      await refresh();
      cancel();
    } catch (e) {
      alert(String(e));
    } finally {
      setBusy(false);
    }
  };

  const onDelete = async (s: DataSource) => {
    if (!confirm(`确认删除数据源「${s.name}」？此操作不可撤销。`)) return;
    try {
      await deleteSource(s.id);
      await refresh();
    } catch (e) {
      alert(String(e));
    }
  };

  const testExisting = async (s: DataSource) => {
    setBusy(true);
    try {
      const r = await testSourceById(s.id);
      setTestResults((prev) => ({ ...prev, [s.id]: r }));
    } finally {
      setBusy(false);
    }
  };

  const testForm = async () => {
    if (!form.password && mode === "edit") {
      alert("编辑模式下要测试连接，请填入密码（保存时留空才表示保留原值）");
      return;
    }
    setBusy(true);
    try {
      const r = await testSourceConfig({
        kind: form.kind,
        host: form.host,
        port: form.port,
        database: form.database,
        user: form.user,
        password: form.password,
        charset: form.charset,
      });
      setTestResults((prev) => ({ ...prev, _form: r }));
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <FullPageHint text="加载数据源…" />;
  }
  if (error) {
    return <FullPageHint text={error} tone="error" />;
  }

  return (
    <div className="flex flex-col flex-1 min-h-0" style={{ background: "var(--bg-void)" }}>
      <Header onNew={startNew} sourceCount={sources.length} mode={mode} />
      <div className="flex-1 overflow-y-auto">
        {mode === "list" && (
          <SourceList
            sources={sources}
            testResults={testResults}
            onTest={testExisting}
            onEdit={startEdit}
            onDelete={onDelete}
            busy={busy}
          />
        )}
        {(mode === "new" || mode === "edit") && (
          <SourceForm
            mode={mode}
            form={form}
            setForm={setForm}
            onTest={testForm}
            onSave={save}
            onCancel={cancel}
            testResult={testResults._form}
            busy={busy}
          />
        )}
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Header
// ═══════════════════════════════════════════════════════════════════════════

function Header({
  onNew, sourceCount, mode,
}: {
  onNew: () => void;
  sourceCount: number;
  mode: Mode;
}) {
  return (
    <div
      className="flex items-center gap-6 px-6 py-3.5 border-b"
      style={{
        borderColor: "var(--border-faint)",
        background: "var(--bg-side)",
        backdropFilter: "blur(8px)",
      }}
    >
      <span
        className="text-[10px] tracking-widest uppercase"
        style={{
          color: "var(--text-tertiary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        DATA SOURCES
      </span>
      <span
        className="px-2 py-[3px] rounded text-[11px]"
        style={{
          fontFamily: "var(--font-jetbrains), monospace",
          background: "rgba(77,214,255,0.10)",
          color: "#4DD6FF",
        }}
      >
        {sourceCount} 个数据源
      </span>
      <p
        className="text-[12px]"
        style={{ color: "var(--text-tertiary)" }}
      >
        管理 R2RML 映射所引用的关系数据库连接 · 密码加密存储 · 永不在 API 响应中回传
      </p>

      {mode === "list" && (
        <button
          onClick={onNew}
          className="ml-auto px-4 py-[7px] rounded text-[12.5px] font-semibold transition-transform hover:scale-105 flex items-center gap-2"
          style={{
            background: "linear-gradient(135deg,#4DD6FF 0%,#A78BFA 100%)",
            color: "#fff",
            boxShadow: "0 4px 16px rgba(139,92,246,0.32)",
          }}
        >
          <span>+</span>新建数据源
        </button>
      )}
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Source List
// ═══════════════════════════════════════════════════════════════════════════

function SourceList({
  sources, testResults, onTest, onEdit, onDelete, busy,
}: {
  sources: DataSource[];
  testResults: Record<string, SourceTestResult>;
  onTest: (s: DataSource) => void;
  onEdit: (s: DataSource) => void;
  onDelete: (s: DataSource) => void;
  busy: boolean;
}) {
  if (sources.length === 0) {
    return (
      <div className="flex items-center justify-center h-full min-h-[60vh]">
        <span
          className="text-[13px]"
          style={{
            color: "var(--text-tertiary)",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          尚无数据源 — 点击右上角「+ 新建数据源」开始
        </span>
      </div>
    );
  }
  return (
    <div className="max-w-[1200px] mx-auto px-8 py-6 space-y-3">
      {sources.map((s) => (
        <SourceCard
          key={s.id}
          source={s}
          testResult={testResults[s.id]}
          onTest={() => onTest(s)}
          onEdit={() => onEdit(s)}
          onDelete={() => onDelete(s)}
          busy={busy}
        />
      ))}
    </div>
  );
}

function SourceCard({
  source, testResult, onTest, onEdit, onDelete, busy,
}: {
  source: DataSource;
  testResult: SourceTestResult | undefined;
  onTest: () => void;
  onEdit: () => void;
  onDelete: () => void;
  busy: boolean;
}) {
  const status = testResult ? (testResult.ok ? "ok" : "err") : "idle";
  const statusColor = status === "ok" ? "#34D399" : status === "err" ? "#F472B6" : "#6b7385";
  const statusLabel = testResult
    ? testResult.ok ? `ONLINE · ${testResult.latency_ms} ms` : "ERROR"
    : "未测试";

  const connStr = `${source.kind}://${source.user}:●●●●●●●●@${source.host}:${source.port}/${source.database}`;

  return (
    <div
      className="rounded-xl p-5"
      style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
    >
      <div className="flex items-start gap-4">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-2 flex-wrap">
            <Dot color={statusColor} />
            <span
              className="text-[16px] font-semibold"
              style={{
                color: "var(--text-primary)",
                fontFamily: "var(--font-space-grotesk), sans-serif",
              }}
            >
              {source.name}
            </span>
            {source.is_default && (
              <span
                className="px-2 py-[2px] rounded text-[10px]"
                style={{
                  background: "rgba(167,139,250,0.14)",
                  color: "#A78BFA",
                  fontFamily: "var(--font-jetbrains), monospace",
                }}
              >
                默认
              </span>
            )}
            <span
              className="px-2 py-[2px] rounded text-[10px]"
              style={{
                background: "rgba(77,214,255,0.10)",
                color: "#4DD6FF",
                fontFamily: "var(--font-jetbrains), monospace",
              }}
            >
              {source.kind}
            </span>
          </div>

          <div
            className="text-[12.5px] mb-3 break-all"
            style={{
              fontFamily: "var(--font-jetbrains), monospace",
              color: "var(--text-secondary)",
            }}
          >
            {connStr}
          </div>

          <div className="flex items-center gap-3 text-[11.5px]" style={{ color: "var(--text-tertiary)" }}>
            <span style={{ color: statusColor }}>● {statusLabel}</span>
            {testResult?.ok && testResult.table_count != null && (
              <>
                <span style={{ color: "var(--text-faint)" }}>·</span>
                <span>
                  <span className="mono" style={{ color: "var(--text-primary)" }}>
                    {testResult.table_count}
                  </span>{" "}
                  张表
                </span>
              </>
            )}
            {testResult && !testResult.ok && (
              <>
                <span style={{ color: "var(--text-faint)" }}>·</span>
                <span
                  className="truncate"
                  style={{ color: "#F472B6", maxWidth: 480 }}
                  title={testResult.error || ""}
                >
                  {testResult.error}
                </span>
              </>
            )}
            {source.description && (
              <>
                <span style={{ color: "var(--text-faint)" }}>·</span>
                <span>{source.description}</span>
              </>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={onTest}
            disabled={busy}
            className="px-3 py-[6px] rounded text-[12px] disabled:opacity-50 transition-opacity hover:opacity-100"
            style={{
              background: "var(--bg-elev)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border-faint)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            测试连接
          </button>
          <button
            onClick={onEdit}
            className="px-3 py-[6px] rounded text-[12px] transition-opacity hover:opacity-100"
            style={{
              background: "var(--bg-elev)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border-faint)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            编辑
          </button>
          <button
            onClick={onDelete}
            className="w-8 h-8 grid place-items-center rounded transition-opacity hover:opacity-100 opacity-65"
            style={{
              background: "transparent",
              color: "#F472B6",
              border: "1px solid var(--border-faint)",
            }}
            title="删除"
          >
            ×
          </button>
        </div>
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Source Form (new / edit)
// ═══════════════════════════════════════════════════════════════════════════

function SourceForm({
  mode, form, setForm, onTest, onSave, onCancel, testResult, busy,
}: {
  mode: "new" | "edit";
  form: FormState;
  setForm: (f: FormState) => void;
  onTest: () => void;
  onSave: () => void;
  onCancel: () => void;
  testResult: SourceTestResult | undefined;
  busy: boolean;
}) {
  const set = <K extends keyof FormState>(k: K, v: FormState[K]) =>
    setForm({ ...form, [k]: v });

  const valid = form.name && form.host && form.database && form.user
    && (mode === "edit" || form.password);

  return (
    <div className="max-w-[820px] mx-auto px-8 py-7">
      <h2
        className="text-[22px] font-semibold mb-1"
        style={{
          color: "var(--text-primary)",
          fontFamily: "var(--font-space-grotesk), sans-serif",
        }}
      >
        {mode === "new" ? "新建数据源" : "编辑数据源"}
      </h2>
      <p
        className="text-[12.5px] mb-6"
        style={{ color: "var(--text-tertiary)" }}
      >
        {mode === "new"
          ? "填入连接信息后建议先点「测试连接」确认可达再保存"
          : "保存前请重新「测试连接」；密码留空则保留当前值"}
      </p>

      <div
        className="rounded-xl p-6 space-y-5"
        style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
      >
        <Field label="名称（人类可读）" hint="将出现在数据源列表与映射工作流中">
          <input
            value={form.name}
            onChange={(e) => set("name", e.target.value)}
            placeholder="蓝象生产数据库"
            className="w-full bg-transparent outline-none border-b text-[14px] py-1.5"
            style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)" }}
          />
        </Field>

        <div className="grid grid-cols-3 gap-4">
          <Field label="类型">
            <select
              value={form.kind}
              onChange={(e) => set("kind", e.target.value as "mysql" | "postgresql")}
              className="w-full bg-transparent outline-none border-b text-[14px] py-1.5"
              style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)" }}
            >
              <option value="mysql">MySQL</option>
              <option value="postgresql">PostgreSQL（v2）</option>
            </select>
          </Field>
          <Field label="Host">
            <input
              value={form.host}
              onChange={(e) => set("host", e.target.value)}
              placeholder="10.99.83.13"
              className="w-full bg-transparent outline-none border-b text-[14px] py-1.5 mono"
              style={{ color: "#4DD6FF", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            />
          </Field>
          <Field label="Port">
            <input
              type="number"
              value={form.port}
              onChange={(e) => set("port", Number(e.target.value) || 3306)}
              className="w-full bg-transparent outline-none border-b text-[14px] py-1.5 mono"
              style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            />
          </Field>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <Field label="Database">
            <input
              value={form.database}
              onChange={(e) => set("database", e.target.value)}
              placeholder="lanxiang"
              className="w-full bg-transparent outline-none border-b text-[14px] py-1.5 mono"
              style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            />
          </Field>
          <Field label="User">
            <input
              value={form.user}
              onChange={(e) => set("user", e.target.value)}
              placeholder="root"
              className="w-full bg-transparent outline-none border-b text-[14px] py-1.5 mono"
              style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            />
          </Field>
        </div>

        <Field
          label="Password"
          hint={mode === "edit" ? "留空则保留现有密码（API 永不回传明文）" : "保存到 sources.yaml（已 gitignore）"}
        >
          <input
            type="password"
            value={form.password}
            onChange={(e) => set("password", e.target.value)}
            placeholder={mode === "edit" ? "●●●● （留空保留原值）" : "数据库密码"}
            className="w-full bg-transparent outline-none border-b text-[14px] py-1.5 mono"
            style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
          />
        </Field>

        <div className="grid grid-cols-3 gap-4">
          <Field label="字符集">
            <input
              value={form.charset}
              onChange={(e) => set("charset", e.target.value)}
              className="w-full bg-transparent outline-none border-b text-[14px] py-1.5 mono"
              style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            />
          </Field>
          <Field label="时区">
            <input
              value={form.timezone}
              onChange={(e) => set("timezone", e.target.value)}
              className="w-full bg-transparent outline-none border-b text-[14px] py-1.5 mono"
              style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            />
          </Field>
          <Field label="选项">
            <div className="space-y-2 pt-1">
              <label className="flex items-center gap-2 text-[12.5px] cursor-pointer" style={{ color: "var(--text-secondary)" }}>
                <input
                  type="checkbox"
                  checked={form.ssl}
                  onChange={(e) => set("ssl", e.target.checked)}
                />
                SSL
              </label>
              <label className="flex items-center gap-2 text-[12.5px] cursor-pointer" style={{ color: "var(--text-secondary)" }}>
                <input
                  type="checkbox"
                  checked={form.is_default}
                  onChange={(e) => set("is_default", e.target.checked)}
                />
                设为默认
              </label>
            </div>
          </Field>
        </div>

        <Field label="备注（可选）">
          <input
            value={form.description}
            onChange={(e) => set("description", e.target.value)}
            placeholder="例如：v1 默认数据源 / staging 环境..."
            className="w-full bg-transparent outline-none border-b text-[14px] py-1.5"
            style={{ color: "var(--text-primary)", borderColor: "var(--border-faint)" }}
          />
        </Field>

        {/* test result inline */}
        {testResult && (
          <div
            className="px-4 py-3 rounded-lg flex items-center gap-3"
            style={{
              background: testResult.ok ? "rgba(52,211,153,0.06)" : "rgba(244,114,182,0.06)",
              border: `1px solid ${testResult.ok ? "rgba(52,211,153,0.30)" : "rgba(244,114,182,0.30)"}`,
            }}
          >
            <Dot color={testResult.ok ? "#34D399" : "#F472B6"} />
            {testResult.ok ? (
              <span className="text-[12.5px]" style={{ color: "#34D399" }}>
                连接成功 · {testResult.latency_ms} ms · 共发现 {testResult.table_count} 张表
              </span>
            ) : (
              <span
                className="text-[12.5px] flex-1 break-words"
                style={{ color: "#F472B6", fontFamily: "var(--font-jetbrains), monospace" }}
              >
                {testResult.error}
              </span>
            )}
          </div>
        )}

        {/* action bar */}
        <div className="flex items-center gap-2 pt-2">
          <button
            onClick={onTest}
            disabled={busy || !form.host || !form.database || !form.user}
            className="px-4 py-[7px] rounded text-[12.5px] disabled:opacity-50 transition-opacity"
            style={{
              background: "var(--bg-elev)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border-faint)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            测试连接
          </button>
          <button
            onClick={onCancel}
            disabled={busy}
            className="ml-auto px-3 py-[7px] rounded text-[12.5px] transition-opacity"
            style={{
              background: "transparent",
              color: "var(--text-tertiary)",
              border: "1px solid var(--border-faint)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            取消
          </button>
          <button
            onClick={onSave}
            disabled={busy || !valid}
            className="px-5 py-[7px] rounded text-[12.5px] font-semibold disabled:opacity-50 transition-transform hover:scale-105"
            style={{
              background: "linear-gradient(135deg,#4DD6FF 0%,#A78BFA 100%)",
              color: "#fff",
              boxShadow: "0 4px 16px rgba(139,92,246,0.32)",
            }}
          >
            {mode === "new" ? "创建" : "保存"}
          </button>
        </div>
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Helpers
// ═══════════════════════════════════════════════════════════════════════════

function Field({
  label, hint, children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <div className="flex items-baseline gap-2 mb-1">
        <span className="text-[11px]" style={{
          fontFamily: "var(--font-jetbrains), monospace",
          color: "var(--text-tertiary)",
        }}>
          {label}
        </span>
        {hint && (
          <span className="text-[11px]" style={{ color: "var(--text-faint)" }}>
            {hint}
          </span>
        )}
      </div>
      {children}
    </div>
  );
}

function Dot({ color }: { color: string }) {
  return (
    <i
      className="inline-block flex-shrink-0"
      style={{
        width: 6, height: 6, borderRadius: "50%",
        background: color, boxShadow: `0 0 8px ${color}`,
      }}
    />
  );
}

function FullPageHint({ text, tone = "info" }: { text: string; tone?: "info" | "error" }) {
  return (
    <div className="flex items-center justify-center h-full min-h-[60vh]">
      <span
        className="text-[13px]"
        style={{
          color: tone === "error" ? "#F472B6" : "var(--text-tertiary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        {text}
      </span>
    </div>
  );
}

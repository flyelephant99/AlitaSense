"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  alignTable,
  getSourceSchema,
  listSources,
  saveMappings,
  serializeMappings,
  validateMappings,
  type AlignResponse,
  type ClassCandidate,
  type DataSource,
  type POSuggestion,
  type SchemaTable,
  type SourceSchemaResponse,
  type TriplesMapInput,
  type ValidateResponse,
} from "@/lib/api";

type Phase = 1 | 2 | 3;
type AuthorTab = "visual" | "source";

interface POForm {
  // 来自 align result，加上编辑态
  column: string;
  column_type: string;
  column_comment: string;
  sample_value: string | null;
  predicate_iri: string;
  predicate_local: string;
  kind: "data" | "object";
  datatype: string | null;
  target_class: string | null;
  target_template: string | null;
  confidence: number;
  reasoning: string;
  // 编辑态
  accepted: boolean;          // Phase 2 中是否被接受
  custom_predicate?: string;  // 用户编辑过的谓词
}

// ═══════════════════════════════════════════════════════════════════════════
// Page
// ═══════════════════════════════════════════════════════════════════════════

export default function MappingWizard() {
  const router = useRouter();
  const params = useSearchParams();

  const initialSourceId = params.get("source");
  const initialTable = params.get("table");
  const initialTargetClass = params.get("target_class");

  const [phase, setPhase] = useState<Phase>(initialTable ? 2 : 1);
  const [sources, setSources] = useState<DataSource[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(initialSourceId);
  const [schema, setSchema] = useState<SourceSchemaResponse | null>(null);
  const [selectedTable, setSelectedTable] = useState<string | null>(initialTable);
  const [tableFilter, setTableFilter] = useState<"all" | "unmapped" | "mapped">("unmapped");

  const [aligning, setAligning] = useState(false);
  const [alignResult, setAlignResult] = useState<AlignResponse | null>(null);
  const [poForms, setPOForms] = useState<POForm[]>([]);
  const [activeClassIri, setActiveClassIri] = useState<string | null>(initialTargetClass);

  const [draftMappingId, setDraftMappingId] = useState<string>("");
  const [draftSubject, setDraftSubject] = useState<string>("");
  const [draftClassIri, setDraftClassIri] = useState<string | null>(null);
  const [draftClassLocal, setDraftClassLocal] = useState<string | null>(null);

  const [obdaText, setObdaText] = useState<string>("");
  const [validateResult, setValidateResult] = useState<ValidateResponse | null>(null);
  const [authorTab, setAuthorTab] = useState<AuthorTab>("visual");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 加载 sources（一次）
  useEffect(() => {
    listSources().then((list) => {
      setSources(list);
      if (!selectedSourceId && list.length > 0) {
        const def = list.find((s) => s.is_default) || list[0];
        setSelectedSourceId(def.id);
      }
    }).catch((e) => setError(String(e)));
  }, []);

  // 加载 schema（每次切换 source 时）
  useEffect(() => {
    if (!selectedSourceId) return;
    getSourceSchema(selectedSourceId)
      .then(setSchema)
      .catch((e) => setError(String(e)));
  }, [selectedSourceId]);

  // 跑 AI 推断 · 返回 true 表示成功
  const runAlign = async (table: string, targetClassIri?: string | null): Promise<boolean> => {
    if (!selectedSourceId) return false;
    setAligning(true);
    setError(null);
    try {
      const res = await alignTable({
        source_id: selectedSourceId,
        table,
        target_class_iri: targetClassIri || null,
      });
      setAlignResult(res);
      // 默认接受 conf >= 0.85 的
      setPOForms(res.po_suggestions.map((s) => ({
        ...s,
        accepted: s.confidence >= 0.85,
      })));
      setActiveClassIri(res.suggested_class?.iri || null);
      // 准备 draft
      setDraftMappingId(`${(res.suggested_class?.local || res.table).replace(/[^\w]/g, "")}-info`);
      setDraftSubject(res.subject_template);
      setDraftClassIri(res.suggested_class?.iri || null);
      setDraftClassLocal(res.suggested_class?.local || null);
      return true;
    } catch (e) {
      const msg = String(e);
      if (/connect|2003|10.99/i.test(msg)) {
        setError("数据库不可达 —— 请检查 VPN / 内网连接，或前往「数据源」测试连接");
      } else {
        setError(msg);
      }
      return false;
    } finally {
      setAligning(false);
    }
  };

  const goPhase = async (p: Phase) => {
    if (p === 2) {
      if (!selectedTable) {
        setError("请先选择一张表");
        return;
      }
      if (!alignResult || alignResult.table !== selectedTable) {
        const ok = await runAlign(selectedTable, initialTargetClass);
        if (!ok) {
          // align 失败 → 不切 phase，停在 1 让用户看清错误
          return;
        }
      }
    }
    if (p === 3) {
      await regenerateOBDA();
    }
    setPhase(p);
  };

  const regenerateOBDA = async () => {
    if (!alignResult || !selectedTable) return;
    const accepted = poForms.filter((p) => p.accepted);
    if (accepted.length === 0) {
      setError("至少接受一条 PO 建议");
      return;
    }

    const input: TriplesMapInput = {
      id: draftMappingId,
      source_table: selectedTable,
      source_columns: accepted.map((p) => p.column),
      where_conditions: alignResult.subject_column
        ? `${alignResult.subject_column} IS NOT NULL`
        : "",
      subject_template: draftSubject,
      class_iri: draftClassIri,
      class_local: draftClassLocal,
      po_pairs: accepted.map((p) => ({
        predicate_iri: p.predicate_iri,
        predicate_local: p.custom_predicate || p.predicate_local,
        kind: p.kind,
        column: p.column,
        datatype: p.datatype,
        target_template: p.target_template,
      })),
    };

    try {
      const res = await serializeMappings([input]);
      setObdaText(res.obda_text);
      // 顺手校验
      const v = await validateMappings(res.obda_text);
      setValidateResult(v);
    } catch (e) {
      setError(String(e));
    }
  };

  const onSave = async () => {
    setBusy(true);
    try {
      const res = await saveMappings(obdaText);
      if (res.ok) {
        router.push(`/pipeline?tab=workbench&select=${encodeURIComponent(draftMappingId)}&saved=1`);
      } else {
        setError("保存失败");
      }
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  if (error && phase === 1 && !sources.length) {
    return <FullPageHint text={error} tone="error" />;
  }

  return (
    <div className="flex flex-col flex-1 min-h-0" style={{ background: "var(--bg-void)" }}>
      <Header phase={phase} table={selectedTable} className_={draftClassLocal} />
      <Stepper phase={phase} onGo={goPhase} />
      {error && (
        <ErrorBanner
          message={error}
          onRetry={selectedTable ? () => runAlign(selectedTable, initialTargetClass) : null}
          onClose={() => setError(null)}
        />
      )}

      <div className="flex-1 overflow-hidden min-h-0 relative">
        {phase === 1 && (
          <Phase1Source
            sources={sources}
            selectedSourceId={selectedSourceId}
            onSelectSource={setSelectedSourceId}
            schema={schema}
            selectedTable={selectedTable}
            onSelectTable={setSelectedTable}
            tableFilter={tableFilter}
            onTableFilter={setTableFilter}
            initialTargetClass={initialTargetClass}
          />
        )}
        {phase === 2 && (
          <Phase2Align
            aligning={aligning}
            result={alignResult}
            poForms={poForms}
            setPOForms={setPOForms}
            activeClassIri={activeClassIri}
            onSelectClass={(iri) => {
              setActiveClassIri(iri);
              const c = alignResult?.alternative_classes.find((x) => x.iri === iri)
                || (alignResult?.suggested_class?.iri === iri ? alignResult.suggested_class : null);
              if (c) {
                setDraftClassIri(c.iri);
                setDraftClassLocal(c.local);
                setDraftMappingId(`${c.local}-info`);
              }
            }}
            draftSubject={draftSubject}
            onSubjectChange={setDraftSubject}
          />
        )}
        {phase === 3 && (
          <Phase3Author
            tab={authorTab}
            onTab={setAuthorTab}
            obdaText={obdaText}
            onObdaChange={setObdaText}
            poForms={poForms}
            setPOForms={setPOForms}
            draftSubject={draftSubject}
            onSubjectChange={setDraftSubject}
            draftClassLocal={draftClassLocal}
            draftMappingId={draftMappingId}
            onMappingIdChange={setDraftMappingId}
            validateResult={validateResult}
            onRegen={regenerateOBDA}
          />
        )}
      </div>

      <BottomBar
        phase={phase}
        onPrev={() => setPhase((p) => (Math.max(1, p - 1) as Phase))}
        onNext={async () => {
          if (phase === 1) await goPhase(2);
          else if (phase === 2) await goPhase(3);
        }}
        onSave={onSave}
        canNext={canAdvance(phase, selectedTable, poForms, alignResult)}
        validateResult={validateResult}
        busy={busy || aligning}
        error={error}
      />
    </div>
  );
}

function canAdvance(
  phase: Phase, selectedTable: string | null,
  poForms: POForm[], alignResult: AlignResponse | null,
): boolean {
  if (phase === 1) return !!selectedTable;
  if (phase === 2) return !!alignResult && poForms.some((p) => p.accepted);
  return false;
}

// ═══════════════════════════════════════════════════════════════════════════
// Header + Stepper
// ═══════════════════════════════════════════════════════════════════════════

function Header({
  phase, table, className_,
}: {
  phase: Phase;
  table: string | null;
  className_: string | null;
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
        style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
      >
        MAPPING AUTHOR
      </span>
      {table && (
        <>
          <span className="text-[12px]" style={{ color: "var(--text-tertiary)" }}>选中表</span>
          <span
            className="px-2 py-[3px] rounded text-[11px]"
            style={{
              background: "rgba(77,214,255,0.10)",
              color: "#4DD6FF",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            {table}
          </span>
        </>
      )}
      {className_ && phase >= 2 && (
        <>
          <span className="mono text-[10px]" style={{ color: "var(--text-faint)" }}>→</span>
          <span
            className="px-2 py-[3px] rounded text-[11px]"
            style={{
              background: "rgba(167,139,250,0.10)",
              color: "#A78BFA",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            :{className_}
          </span>
        </>
      )}
    </div>
  );
}

function Stepper({ phase, onGo }: { phase: Phase; onGo: (p: Phase) => void }) {
  const items = [
    { n: 1, title: "数据源查看", subtitle: "SOURCE" },
    { n: 2, title: "AI 智能推荐", subtitle: "ALIGN" },
    { n: 3, title: "编辑落盘", subtitle: "AUTHOR" },
  ];
  return (
    <div
      className="px-6 py-3 border-b flex items-center gap-3"
      style={{ borderColor: "var(--border-faint)", background: "var(--bg-near)" }}
    >
      <span
        className="mono text-[10px] tracking-widest"
        style={{ color: "var(--text-tertiary)" }}
      >
        WORKFLOW
      </span>
      {items.map((it, i) => {
        const isActive = it.n === phase;
        const isPast = it.n < phase;
        return (
          <div key={it.n} className="flex items-center gap-3">
            <button
              onClick={() => it.n <= phase && onGo(it.n as Phase)}
              disabled={it.n > phase}
              className="flex items-center gap-2 px-3 py-1.5 rounded-lg transition-colors disabled:opacity-40"
              style={{
                background: isActive ? "rgba(167,139,250,0.16)" : "transparent",
                border: isActive
                  ? "1px solid rgba(167,139,250,0.32)"
                  : "1px solid transparent",
              }}
            >
              <span
                className="w-6 h-6 rounded-full grid place-items-center text-[11px] font-bold"
                style={{
                  background: isActive
                    ? "#A78BFA"
                    : isPast
                      ? "rgba(52,211,153,0.18)"
                      : "rgba(127,127,127,0.10)",
                  color: isActive
                    ? "#fff"
                    : isPast
                      ? "#34D399"
                      : "var(--text-tertiary)",
                  fontFamily: "var(--font-jetbrains), monospace",
                }}
              >
                {isPast ? "✓" : it.n}
              </span>
              <div className="text-left leading-tight">
                <div className="text-[12px]" style={{ color: "var(--text-primary)" }}>{it.title}</div>
                <div
                  className="text-[10px]"
                  style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
                >
                  {it.subtitle}
                </div>
              </div>
            </button>
            {i < items.length - 1 && (
              <svg width="32" height="2" viewBox="0 0 32 2">
                <line x1="0" y1="1" x2="32" y2="1" stroke="rgba(127,127,127,0.20)" strokeWidth="1.5" />
              </svg>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Phase 1 · SOURCE
// ═══════════════════════════════════════════════════════════════════════════

function Phase1Source({
  sources, selectedSourceId, onSelectSource,
  schema, selectedTable, onSelectTable,
  tableFilter, onTableFilter, initialTargetClass,
}: {
  sources: DataSource[];
  selectedSourceId: string | null;
  onSelectSource: (id: string) => void;
  schema: SourceSchemaResponse | null;
  selectedTable: string | null;
  onSelectTable: (t: string) => void;
  tableFilter: "all" | "unmapped" | "mapped";
  onTableFilter: (f: "all" | "unmapped" | "mapped") => void;
  initialTargetClass: string | null;
}) {
  const filteredTables = useMemo(() => {
    if (!schema) return [];
    if (tableFilter === "all") return schema.tables;
    if (tableFilter === "unmapped") return schema.tables.filter((t) => !t.is_mapped);
    return schema.tables.filter((t) => t.is_mapped);
  }, [schema, tableFilter]);

  const selectedTableInfo = useMemo(
    () => schema?.tables.find((t) => t.name === selectedTable) || null,
    [schema, selectedTable],
  );

  return (
    <div className="flex h-full">
      <aside
        className="w-[440px] shrink-0 overflow-y-auto border-r"
        style={{ background: "var(--bg-side)", borderColor: "var(--border-faint)" }}
      >
        {/* Source 选择器 */}
        <div className="m-4 rounded-xl p-4"
             style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}>
          <div className="flex items-center justify-between mb-2">
            <span
              className="text-[10px] tracking-widest"
              style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
            >
              DATA SOURCE
            </span>
            <Dot color="#34D399" />
          </div>
          <select
            value={selectedSourceId || ""}
            onChange={(e) => onSelectSource(e.target.value)}
            className="w-full bg-transparent outline-none border-b text-[13px] mono py-1"
            style={{ color: "#4DD6FF", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            {sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.kind}://{s.host}/{s.database})
              </option>
            ))}
          </select>
          {schema && (
            <div className="text-[11px] mt-2" style={{ color: "var(--text-tertiary)" }}>
              {schema.total_tables} 张表 · {schema.mapped_tables} 已映射 · {schema.total_tables - schema.mapped_tables} 未映射
            </div>
          )}
        </div>

        {/* Filter chips */}
        <div className="px-4 mb-3 flex items-center gap-1.5 flex-wrap">
          <FilterChip
            active={tableFilter === "all"}
            onClick={() => onTableFilter("all")}
            color="#A78BFA"
            label={`所有 ${schema?.total_tables ?? "—"}`}
          />
          <FilterChip
            active={tableFilter === "unmapped"}
            onClick={() => onTableFilter("unmapped")}
            color="#FBBF24"
            label={`未映射 ${schema ? schema.total_tables - schema.mapped_tables : "—"}`}
          />
          <FilterChip
            active={tableFilter === "mapped"}
            onClick={() => onTableFilter("mapped")}
            color="#34D399"
            label={`已映射 ${schema?.mapped_tables ?? "—"}`}
          />
        </div>

        {/* Table list */}
        <div className="px-2 pb-4">
          {filteredTables.length === 0 && (
            <div className="px-3 py-4 text-[12px]" style={{ color: "var(--text-faint)" }}>
              暂无符合条件的表
            </div>
          )}
          {filteredTables.map((t) => (
            <button
              key={t.name}
              onClick={() => onSelectTable(t.name)}
              className="w-full text-left px-3 py-2.5 mb-1.5 rounded-lg flex items-center gap-2 transition-colors"
              style={{
                background: selectedTable === t.name ? "rgba(167,139,250,0.10)" : "var(--bg-card)",
                border: selectedTable === t.name
                  ? "1px solid rgba(167,139,250,0.32)"
                  : "1px solid var(--border-faint)",
              }}
            >
              <Dot color={t.is_mapped ? "#34D399" : "#FBBF24"} />
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span
                    className="text-[12.5px] truncate"
                    style={{
                      fontFamily: "var(--font-jetbrains), monospace",
                      color: selectedTable === t.name ? "#A78BFA" : "var(--text-primary)",
                    }}
                  >
                    {t.name}
                  </span>
                  {t.is_mapped && (
                    <span
                      className="px-1.5 py-[1px] rounded text-[10px]"
                      style={{
                        background: "rgba(52,211,153,0.10)",
                        color: "#34D399",
                        fontFamily: "var(--font-jetbrains), monospace",
                      }}
                    >
                      已映射 {t.mapping_count}
                    </span>
                  )}
                </div>
                <div className="text-[10.5px] truncate mt-0.5" style={{ color: "var(--text-tertiary)" }}>
                  {t.comment || "(无注释)"} · {humanize(t.rows)} 行 · {t.column_count} 列
                </div>
              </div>
            </button>
          ))}
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto">
        {selectedTableInfo ? (
          <TableDetail table={selectedTableInfo} initialTargetClass={initialTargetClass} />
        ) : (
          <FullPageHint text="选择左侧表查看列详情" />
        )}
      </main>
    </div>
  );
}

function TableDetail({ table, initialTargetClass }: { table: SchemaTable; initialTargetClass: string | null }) {
  return (
    <div className="max-w-[900px] mx-auto px-8 py-6">
      <div className="flex items-center gap-3 mb-1">
        <span
          className="text-[10px] tracking-widest"
          style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
        >
          SELECTED TABLE
        </span>
        <span
          className="px-2 py-[3px] rounded text-[11px]"
          style={{
            background: table.is_mapped ? "rgba(52,211,153,0.10)" : "rgba(251,191,36,0.10)",
            color: table.is_mapped ? "#34D399" : "#FBBF24",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          {table.is_mapped ? `已映射 ${table.mapping_count} 条` : "未映射"}
        </span>
      </div>
      <h2
        className="text-[24px] font-semibold mb-1"
        style={{
          color: "var(--text-primary)",
          fontFamily: "var(--font-space-grotesk), sans-serif",
        }}
      >
        {table.name}
      </h2>
      <div className="text-[12.5px] mb-5" style={{ color: "var(--text-secondary)" }}>
        {table.comment || "(无注释)"} · {humanize(table.rows)} 行 · {table.column_count} 列
        {table.primary_key && (
          <>
            {" · 主键候选 "}
            <span className="mono" style={{ color: "#4DD6FF", fontFamily: "var(--font-jetbrains), monospace" }}>
              {table.primary_key}
            </span>
          </>
        )}
      </div>

      {initialTargetClass && (
        <div
          className="mb-5 px-4 py-3 rounded-lg flex items-start gap-3"
          style={{ background: "rgba(167,139,250,0.06)", border: "1px solid rgba(167,139,250,0.20)" }}
        >
          <span style={{ color: "#A78BFA" }}>🎯</span>
          <div className="text-[12.5px]" style={{ color: "var(--text-secondary)" }}>
            来自拓扑视图的 Gap 入口 · 推断时将以
            <span
              className="mono mx-1 px-1 py-[1px] rounded"
              style={{
                background: "rgba(167,139,250,0.14)",
                color: "#A78BFA",
                fontFamily: "var(--font-jetbrains), monospace",
              }}
            >
              {initialTargetClass}
            </span>
            为目标类
          </div>
        </div>
      )}

      <div
        className="text-[10px] tracking-widest mb-2"
        style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
      >
        COLUMNS · {table.columns.length}
      </div>
      <div className="rounded-xl overflow-hidden" style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}>
        <div
          className="grid gap-2 px-4 py-2.5 border-b text-[10px] uppercase tracking-widest"
          style={{
            gridTemplateColumns: "200px 110px 1fr 100px",
            borderColor: "var(--border-faint)",
            color: "var(--text-tertiary)",
            background: "rgba(127,127,127,0.03)",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          <span>列名</span><span>类型</span><span>注释</span><span className="text-right">空值</span>
        </div>
        {table.columns.map((c, i) => (
          <div
            key={c.name}
            className="grid gap-2 px-4 py-2.5 items-center"
            style={{
              gridTemplateColumns: "200px 110px 1fr 100px",
              borderTop: i === 0 ? "none" : "1px solid var(--border-faint)",
            }}
          >
            <div className="flex items-center gap-2 min-w-0">
              {c.name === table.primary_key && (
                <span
                  className="px-1.5 py-[1px] rounded text-[10px]"
                  style={{
                    background: "rgba(167,139,250,0.10)",
                    color: "#A78BFA",
                    fontFamily: "var(--font-jetbrains), monospace",
                  }}
                >
                  PK
                </span>
              )}
              {c.name.toLowerCase().endsWith("_id") && c.name !== table.primary_key && (
                <span
                  className="px-1.5 py-[1px] rounded text-[10px]"
                  style={{
                    background: "rgba(77,214,255,0.10)",
                    color: "#4DD6FF",
                    fontFamily: "var(--font-jetbrains), monospace",
                  }}
                >
                  FK?
                </span>
              )}
              <span
                className="text-[12.5px] truncate"
                style={{
                  fontFamily: "var(--font-jetbrains), monospace",
                  color: "var(--text-primary)",
                }}
              >
                {c.name}
              </span>
            </div>
            <span
              className="text-[11px]"
              style={{ color: "#4DD6FF", fontFamily: "var(--font-jetbrains), monospace" }}
            >
              {c.type}
            </span>
            <span className="text-[12px] truncate" style={{ color: "var(--text-tertiary)" }}>
              {c.comment || "—"}
            </span>
            <span
              className="text-[10px] text-right"
              style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            >
              {c.nullable ? "可空" : "NOT NULL"}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Phase 2 · ALIGN
// ═══════════════════════════════════════════════════════════════════════════

function Phase2Align({
  aligning, result, poForms, setPOForms,
  activeClassIri, onSelectClass, draftSubject, onSubjectChange,
}: {
  aligning: boolean;
  result: AlignResponse | null;
  poForms: POForm[];
  setPOForms: (p: POForm[]) => void;
  activeClassIri: string | null;
  onSelectClass: (iri: string) => void;
  draftSubject: string;
  onSubjectChange: (s: string) => void;
}) {
  if (aligning) return <FullPageHint text="🤖 AI 智能推荐中…（启发式预筛 + 评分）" />;
  if (!result) return <FullPageHint text="未拿到推断结果" />;

  const candidates: ClassCandidate[] = result.suggested_class
    ? [result.suggested_class, ...result.alternative_classes]
    : result.alternative_classes;

  const acceptedCount = poForms.filter((p) => p.accepted).length;
  const meanConfidence = poForms.length
    ? poForms.reduce((acc, p) => acc + p.confidence, 0) / poForms.length
    : 0;

  const togglePO = (col: string) => {
    setPOForms(poForms.map((p) => p.column === col ? { ...p, accepted: !p.accepted } : p));
  };
  const acceptAllHigh = () => {
    setPOForms(poForms.map((p) => ({ ...p, accepted: p.confidence >= 0.85 })));
  };

  return (
    <div className="overflow-y-auto h-full">
      <div className="max-w-[1200px] mx-auto px-8 py-6">

        {/* Banner */}
        <div
          className="mb-6 px-4 py-3 rounded-lg flex items-center gap-3"
          style={{
            background: "linear-gradient(90deg,rgba(77,214,255,0.06),rgba(167,139,250,0.06))",
            border: "1px solid rgba(167,139,250,0.20)",
          }}
        >
          <div className="flex items-center gap-2">
            <span className="text-[18px]">🤖</span>
            <div>
              <div className="text-[12.5px]" style={{ color: "var(--text-primary)" }}>
                启发式 AI 智能推荐完成 · v1
              </div>
              <div
                className="text-[10.5px] mt-0.5"
                style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
              >
                字符相似度 + 类型兼容 · 人工 ✓/✗ 后进入下一步 · LLM 精化将在 v2 加入
              </div>
            </div>
          </div>
          <span
            className="ml-auto px-2 py-[3px] rounded text-[11px]"
            style={{
              background: meanConfidence >= 0.7 ? "rgba(52,211,153,0.10)" : "rgba(251,191,36,0.10)",
              color: meanConfidence >= 0.7 ? "#34D399" : "#FBBF24",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            置信度均值 {meanConfidence.toFixed(2)}
          </span>
        </div>

        {/* Class candidates */}
        <SectionLabel>CLASS CANDIDATES · 推断目标类</SectionLabel>
        <div className="grid grid-cols-3 gap-3 mb-6">
          {candidates.slice(0, 3).map((c) => (
            <ClassCard
              key={c.iri}
              candidate={c}
              active={activeClassIri === c.iri}
              onClick={() => onSelectClass(c.iri)}
            />
          ))}
        </div>

        {/* Subject template */}
        <div className="mb-6">
          <div className="flex items-center justify-between mb-2">
            <SectionLabel>SUBJECT MAP · 主语 IRI 模板</SectionLabel>
            <span
              className="px-2 py-[3px] rounded text-[10px]"
              style={{
                background: "rgba(127,127,127,0.05)",
                color: "var(--text-tertiary)",
                fontFamily: "var(--font-jetbrains), monospace",
              }}
            >
              可编辑
            </span>
          </div>
          <div
            className="rounded-xl px-4 py-3 flex items-center gap-2"
            style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
          >
            <input
              value={draftSubject}
              onChange={(e) => onSubjectChange(e.target.value)}
              className="flex-1 bg-transparent outline-none text-[12.5px] mono"
              style={{ color: "#4DD6FF", fontFamily: "var(--font-jetbrains), monospace" }}
            />
            {result.subject_column && (
              <span
                className="text-[10.5px] shrink-0"
                style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
              >
                主键来自 {result.subject_column}
              </span>
            )}
          </div>
        </div>

        {/* PO suggestions */}
        <div className="mb-6">
          <div className="flex items-center justify-between mb-2">
            <SectionLabel>PREDICATE-OBJECT 推断 · {poForms.length}</SectionLabel>
            <div className="flex items-center gap-2">
              <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                已确认 <b style={{ color: "#34D399" }}>{acceptedCount}</b> / {poForms.length}
              </span>
              <button
                onClick={acceptAllHigh}
                className="px-2.5 py-1 rounded text-[11px] transition-opacity hover:opacity-100"
                style={{
                  background: "rgba(52,211,153,0.14)",
                  color: "#34D399",
                  border: "1px solid rgba(52,211,153,0.34)",
                  fontFamily: "var(--font-jetbrains), monospace",
                }}
              >
                ✓ 全接受 ≥85%
              </button>
            </div>
          </div>

          <div
            className="rounded-xl overflow-hidden"
            style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
          >
            <div
              className="grid gap-2 px-4 py-2.5 border-b text-[10px] uppercase tracking-widest"
              style={{
                gridTemplateColumns: "200px 70px minmax(220px,1fr) 90px 200px 100px",
                borderColor: "var(--border-faint)",
                color: "var(--text-tertiary)",
                background: "rgba(127,127,127,0.03)",
                fontFamily: "var(--font-jetbrains), monospace",
              }}
            >
              <span>SQL Column</span>
              <span>Kind</span>
              <span className="text-center">Predicate</span>
              <span className="text-center">Conf.</span>
              <span>Sample / Range</span>
              <span className="text-right">Action</span>
            </div>
            {poForms.map((p) => (
              <PORow key={p.column} po={p} onToggle={() => togglePO(p.column)} />
            ))}
            {poForms.length === 0 && (
              <div className="px-4 py-8 text-center text-[12px]" style={{ color: "var(--text-faint)" }}>
                没有可推断的 PO（所有列都被识别为无对应属性）
              </div>
            )}
          </div>
        </div>

        {/* Reverse links */}
        {result.reverse_links.length > 0 && (
          <div className="mb-6">
            <SectionLabel>REVERSE LINK · 反向连接候选</SectionLabel>
            {result.reverse_links.map((l, i) => (
              <div
                key={i}
                className="mt-2 rounded-xl px-4 py-3 flex items-center gap-3"
                style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
              >
                <span className="mono text-[12px]" style={{ color: "#4DD6FF", fontFamily: "var(--font-jetbrains), monospace" }}>
                  :{l.from_class_local}
                </span>
                <span className="text-[11px]" style={{ color: "var(--text-faint)" }}>─</span>
                <span className="mono text-[12px]" style={{ color: "#A78BFA", fontFamily: "var(--font-jetbrains), monospace" }}>
                  :{l.predicate_local}
                </span>
                <span className="text-[11px]" style={{ color: "var(--text-faint)" }}>─►</span>
                <span className="mono text-[12px]" style={{ color: "#34D399", fontFamily: "var(--font-jetbrains), monospace" }}>
                  :{l.to_class_local}
                </span>
                <ConfidenceChip value={l.confidence} className="ml-auto" />
              </div>
            ))}
          </div>
        )}

        {/* Rejected columns */}
        {result.rejected_columns.length > 0 && (
          <div className="mb-6">
            <SectionLabel>REJECTED · {result.rejected_columns.length} 列被推断为无对应属性</SectionLabel>
            <div
              className="mt-2 rounded-xl p-4"
              style={{
                background: "var(--bg-card)",
                border: "1px dashed var(--border-base)",
              }}
            >
              <div className="flex flex-wrap gap-1.5">
                {result.rejected_columns.map((r) => (
                  <span
                    key={r.column}
                    className="px-2 py-1 rounded text-[11px]"
                    style={{
                      background: "rgba(127,127,127,0.05)",
                      color: "var(--text-tertiary)",
                      fontFamily: "var(--font-jetbrains), monospace",
                    }}
                    title={r.reason}
                  >
                    {r.column}
                  </span>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function ClassCard({
  candidate, active, onClick,
}: {
  candidate: ClassCandidate;
  active: boolean;
  onClick: () => void;
}) {
  const conf = candidate.confidence;
  const color = conf >= 0.7 ? "#34D399" : conf >= 0.4 ? "#FBBF24" : "#F472B6";
  return (
    <button
      onClick={onClick}
      className="text-left rounded-xl p-4 transition-opacity hover:opacity-100"
      style={{
        background: "var(--bg-card)",
        border: active ? "1px solid rgba(167,139,250,0.32)" : "1px solid var(--border-faint)",
        opacity: active ? 1 : 0.7,
        boxShadow: active ? "0 0 0 1px rgba(167,139,250,0.16)" : "none",
      }}
    >
      <div className="flex items-start justify-between mb-2">
        <span
          className="mono text-[12.5px]"
          style={{ color: active ? "#A78BFA" : "var(--text-primary)", fontFamily: "var(--font-jetbrains), monospace" }}
        >
          :{candidate.local}
        </span>
        <ConfidenceChip value={conf} />
      </div>
      <div
        className="text-[16px] font-semibold mb-1"
        style={{ color: "var(--text-primary)", fontFamily: "var(--font-space-grotesk), sans-serif" }}
      >
        {candidate.label || candidate.local}
      </div>
      <div
        className="rounded mb-2"
        style={{ height: 4, background: "rgba(127,127,127,0.14)" }}
      >
        <div
          style={{
            height: "100%",
            width: `${Math.round(conf * 100)}%`,
            background: color,
            borderRadius: 2,
          }}
        />
      </div>
      <p
        className="text-[11.5px] leading-snug"
        style={{ color: "var(--text-secondary)" }}
      >
        <span style={{ color: "var(--text-tertiary)" }}>推断理由：</span>
        {candidate.reasoning}
      </p>
    </button>
  );
}

function PORow({ po, onToggle }: { po: POForm; onToggle: () => void }) {
  const isObject = po.kind === "object";
  const conf = po.confidence;
  const isAccepted = po.accepted;
  return (
    <div
      className="grid gap-2 px-4 py-2.5 items-center transition-colors"
      style={{
        gridTemplateColumns: "200px 70px minmax(220px,1fr) 90px 200px 100px",
        borderTop: "1px solid var(--border-faint)",
        background: isAccepted ? "rgba(52,211,153,0.03)" : "transparent",
      }}
    >
      <div className="flex items-center gap-2 min-w-0">
        <span
          className="px-1.5 py-[1px] rounded text-[10px]"
          style={{
            background: "rgba(77,214,255,0.10)",
            color: "#4DD6FF",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          {po.column_type}
        </span>
        <span
          className="text-[12.5px] truncate"
          style={{ color: "var(--text-primary)", fontFamily: "var(--font-jetbrains), monospace" }}
        >
          {po.column}
        </span>
      </div>
      <span
        className="px-1.5 py-[1px] rounded text-[10px] text-center"
        style={{
          background: isObject ? "rgba(77,214,255,0.10)" : "rgba(52,211,153,0.10)",
          color: isObject ? "#4DD6FF" : "#34D399",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        {isObject ? "OP" : "DP"}
      </span>
      <span
        className="mono text-[12.5px] text-center truncate"
        style={{ color: "#A78BFA", fontFamily: "var(--font-jetbrains), monospace" }}
        title={po.reasoning}
      >
        :{po.predicate_local}
      </span>
      <ConfidenceChip value={conf} className="text-center" />
      <span
        className="text-[11px] truncate"
        style={{
          color: isObject ? "#A78BFA" : "var(--text-secondary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        {isObject
          ? `→ :${po.target_class || "?"}`
          : (po.sample_value ?? "—") + (po.datatype ? ` · ${po.datatype}` : "")}
      </span>
      <div className="flex items-center justify-end gap-1">
        <button
          onClick={onToggle}
          className="w-6 h-6 grid place-items-center rounded transition-colors"
          style={{
            background: isAccepted ? "rgba(52,211,153,0.16)" : "rgba(127,127,127,0.06)",
            color: isAccepted ? "#34D399" : "var(--text-tertiary)",
            border: isAccepted
              ? "1px solid rgba(52,211,153,0.34)"
              : "1px solid var(--border-faint)",
          }}
          title={isAccepted ? "已接受（点击撤回）" : "未接受（点击接受）"}
        >
          {isAccepted ? "✓" : "○"}
        </button>
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Phase 3 · AUTHOR
// ═══════════════════════════════════════════════════════════════════════════

function Phase3Author({
  tab, onTab, obdaText, onObdaChange,
  poForms, setPOForms,
  draftSubject, onSubjectChange, draftClassLocal,
  draftMappingId, onMappingIdChange,
  validateResult, onRegen,
}: {
  tab: AuthorTab;
  onTab: (t: AuthorTab) => void;
  obdaText: string;
  onObdaChange: (s: string) => void;
  poForms: POForm[];
  setPOForms: (p: POForm[]) => void;
  draftSubject: string;
  onSubjectChange: (s: string) => void;
  draftClassLocal: string | null;
  draftMappingId: string;
  onMappingIdChange: (s: string) => void;
  validateResult: ValidateResponse | null;
  onRegen: () => Promise<void>;
}) {
  return (
    <div className="flex flex-col h-full">
      {/* View switch */}
      <div
        className="px-6 py-2.5 border-b flex items-center gap-3"
        style={{ borderColor: "var(--border-faint)", background: "var(--bg-near)" }}
      >
        <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>编辑映射：</span>
        <input
          value={draftMappingId}
          onChange={(e) => onMappingIdChange(e.target.value)}
          className="px-2 py-[3px] rounded text-[11px] bg-transparent outline-none border"
          style={{
            background: "rgba(167,139,250,0.10)",
            color: "#A78BFA",
            borderColor: "rgba(167,139,250,0.30)",
            fontFamily: "var(--font-jetbrains), monospace",
            minWidth: 200,
          }}
        />

        <nav
          className="ml-auto flex items-center gap-1 p-1 rounded-lg"
          style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
        >
          <AuthorTabBtn active={tab === "visual"} onClick={() => onTab("visual")}>
            ✎ Visual 工作台
          </AuthorTabBtn>
          <AuthorTabBtn active={tab === "source"} onClick={() => onTab("source")}>
            { } Source · OBDA
          </AuthorTabBtn>
        </nav>
      </div>

      {tab === "visual" ? (
        <VisualEditor
          poForms={poForms}
          setPOForms={setPOForms}
          draftSubject={draftSubject}
          onSubjectChange={onSubjectChange}
          draftClassLocal={draftClassLocal}
          onRegen={onRegen}
        />
      ) : (
        <SourceEditor obdaText={obdaText} onChange={onObdaChange} />
      )}

      {validateResult && validateResult.errors.length > 0 && (
        <div
          className="px-6 py-3 border-t"
          style={{
            borderColor: "var(--border-faint)",
            background: validateResult.ok ? "rgba(251,191,36,0.06)" : "rgba(244,114,182,0.06)",
          }}
        >
          <div className="text-[11px] mb-1" style={{ color: "var(--text-tertiary)" }}>
            校验结果（{validateResult.errors.length} 条）
          </div>
          {validateResult.errors.slice(0, 3).map((e, i) => (
            <div
              key={i}
              className="text-[12px] flex items-center gap-2"
              style={{ color: e.severity === "error" ? "#F472B6" : "#FBBF24" }}
            >
              <span className="mono" style={{ fontFamily: "var(--font-jetbrains), monospace" }}>
                [{e.severity}]
              </span>
              {e.message}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AuthorTabBtn({
  active, onClick, children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className="px-3 py-1.5 rounded-md text-[12px] transition-colors"
      style={{
        background: active ? "rgba(167,139,250,0.16)" : "transparent",
        color: active ? "#A78BFA" : "var(--text-tertiary)",
        border: active ? "1px solid rgba(167,139,250,0.32)" : "1px solid transparent",
        fontFamily: "var(--font-jetbrains), monospace",
      }}
    >
      {children}
    </button>
  );
}

function VisualEditor({
  poForms, setPOForms, draftSubject, onSubjectChange, draftClassLocal, onRegen,
}: {
  poForms: POForm[];
  setPOForms: (p: POForm[]) => void;
  draftSubject: string;
  onSubjectChange: (s: string) => void;
  draftClassLocal: string | null;
  onRegen: () => Promise<void>;
}) {
  const accepted = poForms.filter((p) => p.accepted);
  return (
    <div className="flex-1 overflow-y-auto canvas-grid">
      <div className="max-w-[1100px] mx-auto px-8 py-6">
        <div className="mb-5">
          <div
            className="text-[10px] tracking-widest mb-2"
            style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            SUBJECT MAP
          </div>
          <div
            className="rounded-xl p-4 flex items-center gap-3"
            style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
          >
            <span className="text-[11px] shrink-0" style={{ color: "var(--text-tertiary)" }}>主语模板：</span>
            <input
              value={draftSubject}
              onChange={(e) => onSubjectChange(e.target.value)}
              className="flex-1 bg-transparent outline-none border-b text-[12.5px] py-1"
              style={{ color: "#4DD6FF", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            />
            {draftClassLocal && (
              <>
                <span className="text-[11px] shrink-0" style={{ color: "var(--text-tertiary)" }}>类：</span>
                <span
                  className="mono text-[12.5px]"
                  style={{ color: "#A78BFA", fontFamily: "var(--font-jetbrains), monospace" }}
                >
                  :{draftClassLocal}
                </span>
              </>
            )}
            <button
              onClick={onRegen}
              className="ml-auto px-2.5 py-[5px] rounded text-[11px] transition-opacity"
              style={{
                background: "var(--bg-elev)",
                color: "var(--text-secondary)",
                border: "1px solid var(--border-faint)",
                fontFamily: "var(--font-jetbrains), monospace",
              }}
            >
              ↻ 重生成 OBDA
            </button>
          </div>
        </div>

        <div
          className="text-[10px] tracking-widest mb-2"
          style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
        >
          PREDICATE-OBJECT MAPS · {accepted.length}
        </div>
        <div className="rounded-xl overflow-hidden" style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}>
          <div
            className="grid gap-2 px-4 py-2.5 border-b text-[10px] uppercase tracking-widest"
            style={{
              gridTemplateColumns: "200px 70px minmax(220px,1.2fr) 160px 140px",
              borderColor: "var(--border-faint)",
              color: "var(--text-tertiary)",
              background: "rgba(127,127,127,0.03)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            <span>Column</span><span>Kind</span><span className="text-center">Predicate</span><span>Sample</span><span className="text-right">Range</span>
          </div>
          {accepted.map((p, i) => (
            <div
              key={p.column}
              className="grid gap-2 px-4 py-3 items-center"
              style={{
                gridTemplateColumns: "200px 70px minmax(220px,1.2fr) 160px 140px",
                borderTop: i === 0 ? "none" : "1px solid var(--border-faint)",
              }}
            >
              <div className="flex items-center gap-2 min-w-0">
                <span
                  className="px-1.5 py-[1px] rounded text-[10px]"
                  style={{
                    background: "rgba(77,214,255,0.10)",
                    color: "#4DD6FF",
                    fontFamily: "var(--font-jetbrains), monospace",
                  }}
                >
                  {p.column_type}
                </span>
                <span
                  className="text-[12.5px] truncate"
                  style={{ color: "var(--text-primary)", fontFamily: "var(--font-jetbrains), monospace" }}
                >
                  {p.column}
                </span>
              </div>
              <span
                className="px-1.5 py-[1px] rounded text-[10px] text-center"
                style={{
                  background: p.kind === "object" ? "rgba(77,214,255,0.10)" : "rgba(52,211,153,0.10)",
                  color: p.kind === "object" ? "#4DD6FF" : "#34D399",
                  fontFamily: "var(--font-jetbrains), monospace",
                }}
              >
                {p.kind === "object" ? "OP" : "DP"}
              </span>
              <input
                value={p.custom_predicate ?? p.predicate_local}
                onChange={(e) => {
                  setPOForms(poForms.map((x) =>
                    x.column === p.column ? { ...x, custom_predicate: e.target.value } : x,
                  ));
                }}
                className="bg-transparent outline-none border-b text-[12.5px] mono py-1 text-center"
                style={{ color: "#A78BFA", borderColor: "var(--border-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
              />
              <span
                className="text-[11px] truncate"
                style={{ color: "var(--text-secondary)", fontFamily: "var(--font-jetbrains), monospace" }}
              >
                {p.sample_value ?? "—"}
              </span>
              <span
                className="text-[11px] text-right"
                style={{
                  color: p.kind === "object" ? "#A78BFA" : "#34D399",
                  fontFamily: "var(--font-jetbrains), monospace",
                }}
              >
                {p.kind === "object" ? `→ :${p.target_class || "?"}` : (p.datatype || "xsd:string")}
              </span>
            </div>
          ))}
          {accepted.length === 0 && (
            <div className="px-4 py-8 text-center text-[12px]" style={{ color: "var(--text-faint)" }}>
              还没接受任何 PO，请回到 Phase 2 选择
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function SourceEditor({ obdaText, onChange }: { obdaText: string; onChange: (s: string) => void }) {
  return (
    <div className="flex-1 flex flex-col" style={{ background: "var(--bg-code)" }}>
      <textarea
        value={obdaText}
        onChange={(e) => onChange(e.target.value)}
        spellCheck={false}
        className="flex-1 bg-transparent outline-none p-6"
        style={{
          color: "#cae9ff",
          fontFamily: "var(--font-jetbrains), monospace",
          fontSize: "12.5px",
          lineHeight: 1.7,
          tabSize: 4,
          resize: "none",
        }}
      />
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Bottom action bar
// ═══════════════════════════════════════════════════════════════════════════

function BottomBar({
  phase, onPrev, onNext, onSave, canNext, validateResult, busy, error,
}: {
  phase: Phase;
  onPrev: () => void;
  onNext: () => void;
  onSave: () => void;
  canNext: boolean;
  validateResult: ValidateResponse | null;
  busy: boolean;
  error: string | null;
}) {
  return (
    <div
      className="px-6 py-3 border-t flex items-center gap-3"
      style={{
        borderColor: "var(--border-faint)",
        background: "var(--bg-side)",
        backdropFilter: "blur(8px)",
      }}
    >
      {phase === 3 && validateResult && (
        <span
          className="flex items-center gap-1.5 text-[11.5px]"
          style={{ color: validateResult.ok ? "#34D399" : "#F472B6" }}
        >
          <Dot color={validateResult.ok ? "#34D399" : "#F472B6"} />
          {validateResult.ok ? `校验通过 · ${validateResult.parsed_mappings} 个 mapping` : `校验失败 · ${validateResult.errors.filter((e) => e.severity === "error").length} 错误`}
        </span>
      )}
      {error && (
        <span
          className="text-[11.5px] truncate"
          style={{ color: "#F472B6", maxWidth: 480 }}
          title={error}
        >
          {error}
        </span>
      )}

      <button
        onClick={onPrev}
        disabled={phase === 1}
        className="ml-auto px-3 py-[7px] rounded text-[12px] disabled:opacity-40 transition-opacity"
        style={{
          background: "var(--bg-card)",
          color: "var(--text-tertiary)",
          border: "1px solid var(--border-faint)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        ← 上一步
      </button>

      {phase < 3 ? (
        <button
          onClick={onNext}
          disabled={!canNext || busy}
          className="px-4 py-[7px] rounded text-[12.5px] font-semibold disabled:opacity-40 transition-transform hover:scale-105"
          style={{
            background: "linear-gradient(135deg,#4DD6FF 0%,#A78BFA 100%)",
            color: "#fff",
            boxShadow: "0 4px 16px rgba(139,92,246,0.32)",
          }}
        >
          {phase === 1 ? "🤖 AI 智能推荐映射" : "进入编辑器 →"}
        </button>
      ) : (
        <button
          onClick={onSave}
          disabled={busy || (validateResult ? !validateResult.ok : false)}
          className="px-4 py-[7px] rounded text-[12.5px] font-semibold disabled:opacity-40 transition-transform hover:scale-105 flex items-center gap-2"
          style={{
            background: "linear-gradient(135deg,#34D399 0%,#A78BFA 100%)",
            color: "#fff",
            boxShadow: "0 4px 16px rgba(52,211,153,0.32)",
          }}
        >
          {busy ? "保存中…" : "✓ 保存到 mapping.obda"}
        </button>
      )}
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Helpers
// ═══════════════════════════════════════════════════════════════════════════

function FilterChip({
  active, onClick, color, label,
}: {
  active: boolean;
  onClick: () => void;
  color: string;
  label: string;
}) {
  return (
    <button
      onClick={onClick}
      className="px-2 py-[3px] rounded text-[11px] transition-colors"
      style={{
        background: active ? `${color}1f` : "transparent",
        color: active ? color : "var(--text-tertiary)",
        border: active ? `1px solid ${color}40` : "1px solid transparent",
        fontFamily: "var(--font-jetbrains), monospace",
      }}
    >
      {label}
    </button>
  );
}

function ConfidenceChip({ value, className }: { value: number; className?: string }) {
  const color = value >= 0.7 ? "#34D399" : value >= 0.4 ? "#FBBF24" : "#F472B6";
  return (
    <span
      className={`px-1.5 py-[1px] rounded text-[10px] ${className ?? ""}`}
      style={{
        background: `${color}1f`,
        color,
        border: `1px solid ${color}40`,
        fontFamily: "var(--font-jetbrains), monospace",
      }}
    >
      {Math.round(value * 100)}%
    </span>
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

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="text-[10px] tracking-widest uppercase mb-2"
      style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
    >
      {children}
    </div>
  );
}

function ErrorBanner({
  message, onRetry, onClose,
}: {
  message: string;
  onRetry: (() => void) | null;
  onClose: () => void;
}) {
  const isDbError = /数据库|connect|2003|10\.99/i.test(message);
  return (
    <div
      className="px-6 py-3 border-b flex items-center gap-3"
      style={{
        borderColor: "rgba(244,114,182,0.30)",
        background: "linear-gradient(90deg,rgba(244,114,182,0.10),rgba(167,139,250,0.05))",
      }}
    >
      <span style={{ color: "#F472B6", fontSize: 16 }}>⚠</span>
      <div className="flex-1 min-w-0">
        <div
          className="text-[12.5px]"
          style={{ color: "var(--text-primary)", fontFamily: isDbError ? "inherit" : "var(--font-jetbrains), monospace" }}
        >
          {message}
        </div>
        {isDbError && (
          <div
            className="text-[11px] mt-0.5"
            style={{ color: "var(--text-tertiary)" }}
          >
            常见原因：VPN 未连接 · MySQL 实例 down · 防火墙阻断 · 数据源密码错误
          </div>
        )}
      </div>
      <div className="flex items-center gap-2 shrink-0">
        {isDbError && (
          <a
            href="/sources"
            className="px-3 py-1.5 rounded text-[11.5px] transition-opacity hover:opacity-90"
            style={{
              background: "var(--bg-card)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border-faint)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            前往「数据源」测试 →
          </a>
        )}
        {onRetry && (
          <button
            onClick={onRetry}
            className="px-3 py-1.5 rounded text-[11.5px] transition-opacity hover:opacity-90"
            style={{
              background: "rgba(244,114,182,0.16)",
              color: "#F472B6",
              border: "1px solid rgba(244,114,182,0.34)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            ↻ 重试
          </button>
        )}
        <button
          onClick={onClose}
          className="w-7 h-7 grid place-items-center rounded text-[14px] transition-opacity hover:opacity-100 opacity-65"
          style={{ color: "var(--text-tertiary)" }}
          title="关闭"
        >
          ×
        </button>
      </div>
    </div>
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

function humanize(n: number): string {
  if (n < 1000) return String(n);
  if (n < 1_000_000) return `${(n / 1000).toFixed(1)}K`;
  return `${(n / 1_000_000).toFixed(1)}M`;
}

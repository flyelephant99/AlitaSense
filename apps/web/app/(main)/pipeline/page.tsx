"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  getPipelineTopology,
  getTriplesMap,
  listTriplesMaps,
  type CoverageStats,
  type POEntry,
  type TopologyResponse,
  type TopologyStage,
  type TriplesMapDetail,
  type TriplesMapsGroup,
  type TriplesMapSummary,
} from "@/lib/api";

type Tab = "topology" | "workbench";

// ═══════════════════════════════════════════════════════════════════════════
// Page
// ═══════════════════════════════════════════════════════════════════════════

export default function PipelinePage() {
  const params = useSearchParams();
  const initialTab = (params.get("tab") === "workbench" ? "workbench" : "topology") as Tab;
  const initialSelect = params.get("select");
  const justSaved = params.get("saved") === "1";

  const [tab, setTab] = useState<Tab>(initialTab);
  const [topology, setTopology] = useState<TopologyResponse | null>(null);
  const [groups, setGroups] = useState<TriplesMapsGroup[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");

  useEffect(() => {
    Promise.all([getPipelineTopology(), listTriplesMaps()])
      .then(([t, l]) => {
        setTopology(t);
        setGroups(l.groups);
      })
      .catch((e) => setError(String(e)))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return <FullPageHint text="加载数据管道…" />;
  }
  if (error) {
    return <FullPageHint text={error} tone="error" />;
  }

  return (
    <div
      className="flex flex-col flex-1 min-h-0 relative"
      style={{ background: "var(--bg-void)" }}
    >
      {justSaved && (
        <SavedToast id={initialSelect} />
      )}
      <Header
        topology={topology}
        groupsTotal={groups.reduce((acc, g) => acc + g.count, 0)}
        tab={tab}
        onTab={setTab}
        search={search}
        onSearch={setSearch}
      />
      <div className="flex-1 overflow-hidden min-h-0">
        {tab === "topology" && topology && (
          <TopologyView topology={topology} />
        )}
        {tab === "workbench" && (
          <WorkbenchView groups={groups} search={search} initialSelect={initialSelect} />
        )}
      </div>
    </div>
  );
}

function SavedToast({ id }: { id: string | null }) {
  const [show, setShow] = useState(true);
  useEffect(() => {
    const t = setTimeout(() => setShow(false), 5000);
    return () => clearTimeout(t);
  }, []);
  if (!show) return null;
  return (
    <div
      className="absolute top-3 left-1/2 -translate-x-1/2 z-30 px-4 py-2.5 rounded-lg flex items-center gap-3"
      style={{
        background: "linear-gradient(135deg,rgba(52,211,153,0.18),rgba(167,139,250,0.18))",
        border: "1px solid rgba(52,211,153,0.32)",
        backdropFilter: "blur(8px)",
        boxShadow: "0 4px 24px rgba(52,211,153,0.22)",
      }}
    >
      <span className="text-[14px]">✓</span>
      <div>
        <div className="text-[12.5px]" style={{ color: "var(--text-primary)" }}>
          映射已保存{id ? <> · <span className="mono" style={{ fontFamily: "var(--font-jetbrains), monospace", color: "#A78BFA" }}>{id}</span></> : null}
        </div>
        <div
          className="text-[10.5px] mt-0.5"
          style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
        >
          重启 Ontop 后 SPARQL 改写生效 · docker compose restart ontop
        </div>
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Header
// ═══════════════════════════════════════════════════════════════════════════

function Header({
  topology, groupsTotal, tab, onTab, search, onSearch,
}: {
  topology: TopologyResponse | null;
  groupsTotal: number;
  tab: Tab;
  onTab: (t: Tab) => void;
  search: string;
  onSearch: (v: string) => void;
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
        DATA PIPELINE
      </span>
      <div className="flex items-center gap-1.5">
        <BreadChip color="#4DD6FF" label={topology?.stages[0]?.subtitle || "—"} title="MySQL 数据库" />
        <Arrow />
        <BreadChip color="#A78BFA" label={topology?.stages[1]?.subtitle || "—"} title="R2RML 映射文件" />
        <Arrow />
        <BreadChip color="#34D399" label={topology?.stages[3]?.subtitle || "—"} title="本体" />
      </div>

      <nav
        className="ml-auto flex items-center gap-1 p-1 rounded-lg"
        style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
      >
        <TabBtn active={tab === "topology"} onClick={() => onTab("topology")}>数据流拓扑</TabBtn>
        <TabBtn active={tab === "workbench"} onClick={() => onTab("workbench")}>R2RML 工作台 · {groupsTotal}</TabBtn>
      </nav>

      <SearchInput value={search} onChange={onSearch} />

      <Link
        href="/pipeline/new"
        className="px-3.5 py-[7px] rounded text-[12.5px] font-semibold transition-transform hover:scale-105 flex items-center gap-1.5"
        style={{
          background: "linear-gradient(135deg,#4DD6FF 0%,#A78BFA 100%)",
          color: "#fff",
          boxShadow: "0 4px 14px rgba(139,92,246,0.30)",
        }}
      >
        <span>+</span>新建映射
      </Link>
    </div>
  );
}

function SearchInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div
      className="flex items-center gap-2 px-2.5 py-1.5 rounded-md"
      style={{
        background: "var(--bg-card)",
        border: "1px solid var(--border-faint)",
        width: 220,
      }}
    >
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
           style={{ color: "var(--text-faint)", flexShrink: 0 }}>
        <circle cx="11" cy="11" r="7" /><path d="m21 21-4.3-4.3" />
      </svg>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="搜索表名 / 类名 / mappingId…"
        className="bg-transparent outline-none text-[12px] w-full"
        style={{
          color: "var(--text-primary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      />
    </div>
  );
}

function BreadChip({ label, color, title }: { label: string; color: string; title: string }) {
  return (
    <span
      title={title}
      className="px-2 py-[3px] rounded text-[11px] mono"
      style={{
        fontFamily: "var(--font-jetbrains), monospace",
        background: `${color}1f`,
        color,
      }}
    >
      {label}
    </span>
  );
}

function Arrow() {
  return (
    <span
      className="text-[10px]"
      style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
    >
      →
    </span>
  );
}

function TabBtn({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className="px-3 py-[6px] rounded text-[12px] transition-colors"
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

// ═══════════════════════════════════════════════════════════════════════════
// Topology View
// ═══════════════════════════════════════════════════════════════════════════

function TopologyView({ topology }: { topology: TopologyResponse }) {
  const { stages, coverage, derived_views } = topology;

  return (
    <div className="canvas-grid h-full overflow-y-auto">
      <div className="max-w-[1400px] mx-auto px-8 pt-8 pb-12">

        {/* DAG */}
        <div className="mb-8">
          <SectionLabel>PIPELINE · LIVE</SectionLabel>
          <DAGSvg stages={stages} />
        </div>

        {/* Coverage 仪表板 */}
        <div className="mb-8">
          <SectionLabel>COVERAGE · 智能覆盖度</SectionLabel>
          <div className="grid grid-cols-3 gap-4">
            <ClassCoverageCard coverage={coverage} />
            <TableUsageCard coverage={coverage} />
            <DerivedViewsCard derivedViews={derived_views} />
          </div>
        </div>

        {/* Gaps */}
        {coverage.unmapped_classes.length > 0 && (
          <div>
            <div className="flex items-center justify-between mb-3">
              <SectionLabel>GAPS · 待补齐</SectionLabel>
              <span
                className="px-2 py-[3px] rounded text-[11px]"
                style={{
                  background: "rgba(251,191,36,0.10)",
                  color: "#FBBF24",
                  fontFamily: "var(--font-jetbrains), monospace",
                }}
              >
                {coverage.unmapped_classes.length} 个未映射类
              </span>
            </div>
            <div
              className="rounded-xl p-4"
              style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
            >
              <div className="flex flex-wrap gap-2">
                {coverage.unmapped_classes.slice(0, 32).map((c) => (
                  <Link
                    key={c.iri}
                    href={`/pipeline/new?target_class=${encodeURIComponent(c.iri)}`}
                    className="px-2.5 py-1 rounded-md text-[11.5px] flex items-center gap-1.5 transition-colors hover:scale-105"
                    style={{
                      fontFamily: "var(--font-jetbrains), monospace",
                      background: "rgba(127,127,127,0.06)",
                      color: "var(--text-tertiary)",
                      border: "1px dashed var(--border-base)",
                    }}
                    title={`点击 → AI 智能推荐该类的映射 · ${c.iri}`}
                  >
                    <span>{c.standard_name || c.label}</span>
                    <span className="opacity-50">🤖</span>
                  </Link>
                ))}
                {coverage.unmapped_classes.length > 32 && (
                  <span
                    className="px-1 text-[11px]"
                    style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
                  >
                    +{coverage.unmapped_classes.length - 32} 更多
                  </span>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function DAGSvg({ stages }: { stages: TopologyStage[] }) {
  // 4 stages 等距，cardW=210, gap≈100, margin=80
  const W = 1340, H = 200;
  const cardW = 210, cardH = 120;
  const gap = (W - cardW * 4 - 80) / 3;
  const xs = [40, 40 + cardW + gap, 40 + (cardW + gap) * 2, 40 + (cardW + gap) * 3];
  const cy = 100;

  const stageColors: Record<string, string> = {
    mysql: "#4DD6FF",
    r2rml: "#A78BFA",
    ontop: "#A78BFA",
    ontology: "#34D399",
  };

  const statusColors: Record<string, string> = {
    ok: "#34D399",
    warn: "#FBBF24",
    err: "#F472B6",
    idle: "#6b7385",
  };

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="block w-full">
      <defs>
        <linearGradient id="pl-flow" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="#4DD6FF" stopOpacity="0.55" />
          <stop offset="100%" stopColor="#A78BFA" stopOpacity="0.55" />
        </linearGradient>
        <marker id="pl-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
          <path d="M0,0 L10,5 L0,10 z" fill="#A78BFA" opacity="0.85" />
        </marker>
        <filter id="pl-shadow" x="-50%" y="-50%" width="200%" height="200%">
          <feDropShadow dx="0" dy="6" stdDeviation="12" floodColor="#000" floodOpacity="0.40" />
        </filter>
      </defs>

      {/* connecting flows */}
      {[0, 1, 2].map((i) => {
        const x1 = xs[i] + cardW;
        const x2 = xs[i + 1];
        return (
          <path
            key={i}
            d={`M${x1},${cy} C${x1 + 30},${cy} ${x2 - 30},${cy} ${x2},${cy}`}
            fill="none"
            stroke="url(#pl-flow)"
            strokeWidth="2"
            markerEnd="url(#pl-arrow)"
          >
            <animate
              attributeName="stroke-dasharray"
              values="0,100;4 4;4 4"
              dur="0.001s"
              fill="freeze"
            />
            <animate
              attributeName="stroke-dashoffset"
              from="0"
              to="-16"
              dur="1.2s"
              repeatCount="indefinite"
            />
          </path>
        );
      })}

      {/* stages */}
      {stages.map((s, i) => {
        const x = xs[i];
        const c = stageColors[s.key] || "#A78BFA";
        const sc = statusColors[s.status] || "#6b7385";
        return (
          <g key={s.key} filter="url(#pl-shadow)">
            <rect
              x={x}
              y={cy - cardH / 2}
              rx={14}
              ry={14}
              width={cardW}
              height={cardH}
              style={{ fill: "var(--bg-card)", stroke: c, strokeWidth: i === 1 ? 1.6 : 1 }}
            />
            {/* title */}
            <text
              x={x + 22}
              y={cy - cardH / 2 + 28}
              fontSize={13}
              fontWeight={700}
              style={{ fill: "var(--text-primary)" }}
            >
              {s.title}
            </text>
            <text
              x={x + 22}
              y={cy - cardH / 2 + 44}
              fontSize={10.5}
              fontFamily="var(--font-jetbrains), monospace"
              style={{ fill: c }}
            >
              {truncate(s.subtitle, 22)}
            </text>

            <line
              x1={x + 18}
              y1={cy - cardH / 2 + 58}
              x2={x + cardW - 18}
              y2={cy - cardH / 2 + 58}
              style={{ stroke: "var(--border-faint)" }}
            />

            {/* primary metric */}
            <text
              x={x + 22}
              y={cy - cardH / 2 + 80}
              fontSize={13}
              fontWeight={600}
              style={{ fill: "var(--text-primary)" }}
            >
              {s.primary_metric}
            </text>
            <text
              x={x + 22}
              y={cy - cardH / 2 + 80}
              dx={`${s.primary_metric.length * 8 + 6}`}
              fontSize={10.5}
              fontFamily="var(--font-jetbrains), monospace"
              style={{ fill: "var(--text-tertiary)" }}
            >
              {s.primary_label}
            </text>
            {s.secondary_metric && (
              <>
                <text
                  x={x + 110}
                  y={cy - cardH / 2 + 80}
                  fontSize={13}
                  fontWeight={600}
                  style={{ fill: "var(--text-primary)" }}
                >
                  {s.secondary_metric}
                </text>
                {s.secondary_label && (
                  <text
                    x={x + 110}
                    y={cy - cardH / 2 + 80}
                    dx={`${s.secondary_metric.length * 8 + 6}`}
                    fontSize={10.5}
                    fontFamily="var(--font-jetbrains), monospace"
                    style={{ fill: "var(--text-tertiary)" }}
                  >
                    {s.secondary_label}
                  </text>
                )}
              </>
            )}
            {/* status dot + label */}
            <circle cx={x + 28} cy={cy - cardH / 2 + 102} r={3} fill={sc} />
            <text
              x={x + 38}
              y={cy - cardH / 2 + 105}
              fontSize={9.5}
              fontFamily="var(--font-jetbrains), monospace"
              style={{ fill: sc }}
            >
              ● {s.status_label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function ClassCoverageCard({ coverage }: { coverage: CoverageStats }) {
  const ratio = coverage.classes_total > 0 ? coverage.classes_mapped / coverage.classes_total : 0;
  const pct = Math.round(ratio * 100);
  const C = 2 * Math.PI * 32; // 201
  const dashoffset = C * (1 - ratio);

  return (
    <Card>
      <div className="flex items-start justify-between mb-3">
        <div>
          <div className="text-[12px]" style={{ color: "var(--text-tertiary)" }}>类映射率</div>
          <div
            className="text-[26px] font-semibold mt-1"
            style={{
              fontFamily: "var(--font-space-grotesk), sans-serif",
              color: "var(--text-primary)",
            }}
          >
            {coverage.classes_mapped} / {coverage.classes_total}
          </div>
        </div>
        <svg width="78" height="78" viewBox="0 0 80 80">
          <circle cx="40" cy="40" r="32" stroke="rgba(167,139,250,0.10)" strokeWidth="7" fill="none" />
          <circle
            cx="40" cy="40" r="32"
            stroke="#A78BFA" strokeWidth="7" fill="none" strokeLinecap="round"
            strokeDasharray={C}
            strokeDashoffset={dashoffset}
            transform="rotate(-90 40 40)"
          />
          <text x="40" y="44" textAnchor="middle" fontSize="14" fontWeight="700" fill="#A78BFA">
            {pct}%
          </text>
        </svg>
      </div>
      <div className="text-[11.5px] flex items-center gap-3" style={{ color: "var(--text-secondary)" }}>
        <span className="flex items-center gap-1.5"><Dot color="#34D399" />已映射 {coverage.classes_mapped}</span>
        <span className="flex items-center gap-1.5"><Dot color="#6b7385" />未映射 {coverage.classes_total - coverage.classes_mapped}</span>
      </div>
    </Card>
  );
}

function TableUsageCard({ coverage }: { coverage: CoverageStats }) {
  const used = coverage.tables_used;
  const total = coverage.tables_total || used;
  const pct = total > 0 ? Math.round((used / total) * 100) : 0;
  const segments = total > 0 ? Array.from({ length: total }, (_, i) => i < used) : [];

  return (
    <Card>
      <div className="flex items-start justify-between mb-3">
        <div>
          <div className="text-[12px]" style={{ color: "var(--text-tertiary)" }}>表使用率</div>
          <div
            className="text-[26px] font-semibold mt-1"
            style={{
              fontFamily: "var(--font-space-grotesk), sans-serif",
              color: "var(--text-primary)",
            }}
          >
            {used} / {total}
          </div>
        </div>
        <span
          className="px-2 py-[3px] rounded text-[11px]"
          style={{
            background: "rgba(77,214,255,0.10)",
            color: "#4DD6FF",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          {pct}%
        </span>
      </div>
      <div className="flex gap-1.5 h-3 mb-3">
        {segments.length > 0
          ? segments.map((on, i) => (
              <div
                key={i}
                className="flex-1 rounded-sm"
                style={{
                  background: on ? "#4DD6FF" : "rgba(127,127,127,0.18)",
                  opacity: on ? 0.85 : 1,
                }}
              />
            ))
          : <div className="flex-1 rounded-sm" style={{ background: "rgba(127,127,127,0.10)" }} />
        }
      </div>
      <div className="text-[11.5px]" style={{ color: "var(--text-secondary)" }}>
        {coverage.unused_tables.length > 0 ? (
          <>
            <span style={{ color: "var(--text-tertiary)" }}>闲置：</span>
            <span className="mono" style={{ fontFamily: "var(--font-jetbrains), monospace" }}>
              {coverage.unused_tables.slice(0, 3).join(" · ")}
              {coverage.unused_tables.length > 3 && ` +${coverage.unused_tables.length - 3}`}
            </span>
          </>
        ) : (
          <span style={{ color: "var(--text-tertiary)" }}>所有声明的表都已使用</span>
        )}
      </div>
    </Card>
  );
}

function DerivedViewsCard({ derivedViews }: { derivedViews: { name: string }[] }) {
  return (
    <Card>
      <div className="flex items-start justify-between mb-3">
        <div>
          <div className="text-[12px]" style={{ color: "var(--text-tertiary)" }}>派生属性视图</div>
          <div
            className="text-[26px] font-semibold mt-1"
            style={{
              fontFamily: "var(--font-space-grotesk), sans-serif",
              color: "var(--text-primary)",
            }}
          >
            {derivedViews.length}
          </div>
        </div>
        <span
          className="px-2 py-[3px] rounded text-[11px]"
          style={{
            background: "rgba(52,211,153,0.10)",
            color: "#34D399",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          OBAC + 穿透
        </span>
      </div>
      <div className="space-y-1.5">
        {derivedViews.slice(0, 4).map((v) => (
          <div
            key={v.name}
            className="flex items-center justify-between text-[11.5px]"
            style={{ color: "var(--text-secondary)" }}
          >
            <span
              className="mono truncate"
              style={{ color: "#34D399", fontFamily: "var(--font-jetbrains), monospace" }}
            >
              {v.name}
            </span>
            <Dot color="#34D399" />
          </div>
        ))}
        {derivedViews.length > 4 && (
          <div className="text-[10px]" style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}>
            +{derivedViews.length - 4} 更多
          </div>
        )}
      </div>
    </Card>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Workbench View
// ═══════════════════════════════════════════════════════════════════════════

function WorkbenchView({
  groups, search, initialSelect,
}: {
  groups: TriplesMapsGroup[];
  search: string;
  initialSelect?: string | null;
}) {
  const allMappings = useMemo(
    () => groups.flatMap((g) => g.mappings),
    [groups],
  );
  const initial = (initialSelect && allMappings.some((m) => m.id === initialSelect))
    ? initialSelect
    : (allMappings[0]?.id ?? null);
  const [selected, setSelected] = useState<string | null>(initial);
  const [detail, setDetail] = useState<TriplesMapDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    if (!selected) return;
    setLoadingDetail(true);
    setDetailError(null);
    getTriplesMap(selected)
      .then(setDetail)
      .catch((e) => setDetailError(String(e)))
      .finally(() => setLoadingDetail(false));
  }, [selected]);

  const filteredGroups = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return groups;
    return groups
      .map((g) => ({
        ...g,
        mappings: g.mappings.filter(
          (m) =>
            m.id.toLowerCase().includes(q)
            || m.source_table.toLowerCase().includes(q)
            || (m.primary_class_local || "").toLowerCase().includes(q),
        ),
      }))
      .filter((g) => g.mappings.length > 0);
  }, [groups, search]);

  return (
    <div className="flex h-full">
      <aside
        className="w-[300px] shrink-0 overflow-y-auto border-r"
        style={{ background: "var(--bg-side)", borderColor: "var(--border-faint)" }}
      >
        <MappingList groups={filteredGroups} selected={selected} onSelect={setSelected} />
      </aside>
      <main className="flex-1 overflow-y-auto canvas-grid">
        {loadingDetail ? (
          <FullPageHint text="加载映射详情…" />
        ) : detailError ? (
          <FullPageHint text={detailError} tone="error" />
        ) : detail ? (
          <MappingDetail detail={detail} />
        ) : (
          <FullPageHint text="选择左侧映射查看详情" />
        )}
      </main>
    </div>
  );
}

function MappingList({
  groups, selected, onSelect,
}: {
  groups: TriplesMapsGroup[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <>
      <div
        className="px-4 py-3 border-b sticky top-0 z-10 flex items-center justify-between"
        style={{ background: "var(--bg-side)", borderColor: "var(--border-faint)" }}
      >
        <span
          className="text-[10px] tracking-widest"
          style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
        >
          TRIPLES MAPS
        </span>
        <span
          className="px-2 py-[3px] rounded text-[11px]"
          style={{
            background: "rgba(167,139,250,0.10)",
            color: "#A78BFA",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          {groups.reduce((acc, g) => acc + g.count, 0)}
        </span>
      </div>
      <div className="p-2">
        {groups.map((g) => (
          <MappingGroup key={g.key} group={g} selected={selected} onSelect={onSelect} />
        ))}
      </div>
    </>
  );
}

function MappingGroup({
  group, selected, onSelect,
}: {
  group: TriplesMapsGroup;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const [open, setOpen] = useState(true);
  const isDerived = group.key === "derived";
  const groupColor = isDerived ? "#34D399" : "#4DD6FF";

  return (
    <div className="mb-2 border-t pt-2 first:border-0 first:pt-0" style={{ borderColor: "var(--border-faint)" }}>
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full px-2 py-1.5 flex items-center gap-2 transition-opacity hover:opacity-100 opacity-85"
        style={{ color: "var(--text-faint)" }}
      >
        <svg width="9" height="9" viewBox="0 0 8 8" fill="currentColor">
          {open ? <path d="M0 2l4 4 4-4H0z" /> : <path d="M2 0l4 4-4 4V0z" />}
        </svg>
        <span
          className="text-[11px] flex-1 text-left mono truncate"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: groupColor }}
        >
          {group.title}
        </span>
        <span
          className="text-[10px] mono"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-faint)" }}
        >
          {group.count}
        </span>
      </button>
      {open && (
        <div>
          {group.mappings.map((m) => (
            <MappingItem
              key={m.id}
              mapping={m}
              selected={selected === m.id}
              onSelect={() => onSelect(m.id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function MappingItem({
  mapping, selected, onSelect,
}: {
  mapping: TriplesMapSummary;
  selected: boolean;
  onSelect: () => void;
}) {
  const dotColor = mapping.status === "warn"
    ? "#FBBF24"
    : mapping.kind === "derived"
      ? "#34D399"
      : "#34D399";
  const sub = mapping.primary_class_local
    ? `→ ${mapping.primary_class_local}`
    : mapping.kind === "link"
      ? "(link)"
      : "—";

  return (
    <button
      onClick={onSelect}
      className="w-full px-2.5 py-2 rounded-lg flex items-center gap-2 mb-1 text-left transition-colors"
      style={{
        background: selected ? "rgba(167,139,250,0.10)" : "transparent",
        border: selected ? "1px solid rgba(167,139,250,0.32)" : "1px solid transparent",
      }}
    >
      <Dot color={dotColor} />
      <div className="flex-1 min-w-0">
        <div
          className="text-[12.5px] truncate"
          style={{ color: selected ? "#A78BFA" : "var(--text-primary)" }}
        >
          {mapping.id}
        </div>
        <div
          className="text-[10.5px] truncate"
          style={{
            fontFamily: "var(--font-jetbrains), monospace",
            color: "var(--text-tertiary)",
          }}
        >
          {sub}
        </div>
      </div>
      {mapping.po_count > 0 && (
        <span
          className="px-1.5 py-[2px] rounded text-[10px]"
          style={{
            background: "rgba(77,214,255,0.10)",
            color: "#4DD6FF",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          {mapping.po_count}
        </span>
      )}
    </button>
  );
}

function MappingDetail({ detail }: { detail: TriplesMapDetail }) {
  const allPO = detail.target_groups.flatMap((g) => g.po_pairs);
  const primaryGroup = detail.target_groups.find((g) => g.class_iri) || detail.target_groups[0];
  const subjectColumn = primaryGroup?.subject_template.match(/\{(\w+)\}/)?.[1];

  return (
    <div className="max-w-[1100px] mx-auto px-8 py-7">
      {/* Header */}
      <div className="mb-6">
        <div className="flex items-center gap-3 mb-3">
          <span
            className="text-[10px] tracking-widest"
            style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            SELECTED · TRIPLES MAP
          </span>
          <KindChip kind={detail.kind} />
          <Link
            href={`/pipeline/new?edit=${encodeURIComponent(detail.id)}`}
            className="ml-auto px-3 py-[5px] rounded text-[11.5px] flex items-center gap-1.5 transition-colors"
            style={{
              background: "rgba(167,139,250,0.10)",
              color: "#A78BFA",
              border: "1px solid rgba(167,139,250,0.30)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            <span>✎</span> 编辑
          </Link>
        </div>
        <h2
          className="text-[26px] font-semibold mb-3 leading-tight"
          style={{
            fontFamily: "var(--font-space-grotesk), sans-serif",
            color: "var(--text-primary)",
            wordBreak: "keep-all",
          }}
        >
          {detail.id}
        </h2>

        <FlowHeader detail={detail} mappedColCount={countMappedColumns(detail)} />
      </div>

      {/* Subject IRI 模板 */}
      {primaryGroup && (
        <SubjectTemplate
          template={primaryGroup.subject_template}
          source={subjectColumn || ""}
        />
      )}

      {/* PO 表 */}
      <POTable poEntries={allPO} hasSample={detail.sample_row !== null} />

      {/* 未映射列 */}
      {detail.unmapped_columns.length > 0 && (
        <UnmappedColumns columns={detail.unmapped_columns} />
      )}
    </div>
  );
}

function FlowHeader({ detail, mappedColCount }: { detail: TriplesMapDetail; mappedColCount: number }) {
  const totalCols = detail.table_meta?.column_count ?? detail.source_columns.length;
  const primaryGroup = detail.target_groups.find((g) => g.class_iri);

  return (
    <div className="flex items-center gap-3 flex-wrap">
      {/* Source */}
      <div
        className="px-3 py-2 rounded-lg"
        style={{
          background: "rgba(77,214,255,0.06)",
          border: "1px solid rgba(77,214,255,0.22)",
        }}
      >
        <div className="flex items-center gap-2 mb-0.5">
          <DBIcon />
          <span
            className="text-[12.5px] mono"
            style={{ color: "#4DD6FF", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            {detail.source_table || "(no table)"}
          </span>
        </div>
        <div
          className="text-[10.5px]"
          style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
        >
          {detail.table_meta?.rows != null
            ? `${humanize(detail.table_meta.rows)} 行 · ${totalCols} 列 · MySQL`
            : `${totalCols} 列 · MySQL`}
        </div>
      </div>

      <FlowArrow />

      {/* Target class */}
      {primaryGroup?.class_local ? (
        <div
          className="px-3 py-2 rounded-lg"
          style={{
            background: "rgba(167,139,250,0.06)",
            border: "1px solid rgba(167,139,250,0.22)",
          }}
        >
          <div className="flex items-center gap-2 mb-0.5">
            <ClassIcon />
            <span
              className="text-[12.5px] mono"
              style={{ color: "#A78BFA", fontFamily: "var(--font-jetbrains), monospace" }}
            >
              :{primaryGroup.class_local}
            </span>
          </div>
          <div
            className="text-[10.5px]"
            style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            本体类
          </div>
        </div>
      ) : (
        <div
          className="px-3 py-2 rounded-lg"
          style={{
            background: "rgba(127,127,127,0.04)",
            border: "1px dashed var(--border-base)",
          }}
        >
          <span
            className="text-[12.5px]"
            style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            (link only) — 关系连接，无类断言
          </span>
        </div>
      )}

      <span
        className="ml-auto px-2 py-[3px] rounded text-[11px]"
        style={{
          background: "rgba(167,139,250,0.10)",
          color: "#A78BFA",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        {mappedColCount} / {totalCols} 列已映射
      </span>
    </div>
  );
}

function SubjectTemplate({ template, source }: { template: string; source: string }) {
  // Render template with {column} highlighted
  const parts = template.split(/(\{\w+\})/);
  return (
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
          rr:template
        </span>
      </div>
      <div
        className="rounded-xl px-4 py-3 text-[12.5px] flex items-center gap-1 flex-wrap"
        style={{
          background: "var(--bg-card)",
          border: "1px solid var(--border-faint)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        {parts.map((p, i) =>
          p.startsWith("{") ? (
            <span
              key={i}
              className="px-1.5 py-0.5 rounded"
              style={{ background: "rgba(77,214,255,0.18)", color: "#4DD6FF" }}
            >
              {p}
            </span>
          ) : (
            <span key={i} style={{ color: "var(--text-tertiary)" }}>
              {p}
            </span>
          ),
        )}
        {source && (
          <span
            className="ml-auto text-[10px]"
            style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            → 主键来源 · {source}
          </span>
        )}
      </div>
    </div>
  );
}

function POTable({ poEntries, hasSample }: { poEntries: POEntry[]; hasSample: boolean }) {
  return (
    <div className="mb-6">
      <SectionLabel>PREDICATE-OBJECT MAPS · {poEntries.length}</SectionLabel>
      <div
        className="rounded-xl overflow-hidden mt-2"
        style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
      >
        {/* header row */}
        <div
          className="grid gap-2 px-4 py-2.5 border-b text-[10px] tracking-widest uppercase"
          style={{
            gridTemplateColumns: hasSample
              ? "minmax(220px,1fr) minmax(240px,1.2fr) 160px 160px"
              : "minmax(220px,1fr) minmax(240px,1.2fr) 200px",
            borderColor: "var(--border-faint)",
            color: "var(--text-tertiary)",
            background: "rgba(127,127,127,0.03)",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          <span>SQL Column</span>
          <span className="text-center">Predicate</span>
          {hasSample && <span>Sample</span>}
          <span className="text-right">Range / Datatype</span>
        </div>

        {poEntries.map((po, i) => (
          <PORow key={i} po={po} hasSample={hasSample} isLast={i === poEntries.length - 1} />
        ))}
      </div>
    </div>
  );
}

function PORow({ po, hasSample, isLast }: { po: POEntry; hasSample: boolean; isLast: boolean }) {
  const isObject = po.kind === "object";
  const tagColor = isObject ? "#4DD6FF" : "#34D399";

  return (
    <div
      className="grid gap-2 px-4 py-3 items-center"
      style={{
        gridTemplateColumns: hasSample
          ? "minmax(220px,1fr) minmax(240px,1.2fr) 160px 160px"
          : "minmax(220px,1fr) minmax(240px,1.2fr) 200px",
        borderBottom: isLast ? "none" : "1px solid var(--border-faint)",
      }}
    >
      {/* Column */}
      <div className="flex items-center gap-2 min-w-0">
        {po.column_type && (
          <span
            className="px-2 py-0.5 rounded text-[10px] flex-shrink-0"
            style={{
              background: "rgba(77,214,255,0.10)",
              color: "#4DD6FF",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            {po.column_type}
          </span>
        )}
        <span
          className="text-[12.5px] truncate"
          style={{
            color: "var(--text-primary)",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          {po.column || "(no col)"}
        </span>
        {po.column_comment && (
          <span
            className="text-[10px] truncate"
            style={{ color: "var(--text-faint)" }}
            title={po.column_comment}
          >
            {po.column_comment}
          </span>
        )}
      </div>

      {/* Predicate */}
      <div className="flex items-center justify-center gap-2 min-w-0">
        <span
          className="px-2 py-0.5 rounded text-[10px] flex-shrink-0"
          style={{
            background: isObject ? "rgba(77,214,255,0.10)" : "rgba(52,211,153,0.10)",
            color: tagColor,
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          {isObject ? "OP" : "DP"}
        </span>
        <span
          className="text-[12.5px] truncate"
          style={{ color: "#A78BFA", fontFamily: "var(--font-jetbrains), monospace" }}
        >
          :{po.predicate_local}
        </span>
      </div>

      {/* Sample value */}
      {hasSample && (
        <div className="min-w-0">
          {po.sample_value != null ? (
            <span
              className="text-[11.5px] truncate inline-block max-w-full"
              style={{
                color: "var(--text-secondary)",
                fontFamily: "var(--font-jetbrains), monospace",
              }}
              title={po.sample_value}
            >
              {truncate(po.sample_value, 22)}
            </span>
          ) : (
            <span className="text-[11px]" style={{ color: "var(--text-faint)" }}>—</span>
          )}
        </div>
      )}

      {/* Range / Datatype */}
      <div className="text-right">
        {isObject ? (
          <span
            className="text-[11.5px]"
            style={{ color: "#A78BFA", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            → {extractTargetClass(po.target_template)}
          </span>
        ) : (
          <span
            className="text-[11.5px]"
            style={{ color: "#34D399", fontFamily: "var(--font-jetbrains), monospace" }}
          >
            {po.datatype || "xsd:string"}
          </span>
        )}
      </div>
    </div>
  );
}

function UnmappedColumns({ columns }: { columns: string[] }) {
  return (
    <div className="mb-6">
      <SectionLabel>UNMAPPED · {columns.length} 列尚未声明谓词</SectionLabel>
      <div
        className="rounded-xl p-4 mt-2"
        style={{
          background: "var(--bg-card)",
          border: "1px dashed var(--border-base)",
        }}
      >
        <div className="flex flex-wrap gap-1.5">
          {columns.slice(0, 24).map((c) => (
            <span
              key={c}
              className="px-2 py-1 rounded text-[11px]"
              style={{
                background: "rgba(127,127,127,0.05)",
                color: "var(--text-tertiary)",
                fontFamily: "var(--font-jetbrains), monospace",
              }}
            >
              {c}
            </span>
          ))}
          {columns.length > 24 && (
            <span
              className="text-[10.5px] px-1"
              style={{ color: "var(--text-faint)", fontFamily: "var(--font-jetbrains), monospace" }}
            >
              +{columns.length - 24} 更多
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Helpers
// ═══════════════════════════════════════════════════════════════════════════

function Card({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="rounded-xl p-5"
      style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
    >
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

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="text-[10px] tracking-widest uppercase mb-3"
      style={{
        fontFamily: "var(--font-jetbrains), monospace",
        color: "var(--text-tertiary)",
      }}
    >
      {children}
    </div>
  );
}

function KindChip({ kind }: { kind: "main" | "link" | "derived" }) {
  const cfg = {
    main:    { color: "#A78BFA", label: "main · 类映射" },
    link:    { color: "#4DD6FF", label: "link · 关系连接" },
    derived: { color: "#34D399", label: "derived · 派生视图" },
  }[kind];
  return (
    <span
      className="px-2 py-[3px] rounded text-[11px] flex items-center gap-1.5"
      style={{
        background: `${cfg.color}1f`,
        color: cfg.color,
        fontFamily: "var(--font-jetbrains), monospace",
      }}
    >
      <Dot color={cfg.color} />
      {cfg.label}
    </span>
  );
}

function FlowArrow() {
  return (
    <svg width="44" height="20" viewBox="0 0 44 20" aria-hidden>
      <defs>
        <linearGradient id="fa-grad" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="#4DD6FF" stopOpacity="0.8" />
          <stop offset="100%" stopColor="#A78BFA" stopOpacity="0.8" />
        </linearGradient>
        <marker id="fa-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto">
          <path d="M0,0 L10,5 L0,10 z" fill="#A78BFA" opacity="0.85" />
        </marker>
      </defs>
      <path d="M2 10 L40 10" stroke="url(#fa-grad)" strokeWidth="1.4" fill="none" markerEnd="url(#fa-arrow)" />
    </svg>
  );
}

function DBIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#4DD6FF" strokeWidth="2" aria-hidden>
      <ellipse cx="12" cy="5" rx="9" ry="3" />
      <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
      <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" />
    </svg>
  );
}

function ClassIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#A78BFA" strokeWidth="2" aria-hidden>
      <circle cx="12" cy="12" r="3" />
      <circle cx="5" cy="5" r="2" />
      <circle cx="19" cy="5" r="2" />
    </svg>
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

function truncate(s: string, n: number) {
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}

function humanize(n: number) {
  if (n < 1000) return String(n);
  if (n < 1_000_000) return `${(n / 1000).toFixed(1)}K`;
  return `${(n / 1_000_000).toFixed(1)}M`;
}

function extractTargetClass(template: string | null): string {
  if (!template) return "?";
  // data:enterprise/{entity_id} → enterprise
  const m = template.match(/^[\w-]+:([\w-]+)/);
  return m ? m[1] : truncate(template, 16);
}

function countMappedColumns(detail: TriplesMapDetail): number {
  const cols = new Set<string>();
  for (const g of detail.target_groups) {
    for (const po of g.po_pairs) {
      if (po.column) cols.add(po.column);
    }
  }
  return cols.size;
}

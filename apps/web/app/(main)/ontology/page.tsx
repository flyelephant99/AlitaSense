"use client";

import { useEffect, useMemo, useState } from "react";
import {
  listOntologyClasses,
  listOntologyProperties,
  type OntologyClass,
  type OntologyProperty,
} from "@/lib/api";

type Tab = "tree" | "graph";

export default function OntologyPage() {
  const [classes, setClasses] = useState<OntologyClass[]>([]);
  const [properties, setProperties] = useState<OntologyProperty[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<OntologyClass | null>(null);
  const [tab, setTab] = useState<Tab>("tree");

  useEffect(() => {
    Promise.all([listOntologyClasses(), listOntologyProperties()])
      .then(([c, p]) => {
        setClasses(c.classes);
        setProperties(p.properties);
      })
      .catch((e) => setError(String(e)))
      .finally(() => setLoading(false));
  }, []);

  const classProps = useMemo(() => {
    if (!selected) return { obj: [] as OntologyProperty[], data: [] as OntologyProperty[] };
    const obj = properties.filter((p) => p.kind === "object" && p.domains.includes(selected.iri));
    const data = properties.filter((p) => p.kind === "data" && p.domains.includes(selected.iri));
    return { obj, data };
  }, [selected, properties]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full min-h-[60vh]">
        <span className="text-[13px]" style={{ color: "var(--text-tertiary)", fontFamily: "var(--font-jetbrains), monospace" }}>
          加载本体…
        </span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex items-center justify-center h-full min-h-[60vh]">
        <span className="text-[13px] text-red-400">{error}</span>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full min-h-screen" style={{ background: "var(--bg-void)" }}>
      {/* Header */}
      <div
        className="flex items-center justify-between px-6 py-4 border-b"
        style={{ borderColor: "var(--border-faint)", background: "var(--bg-side)" }}
      >
        <div className="flex items-center gap-4">
          <span
            className="text-[11px] tracking-widest uppercase"
            style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
          >
            ONTOLOGY
          </span>
          <div className="flex gap-3">
            <Chip label={`${classes.length} 类`} color="#8B5CF6" />
            <Chip label={`${properties.filter((p) => p.kind === "object").length} 对象属性`} color="#4DD6FF" />
            <Chip label={`${properties.filter((p) => p.kind === "data").length} 数据属性`} color="#34D399" />
          </div>
        </div>
        <div className="flex gap-1">
          <TabBtn active={tab === "tree"} onClick={() => setTab("tree")}>类层次树</TabBtn>
          <TabBtn active={tab === "graph"} onClick={() => setTab("graph")}>继承图</TabBtn>
        </div>
      </div>

      {/* Body */}
      <div className="flex flex-1 overflow-hidden">
        {tab === "tree" ? (
          <>
            <div
              className="w-72 shrink-0 border-r overflow-y-auto py-3"
              style={{ borderColor: "var(--border-faint)", background: "var(--bg-side)" }}
            >
              <ClassTree classes={classes} selected={selected} onSelect={setSelected} />
            </div>
            <div className="flex-1 overflow-y-auto px-8 py-6">
              {selected ? (
                <ClassDetail cls={selected} obj={classProps.obj} data={classProps.data} />
              ) : (
                <div className="flex items-center justify-center h-full min-h-[300px]">
                  <span className="text-[13px]" style={{ color: "var(--text-faint)" }}>
                    选择左侧类查看详情
                  </span>
                </div>
              )}
            </div>
          </>
        ) : (
          <div className="flex-1 overflow-hidden">
            <InheritanceGraph classes={classes} selected={selected} onSelect={setSelected} />
          </div>
        )}
      </div>
    </div>
  );
}

// ─── Class Tree ───────────────────────────────────────────────────────────────

function ClassTree({
  classes,
  selected,
  onSelect,
}: {
  classes: OntologyClass[];
  selected: OntologyClass | null;
  onSelect: (c: OntologyClass) => void;
}) {
  const iriToClass = useMemo(
    () => Object.fromEntries(classes.map((c) => [c.iri, c])),
    [classes]
  );

  const children = useMemo(() => {
    const map: Record<string, string[]> = {};
    for (const c of classes) {
      for (const p of c.parents) {
        if (!map[p]) map[p] = [];
        map[p].push(c.iri);
      }
    }
    return map;
  }, [classes]);

  const roots = useMemo(
    () => classes.filter((c) => c.parents.every((p) => !iriToClass[p])),
    [classes, iriToClass]
  );

  return (
    <div className="px-2">
      {roots.map((r) => (
        <TreeNode
          key={r.iri}
          iri={r.iri}
          iriToClass={iriToClass}
          childMap={children}
          selected={selected}
          onSelect={onSelect}
          depth={0}
        />
      ))}
    </div>
  );
}

function TreeNode({
  iri,
  iriToClass,
  childMap,
  selected,
  onSelect,
  depth,
}: {
  iri: string;
  iriToClass: Record<string, OntologyClass>;
  childMap: Record<string, string[]>;
  selected: OntologyClass | null;
  onSelect: (c: OntologyClass) => void;
  depth: number;
}) {
  const cls = iriToClass[iri];
  const [open, setOpen] = useState(depth < 2);
  const kids = childMap[iri] ?? [];
  const isSelected = selected?.iri === iri;

  if (!cls) return null;

  const label = cls.label || cls.standard_name || iri.split(/[/#]/).pop() || iri;

  return (
    <div>
      <div
        className="flex items-center gap-1 py-[6px] rounded-lg cursor-pointer transition-colors"
        style={{
          paddingLeft: `${8 + depth * 14}px`,
          paddingRight: 8,
          background: isSelected ? "rgba(139,92,246,0.12)" : "transparent",
          color: isSelected ? "#8B5CF6" : "var(--text-secondary)",
        }}
        onClick={() => onSelect(cls)}
      >
        {kids.length > 0 ? (
          <button
            onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}
            className="w-4 h-4 flex items-center justify-center flex-shrink-0 opacity-50 hover:opacity-100"
          >
            <svg width="8" height="8" viewBox="0 0 8 8" fill="currentColor">
              {open ? <path d="M0 2l4 4 4-4H0z" /> : <path d="M2 0l4 4-4 4V0z" />}
            </svg>
          </button>
        ) : (
          <span className="w-4 flex-shrink-0" />
        )}
        <span className="text-[12.5px] truncate">{label}</span>
        {cls.label && cls.standard_name && (
          <span
            className="ml-1 text-[10px] opacity-40 truncate"
            style={{ fontFamily: "var(--font-jetbrains), monospace" }}
          >
            {cls.standard_name}
          </span>
        )}
      </div>
      {open &&
        kids.map((kid) => (
          <TreeNode
            key={kid}
            iri={kid}
            iriToClass={iriToClass}
            childMap={childMap}
            selected={selected}
            onSelect={onSelect}
            depth={depth + 1}
          />
        ))}
    </div>
  );
}

// ─── Class Detail ─────────────────────────────────────────────────────────────

function ClassDetail({
  cls,
  obj,
  data,
}: {
  cls: OntologyClass;
  obj: OntologyProperty[];
  data: OntologyProperty[];
}) {
  const label = cls.label || cls.standard_name || cls.iri.split(/[/#]/).pop() || cls.iri;

  return (
    <div className="max-w-2xl">
      <div className="mb-6">
        <div className="flex items-baseline gap-3 mb-1">
          <h2
            className="text-[22px] font-semibold"
            style={{ fontFamily: "var(--font-space-grotesk), sans-serif", color: "var(--text-primary)" }}
          >
            {label}
          </h2>
          {cls.standard_name && cls.label && (
            <span
              className="text-[13px]"
              style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
            >
              {cls.standard_name}
            </span>
          )}
        </div>
        <div
          className="text-[11px] break-all mb-3"
          style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-faint)" }}
        >
          {cls.iri}
        </div>
        {cls.comment && (
          <p className="text-[13.5px] leading-relaxed" style={{ color: "var(--text-secondary)" }}>
            {cls.comment}
          </p>
        )}
      </div>

      {cls.parents.length > 0 && (
        <Section title="父类">
          <div className="flex flex-wrap gap-2">
            {cls.parents.map((p) => (
              <IriChip key={p} iri={p} color="#8B5CF6" />
            ))}
          </div>
        </Section>
      )}

      {obj.length > 0 && (
        <Section title={`对象属性 (${obj.length})`}>
          <div className="space-y-2">
            {obj.map((p) => <PropRow key={p.iri} prop={p} />)}
          </div>
        </Section>
      )}

      {data.length > 0 && (
        <Section title={`数据属性 (${data.length})`}>
          <div className="space-y-2">
            {data.map((p) => <PropRow key={p.iri} prop={p} />)}
          </div>
        </Section>
      )}

      {obj.length === 0 && data.length === 0 && (
        <p className="text-[13px]" style={{ color: "var(--text-faint)" }}>
          该类无直接声明属性
        </p>
      )}
    </div>
  );
}

function PropRow({ prop }: { prop: OntologyProperty }) {
  const label = prop.label || prop.standard_name || prop.iri.split(/[/#]/).pop() || prop.iri;
  const color = prop.kind === "object" ? "#4DD6FF" : "#34D399";

  return (
    <div
      className="flex items-start gap-3 px-3 py-2 rounded-lg"
      style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
    >
      <span
        className="text-[10px] px-2 py-[2px] rounded mt-[2px] flex-shrink-0"
        style={{
          fontFamily: "var(--font-jetbrains), monospace",
          background: prop.kind === "object" ? "rgba(77,214,255,0.08)" : "rgba(52,211,153,0.08)",
          color,
        }}
      >
        {prop.kind === "object" ? "OP" : "DP"}
      </span>
      <div className="flex-1 min-w-0">
        <div className="flex items-baseline gap-2">
          <span className="text-[13px] font-medium" style={{ color: "var(--text-primary)" }}>{label}</span>
          {prop.standard_name && prop.label && (
            <span
              className="text-[11px]"
              style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-faint)" }}
            >
              {prop.standard_name}
            </span>
          )}
        </div>
        {prop.ranges.length > 0 && (
          <div className="flex flex-wrap gap-1 mt-1">
            {prop.ranges.map((r) => (
              <IriChip key={r} iri={r} color={color} small />
            ))}
          </div>
        )}
        {prop.comment && (
          <p className="text-[12px] mt-1 leading-snug" style={{ color: "var(--text-tertiary)" }}>
            {prop.comment}
          </p>
        )}
      </div>
    </div>
  );
}

// ─── Inheritance Graph ────────────────────────────────────────────────────────

function InheritanceGraph({
  classes,
  selected,
  onSelect,
}: {
  classes: OntologyClass[];
  selected: OntologyClass | null;
  onSelect: (c: OntologyClass) => void;
}) {
  const iriToClass = useMemo(
    () => Object.fromEntries(classes.map((c) => [c.iri, c])),
    [classes]
  );

  const childMap = useMemo(() => {
    const map: Record<string, string[]> = {};
    for (const c of classes) {
      for (const p of c.parents) {
        if (!map[p]) map[p] = [];
        map[p].push(c.iri);
      }
    }
    return map;
  }, [classes]);

  const roots = useMemo(
    () => classes.filter((c) => c.parents.every((p) => !iriToClass[p])),
    [classes, iriToClass]
  );

  const positions = useMemo(() => {
    const pos: Record<string, { x: number; y: number; level: number }> = {};
    const levelNodes: Record<number, string[]> = {};

    function assignLevel(iri: string, level: number) {
      if (pos[iri]) return;
      pos[iri] = { x: 0, y: level * 80, level };
      if (!levelNodes[level]) levelNodes[level] = [];
      levelNodes[level].push(iri);
      for (const kid of childMap[iri] ?? []) assignLevel(kid, level + 1);
    }

    for (const r of roots) assignLevel(r.iri, 0);

    // Assign x within each level
    for (const [lvl, iris] of Object.entries(levelNodes)) {
      const count = iris.length;
      iris.forEach((iri, i) => {
        pos[iri].x = (i - (count - 1) / 2) * 150;
      });
      void lvl;
    }

    return pos;
  }, [classes, roots, childMap]);

  const allX = Object.values(positions).map((p) => p.x);
  const allY = Object.values(positions).map((p) => p.y);
  const minX = Math.min(...allX, 0);
  const maxX = Math.max(...allX, 0);
  const maxY = Math.max(...allY, 0);
  const W = maxX - minX + 200;
  const H = maxY + 120;
  const offsetX = -minX + 80;

  return (
    <div className="w-full h-full overflow-auto p-4" style={{ background: "var(--bg-void)" }}>
      <svg width={Math.max(W, 800)} height={H} style={{ display: "block", margin: "0 auto" }}>
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
            <path d="M0,0 L0,6 L8,3 z" fill="rgba(139,92,246,0.4)" />
          </marker>
        </defs>

        {classes.map((c) =>
          c.parents.map((p) => {
            const from = positions[p];
            const to = positions[c.iri];
            if (!from || !to) return null;
            return (
              <line
                key={`${p}-${c.iri}`}
                x1={from.x + offsetX}
                y1={from.y + 26}
                x2={to.x + offsetX}
                y2={to.y}
                stroke="rgba(139,92,246,0.20)"
                strokeWidth={1.5}
                markerEnd="url(#arrow)"
              />
            );
          })
        )}

        {classes.map((c) => {
          const pos = positions[c.iri];
          if (!pos) return null;
          const label = c.label || c.standard_name || c.iri.split(/[/#]/).pop() || "";
          const isSelected = selected?.iri === c.iri;
          const cx = pos.x + offsetX;
          const cy = pos.y;

          return (
            <g key={c.iri} onClick={() => onSelect(c)} style={{ cursor: "pointer" }}>
              <rect
                x={cx - 58}
                y={cy}
                width={116}
                height={26}
                rx={6}
                fill={isSelected ? "rgba(139,92,246,0.22)" : "rgba(127,127,127,0.06)"}
                stroke={isSelected ? "#8B5CF6" : "rgba(139,92,246,0.18)"}
                strokeWidth={isSelected ? 1.5 : 1}
              />
              <text
                x={cx}
                y={cy + 17}
                textAnchor="middle"
                fontSize={11}
                fill={isSelected ? "#8B5CF6" : "var(--text-secondary)"}
                fontFamily="var(--font-jetbrains), monospace"
              >
                {label.length > 11 ? label.slice(0, 10) + "…" : label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function IriChip({ iri, color, small }: { iri: string; color: string; small?: boolean }) {
  const local = iri.split(/[/#]/).pop() || iri;
  return (
    <span
      className="px-2 py-[2px] rounded"
      style={{
        fontFamily: "var(--font-jetbrains), monospace",
        background: `${color}14`,
        color,
        fontSize: small ? 10 : 11,
      }}
    >
      {local}
    </span>
  );
}

function Chip({ label, color }: { label: string; color: string }) {
  return (
    <span
      className="px-2 py-[3px] rounded text-[11px]"
      style={{
        fontFamily: "var(--font-jetbrains), monospace",
        background: `${color}14`,
        color,
      }}
    >
      {label}
    </span>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mb-6">
      <div
        className="text-[10px] tracking-widest uppercase mb-3"
        style={{ fontFamily: "var(--font-jetbrains), monospace", color: "var(--text-tertiary)" }}
      >
        {title}
      </div>
      {children}
    </div>
  );
}

function TabBtn({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className="px-3 py-[6px] rounded text-[12px] transition-colors"
      style={{
        background: active ? "rgba(139,92,246,0.15)" : "transparent",
        color: active ? "#8B5CF6" : "var(--text-tertiary)",
        border: active ? "1px solid rgba(139,92,246,0.30)" : "1px solid transparent",
        fontFamily: "var(--font-jetbrains), monospace",
      }}
    >
      {children}
    </button>
  );
}

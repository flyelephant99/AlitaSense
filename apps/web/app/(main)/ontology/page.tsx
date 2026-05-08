"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  listOntologyClasses,
  listOntologyProperties,
  type OntologyClass,
  type OntologyProperty,
} from "@/lib/api";

// ═══════════════════════════════════════════════════════════════════════════
// Types & constants
// ═══════════════════════════════════════════════════════════════════════════

type Tab = "tree" | "inheritance" | "relations";

// 深度色阶：L0 紫 → L1 靛 → L2 青 → L3 翠绿 → L4 琥珀 → L5+ 玫瑰
const DEPTH_COLORS = ["#A78BFA", "#9F7AEA", "#4DD6FF", "#34D399", "#FBBF24", "#F472B6"];

const NODE_W = 168;
const NODE_H = 42;
const COL_W = 220;
const ROW_H = 56;

interface Viewport { x: number; y: number; k: number }
interface FNode { iri: string; x: number; y: number; vx: number; vy: number; deg: number; lvl: number }
interface FEdge { s: number; t: number; labels: string[] }

// ═══════════════════════════════════════════════════════════════════════════
// Helpers
// ═══════════════════════════════════════════════════════════════════════════

const depthColor = (lvl: number) =>
  DEPTH_COLORS[Math.min(Math.max(lvl, 0), DEPTH_COLORS.length - 1)];
const labelOf = (c: OntologyClass) =>
  c.label || c.standard_name || c.iri.split(/[/#]/).pop() || c.iri;
const propLabelOf = (p: OntologyProperty) =>
  p.label || p.standard_name || p.iri.split(/[/#]/).pop() || p.iri;
const matches = (c: OntologyClass, q: string) => {
  const ql = q.trim().toLowerCase();
  if (!ql) return true;
  return [c.label, c.standard_name, c.iri].some(
    (s) => s && s.toLowerCase().includes(ql),
  );
};
const truncate = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

// 关系图过滤：把"是…的子类"这类伪对象属性（实质上是 rdfs:subClassOf）排除
// —— 它们已经在继承图中显式呈现，关系图保留只会污染视觉
const isInheritanceLikeProp = (p: OntologyProperty): boolean => {
  const iri = p.iri.toLowerCase();
  if (/(subclassof|subtypeof|isa\b|is_a\b)/.test(iri.split(/[/#]/).pop() || "")) return true;
  const txt = `${p.label || ""} ${p.standard_name || ""}`;
  return /子类|子类型|subclass|sub class|isa\b/i.test(txt);
};

// ═══════════════════════════════════════════════════════════════════════════
// Pan + zoom hook
// ═══════════════════════════════════════════════════════════════════════════

function useViewport() {
  const [vp, setVp] = useState<Viewport>({ x: 0, y: 0, k: 1 });
  const dragRef = useRef<{ sx: number; sy: number; tx: number; ty: number } | null>(null);

  const onWheel = useCallback((e: React.WheelEvent<SVGSVGElement>) => {
    const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
    const svg = e.currentTarget;
    const ctm = svg.getScreenCTM();
    if (!ctm) return;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const wp = pt.matrixTransform(ctm.inverse());
    setVp((prev) => {
      const k2 = Math.max(0.25, Math.min(3, prev.k * factor));
      const wx = (wp.x - prev.x) / prev.k;
      const wy = (wp.y - prev.y) / prev.k;
      return { x: wp.x - wx * k2, y: wp.y - wy * k2, k: k2 };
    });
  }, []);

  const onMouseDown = useCallback((e: React.MouseEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    const target = e.target as Element;
    if (target.closest("[data-node='1']")) return; // 不抢节点点击
    setVp((prev) => {
      dragRef.current = { sx: e.clientX, sy: e.clientY, tx: prev.x, ty: prev.y };
      return prev;
    });
  }, []);

  const onMouseMove = useCallback((e: React.MouseEvent<SVGSVGElement>) => {
    if (!dragRef.current) return;
    const d = dragRef.current;
    setVp((prev) => ({ ...prev, x: d.tx + (e.clientX - d.sx), y: d.ty + (e.clientY - d.sy) }));
  }, []);

  const onMouseUp = useCallback(() => { dragRef.current = null; }, []);

  const reset = useCallback(() => setVp({ x: 0, y: 0, k: 1 }), []);
  const zoomIn = useCallback(
    () => setVp((p) => ({ ...p, k: Math.min(3, p.k * 1.2) })), [],
  );
  const zoomOut = useCallback(
    () => setVp((p) => ({ ...p, k: Math.max(0.25, p.k / 1.2) })), [],
  );

  return {
    vp, reset, zoomIn, zoomOut,
    handlers: { onWheel, onMouseDown, onMouseMove, onMouseUp, onMouseLeave: onMouseUp },
  };
}

// ═══════════════════════════════════════════════════════════════════════════
// Page
// ═══════════════════════════════════════════════════════════════════════════

export default function OntologyPage() {
  const [classes, setClasses] = useState<OntologyClass[]>([]);
  const [properties, setProperties] = useState<OntologyProperty[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<OntologyClass | null>(null);
  const [tab, setTab] = useState<Tab>("inheritance");
  const [search, setSearch] = useState("");

  useEffect(() => {
    Promise.all([listOntologyClasses(), listOntologyProperties()])
      .then(([c, p]) => { setClasses(c.classes); setProperties(p.properties); })
      .catch((e) => setError(String(e)))
      .finally(() => setLoading(false));
  }, []);

  const iriToClass = useMemo(
    () => Object.fromEntries(classes.map((c) => [c.iri, c])),
    [classes],
  );

  const childMap = useMemo(() => {
    const m: Record<string, string[]> = {};
    for (const c of classes) {
      for (const p of c.parents) {
        if (!iriToClass[p]) continue;
        (m[p] ??= []).push(c.iri);
      }
    }
    return m;
  }, [classes, iriToClass]);

  const level = useMemo(() => {
    const lvl: Record<string, number> = {};
    const roots = classes.filter((c) => c.parents.every((p) => !iriToClass[p]));
    let frontier = roots.map((r) => r.iri);
    for (const r of frontier) lvl[r] = 0;
    let safety = 0;
    while (frontier.length && safety++ < 64) {
      const next: string[] = [];
      for (const iri of frontier) {
        for (const k of childMap[iri] ?? []) {
          const want = lvl[iri] + 1;
          if (lvl[k] === undefined || lvl[k] < want) {
            lvl[k] = want;
            next.push(k);
          }
        }
      }
      frontier = next;
    }
    for (const c of classes) if (lvl[c.iri] === undefined) lvl[c.iri] = 0;
    return lvl;
  }, [classes, iriToClass, childMap]);

  const objectPropCount = properties.filter((p) => p.kind === "object").length;
  const dataPropCount = properties.filter((p) => p.kind === "data").length;

  const classProps = useMemo(() => {
    if (!selected) return { obj: [] as OntologyProperty[], data: [] as OntologyProperty[] };
    return {
      obj: properties.filter((p) => p.kind === "object" && p.domains.includes(selected.iri)),
      data: properties.filter((p) => p.kind === "data" && p.domains.includes(selected.iri)),
    };
  }, [selected, properties]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full min-h-[60vh]">
        <span
          className="text-[13px]"
          style={{
            color: "var(--text-tertiary)",
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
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
    <div
      className="flex flex-col flex-1 min-h-0"
      style={{ background: "var(--bg-void)" }}
    >
      <Header
        classCount={classes.length}
        objectPropCount={objectPropCount}
        dataPropCount={dataPropCount}
        tab={tab}
        onTab={setTab}
        search={search}
        onSearch={setSearch}
      />
      <div className="flex flex-1 overflow-hidden relative min-h-0">
        {tab === "tree" && (
          <>
            <div
              className="w-72 shrink-0 border-r overflow-y-auto py-3"
              style={{ borderColor: "var(--border-faint)", background: "var(--bg-side)" }}
            >
              <ClassTree
                classes={classes}
                childMap={childMap}
                iriToClass={iriToClass}
                search={search}
                selected={selected}
                onSelect={setSelected}
              />
            </div>
            <div className="flex-1 overflow-y-auto px-8 py-6">
              {selected ? (
                <ClassDetail
                  cls={selected}
                  obj={classProps.obj}
                  data={classProps.data}
                  level={level[selected.iri] ?? 0}
                />
              ) : (
                <EmptyHint text="选择左侧类查看详情" />
              )}
            </div>
          </>
        )}
        {tab === "inheritance" && (
          <div className="flex-1 relative overflow-hidden">
            <InheritanceGraph
              classes={classes}
              iriToClass={iriToClass}
              level={level}
              selected={selected}
              onSelect={setSelected}
              search={search}
            />
            {selected && (
              <DetailDrawer
                cls={selected}
                obj={classProps.obj}
                data={classProps.data}
                level={level[selected.iri] ?? 0}
                onClose={() => setSelected(null)}
              />
            )}
          </div>
        )}
        {tab === "relations" && (
          <div className="flex-1 relative overflow-hidden">
            <RelationshipGraph
              classes={classes}
              properties={properties}
              level={level}
              selected={selected}
              onSelect={setSelected}
              search={search}
            />
            {selected && (
              <DetailDrawer
                cls={selected}
                obj={classProps.obj}
                data={classProps.data}
                level={level[selected.iri] ?? 0}
                onClose={() => setSelected(null)}
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Header (top bar)
// ═══════════════════════════════════════════════════════════════════════════

function Header({
  classCount, objectPropCount, dataPropCount, tab, onTab, search, onSearch,
}: {
  classCount: number;
  objectPropCount: number;
  dataPropCount: number;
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
        ONTOLOGY
      </span>
      <div className="flex items-center gap-2">
        <Chip label={`${classCount} 类`} color="#A78BFA" />
        <Chip label={`${objectPropCount} 对象属性`} color="#4DD6FF" />
        <Chip label={`${dataPropCount} 数据属性`} color="#34D399" />
      </div>

      <nav
        className="ml-auto flex items-center gap-1 p-1 rounded-lg"
        style={{ background: "var(--bg-card)", border: "1px solid var(--border-faint)" }}
      >
        <TabBtn active={tab === "tree"} onClick={() => onTab("tree")}>
          类层次树
        </TabBtn>
        <TabBtn active={tab === "inheritance"} onClick={() => onTab("inheritance")}>
          继承图 · LR
        </TabBtn>
        <TabBtn active={tab === "relations"} onClick={() => onTab("relations")}>
          关系图
        </TabBtn>
      </nav>

      <SearchInput value={search} onChange={onSearch} />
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
      <svg
        width="13" height="13" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="2"
        style={{ color: "var(--text-faint)", flexShrink: 0 }}
      >
        <circle cx="11" cy="11" r="7" />
        <path d="m21 21-4.3-4.3" />
      </svg>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="过滤类名 / IRI…"
        className="bg-transparent outline-none text-[12px] w-full"
        style={{
          color: "var(--text-primary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      />
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Class Tree (existing logic, polished)
// ═══════════════════════════════════════════════════════════════════════════

function ClassTree({
  classes, childMap, iriToClass, search, selected, onSelect,
}: {
  classes: OntologyClass[];
  childMap: Record<string, string[]>;
  iriToClass: Record<string, OntologyClass>;
  search: string;
  selected: OntologyClass | null;
  onSelect: (c: OntologyClass) => void;
}) {
  const roots = useMemo(
    () => classes.filter((c) => c.parents.every((p) => !iriToClass[p])),
    [classes, iriToClass],
  );

  // 当搜索时，展开所有匹配祖先链
  const expanded = useMemo(() => {
    const set = new Set<string>();
    if (!search.trim()) return set;
    for (const c of classes) {
      if (matches(c, search)) {
        let cur: OntologyClass | undefined = c;
        const seen = new Set<string>();
        while (cur && !seen.has(cur.iri)) {
          seen.add(cur.iri);
          for (const p of cur.parents) set.add(p);
          cur = cur.parents.map((p) => iriToClass[p]).find((x) => x);
        }
      }
    }
    return set;
  }, [classes, iriToClass, search]);

  return (
    <div className="px-2">
      {roots.map((r) => (
        <TreeNode
          key={r.iri}
          iri={r.iri}
          iriToClass={iriToClass}
          childMap={childMap}
          selected={selected}
          onSelect={onSelect}
          depth={0}
          search={search}
          forceOpen={expanded}
        />
      ))}
    </div>
  );
}

function TreeNode({
  iri, iriToClass, childMap, selected, onSelect, depth, search, forceOpen,
}: {
  iri: string;
  iriToClass: Record<string, OntologyClass>;
  childMap: Record<string, string[]>;
  selected: OntologyClass | null;
  onSelect: (c: OntologyClass) => void;
  depth: number;
  search: string;
  forceOpen: Set<string>;
}) {
  const cls = iriToClass[iri];
  const initial = depth < 2;
  const [openLocal, setOpenLocal] = useState(initial);
  const open = forceOpen.has(iri) || openLocal;
  const kids = childMap[iri] ?? [];
  const isSelected = selected?.iri === iri;

  if (!cls) return null;

  const label = labelOf(cls);
  const dim = search.trim() && !matches(cls, search);

  return (
    <div>
      <div
        className="flex items-center gap-1 py-[6px] rounded-lg cursor-pointer transition-colors"
        style={{
          paddingLeft: `${8 + depth * 14}px`,
          paddingRight: 8,
          background: isSelected ? "rgba(167,139,250,0.12)" : "transparent",
          color: isSelected ? "#A78BFA" : "var(--text-secondary)",
          opacity: dim ? 0.32 : 1,
        }}
        onClick={() => onSelect(cls)}
      >
        {kids.length > 0 ? (
          <button
            onClick={(e) => { e.stopPropagation(); setOpenLocal((o) => !o); }}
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
            search={search}
            forceOpen={forceOpen}
          />
        ))}
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Class Detail
// ═══════════════════════════════════════════════════════════════════════════

function ClassDetail({
  cls, obj, data, level,
}: {
  cls: OntologyClass;
  obj: OntologyProperty[];
  data: OntologyProperty[];
  level: number;
}) {
  const label = labelOf(cls);
  const color = depthColor(level);

  return (
    <div className="max-w-2xl">
      <div className="mb-6">
        <h2
          className="text-[22px] font-semibold leading-tight mb-2"
          style={{
            fontFamily: "var(--font-space-grotesk), sans-serif",
            color: "var(--text-primary)",
            wordBreak: "keep-all",
          }}
        >
          {label}
        </h2>
        <div className="flex items-center gap-2 flex-wrap mb-2">
          {cls.standard_name && cls.label && (
            <span
              className="text-[12.5px] break-all"
              style={{
                fontFamily: "var(--font-jetbrains), monospace",
                color: "var(--text-tertiary)",
              }}
            >
              {cls.standard_name}
            </span>
          )}
          <span
            className="px-2 py-[2px] rounded text-[10px] flex-shrink-0"
            style={{
              background: `${color}1f`,
              color,
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            L{level}
          </span>
        </div>
        <div
          className="text-[11px] break-all mb-3"
          style={{
            fontFamily: "var(--font-jetbrains), monospace",
            color: "var(--text-faint)",
          }}
        >
          {cls.iri}
        </div>
        {cls.comment && (
          <p
            className="text-[13.5px] leading-relaxed"
            style={{ color: "var(--text-secondary)" }}
          >
            {cls.comment}
          </p>
        )}
      </div>

      {cls.parents.length > 0 && (
        <Section title="父类">
          <div className="flex flex-wrap gap-2">
            {cls.parents.map((p) => (
              <IriChip key={p} iri={p} color="#A78BFA" />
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
  const label = propLabelOf(prop);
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
          <span
            className="text-[13px] font-medium"
            style={{ color: "var(--text-primary)" }}
          >
            {label}
          </span>
          {prop.standard_name && prop.label && (
            <span
              className="text-[11px]"
              style={{
                fontFamily: "var(--font-jetbrains), monospace",
                color: "var(--text-faint)",
              }}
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
          <p
            className="text-[12px] mt-1 leading-snug"
            style={{ color: "var(--text-tertiary)" }}
          >
            {prop.comment}
          </p>
        )}
      </div>
    </div>
  );
}

function DetailDrawer({
  cls, obj, data, level, onClose,
}: {
  cls: OntologyClass;
  obj: OntologyProperty[];
  data: OntologyProperty[];
  level: number;
  onClose: () => void;
}) {
  return (
    <aside
      className="absolute right-0 top-0 bottom-0 w-[340px] overflow-y-auto border-l z-10"
      style={{
        borderColor: "var(--border-faint)",
        background: "var(--bg-side)",
        backdropFilter: "blur(12px)",
      }}
    >
      <div className="px-5 py-4">
        <div className="flex items-center justify-between mb-3">
          <span
            className="text-[10px] tracking-widest"
            style={{
              color: "var(--text-tertiary)",
              fontFamily: "var(--font-jetbrains), monospace",
            }}
          >
            SELECTED · CLASS
          </span>
          <button
            onClick={onClose}
            className="w-6 h-6 grid place-items-center rounded text-[16px] hover:opacity-100 opacity-60"
            style={{ color: "var(--text-tertiary)" }}
            title="关闭"
          >
            ×
          </button>
        </div>
        <ClassDetail cls={cls} obj={obj} data={data} level={level} />
      </div>
    </aside>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Inheritance Graph (Left → Right)
// ═══════════════════════════════════════════════════════════════════════════

function InheritanceGraph({
  classes, iriToClass, level, selected, onSelect, search,
}: {
  classes: OntologyClass[];
  iriToClass: Record<string, OntologyClass>;
  level: Record<string, number>;
  selected: OntologyClass | null;
  onSelect: (c: OntologyClass) => void;
  search: string;
}) {
  const { positions, layoutW, layoutH } = useMemo(
    () => computeLRLayout(classes, iriToClass, level),
    [classes, iriToClass, level],
  );
  const { vp, reset, zoomIn, zoomOut, handlers } = useViewport();
  const [hovered, setHovered] = useState<string | null>(null);

  const isMatched = useCallback(
    (iri: string) => {
      const c = iriToClass[iri];
      return c ? matches(c, search) : false;
    },
    [iriToClass, search],
  );

  const isNodeDim = useCallback(
    (iri: string) => {
      if (search.trim() && !isMatched(iri)) return true;
      if (hovered && hovered !== iri) {
        const hCls = iriToClass[hovered];
        const cur = iriToClass[iri];
        if (!hCls || !cur) return false;
        const isParent = cur.parents.includes(hovered);
        const isChild = hCls.parents.includes(iri);
        return !isParent && !isChild;
      }
      return false;
    },
    [hovered, search, isMatched, iriToClass],
  );

  const isEdgeDim = useCallback(
    (parentIri: string, childIri: string) => {
      if (hovered && hovered !== parentIri && hovered !== childIri) return true;
      if (search.trim() && !isMatched(parentIri) && !isMatched(childIri)) return true;
      return false;
    },
    [hovered, search, isMatched],
  );

  if (classes.length === 0) {
    return <EmptyHint text="本体中暂无类" />;
  }

  return (
    <div className="absolute inset-0 canvas-grid canvas-halo">
      <svg
        viewBox={`0 0 ${Math.max(layoutW, 1200)} ${Math.max(layoutH, 600)}`}
        preserveAspectRatio="xMidYMid meet"
        className="block w-full h-full"
        style={{ cursor: "grab", userSelect: "none" }}
        {...handlers}
      >
        <defs>
          <linearGradient id="lr-edge" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#A78BFA" stopOpacity="0.55" />
            <stop offset="100%" stopColor="#4DD6FF" stopOpacity="0.55" />
          </linearGradient>
          <marker
            id="arrow-lr"
            viewBox="0 0 10 10"
            refX="9" refY="5"
            markerWidth="6" markerHeight="6"
            orient="auto"
          >
            <path d="M0,0 L10,5 L0,10 z" fill="#4DD6FF" opacity="0.7" />
          </marker>
          <filter id="lr-shadow" x="-50%" y="-50%" width="200%" height="200%">
            <feDropShadow dx="0" dy="3" stdDeviation="6" floodColor="#000" floodOpacity="0.32" />
          </filter>
        </defs>

        <g transform={`translate(${vp.x}, ${vp.y}) scale(${vp.k})`}>
          {/* Edges */}
          {classes.map((c) =>
            c.parents.map((p) => {
              const pp = positions[p];
              const cp = positions[c.iri];
              if (!pp || !cp) return null;
              return (
                <path
                  key={`${p}->${c.iri}`}
                  d={lrBezier(pp, cp)}
                  fill="none"
                  stroke="url(#lr-edge)"
                  strokeWidth={1.4}
                  markerEnd="url(#arrow-lr)"
                  opacity={isEdgeDim(p, c.iri) ? 0.12 : 1}
                  style={{ transition: "opacity 200ms" }}
                />
              );
            }),
          )}

          {/* Nodes */}
          {classes.map((c) => {
            const pos = positions[c.iri];
            if (!pos) return null;
            return (
              <NodeRect
                key={c.iri}
                cls={c}
                x={pos.x}
                y={pos.y}
                lvl={level[c.iri] ?? 0}
                selected={selected?.iri === c.iri}
                dimmed={isNodeDim(c.iri)}
                onSelect={onSelect}
                onHover={setHovered}
              />
            );
          })}
        </g>
      </svg>

      <Toolbar onZoomIn={zoomIn} onZoomOut={zoomOut} onReset={reset} k={vp.k} />
      <DepthLegend />
    </div>
  );
}

function NodeRect({
  cls, x, y, lvl, selected, dimmed, onSelect, onHover,
}: {
  cls: OntologyClass;
  x: number; y: number; lvl: number;
  selected: boolean;
  dimmed: boolean;
  onSelect: (c: OntologyClass) => void;
  onHover: (iri: string | null) => void;
}) {
  const color = depthColor(lvl);
  const label = labelOf(cls);
  const sub = cls.label && cls.standard_name
    ? cls.standard_name
    : cls.iri.split(/[/#]/).pop() || "";

  return (
    <g
      data-node="1"
      transform={`translate(${x}, ${y})`}
      style={{
        cursor: "pointer",
        opacity: dimmed ? 0.18 : 1,
        transition: "opacity 200ms",
      }}
      onClick={(e) => { e.stopPropagation(); onSelect(cls); }}
      onMouseEnter={() => onHover(cls.iri)}
      onMouseLeave={() => onHover(null)}
    >
      {selected && (
        <rect
          x={-5} y={-5}
          width={NODE_W + 10} height={NODE_H + 10}
          rx={11} ry={11}
          style={{ fill: `${color}22`, stroke: color, strokeWidth: 1.5 }}
        >
          <animate
            attributeName="opacity"
            values="0.85;0.25;0.85"
            dur="2.4s"
            repeatCount="indefinite"
          />
        </rect>
      )}
      <rect
        x={0} y={0}
        width={NODE_W} height={NODE_H}
        rx={9} ry={9}
        filter="url(#lr-shadow)"
        style={{
          fill: "var(--bg-card)",
          stroke: color,
          strokeWidth: selected ? 1.8 : 1.1,
        }}
      />
      <circle cx={14} cy={NODE_H / 2} r={3.2} style={{ fill: color }} pointerEvents="none" />
      <text
        x={26} y={NODE_H / 2 - 3}
        pointerEvents="none"
        style={{ fill: "var(--text-primary)", fontSize: 12.5, fontWeight: 600 }}
      >
        {truncate(label, 17)}
      </text>
      <text
        x={26} y={NODE_H / 2 + 11}
        pointerEvents="none"
        style={{
          fill: "var(--text-tertiary)",
          fontSize: 10,
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        {truncate(sub, 19)}
      </text>
    </g>
  );
}

function computeLRLayout(
  classes: OntologyClass[],
  iriToClass: Record<string, OntologyClass>,
  level: Record<string, number>,
): {
  positions: Record<string, { x: number; y: number; lvl: number }>;
  layoutW: number;
  layoutH: number;
} {
  const byLevel: Record<number, string[]> = {};
  for (const c of classes) {
    const lvl = level[c.iri] ?? 0;
    (byLevel[lvl] ??= []).push(c.iri);
  }
  const sortedLevels = Object.keys(byLevel).map(Number).sort((a, b) => a - b);
  const maxColCount = Math.max(...sortedLevels.map((l) => byLevel[l].length), 1);
  const layoutH = Math.max(maxColCount * ROW_H + 80, 600);
  const layoutW = (sortedLevels.length || 1) * COL_W + 80;

  const positions: Record<string, { x: number; y: number; lvl: number }> = {};

  for (const lvl of sortedLevels) {
    const iris = byLevel[lvl];
    if (lvl > 0) {
      iris.sort((a, b) => avgParentY(a, iriToClass, positions) - avgParentY(b, iriToClass, positions));
    } else {
      // 根层按 label 字典序，结果稳定
      iris.sort((a, b) => labelOf(iriToClass[a]).localeCompare(labelOf(iriToClass[b])));
    }
    const count = iris.length;
    const pad = 40;
    iris.forEach((iri, i) => {
      const slot = pad + (i + 0.5) * ((layoutH - pad * 2) / count);
      positions[iri] = {
        x: lvl * COL_W + 40,
        y: slot - NODE_H / 2,
        lvl,
      };
    });
  }
  return { positions, layoutW, layoutH };
}

function avgParentY(
  iri: string,
  iriToClass: Record<string, OntologyClass>,
  positions: Record<string, { y: number }>,
): number {
  const cls = iriToClass[iri];
  if (!cls) return 0;
  const ys: number[] = [];
  for (const p of cls.parents) {
    const pos = positions[p];
    if (pos) ys.push(pos.y);
  }
  if (!ys.length) return 0;
  return ys.reduce((a, b) => a + b, 0) / ys.length;
}

function lrBezier(
  p: { x: number; y: number },
  c: { x: number; y: number },
): string {
  const x1 = p.x + NODE_W;
  const y1 = p.y + NODE_H / 2;
  const x2 = c.x;
  const y2 = c.y + NODE_H / 2;
  const cp = Math.max(20, (x2 - x1) * 0.5);
  return `M ${x1},${y1} C ${x1 + cp},${y1} ${x2 - cp},${y2} ${x2},${y2}`;
}

// ═══════════════════════════════════════════════════════════════════════════
// Relationship Graph (force-directed)
// ═══════════════════════════════════════════════════════════════════════════

function RelationshipGraph({
  classes, properties, level, selected, onSelect, search,
}: {
  classes: OntologyClass[];
  properties: OntologyProperty[];
  level: Record<string, number>;
  selected: OntologyClass | null;
  onSelect: (c: OntologyClass) => void;
  search: string;
}) {
  const iriToClass = useMemo(
    () => Object.fromEntries(classes.map((c) => [c.iri, c])),
    [classes],
  );

  const { nodes, edges, adjacency, bounds } = useMemo(
    () => buildRelationGraph(classes, properties, level),
    [classes, properties, level],
  );

  const { vp, reset, zoomIn, zoomOut, handlers } = useViewport();
  const [hovered, setHovered] = useState<number | null>(null);

  const W = Math.max(bounds.width + 240, 1200);
  const H = Math.max(bounds.height + 240, 720);
  const offX = -bounds.minX + 120;
  const offY = -bounds.minY + 120;

  const isMatched = (iri: string) => {
    const c = iriToClass[iri];
    return c ? matches(c, search) : false;
  };
  const selectedIdx = useMemo(
    () => (selected ? nodes.findIndex((n) => n.iri === selected.iri) : -1),
    [selected, nodes],
  );
  const focusIdx = hovered !== null ? hovered : selectedIdx >= 0 ? selectedIdx : null;
  const hasFocus = focusIdx !== null;

  const isNodeDim = (idx: number) => {
    if (search.trim() && !isMatched(nodes[idx].iri)) return true;
    if (hasFocus && idx !== focusIdx && !adjacency[focusIdx!].has(idx)) return true;
    return false;
  };
  // Edge state: focused（焦点边，full + label）/ idle（无焦点，半透明无 label）/ dim（被淡化）
  const edgeState = (e: FEdge): "focused" | "idle" | "dim" => {
    if (search.trim() && !isMatched(nodes[e.s].iri) && !isMatched(nodes[e.t].iri)) return "dim";
    if (!hasFocus) return "idle";
    if (e.s === focusIdx || e.t === focusIdx) return "focused";
    return "dim";
  };

  if (edges.length === 0) {
    return <EmptyHint text="本体中暂无对象属性，无法生成关系图" />;
  }

  const topDeg = topDegreeNodes(nodes, 3);

  return (
    <div className="absolute inset-0 canvas-grid canvas-halo">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="xMidYMid meet"
        className="block w-full h-full"
        style={{ cursor: "grab", userSelect: "none" }}
        {...handlers}
      >
        <defs>
          <linearGradient id="rel-edge" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#A78BFA" stopOpacity="0.55" />
            <stop offset="100%" stopColor="#4DD6FF" stopOpacity="0.55" />
          </linearGradient>
          <marker
            id="arrow-rel"
            viewBox="0 0 10 10"
            refX="9" refY="5"
            markerWidth="7" markerHeight="7"
            orient="auto"
          >
            <path d="M0,0 L10,5 L0,10 z" fill="#A78BFA" opacity="0.85" />
          </marker>
          <filter id="rel-shadow" x="-50%" y="-50%" width="200%" height="200%">
            <feDropShadow dx="0" dy="4" stdDeviation="10" floodColor="#000" floodOpacity="0.45" />
          </filter>
          <radialGradient id="hub-glow">
            <stop offset="0%" stopColor="#A78BFA" stopOpacity="0.30" />
            <stop offset="100%" stopColor="#A78BFA" stopOpacity="0" />
          </radialGradient>
        </defs>

        <g transform={`translate(${vp.x}, ${vp.y}) scale(${vp.k})`}>
          {/* Hub halos */}
          {topDeg.map((idx) => {
            const n = nodes[idx];
            const cx = n.x + offX, cy = n.y + offY;
            const r = nodeRadius(n) * 2.2;
            return (
              <circle
                key={`halo-${idx}`}
                cx={cx} cy={cy} r={r}
                fill="url(#hub-glow)"
                pointerEvents="none"
              />
            );
          })}

          {/* Edges：先画 idle/dim 层，再画 focused 层确保焦点边压在最上 */}
          {edges.map((e, i) => {
            const st = edgeState(e);
            if (st === "focused") return null;
            return (
              <RelEdge
                key={`e${i}`}
                edge={e}
                nodes={nodes}
                offX={offX}
                offY={offY}
                state={st}
              />
            );
          })}
          {edges.map((e, i) => {
            if (edgeState(e) !== "focused") return null;
            return (
              <RelEdge
                key={`ef${i}`}
                edge={e}
                nodes={nodes}
                offX={offX}
                offY={offY}
                state="focused"
              />
            );
          })}

          {/* Nodes */}
          {nodes.map((n, i) => (
            <RelNode
              key={n.iri}
              node={n}
              idx={i}
              cx={n.x + offX}
              cy={n.y + offY}
              cls={iriToClass[n.iri]}
              selected={selected?.iri === n.iri}
              dimmed={isNodeDim(i)}
              onSelect={onSelect}
              onHover={setHovered}
            />
          ))}
        </g>
      </svg>

      <Toolbar onZoomIn={zoomIn} onZoomOut={zoomOut} onReset={reset} k={vp.k} />
      <RelationLegend />
    </div>
  );
}

function RelEdge({
  edge, nodes, offX, offY, state,
}: {
  edge: FEdge;
  nodes: FNode[];
  offX: number; offY: number;
  state: "focused" | "idle" | "dim";
}) {
  const a = nodes[edge.s];
  const b = nodes[edge.t];
  const ar = nodeRadius(a);
  const br = nodeRadius(b);
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const len = Math.sqrt(dx * dx + dy * dy) || 1;
  const ux = dx / len, uy = dy / len;
  const sx = a.x + ux * ar;
  const sy = a.y + uy * ar;
  const ex = b.x - ux * (br + 6);
  const ey = b.y - uy * (br + 6);
  const px = -uy, py = ux;
  const offset = 18;
  const mx = (sx + ex) / 2 + px * offset;
  const my = (sy + ey) / 2 + py * offset;

  const showLabel = state === "focused";
  const opacity = state === "focused" ? 1 : state === "idle" ? 0.32 : 0.06;
  const strokeW = state === "focused" ? 1.8 : 1.2;

  // 估算 label box 宽度（中文字符 11 / 英文 6.5）
  const charW = (s: string) =>
    [...s].reduce((sum, ch) => sum + (/[一-龥]/.test(ch) ? 11 : 6.5), 0);

  return (
    <g
      pointerEvents="none"
      opacity={opacity}
      style={{ transition: "opacity 220ms" }}
    >
      <path
        d={`M ${sx + offX},${sy + offY} Q ${mx + offX},${my + offY} ${ex + offX},${ey + offY}`}
        fill="none"
        stroke="url(#rel-edge)"
        strokeWidth={strokeW}
        markerEnd="url(#arrow-rel)"
      />
      {showLabel && edge.labels.map((lbl, i) => {
        const text = lbl + (i === 0 && edge.labels.length > 1 ? "" : "");
        const boxW = charW(text) + 14;
        // 多 label 时纵向堆叠
        const dy2 = (i - (edge.labels.length - 1) / 2) * 22;
        return (
          <g key={i} transform={`translate(${mx + offX}, ${my + offY + dy2})`}>
            <rect
              x={-boxW / 2} y={-9}
              width={boxW} height={18}
              rx={5} ry={5}
              style={{
                fill: "var(--bg-card)",
                stroke: "rgba(167,139,250,0.40)",
                strokeWidth: 1,
                filter: "drop-shadow(0 2px 6px rgba(0,0,0,0.45))",
              }}
            />
            <text
              x={0} y={3.5}
              textAnchor="middle"
              style={{
                fill: "var(--text-primary)",
                fontSize: 10.5,
                fontFamily: "var(--font-jetbrains), monospace",
              }}
            >
              {text}
            </text>
          </g>
        );
      })}
    </g>
  );
}

function RelNode({
  node, idx, cx, cy, cls, selected, dimmed, onSelect, onHover,
}: {
  node: FNode;
  idx: number;
  cx: number; cy: number;
  cls: OntologyClass | undefined;
  selected: boolean;
  dimmed: boolean;
  onSelect: (c: OntologyClass) => void;
  onHover: (i: number | null) => void;
}) {
  const r = nodeRadius(node);
  const color = depthColor(node.lvl);
  const label = cls ? labelOf(cls) : "?";
  const sub = cls && cls.standard_name && cls.label
    ? cls.standard_name
    : cls?.iri.split(/[/#]/).pop() || "";

  return (
    <g
      data-node="1"
      style={{ cursor: "pointer", opacity: dimmed ? 0.2 : 1, transition: "opacity 200ms" }}
      onClick={(e) => { e.stopPropagation(); if (cls) onSelect(cls); }}
      onMouseEnter={() => onHover(idx)}
      onMouseLeave={() => onHover(null)}
    >
      {selected && (
        <circle
          cx={cx} cy={cy} r={r + 8}
          style={{ fill: `${color}22`, stroke: color, strokeWidth: 1.5 }}
        >
          <animate
            attributeName="opacity"
            values="0.85;0.25;0.85"
            dur="2.4s"
            repeatCount="indefinite"
          />
        </circle>
      )}
      <circle
        cx={cx} cy={cy} r={r}
        filter="url(#rel-shadow)"
        style={{
          fill: "var(--bg-card)",
          stroke: color,
          strokeWidth: selected ? 1.8 : 1.3,
        }}
      />
      <text
        x={cx} y={cy + 4}
        textAnchor="middle"
        pointerEvents="none"
        style={{
          fill: color,
          fontSize: r > 32 ? 12 : 10.5,
          fontWeight: 700,
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        {node.deg}
      </text>
      <text
        x={cx} y={cy + r + 16}
        textAnchor="middle"
        pointerEvents="none"
        style={{ fill: "var(--text-primary)", fontSize: 12, fontWeight: 600 }}
      >
        {truncate(label, 10)}
      </text>
      {sub && sub !== label && (
        <text
          x={cx} y={cy + r + 30}
          textAnchor="middle"
          pointerEvents="none"
          style={{
            fill: "var(--text-tertiary)",
            fontSize: 10,
            fontFamily: "var(--font-jetbrains), monospace",
          }}
        >
          {truncate(sub, 14)}
        </text>
      )}
    </g>
  );
}

function nodeRadius(n: FNode): number {
  return Math.max(22, Math.min(46, 22 + Math.sqrt(n.deg) * 4));
}

function topDegreeNodes(nodes: FNode[], k: number): number[] {
  return nodes
    .map((n, i) => ({ i, d: n.deg }))
    .sort((a, b) => b.d - a.d)
    .slice(0, k)
    .filter((x) => x.d > 0)
    .map((x) => x.i);
}

function buildRelationGraph(
  classes: OntologyClass[],
  properties: OntologyProperty[],
  level: Record<string, number>,
): {
  nodes: FNode[];
  edges: FEdge[];
  adjacency: Set<number>[];
  bounds: { minX: number; maxX: number; minY: number; maxY: number; width: number; height: number };
} {
  const indexOf = new Map<string, number>();
  classes.forEach((c, i) => indexOf.set(c.iri, i));

  // Merge same-pair edges into one with multiple labels
  const merged = new Map<string, FEdge>();
  for (const p of properties) {
    if (p.kind !== "object") continue;
    if (isInheritanceLikeProp(p)) continue; // 继承类边在继承图中渲染，关系图剔除
    const lbl = propLabelOf(p);
    for (const d of p.domains) {
      const si = indexOf.get(d);
      if (si === undefined) continue;
      for (const r of p.ranges) {
        const ti = indexOf.get(r);
        if (ti === undefined) continue;
        const key = `${si}->${ti}`;
        const cur = merged.get(key);
        if (cur) cur.labels.push(lbl);
        else merged.set(key, { s: si, t: ti, labels: [lbl] });
      }
    }
  }
  const edges = [...merged.values()];

  // Initialize node degree
  const deg = new Array(classes.length).fill(0);
  for (const e of edges) {
    deg[e.s]++;
    deg[e.t]++;
  }

  const nodes: FNode[] = classes.map((c, i) => ({
    iri: c.iri,
    x: 0, y: 0, vx: 0, vy: 0,
    deg: deg[i],
    lvl: level[c.iri] ?? 0,
  }));

  // Initial circular placement (deterministic) —— 半径随节点数自适应，避免一开始挤一团
  const r0 = Math.max(320, Math.sqrt(nodes.length) * 95);
  nodes.forEach((n, i) => {
    const a = (i / Math.max(nodes.length, 1)) * Math.PI * 2;
    n.x = Math.cos(a) * r0;
    n.y = Math.sin(a) * r0;
  });

  simulate(nodes, edges, 360);

  // Compute bounds for canvas sizing
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const n of nodes) {
    if (n.x < minX) minX = n.x;
    if (n.x > maxX) maxX = n.x;
    if (n.y < minY) minY = n.y;
    if (n.y > maxY) maxY = n.y;
  }
  if (!isFinite(minX)) { minX = 0; maxX = 0; minY = 0; maxY = 0; }

  const adjacency: Set<number>[] = nodes.map(() => new Set<number>());
  for (const e of edges) {
    adjacency[e.s].add(e.t);
    adjacency[e.t].add(e.s);
  }

  return {
    nodes, edges, adjacency,
    bounds: { minX, maxX, minY, maxY, width: maxX - minX, height: maxY - minY },
  };
}

// 力导向布局：Coulomb 排斥 + edge spring + 弱重力 + 退火 + 碰撞避让
function simulate(nodes: FNode[], edges: FEdge[], iters: number): void {
  const REPEL = 22000;       // 加强排斥（原 9000）：稀释中心团块
  const SPRING = 0.035;
  const SPRING_LEN = 280;    // 加大理想边长（原 200）
  const DAMP = 0.86;
  const GRAVITY = 0.0016;    // 弱化重力（原 0.0025）：避免被拉回中心
  const COLLIDE_PAD = 18;    // 节点之间最小间隙（除半径外）

  for (let iter = 0; iter < iters; iter++) {
    const cool = 1 - (iter / iters) * 0.55;

    // 1) 全对斥力
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i], b = nodes[j];
        const dx = b.x - a.x, dy = b.y - a.y;
        const d2 = dx * dx + dy * dy + 0.01;
        const d = Math.sqrt(d2);
        const f = (REPEL / d2) * cool;
        const fx = (dx / d) * f;
        const fy = (dy / d) * f;
        a.vx -= fx; a.vy -= fy;
        b.vx += fx; b.vy += fy;
      }
    }

    // 2) 边弹簧
    for (const e of edges) {
      const a = nodes[e.s], b = nodes[e.t];
      const dx = b.x - a.x, dy = b.y - a.y;
      const d = Math.sqrt(dx * dx + dy * dy) || 0.01;
      const f = (d - SPRING_LEN) * SPRING;
      const fx = (dx / d) * f;
      const fy = (dy / d) * f;
      a.vx += fx; a.vy += fy;
      b.vx -= fx; b.vy -= fy;
    }

    // 3) 重力 + 速度积分
    for (const n of nodes) {
      n.vx += -n.x * GRAVITY;
      n.vy += -n.y * GRAVITY;
      n.vx *= DAMP; n.vy *= DAMP;
      n.x += n.vx; n.y += n.vy;
    }

    // 4) 碰撞避让（位置约束，确保节点圆不重叠）
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i], b = nodes[j];
        const minD = nodeRadius(a) + nodeRadius(b) + COLLIDE_PAD;
        const dx = b.x - a.x, dy = b.y - a.y;
        const d = Math.sqrt(dx * dx + dy * dy) || 0.01;
        if (d < minD) {
          const half = (minD - d) * 0.5;
          const ux = dx / d, uy = dy / d;
          a.x -= ux * half; a.y -= uy * half;
          b.x += ux * half; b.y += uy * half;
        }
      }
    }
  }
}

// ═══════════════════════════════════════════════════════════════════════════
// Toolbar / Legends / shared chips
// ═══════════════════════════════════════════════════════════════════════════

function Toolbar({
  onZoomIn, onZoomOut, onReset, k,
}: {
  onZoomIn: () => void;
  onZoomOut: () => void;
  onReset: () => void;
  k: number;
}) {
  return (
    <div
      className="absolute bottom-4 left-4 flex items-center gap-1 px-1.5 py-1.5 rounded-lg z-20"
      style={{
        background: "var(--bg-glass)",
        border: "1px solid var(--border-faint)",
        backdropFilter: "blur(8px)",
      }}
    >
      <ToolBtn onClick={onZoomOut} title="缩小 (滚轮)">
        <IconZoomOut />
      </ToolBtn>
      <span
        className="px-1.5 text-[10px] tabular-nums select-none"
        style={{
          color: "var(--text-tertiary)",
          fontFamily: "var(--font-jetbrains), monospace",
          minWidth: 36,
          textAlign: "center",
        }}
      >
        {Math.round(k * 100)}%
      </span>
      <ToolBtn onClick={onZoomIn} title="放大 (滚轮)">
        <IconZoomIn />
      </ToolBtn>
      <span
        className="w-px h-4 mx-0.5"
        style={{ background: "var(--border-faint)" }}
        aria-hidden
      />
      <ToolBtn onClick={onReset} title="自动居中 / 适应窗口">
        <IconFit />
      </ToolBtn>
    </div>
  );
}

function ToolBtn({
  onClick, children, title,
}: {
  onClick: () => void;
  children: React.ReactNode;
  title: string;
}) {
  return (
    <button
      onClick={onClick}
      title={title}
      aria-label={title}
      className="w-7 h-7 grid place-items-center rounded hover:opacity-100 opacity-85 transition-opacity"
      style={{ background: "var(--bg-card)", color: "var(--text-secondary)" }}
    >
      {children}
    </button>
  );
}

// ─── Toolbar icons ───────────────────────────────────────────────────────────

function IconZoomIn() {
  return (
    <svg
      width="14" height="14" viewBox="0 0 24 24"
      fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
      aria-hidden
    >
      <circle cx="11" cy="11" r="7" />
      <line x1="21" y1="21" x2="16.65" y2="16.65" />
      <line x1="11" y1="8" x2="11" y2="14" />
      <line x1="8" y1="11" x2="14" y2="11" />
    </svg>
  );
}

function IconZoomOut() {
  return (
    <svg
      width="14" height="14" viewBox="0 0 24 24"
      fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
      aria-hidden
    >
      <circle cx="11" cy="11" r="7" />
      <line x1="21" y1="21" x2="16.65" y2="16.65" />
      <line x1="8" y1="11" x2="14" y2="11" />
    </svg>
  );
}

function IconFit() {
  // 四角向内的 maximize 图标 —— 表示"适应/居中"
  return (
    <svg
      width="14" height="14" viewBox="0 0 24 24"
      fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
      aria-hidden
    >
      <path d="M8 3H5a2 2 0 0 0-2 2v3" />
      <path d="M21 8V5a2 2 0 0 0-2-2h-3" />
      <path d="M3 16v3a2 2 0 0 0 2 2h3" />
      <path d="M16 21h3a2 2 0 0 0 2-2v-3" />
    </svg>
  );
}

function DepthLegend() {
  return (
    <div
      className="absolute bottom-16 left-4 flex items-center gap-3 px-3 py-2 rounded-lg z-10"
      style={{
        background: "var(--bg-glass)",
        border: "1px solid var(--border-faint)",
        backdropFilter: "blur(8px)",
      }}
    >
      <span
        className="text-[10px] tracking-widest"
        style={{
          color: "var(--text-tertiary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        DEPTH
      </span>
      {DEPTH_COLORS.map((c, i) => (
        <span
          key={i}
          className="flex items-center gap-1.5 text-[11px]"
          style={{ color: "var(--text-secondary)" }}
        >
          <i className="w-2.5 h-2.5 rounded-full" style={{ background: c }} />
          L{i}
          {i === DEPTH_COLORS.length - 1 ? "+" : ""}
        </span>
      ))}
    </div>
  );
}

function RelationLegend() {
  return (
    <div
      className="absolute bottom-16 left-4 flex items-center gap-3 px-3 py-2 rounded-lg z-10"
      style={{
        background: "var(--bg-glass)",
        border: "1px solid var(--border-faint)",
        backdropFilter: "blur(8px)",
      }}
    >
      <span
        className="text-[10px] tracking-widest"
        style={{
          color: "var(--text-tertiary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        RELATION
      </span>
      <span
        className="flex items-center gap-1.5 text-[11px]"
        style={{ color: "var(--text-secondary)" }}
      >
        <span
          className="inline-block w-6 h-px"
          style={{ background: "linear-gradient(to right,#A78BFA,#4DD6FF)" }}
        />
        对象属性
      </span>
      <span style={{ color: "var(--text-faint)" }}>·</span>
      <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
        节点大小 ∝ 度数
      </span>
      <span style={{ color: "var(--text-faint)" }}>·</span>
      <span
        className="text-[11px]"
        style={{
          color: "var(--text-tertiary)",
          fontFamily: "var(--font-jetbrains), monospace",
        }}
      >
        悬停节点 → 显示属性名
      </span>
    </div>
  );
}

function Chip({ label, color }: { label: string; color: string }) {
  return (
    <span
      className="px-2 py-[3px] rounded text-[11px]"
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

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mb-6">
      <div
        className="text-[10px] tracking-widest uppercase mb-3"
        style={{
          fontFamily: "var(--font-jetbrains), monospace",
          color: "var(--text-tertiary)",
        }}
      >
        {title}
      </div>
      {children}
    </div>
  );
}

function TabBtn({
  active, onClick, children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className="px-3 py-[6px] rounded text-[12px] transition-colors"
      style={{
        background: active ? "rgba(167,139,250,0.16)" : "transparent",
        color: active ? "#A78BFA" : "var(--text-tertiary)",
        border: active
          ? "1px solid rgba(167,139,250,0.32)"
          : "1px solid transparent",
        fontFamily: "var(--font-jetbrains), monospace",
      }}
    >
      {children}
    </button>
  );
}

function EmptyHint({ text }: { text: string }) {
  return (
    <div className="flex items-center justify-center h-full min-h-[300px]">
      <span className="text-[13px]" style={{ color: "var(--text-faint)" }}>
        {text}
      </span>
    </div>
  );
}

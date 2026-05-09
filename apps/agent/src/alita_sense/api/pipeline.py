"""Data Pipeline API · M5。

R2RML/OBDA 元数据解析与可视化端点。

端点:
  GET /pipeline/topology              → 4 阶段拓扑 + 覆盖率
  GET /pipeline/triples-maps          → 所有 TriplesMap 列表（按源表分组）
  GET /pipeline/triples-maps/{id}     → 单个 TriplesMap 详情 + 列类型 + 样例行
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import aiomysql
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..db import get_pool

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


# ─── OBDA Parser ─────────────────────────────────────────────────────────────


@dataclass
class POPair:
    """target 中的一个谓词-对象对。"""
    predicate_iri: str
    predicate_local: str
    kind: str               # 'data' | 'object'
    column: str | None      # 数据属性引用的列；对象属性引用 IRI 模板里的列
    datatype: str | None    # 'xsd:string' / 'xsd:decimal' / ...
    target_template: str | None  # 对象属性的目标 IRI 模板（如 data:enterprise/{id}）


@dataclass
class TargetGroup:
    """一个 mapping 的 target 段里若干个独立 subject —— 通常 1 个，含子图时多个。"""
    subject_template: str
    class_iri: str | None
    class_local: str | None
    po_pairs: list[POPair] = field(default_factory=list)


@dataclass
class ParsedMapping:
    id: str
    source_table: str
    source_columns: list[str]
    where_conditions: str
    target_groups: list[TargetGroup]
    raw_target: str
    raw_source: str

    @property
    def primary_class_iri(self) -> str | None:
        for g in self.target_groups:
            if g.class_iri:
                return g.class_iri
        return None

    @property
    def primary_class_local(self) -> str | None:
        for g in self.target_groups:
            if g.class_local:
                return g.class_local
        return None

    @property
    def kind(self) -> str:
        # 'main' = 至少有一个 class assertion；'link' = 仅关系连接
        return "main" if self.primary_class_iri else "link"

    @property
    def po_count(self) -> int:
        return sum(len(g.po_pairs) for g in self.target_groups)


def _smart_split(text: str, delim: str) -> list[str]:
    """按 delim 切分，跳过 "..." 字面量内部。"""
    parts: list[str] = []
    cur: list[str] = []
    in_str = False
    escape = False
    for ch in text:
        if escape:
            cur.append(ch)
            escape = False
        elif ch == "\\":
            cur.append(ch)
            escape = True
        elif ch == '"':
            in_str = not in_str
            cur.append(ch)
        elif ch == delim and not in_str:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur))
    return parts


def _expand_iri(token: str, prefixes: dict[str, str]) -> str:
    """token 形如 :Enterprise / xsd:decimal / <http://...> → 完整 IRI。"""
    if not token:
        return ""
    token = token.strip()
    if token.startswith("<") and token.endswith(">"):
        return token[1:-1]
    if ":" in token:
        prefix, local = token.split(":", 1)
        if prefix in prefixes:
            return prefixes[prefix] + local
        if prefix == "" and "" in prefixes:
            return prefixes[""] + local
    return token


def _local_part(token: str) -> str:
    if not token:
        return ""
    token = token.strip()
    if token.startswith("<") and token.endswith(">"):
        token = token[1:-1]
        return token.rsplit("/", 1)[-1].rsplit("#", 1)[-1]
    if ":" in token:
        return token.split(":", 1)[1]
    return token


def _parse_po(pred: str, obj: str, prefixes: dict[str, str]) -> POPair:
    pred_iri = _expand_iri(pred, prefixes)
    pred_local = _local_part(pred)
    obj = obj.strip()

    if obj.startswith('"'):
        col_m = re.search(r"\{(\w+)\}", obj)
        dt_m = re.search(r"\^\^(\S+)", obj)
        dt = dt_m.group(1) if dt_m else "xsd:string"
        return POPair(
            predicate_iri=pred_iri,
            predicate_local=pred_local,
            kind="data",
            column=col_m.group(1) if col_m else None,
            datatype=dt,
            target_template=None,
        )

    # 对象属性：`data:enterprise/{entity_id}` 或完整 <iri>
    col_m = re.search(r"\{(\w+)\}", obj)
    return POPair(
        predicate_iri=pred_iri,
        predicate_local=pred_local,
        kind="object",
        column=col_m.group(1) if col_m else None,
        datatype=None,
        target_template=obj,
    )


def _parse_target(target: str, prefixes: dict[str, str]) -> list[TargetGroup]:
    """解析 target 段 → 多个 TargetGroup（每个 subject 一个）。"""
    target_clean = re.sub(r"\s+", " ", target).strip()
    sentences = _smart_split(target_clean, ".")
    groups: list[TargetGroup] = []
    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        m = re.match(r"^(\S+)\s+(.+)$", sent)
        if not m:
            continue
        subject = m.group(1)
        rest = m.group(2)
        parts = _smart_split(rest, ";")
        cls = None
        po_pairs: list[POPair] = []
        for p in parts:
            p = p.strip()
            if not p:
                continue
            sp = re.match(r"^(\S+)\s+(.+)$", p)
            if not sp:
                continue
            pred, obj = sp.group(1), sp.group(2).strip()
            if pred == "a":
                cls = obj
            else:
                po_pairs.append(_parse_po(pred, obj, prefixes))
        groups.append(TargetGroup(
            subject_template=subject,
            class_iri=_expand_iri(cls, prefixes) if cls else None,
            class_local=_local_part(cls) if cls else None,
            po_pairs=po_pairs,
        ))
    return groups


def _parse_source(source: str) -> tuple[str, list[str], str]:
    """解析 source SQL → (FROM 表名, SELECT 列别名列表, WHERE 文本)。"""
    source = source.strip()
    table = ""
    fm = re.search(r"(?is)\bFROM\s+(\w+)", source)
    if fm:
        table = fm.group(1)

    columns: list[str] = []
    sm = re.search(r"(?is)^SELECT\s+(.*?)\s+FROM\s+", source)
    if sm:
        cols_text = sm.group(1)
        # 按逗号分，跳过括号内
        for c in re.split(r",(?![^(]*\))", cols_text):
            c = c.strip()
            if not c:
                continue
            am = re.search(r"(?i)\bAS\s+(\w+)\s*$", c)
            if am:
                columns.append(am.group(1))
            else:
                # 取最后一个 token
                tokens = c.split()
                columns.append(tokens[-1] if tokens else "")

    where = ""
    wm = re.search(r"(?is)\bWHERE\b(.*)$", source)
    if wm:
        where = wm.group(1).strip()

    return table, columns, where


def parse_obda(text: str) -> tuple[dict[str, str], list[ParsedMapping]]:
    # 去除 ;; 注释
    text = re.sub(r"(?m)^\s*;;.*$", "", text)

    prefixes: dict[str, str] = {}
    pre_m = re.search(r"\[PrefixDeclaration\]\s*\n(.+?)(?=\[)", text, re.S)
    if pre_m:
        for line in pre_m.group(1).strip().splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) == 2:
                prefixes[parts[0].rstrip(":")] = parts[1]

    map_m = re.search(
        r"\[MappingDeclaration\]\s*@collection\s*\[\[(.+?)\]\]", text, re.S
    )
    if not map_m:
        return prefixes, []

    map_text = map_m.group(1)
    blocks = re.split(r"(?m)^mappingId\s+", map_text)

    mappings: list[ParsedMapping] = []
    for blk in blocks[1:]:
        lines = blk.split("\n")
        mid = lines[0].strip()
        body = "\n".join(lines[1:])

        target_m = re.search(r"(?ms)^\s*target\s+(.*?)(?=^\s*source\s+)", body)
        source_m = re.search(r"(?ms)^\s*source\s+(.*)\Z", body)
        target = target_m.group(1).strip() if target_m else ""
        source = source_m.group(1).strip() if source_m else ""

        target_groups = _parse_target(target, prefixes)
        table, columns, where = _parse_source(source)

        mappings.append(ParsedMapping(
            id=mid,
            source_table=table,
            source_columns=columns,
            where_conditions=where,
            target_groups=target_groups,
            raw_target=target,
            raw_source=source,
        ))

    return prefixes, mappings


# ─── Caching layer ───────────────────────────────────────────────────────────


# 进程级缓存：解析结果按文件 mtime 失效。
# 编辑 mapping.obda 后无需重启 agent；下一次访问 /pipeline/* 自动重新解析。
# 注意：Ontop 侧不会自动重载，仍需 `docker compose restart ontop` 才能让
# SPARQL 改写用上新 mapping —— 见 spec §12.4 末注。
_cache: dict[str, Any] = {}


def _obda_path() -> Path:
    # 优先级：env > ProjectRegistry 默认项目 > docker /app/ontop > repo apps/ontop（旧）
    env = os.environ.get("ONTOP_MAPPING_FILE")
    if env and Path(env).exists():
        return Path(env)
    from ..projects import get_registry
    p = get_registry().default()
    if p is not None and p.mapping_path.exists():
        return p.mapping_path
    candidates = [Path("/app/ontop/mapping.obda")]
    here = Path(__file__).resolve()
    for n in range(3, 8):
        try:
            candidates.append(here.parents[n] / "apps" / "ontop" / "mapping.obda")
        except IndexError:
            break
    for c in candidates:
        if c.exists():
            return c
    return Path("/app/ontop/mapping.obda")


def _load_mappings() -> tuple[dict[str, str], list[ParsedMapping]]:
    path = _obda_path()
    if not path.exists():
        return {}, []
    mtime = path.stat().st_mtime
    cached = _cache.get("obda")
    if cached is not None and _cache.get("mtime") == mtime:
        return cached
    text = path.read_text(encoding="utf-8")
    result = parse_obda(text)
    _cache["obda"] = result
    _cache["mtime"] = mtime
    return result


def _is_derived(m: ParsedMapping) -> bool:
    """启发式：派生映射 = id 以 Derived/Demo- 开头 OR source 表名以 v_ 开头。"""
    return (
        m.id.startswith(("Derived-", "Demo-"))
        or m.source_table.startswith("v_")
    )


# ─── DB helpers ──────────────────────────────────────────────────────────────


async def _try_pool() -> aiomysql.Pool | None:
    """获取 MySQL 连接池。若启动时 init 失败（如 DB 当时不可达），现场惰性重试。"""
    try:
        return get_pool()
    except RuntimeError:
        pass
    # 启动时 init 失败的话，现场重试一次（DB 已恢复 → 后续端点立刻可用，不需重启 agent）
    try:
        from ..db import init_pool
        return await init_pool()
    except Exception:
        return None


async def _fetch_table_stats() -> dict[str, dict[str, Any]] | None:
    """{table_name: {rows: int, comment: str}}（INFORMATION_SCHEMA 近似行数）。"""
    pool = await _try_pool()
    if pool is None:
        return None
    db = os.environ.get("MYSQL_DB", "lanxiang")
    sql = """
        SELECT TABLE_NAME, TABLE_ROWS, TABLE_COMMENT
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = %s
    """
    try:
        async with pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute(sql, (db,))
                rows = await cur.fetchall()
        return {
            r["TABLE_NAME"]: {
                "rows": int(r["TABLE_ROWS"] or 0),
                "comment": r["TABLE_COMMENT"] or "",
            }
            for r in rows
        }
    except Exception:
        return None


async def _fetch_column_meta(table: str) -> dict[str, dict[str, Any]] | None:
    pool = await _try_pool()
    if pool is None:
        return None
    db = os.environ.get("MYSQL_DB", "lanxiang")
    sql = """
        SELECT COLUMN_NAME, DATA_TYPE, COLUMN_COMMENT, IS_NULLABLE,
               CHARACTER_MAXIMUM_LENGTH AS char_len
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        ORDER BY ORDINAL_POSITION
    """
    try:
        async with pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute(sql, (db, table))
                rows = await cur.fetchall()
        return {
            r["COLUMN_NAME"]: {
                "type": (r["DATA_TYPE"] or "").upper(),
                "comment": r["COLUMN_COMMENT"] or "",
                "nullable": r["IS_NULLABLE"] == "YES",
                "char_len": r["char_len"],
            }
            for r in rows
        }
    except Exception:
        return None


async def _fetch_sample_row(sql: str) -> dict[str, Any] | None:
    pool = await _try_pool()
    if pool is None:
        return None
    sql_clean = sql.rstrip(";").strip()
    if not re.search(r"(?i)\bLIMIT\s+\d+", sql_clean):
        sql_clean += " LIMIT 1"
    try:
        async with pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute(sql_clean)
                row = await cur.fetchone()
        if row is None:
            return None
        return {k: (str(v) if v is not None else None) for k, v in row.items()}
    except Exception:
        return None


# ─── Schemas (Pydantic) ──────────────────────────────────────────────────────


class CoverageStats(BaseModel):
    classes_mapped: int
    classes_total: int
    tables_used: int
    tables_total: int
    derived_views_total: int
    object_props_mapped: int
    object_props_total: int
    unmapped_classes: list[dict[str, str]]
    unused_tables: list[str]


class TopologyStage(BaseModel):
    key: str               # 'mysql' | 'r2rml' | 'ontop' | 'ontology'
    title: str
    subtitle: str
    primary_metric: str
    primary_label: str
    secondary_metric: str | None = None
    secondary_label: str | None = None
    status: str            # 'ok' | 'warn' | 'err' | 'idle'
    status_label: str | None = None


class TopologyResponse(BaseModel):
    stages: list[TopologyStage]
    coverage: CoverageStats
    derived_views: list[dict[str, str]]


class POEntry(BaseModel):
    predicate_iri: str
    predicate_local: str
    kind: str
    column: str | None
    column_type: str | None = None  # SQL 类型 from INFORMATION_SCHEMA
    column_comment: str | None = None
    datatype: str | None
    target_template: str | None
    sample_value: str | None = None


class TargetGroupDTO(BaseModel):
    subject_template: str
    class_iri: str | None
    class_local: str | None
    po_pairs: list[POEntry]


class TriplesMapSummary(BaseModel):
    id: str
    source_table: str
    source_group: str       # 用于左栏分组的逻辑组（按表名）
    primary_class_local: str | None
    primary_class_iri: str | None
    kind: str               # 'main' | 'link' | 'derived'
    po_count: int
    column_count: int
    status: str             # 'ok' | 'warn'


class TriplesMapsListResponse(BaseModel):
    total: int
    groups: list[dict[str, Any]]   # [{ key, title, count, mappings }]


class TriplesMapDetail(BaseModel):
    id: str
    kind: str
    source_table: str
    source_columns: list[str]
    raw_source: str
    raw_target: str
    target_groups: list[TargetGroupDTO]
    unmapped_columns: list[str]
    table_meta: dict[str, Any] | None = None  # rows / comment from INFORMATION_SCHEMA
    sample_row: dict[str, str | None] | None = None


# ─── Helpers for endpoints ───────────────────────────────────────────────────


def _group_for(m: ParsedMapping) -> tuple[str, str]:
    """(group_key, group_title) 用于左栏分组。"""
    if _is_derived(m):
        return "derived", "派生视图"
    return f"tbl:{m.source_table}", m.source_table


# ─── Endpoints ───────────────────────────────────────────────────────────────


@router.get("/topology", response_model=TopologyResponse)
async def get_topology(request: Request) -> TopologyResponse:
    prefixes, mappings = _load_mappings()

    # ontology TBox（从 app.state 拿到，已加载）
    state = getattr(request.app.state, "alita", None)
    tbox = state.tbox if state else None

    classes_total = len(tbox.classes) if tbox else 0
    object_props_total = len(tbox.object_properties) if tbox else 0

    # mapped class IRIs
    mapped_class_iris = {
        g.class_iri for m in mappings for g in m.target_groups if g.class_iri
    }
    classes_mapped = (
        len(mapped_class_iris & set(tbox.classes.keys())) if tbox else len(mapped_class_iris)
    )

    # mapped object props
    mapped_op_iris = {
        po.predicate_iri
        for m in mappings
        for g in m.target_groups
        for po in g.po_pairs
        if po.kind == "object"
    }
    object_props_mapped = (
        len(mapped_op_iris & set(tbox.object_properties.keys())) if tbox else len(mapped_op_iris)
    )

    # 表使用率
    tables_used_set = {m.source_table for m in mappings if m.source_table and not m.source_table.startswith("v_")}
    table_stats = await _fetch_table_stats()
    if table_stats:
        all_tables = [t for t in table_stats.keys() if not t.startswith("v_")]
        tables_total = len(all_tables)
        unused = sorted([t for t in all_tables if t not in tables_used_set])
    else:
        tables_total = len(tables_used_set)
        unused = []

    # 派生视图
    derived_views = sorted({m.source_table for m in mappings if _is_derived(m)})
    derived_views_total = len(derived_views)

    # 未映射类（按 label 排序，最多 24 个）
    unmapped_classes: list[dict[str, str]] = []
    if tbox:
        for iri, cls in tbox.classes.items():
            if iri in mapped_class_iris:
                continue
            unmapped_classes.append({
                "iri": iri,
                "label": (cls.labels.primary or cls.labels.standard_name or iri.rsplit("/", 1)[-1]),
                "standard_name": cls.labels.standard_name or "",
            })
        unmapped_classes.sort(key=lambda x: x["label"])

    coverage = CoverageStats(
        classes_mapped=classes_mapped,
        classes_total=classes_total,
        tables_used=len(tables_used_set),
        tables_total=tables_total,
        derived_views_total=derived_views_total,
        object_props_mapped=object_props_mapped,
        object_props_total=object_props_total,
        unmapped_classes=unmapped_classes,
        unused_tables=unused,
    )

    # 4 stages
    total_rows = sum(s["rows"] for s in (table_stats or {}).values())
    stages = [
        TopologyStage(
            key="mysql",
            title="MySQL",
            subtitle=os.environ.get("MYSQL_DB", "lanxiang"),
            primary_metric=str(tables_total) if tables_total else "—",
            primary_label="张表",
            secondary_metric=_humanize(total_rows) if total_rows else None,
            secondary_label="行" if total_rows else None,
            status="ok" if table_stats is not None else "idle",
            status_label="ONLINE" if table_stats is not None else "OFFLINE",
        ),
        TopologyStage(
            key="r2rml",
            title="R2RML 映射",
            subtitle=Path(_obda_path()).name,
            primary_metric=str(len(mappings)),
            primary_label="TriplesMap",
            secondary_metric=str(derived_views_total),
            secondary_label="派生视图",
            status="ok",
            status_label="LOADED",
        ),
        TopologyStage(
            key="ontop",
            title="Ontop",
            subtitle="5.1.3 · OBDA",
            primary_metric="SPARQL",
            primary_label="→ SQL",
            secondary_metric="QL",
            secondary_label=None,
            status="ok",
            status_label="HEALTHY",
        ),
        TopologyStage(
            key="ontology",
            title="本体视图",
            subtitle="蓝象 0503",
            primary_metric=str(classes_total),
            primary_label="类",
            secondary_metric=str(object_props_total),
            secondary_label="对象属性",
            status="ok",
            status_label="ALIGNED",
        ),
    ]

    return TopologyResponse(
        stages=stages,
        coverage=coverage,
        derived_views=[{"name": v} for v in derived_views],
    )


def _humanize(n: int) -> str:
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return f"{n / 1000:.1f}K"
    return f"{n / 1_000_000:.1f}M"


@router.get("/triples-maps", response_model=TriplesMapsListResponse)
async def list_triples_maps() -> TriplesMapsListResponse:
    _, mappings = _load_mappings()

    # group by source table（派生单独一组）
    grouped: dict[str, list[TriplesMapSummary]] = {}
    titles: dict[str, str] = {}

    for m in mappings:
        key, title = _group_for(m)
        titles[key] = title
        kind = "derived" if _is_derived(m) else m.kind
        status = "ok"
        # 启发式：if column count > 0 but po_count == 0，标 warn
        if m.po_count == 0 and not _is_derived(m):
            status = "warn"

        summary = TriplesMapSummary(
            id=m.id,
            source_table=m.source_table,
            source_group=title,
            primary_class_local=m.primary_class_local,
            primary_class_iri=m.primary_class_iri,
            kind=kind,
            po_count=m.po_count,
            column_count=len(m.source_columns),
            status=status,
        )
        grouped.setdefault(key, []).append(summary)

    # 排序：主表组按 mapping 数降序，派生最后
    group_keys = sorted(
        grouped.keys(),
        key=lambda k: (k == "derived", -len(grouped[k]), titles[k]),
    )
    groups = [
        {
            "key": k,
            "title": titles[k],
            "count": len(grouped[k]),
            "mappings": [s.model_dump() for s in grouped[k]],
        }
        for k in group_keys
    ]
    return TriplesMapsListResponse(total=len(mappings), groups=groups)


@router.get("/triples-maps/{mapping_id}", response_model=TriplesMapDetail)
async def get_triples_map(mapping_id: str) -> TriplesMapDetail:
    _, mappings = _load_mappings()
    m = next((x for x in mappings if x.id == mapping_id), None)
    if m is None:
        raise HTTPException(404, f"TriplesMap '{mapping_id}' not found")

    col_meta = await _fetch_column_meta(m.source_table) if m.source_table else None
    sample_row = await _fetch_sample_row(m.raw_source) if m.raw_source else None

    # mapped column set 用于 unmapped_columns 计算
    mapped_cols: set[str] = set()
    for g in m.target_groups:
        for po in g.po_pairs:
            if po.column:
                mapped_cols.add(po.column)
    unmapped_columns = [c for c in m.source_columns if c and c not in mapped_cols]

    target_groups: list[TargetGroupDTO] = []
    for g in m.target_groups:
        po_dtos: list[POEntry] = []
        for po in g.po_pairs:
            col_info = col_meta.get(po.column) if col_meta and po.column else None
            sv = None
            if sample_row and po.column and po.column in sample_row:
                sv = sample_row[po.column]
            po_dtos.append(POEntry(
                predicate_iri=po.predicate_iri,
                predicate_local=po.predicate_local,
                kind=po.kind,
                column=po.column,
                column_type=col_info["type"] if col_info else None,
                column_comment=col_info["comment"] if col_info else None,
                datatype=po.datatype,
                target_template=po.target_template,
                sample_value=sv,
            ))
        target_groups.append(TargetGroupDTO(
            subject_template=g.subject_template,
            class_iri=g.class_iri,
            class_local=g.class_local,
            po_pairs=po_dtos,
        ))

    table_meta_dto = None
    if col_meta is not None:
        # 加上 row count
        stats = await _fetch_table_stats()
        rows = stats.get(m.source_table, {}).get("rows") if stats else None
        comment = stats.get(m.source_table, {}).get("comment") if stats else None
        table_meta_dto = {
            "name": m.source_table,
            "rows": rows,
            "comment": comment,
            "column_count": len(col_meta),
        }

    return TriplesMapDetail(
        id=m.id,
        kind="derived" if _is_derived(m) else m.kind,
        source_table=m.source_table,
        source_columns=m.source_columns,
        raw_source=m.raw_source,
        raw_target=m.raw_target,
        target_groups=target_groups,
        unmapped_columns=unmapped_columns,
        table_meta=table_meta_dto,
        sample_row=sample_row,
    )


# ═════════════════════════════════════════════════════════════════════════════
# M5b · 映射创作工作流 · 后端支撑
# ═════════════════════════════════════════════════════════════════════════════


# ─── Schema endpoint（数据源 schema 探查） ────────────────────────────────────


class SchemaColumn(BaseModel):
    name: str
    type: str
    comment: str
    nullable: bool


class SchemaTable(BaseModel):
    name: str
    comment: str
    rows: int
    column_count: int
    columns: list[SchemaColumn]
    primary_key: str | None       # 启发式推断：UNIQUE NOT NULL / id / rid
    is_mapped: bool                # 表是否被任何 TriplesMap 引用
    mapping_count: int             # 被多少条 mapping 引用


class SourceSchemaResponse(BaseModel):
    source_id: str
    tables: list[SchemaTable]
    total_tables: int
    mapped_tables: int


def _guess_primary_key(cols: list[SchemaColumn]) -> str | None:
    """启发式：UNIQUE 候选优先 id/rid/<name>_id。"""
    candidates = [c for c in cols if not c.nullable]
    if not candidates:
        return cols[0].name if cols else None
    # 优先名为 id / rid / <table>_id
    for c in candidates:
        if c.name.lower() in {"id", "rid", "uid", "uuid"}:
            return c.name
    for c in candidates:
        if c.name.lower().endswith("_id"):
            return c.name
    return candidates[0].name


@router.get("/sources/{source_id}/schema", response_model=SourceSchemaResponse)
async def get_source_schema(source_id: str) -> SourceSchemaResponse:
    """v1: source_id 仅作回显；实际从全局 pool 拉（默认源）。"""
    pool = await _try_pool()
    if pool is None:
        raise HTTPException(503, "Database not available")

    db = os.environ.get("MYSQL_DB", "lanxiang")
    _, mappings = _load_mappings()

    # mapping count per table
    map_counts: dict[str, int] = {}
    for m in mappings:
        if m.source_table:
            map_counts[m.source_table] = map_counts.get(m.source_table, 0) + 1

    # 拉所有表
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT TABLE_NAME, TABLE_ROWS, TABLE_COMMENT FROM INFORMATION_SCHEMA.TABLES "
                "WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME",
                (db,),
            )
            tables_raw = await cur.fetchall()

            # 拉所有列（一次性 join，避免 N+1）
            await cur.execute(
                "SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, COLUMN_COMMENT, IS_NULLABLE, ORDINAL_POSITION "
                "FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = %s "
                "ORDER BY TABLE_NAME, ORDINAL_POSITION",
                (db,),
            )
            cols_raw = await cur.fetchall()

    cols_by_table: dict[str, list[SchemaColumn]] = {}
    for r in cols_raw:
        cols_by_table.setdefault(r["TABLE_NAME"], []).append(SchemaColumn(
            name=r["COLUMN_NAME"],
            type=(r["DATA_TYPE"] or "").upper(),
            comment=r["COLUMN_COMMENT"] or "",
            nullable=r["IS_NULLABLE"] == "YES",
        ))

    tables: list[SchemaTable] = []
    for r in tables_raw:
        tname = r["TABLE_NAME"]
        if tname.startswith("v_"):
            continue  # 视图独立处理（暂不参与 schema 列表）
        cols = cols_by_table.get(tname, [])
        cnt = map_counts.get(tname, 0)
        tables.append(SchemaTable(
            name=tname,
            comment=r["TABLE_COMMENT"] or "",
            rows=int(r["TABLE_ROWS"] or 0),
            column_count=len(cols),
            columns=cols,
            primary_key=_guess_primary_key(cols),
            is_mapped=cnt > 0,
            mapping_count=cnt,
        ))

    return SourceSchemaResponse(
        source_id=source_id,
        tables=tables,
        total_tables=len(tables),
        mapped_tables=sum(1 for t in tables if t.is_mapped),
    )


# ─── Heuristic alignment（启发式 AI 推断映射） ────────────────────────────────


class AlignRequest(BaseModel):
    source_id: str
    table: str
    target_class_iri: str | None = None  # 用户可强制指定目标类


class POSuggestion(BaseModel):
    column: str
    column_type: str
    column_comment: str
    sample_value: str | None
    predicate_iri: str
    predicate_local: str
    kind: str                # 'data' | 'object'
    datatype: str | None     # for data
    target_class: str | None # for object（local 名）
    target_template: str | None
    confidence: float
    reasoning: str


class ClassCandidate(BaseModel):
    iri: str
    local: str
    label: str
    comment: str
    confidence: float
    reasoning: str


class ReverseLink(BaseModel):
    from_class_iri: str
    from_class_local: str
    predicate_local: str
    to_class_iri: str
    to_class_local: str
    fk_column: str
    confidence: float
    reasoning: str


class AlignResponse(BaseModel):
    source_id: str
    table: str
    table_comment: str
    suggested_class: ClassCandidate | None
    alternative_classes: list[ClassCandidate]
    subject_template: str
    subject_column: str | None
    po_suggestions: list[POSuggestion]
    rejected_columns: list[dict[str, str]]
    reverse_links: list[ReverseLink]
    sample_row: dict[str, str | None]


_TYPE_TO_XSD = {
    "VARCHAR": "xsd:string", "CHAR": "xsd:string", "TEXT": "xsd:string",
    "LONGTEXT": "xsd:string", "MEDIUMTEXT": "xsd:string", "TINYTEXT": "xsd:string",
    "INT": "xsd:integer", "BIGINT": "xsd:integer", "TINYINT": "xsd:integer",
    "SMALLINT": "xsd:integer", "MEDIUMINT": "xsd:integer",
    "DECIMAL": "xsd:decimal", "FLOAT": "xsd:decimal", "DOUBLE": "xsd:decimal",
    "NUMERIC": "xsd:decimal",
    "DATE": "xsd:date",
    "DATETIME": "xsd:dateTime", "TIMESTAMP": "xsd:dateTime",
    "TIME": "xsd:time",
}


def _sql_type_to_xsd(sql_type: str) -> str:
    return _TYPE_TO_XSD.get((sql_type or "").upper().split("(")[0], "xsd:string")


def _string_sim(a: str, b: str) -> float:
    """0-1 相似度。简化版：归一化 + token 重合 + 子串包含 加权。"""
    import difflib
    a, b = (a or "").lower().strip(), (b or "").lower().strip()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    # SequenceMatcher
    seq = difflib.SequenceMatcher(None, a, b).ratio()
    # token jaccard
    ta, tb = set(re.findall(r"[\w一-龥]+", a)), set(re.findall(r"[\w一-龥]+", b))
    jac = len(ta & tb) / len(ta | tb) if (ta | tb) else 0.0
    # 子串
    sub = 1.0 if (a in b or b in a) else 0.0
    return 0.5 * seq + 0.3 * jac + 0.2 * sub


def _table_to_resource_name(table: str) -> str:
    """t_base_ent_email → enterprise_email；保守去前缀，去 _ 拼接。"""
    name = table.lower()
    for prefix in ("t_base_ent_", "t_biz_ent_", "t_fin_ent_", "t_ipo_", "t_base_", "t_biz_", "t_fin_", "t_tag_", "t_"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    return name


def _score_classes(table: SchemaTable, classes: dict[str, Any]) -> list[ClassCandidate]:
    """对每个类打分，返回 top 5。"""
    table_signal = f"{table.name} {table.comment}".strip()
    candidates: list[ClassCandidate] = []
    for iri, cls in classes.items():
        local = iri.rsplit("/", 1)[-1].rsplit("#", 1)[-1]
        label = cls.labels.primary or ""
        std = cls.labels.standard_name or ""
        comment = cls.labels.comment or ""

        # 表名 vs 类
        s_table_label = max(_string_sim(table.name, std), _string_sim(table.name, local))
        s_table_lbl = _string_sim(table.name, label)
        s_comment = _string_sim(table.comment, label) if table.comment else 0.0
        s_comment2 = _string_sim(table.comment, comment) if table.comment and comment else 0.0
        s_resource = _string_sim(_table_to_resource_name(table.name), local)

        score = max(s_table_label, s_resource) * 0.45 + s_table_lbl * 0.20 + s_comment * 0.20 + s_comment2 * 0.15
        if score < 0.05:
            continue

        reasons = []
        if s_resource > 0.5:
            reasons.append(f"表名归一化与类名相近 ({s_resource:.2f})")
        if s_comment > 0.3:
            reasons.append(f"表注释与类标签相似 ({s_comment:.2f})")
        if s_table_label > 0.5:
            reasons.append(f"表名与标准名匹配 ({s_table_label:.2f})")

        candidates.append(ClassCandidate(
            iri=iri,
            local=local,
            label=label or local,
            comment=comment[:120],
            confidence=min(round(score, 2), 0.99),
            reasoning="；".join(reasons) or "弱信号匹配",
        ))

    candidates.sort(key=lambda x: -x.confidence)
    return candidates[:5]


def _score_columns(
    table: SchemaTable, target_class_iri: str | None,
    classes: dict[str, Any], object_props: dict[str, Any], data_props: dict[str, Any],
    sample_row: dict[str, str | None],
) -> list[POSuggestion]:
    """对每列推断谓词候选 (top 1)。"""
    suggestions: list[POSuggestion] = []
    # 候选属性 = 全本体属性（v1 不限制 domain，避免错失）
    all_props = list(data_props.items()) + list(object_props.items())

    for col in table.columns:
        col_name = col.name
        sample = sample_row.get(col_name)

        best_iri: str | None = None
        best_kind = "data"
        best_score = 0.0
        best_local = ""
        best_reason = ""
        best_target_class_local: str | None = None
        best_target_template: str | None = None

        # PK / FK 列特殊处理
        is_pk = col_name == table.primary_key
        is_fk_like = col_name.lower().endswith("_id") and not is_pk and col_name.lower() != "rid"

        for iri, prop in all_props:
            local = iri.rsplit("/", 1)[-1].rsplit("#", 1)[-1]
            label = prop.labels.primary or ""
            std = prop.labels.standard_name or ""
            comment = prop.labels.comment or ""

            s_name = max(_string_sim(col_name, local), _string_sim(col_name, std))
            s_lbl = _string_sim(col.comment, label) if col.comment else 0.0
            s_com = _string_sim(col.comment, comment) if col.comment and comment else 0.0
            score = s_name * 0.65 + s_lbl * 0.20 + s_com * 0.15
            if score <= best_score:
                continue
            best_iri = iri
            best_local = local
            best_score = score
            kind_hint = "object" if prop in object_props.values() else "data"
            best_kind = kind_hint
            reasons = []
            if s_name > 0.65: reasons.append(f"列名匹配 ({s_name:.2f})")
            if s_lbl > 0.4:   reasons.append(f"列注释匹配 ({s_lbl:.2f})")
            best_reason = "；".join(reasons) or "弱匹配"

        # FK 推断：列名 _id → 对象属性 + 目标类
        if is_fk_like:
            # 推断 entity_id → :belongsToEnterprise → :Enterprise (按前缀)
            target_part = col_name[:-3].lower()  # entity_id → entity
            for iri, cls in classes.items():
                local = iri.rsplit("/", 1)[-1].rsplit("#", 1)[-1]
                label = cls.labels.primary or ""
                if _string_sim(target_part, local) > 0.5 or _string_sim(target_part, label) > 0.5:
                    # 用 belongsTo<TargetClass> 作为推断的 OP
                    best_kind = "object"
                    best_local = f"belongsTo{local}"
                    best_iri = f"http://ontofly.dev/ontology/{best_local}"
                    best_score = max(best_score, 0.85)
                    best_reason = f"FK 推断 → 目标类 :{local}"
                    best_target_class_local = local
                    best_target_template = f"data:{_table_to_resource_name(target_part + 's')}/{{{col_name}}}"
                    break

        if best_score < 0.30 and not is_pk and not is_fk_like:
            continue  # 过低不推荐

        if is_pk and best_score < 0.50:
            # PK 兜底：保证 PK 至少有一条 mapping
            best_kind = "data"
            best_local = f"{table.name}_pk".replace("t_", "")
            best_iri = f"http://ontofly.dev/ontology/{best_local}"
            best_score = 0.85
            best_reason = "PK 兜底映射"

        if not best_iri:
            continue

        suggestions.append(POSuggestion(
            column=col_name,
            column_type=col.type,
            column_comment=col.comment,
            sample_value=sample,
            predicate_iri=best_iri,
            predicate_local=best_local,
            kind=best_kind,
            datatype=_sql_type_to_xsd(col.type) if best_kind == "data" else None,
            target_class=best_target_class_local,
            target_template=best_target_template,
            confidence=round(best_score, 2),
            reasoning=best_reason,
        ))
    return suggestions


@router.post("/align", response_model=AlignResponse)
async def align_table(body: AlignRequest, request: Request) -> AlignResponse:
    """启发式 AI 推断映射 (v1)。LLM 精化留 v2。"""
    state = getattr(request.app.state, "alita", None)
    tbox = state.tbox if state else None
    if tbox is None:
        raise HTTPException(503, "Ontology TBox not loaded")

    # 拉表元信息
    schema_resp = await get_source_schema(body.source_id)
    table = next((t for t in schema_resp.tables if t.name == body.table), None)
    if table is None:
        raise HTTPException(404, f"Table '{body.table}' not found")

    # 拉一行样例
    sample_sql = f"SELECT * FROM {body.table} LIMIT 1"
    sample_row = await _fetch_sample_row(sample_sql) or {}

    # 推断 class candidates
    class_cands = _score_classes(table, tbox.classes)
    if body.target_class_iri:
        # 用户强制指定目标类
        forced = next((c for c in class_cands if c.iri == body.target_class_iri), None)
        if forced is None and body.target_class_iri in tbox.classes:
            cls = tbox.classes[body.target_class_iri]
            forced = ClassCandidate(
                iri=body.target_class_iri,
                local=body.target_class_iri.rsplit("/", 1)[-1].rsplit("#", 1)[-1],
                label=cls.labels.primary or "",
                comment=cls.labels.comment or "",
                confidence=1.0,
                reasoning="用户指定目标类",
            )
        if forced:
            class_cands = [forced] + [c for c in class_cands if c.iri != forced.iri]

    suggested = class_cands[0] if class_cands else None

    # subject template
    pk = table.primary_key or (table.columns[0].name if table.columns else "id")
    subject_template = f"data:{_table_to_resource_name(table.name)}/{{{pk}}}"

    # PO suggestions
    po_suggestions = _score_columns(
        table, suggested.iri if suggested else None,
        tbox.classes, tbox.object_properties, tbox.data_properties,
        sample_row,
    )

    # rejected columns（被认为不需要映射）
    used_cols = {s.column for s in po_suggestions}
    rejected = [
        {"column": c.name, "reason": "无显著语义匹配，建议人工确认是否需要映射"}
        for c in table.columns if c.name not in used_cols
    ]

    # reverse links（FK 列 → 反向连接）
    reverse_links: list[ReverseLink] = []
    for s in po_suggestions:
        if s.kind == "object" and s.target_class and suggested:
            reverse_links.append(ReverseLink(
                from_class_iri=s.target_class,
                from_class_local=s.target_class,
                predicate_local=f"has{suggested.local}",
                to_class_iri=suggested.iri,
                to_class_local=suggested.local,
                fk_column=s.column,
                confidence=round(s.confidence * 0.9, 2),
                reasoning=f"基于 FK {s.column} 反向推断",
            ))

    return AlignResponse(
        source_id=body.source_id,
        table=body.table,
        table_comment=table.comment,
        suggested_class=suggested,
        alternative_classes=class_cands[1:],
        subject_template=subject_template,
        subject_column=pk,
        po_suggestions=po_suggestions,
        rejected_columns=rejected,
        reverse_links=reverse_links,
        sample_row={k: (str(v) if v is not None else None) for k, v in sample_row.items()},
    )


# ─── Mappings serialize / validate / save ─────────────────────────────────────


class POPairInput(BaseModel):
    predicate_iri: str
    predicate_local: str
    kind: str
    column: str | None = None
    datatype: str | None = None
    target_template: str | None = None


class TriplesMapInput(BaseModel):
    id: str
    source_table: str
    source_columns: list[str]
    where_conditions: str = ""
    subject_template: str
    class_iri: str | None = None
    class_local: str | None = None
    po_pairs: list[POPairInput]
    # 可选附加：reverse link 在 OBDA 里作为单独 mappingId 入
    reverse_link: dict[str, str] | None = None  # { from_template, predicate, to_template }


class SerializeRequest(BaseModel):
    triples_maps: list[TriplesMapInput]


class SerializeResponse(BaseModel):
    obda_text: str


def _shorten_iri(iri: str, prefixes: dict[str, str]) -> str:
    if not iri:
        return ""
    for short, full in prefixes.items():
        if iri.startswith(full):
            local = iri[len(full):]
            return (short + ":" if short else ":") + local
    return f"<{iri}>"


def _emit_tm(tm: TriplesMapInput, prefixes: dict[str, str]) -> str:
    """单个 TriplesMap → OBDA 文本块"""
    lines: list[str] = []
    lines.append(f"mappingId   {tm.id}")

    cls_short = _shorten_iri(tm.class_iri, prefixes) if tm.class_iri else None

    # 构造 target 段
    target_parts: list[str] = []
    if cls_short:
        target_parts.append(f"a {cls_short}")
    for po in tm.po_pairs:
        pred = _shorten_iri(po.predicate_iri, prefixes)
        if po.kind == "data":
            dt = po.datatype or "xsd:string"
            obj = f'"{{{po.column}}}"^^{dt}'
        else:
            obj = po.target_template or f"<{po.predicate_iri}>"
        target_parts.append(f"{pred} {obj}")

    if not target_parts:
        target_parts.append(_shorten_iri(tm.class_iri or "", prefixes) or "rdf:type")

    target_line = f"target      {tm.subject_template} "
    if len(target_parts) == 1:
        lines.append(target_line + target_parts[0] + " .")
    else:
        lines.append(target_line + target_parts[0] + " ;")
        for p in target_parts[1:-1]:
            lines.append(" " * 16 + p + " ;")
        lines.append(" " * 16 + target_parts[-1] + " .")

    # source 段
    cols_str = ", ".join(tm.source_columns) if tm.source_columns else "*"
    src_lines = [f"source      SELECT {cols_str}"]
    src_lines.append(" " * 12 + f"FROM {tm.source_table}")
    if tm.where_conditions:
        src_lines.append(" " * 12 + f"WHERE {tm.where_conditions}")
    lines.extend(src_lines)
    return "\n".join(lines)


@router.post("/mappings/serialize", response_model=SerializeResponse)
async def serialize_mappings(body: SerializeRequest) -> SerializeResponse:
    prefixes, _ = _load_mappings()
    blocks = [_emit_tm(tm, prefixes) for tm in body.triples_maps]
    return SerializeResponse(obda_text="\n\n".join(blocks))


class ValidateRequest(BaseModel):
    obda_text: str
    full_file: bool = False  # True: 输入是完整 .obda 文件；False: 只是 mapping 块


class ValidateError(BaseModel):
    severity: str       # 'error' | 'warning'
    message: str
    line: int | None = None


class ValidateResponse(BaseModel):
    ok: bool
    errors: list[ValidateError]
    parsed_mappings: int


@router.post("/mappings/validate", response_model=ValidateResponse)
async def validate_mappings(body: ValidateRequest, request: Request) -> ValidateResponse:
    """v1 Python 侧轻量校验：parse + IRI 词表 + 列引用一致性。
    v2 升级为调 ontop validate CLI 子进程（spec §12.5）。"""
    state = getattr(request.app.state, "alita", None)
    tbox = state.tbox if state else None

    text = body.obda_text
    if not body.full_file:
        # 包装成完整 OBDA 让 parser 能识别
        existing_prefixes, _ = _load_mappings()
        prefix_block = "[PrefixDeclaration]\n" + "\n".join(
            f"{k}:           {v}" if k else f":           {v}" for k, v in existing_prefixes.items()
        )
        text = f"{prefix_block}\n\n[MappingDeclaration] @collection [[\n\n{text}\n\n]]\n"

    errors: list[ValidateError] = []
    try:
        prefixes, mappings = parse_obda(text)
    except Exception as e:
        return ValidateResponse(ok=False, errors=[
            ValidateError(severity="error", message=f"OBDA 语法解析失败: {e}"),
        ], parsed_mappings=0)

    if not mappings:
        errors.append(ValidateError(severity="warning", message="未解析出任何 TriplesMap"))

    if tbox:
        all_class_iris = set(tbox.classes.keys())
        all_prop_iris = set(tbox.object_properties.keys()) | set(tbox.data_properties.keys())
        for m in mappings:
            for g in m.target_groups:
                if g.class_iri and g.class_iri not in all_class_iris:
                    errors.append(ValidateError(
                        severity="warning",
                        message=f"[{m.id}] 类 {g.class_iri} 在本体 TBox 中未声明（拼写或新增类？）",
                    ))
                # 检查列引用一致性
                for po in g.po_pairs:
                    if po.column and po.column not in m.source_columns:
                        errors.append(ValidateError(
                            severity="error",
                            message=f"[{m.id}] 引用的列 {{{po.column}}} 不在 SELECT 中",
                        ))
                    if po.predicate_iri and po.predicate_iri not in all_prop_iris:
                        errors.append(ValidateError(
                            severity="warning",
                            message=f"[{m.id}] 谓词 {po.predicate_iri} 在本体中未声明",
                        ))

    has_error = any(e.severity == "error" for e in errors)
    return ValidateResponse(ok=not has_error, errors=errors, parsed_mappings=len(mappings))


class SaveRequest(BaseModel):
    obda_text: str               # 替换/追加的 mapping 块（不含 PrefixDeclaration / [[ ]] 包裹）
    mode: Literal["append", "replace_all"] = "append"


class SaveResponse(BaseModel):
    ok: bool
    backup_path: str
    message: str
    triples_maps_after: int


def _backup_dir() -> Path:
    """备份目录：mapping.obda 同级 backups/。挂载在 host 可见处。"""
    d = _obda_path().parent / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _backup_mapping_file() -> str:
    """备份当前 mapping.obda → backups/mapping.obda.bak.<ts>，最多保留 10 份。"""
    src = _obda_path()
    if not src.exists():
        return ""
    ts = time.strftime("%Y%m%d_%H%M%S")
    bak = _backup_dir() / f"{src.name}.bak.{ts}"
    bak.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    backups = sorted(_backup_dir().glob(f"{src.name}.bak.*"), reverse=True)
    for old in backups[10:]:
        try:
            old.unlink()
        except OSError:
            pass
    return str(bak)


@router.post("/mappings/save", response_model=SaveResponse)
async def save_mappings(body: SaveRequest, request: Request) -> SaveResponse:
    # 先校验
    v = await validate_mappings(ValidateRequest(obda_text=body.obda_text, full_file=False), request)
    if not v.ok:
        msgs = "; ".join(e.message for e in v.errors if e.severity == "error")
        raise HTTPException(400, f"校验失败：{msgs}")

    src = _obda_path()
    if not src.exists():
        raise HTTPException(500, f"mapping 文件不存在: {src}")

    # 备份
    bak_path = _backup_mapping_file()

    current = src.read_text(encoding="utf-8")

    if body.mode == "replace_all":
        # 完整替换 [[ ... ]] 内的内容
        new_content = re.sub(
            r"(\[MappingDeclaration\]\s*@collection\s*\[\[)(.*?)(\]\])",
            lambda m: m.group(1) + "\n\n" + body.obda_text.strip() + "\n\n" + m.group(3),
            current,
            count=1,
            flags=re.S,
        )
    else:  # append
        # 在最后一个 mappingId 块之后、]] 之前追加
        new_content = current.replace(
            "]]",
            "\n" + body.obda_text.strip() + "\n\n]]",
            1,
        )

    src.write_text(new_content, encoding="utf-8")
    # 失效 cache
    _cache.pop("obda", None)
    _cache.pop("mtime", None)

    # 重新解析校验
    _, mappings_after = _load_mappings()

    return SaveResponse(
        ok=True,
        backup_path=bak_path,
        message=f"映射已保存 · 备份至 {Path(bak_path).name if bak_path else '(无)'} · 共 {len(mappings_after)} 条 TriplesMap · 重启 Ontop 后 SPARQL 改写生效",
        triples_maps_after=len(mappings_after),
    )

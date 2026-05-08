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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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
    # 多路径回退：env > docker /app/ontop > repo apps/ontop
    env = os.environ.get("ONTOP_MAPPING_FILE")
    if env and Path(env).exists():
        return Path(env)
    candidates = [
        Path("/app/ontop/mapping.obda"),  # docker
    ]
    here = Path(__file__).resolve()
    # 在 repo 中向上找：apps/agent/src/alita_sense/api/pipeline.py
    # parents[0]=api parents[1]=alita_sense parents[2]=src parents[3]=agent parents[4]=apps parents[5]=root
    for n in range(3, 8):
        try:
            candidates.append(here.parents[n] / "apps" / "ontop" / "mapping.obda")
        except IndexError:
            break
    for c in candidates:
        if c.exists():
            return c
    # 最后回退（不存在也返回，让调用方自行处理）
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
    try:
        return get_pool()
    except RuntimeError:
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

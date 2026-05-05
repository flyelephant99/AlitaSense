"""TBox 紧凑 Schema 摘要 · M1.11。

把 ~41 类 / 46 OP / 246 DP 的 TBox 压成 ≤ 2000 tokens 的 prompt 段，
LLM 用它生成 SPARQL（M1.13）。

设计要点：
  • 输出 markdown 格式 — LLM 解析友好且人类可读
  • 类层级：层级树缩进 + 中文 label 提示语义
  • 对象属性：按 domain 分组的 1 行式
  • 数据属性：按 domain 分组 + 每组只显 top-N
  • 派生属性：special section "[virtual]" 标记，LLM 不会误以为 1 跳关系
  • Token 估算：粗略 3 chars/token（中英混合），保 20% 余量
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import OntoClass, ObjectProperty, DataProperty, TBox

# ============================================================================
# Token 估算 (粗略，中英文混合)
# ============================================================================

# 中文 1 char ≈ 1.5 tokens；英文 4 chars ≈ 1 token；混合按 3 chars/token 估
def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 3)


# ============================================================================
# 派生属性元数据（spec §10.1 + §11.4.1）
# ============================================================================

@dataclass(frozen=True)
class DerivedProperty:
    """派生属性 = TBox 里没有但通过 PG 递归 CTE 视图 + R2RML 暴露的虚拟属性。"""

    iri: str            # 完整 IRI
    label: str          # 中文 label
    domain: str         # domain class IRI（紧凑形式如 ":Enterprise"）
    range: str          # range class IRI
    backed_by: str      # 后端实现说明（如 "PG view v_shareholder_path_up"）


# v1 没有派生属性（M2 才落地）；接口预留好让 M2 注入即可
DEFAULT_DERIVED: tuple[DerivedProperty, ...] = ()


# ============================================================================
# 主入口
# ============================================================================

def summarize_tbox(
    tbox: TBox,
    *,
    derived: tuple[DerivedProperty, ...] = DEFAULT_DERIVED,
    max_dp_per_class: int = 15,
    max_tokens: int = 3000,
    drop_cdc_metadata: bool = True,
) -> str:
    """生成紧凑 schema 摘要。

    Args:
        tbox: 加载好的 TBox
        derived: 派生属性列表（v1 默认空；M2 由调用方注入）
        max_dp_per_class: 每个类最多显示几个 DP（控大小）
        max_tokens: 软上限，超出会在 DP 部分截断

    Returns:
        markdown 字符串，可直接拼到 LLM prompt
    """
    parts: list[str] = []

    parts.append(_header(tbox))
    parts.append(_classes_section(tbox))
    parts.append(_object_properties_section(tbox))
    if derived:
        parts.append(_derived_section(derived))
    parts.append(_data_properties_section(tbox, max_dp_per_class, max_tokens, drop_cdc_metadata))

    return "\n\n".join(parts).rstrip() + "\n"


# ============================================================================
# Sections
# ============================================================================

def _header(tbox: TBox) -> str:
    default_ns = tbox.namespaces.get("", "")
    return (
        f"# OWL 2 QL Ontology · 蓝象工商数据\n"
        f"Default prefix `:` = `{default_ns}`\n"
        f"Stats: {len(tbox.classes)}C / "
        f"{len(tbox.object_properties)}OP / {len(tbox.data_properties)}DP"
    )


# ----------------------------------------------------------------------------
# Classes — 层级树
# ----------------------------------------------------------------------------

def _classes_section(tbox: TBox) -> str:
    lines = [f"## Classes ({len(tbox.classes)}) — IRI [zh-label]"]

    # 算每个类的 children 集合（已在 TBox._children 里）
    # 找根类：parents 为空 OR parents 不在本 TBox 中
    own_iris = set(tbox.classes)
    roots = sorted(
        iri for iri, cls in tbox.classes.items()
        if not any(p in own_iris for p in cls.parents)
    )

    seen: set[str] = set()
    for root in roots:
        _emit_class_subtree(tbox, root, depth=0, lines=lines, seen=seen)

    # 漏网（多重继承等）
    missed = sorted(set(tbox.classes) - seen)
    for iri in missed:
        _emit_class_subtree(tbox, iri, depth=0, lines=lines, seen=seen)

    return "\n".join(lines)


def _emit_class_subtree(
    tbox: TBox, iri: str, depth: int, lines: list[str], seen: set[str]
) -> None:
    if iri in seen:
        return
    seen.add(iri)
    cls = tbox.classes[iri]
    label = cls.labels.primary or cls.labels.standard_name or ""
    label_part = f" [{label}]" if label else ""
    lines.append(f"{'  ' * depth}{tbox.compact(iri)}{label_part}")
    children = sorted(tbox._children.get(iri, ()))
    for child in children:
        if child in tbox.classes:
            _emit_class_subtree(tbox, child, depth + 1, lines, seen)


# ----------------------------------------------------------------------------
# Object Properties
# ----------------------------------------------------------------------------

def _object_properties_section(tbox: TBox) -> str:
    lines = [f"## Object Properties ({len(tbox.object_properties)})"]
    # 按 IRI 字母序，显示：name  domain → range
    for iri, op in sorted(tbox.object_properties.items()):
        name = tbox.compact(iri)
        doms = ",".join(sorted(tbox.compact(d) for d in op.domains)) or "?"
        rngs = ",".join(sorted(tbox.compact(r) for r in op.ranges)) or "?"
        lines.append(f"{name}  {doms} → {rngs}")
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# Derived (virtual) properties
# ----------------------------------------------------------------------------

def _derived_section(derived: tuple[DerivedProperty, ...]) -> str:
    lines = [
        f"## Derived (Virtual) Properties · {len(derived)}",
        "_These are backed by PG recursive CTE views; treat as 1-hop in SPARQL._",
        "",
    ]
    for d in sorted(derived, key=lambda x: x.iri):
        lines.append(
            f"`{d.iri}`  {d.domain} → {d.range}  "
            f"[virtual · {d.backed_by}]  — {d.label}"
        )
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# Data Properties — 按 domain 分组 + 每组截断
# ----------------------------------------------------------------------------

_CDC_NAMES = {"cd_create_time", "cd_opt_type", "cd_update_time", "cd_archive_time"}


def _data_properties_section(
    tbox: TBox,
    max_per_class: int,
    token_budget: int,
    drop_cdc: bool = True,
) -> str:
    lines = [f"## Data Properties ({len(tbox.data_properties)} total, by domain)"]

    # 按 domain 分组；同 domain 内按 (有语义注释优先, 字母序) 排序
    by_domain: dict[str, list[tuple[str, DataProperty]]] = {}
    no_domain: list[tuple[str, DataProperty]] = []

    # 名字含这些关键词 → 业务相关，提升优先级
    _SEMANTIC_KEYWORDS = (
        "capital", "percent", "ratio", "amount", "name", "code", "date",
        "address", "status", "count", "level", "kind", "type", "id",
        "industry", "scope", "rank", "title", "rate", "scale",
    )

    def _semantic_priority(item: tuple[str, DataProperty]) -> tuple[int, str]:
        iri, dp = item
        cmt = dp.labels.comment or ""
        boilerplate = cmt.startswith("自 schema 导入") or cmt.startswith("自schema导入")
        local = iri.rsplit("/", 1)[-1].lower()
        has_keyword = any(k in local for k in _SEMANTIC_KEYWORDS)

        # rank: 0=有真注释 | 1=boilerplate但名字含关键词 | 2=boilerplate其它 | 3=无注释无关键词
        if cmt and not boilerplate:
            rank = 0
        elif boilerplate and has_keyword:
            rank = 1
        elif boilerplate:
            rank = 2
        elif has_keyword:
            rank = 1   # 跟 boilerplate+keyword 同级（都比 boilerplate-only 好）
        else:
            rank = 3
        return (rank, iri)

    for iri, dp in tbox.data_properties.items():
        local = iri.rsplit("/", 1)[-1]
        if drop_cdc and local in _CDC_NAMES:
            continue
        if not dp.domains:
            no_domain.append((iri, dp))
            continue
        for d in dp.domains:
            by_domain.setdefault(d, []).append((iri, dp))

    # domain 内按语义优先 + 字母 排序
    for d in by_domain:
        by_domain[d].sort(key=_semantic_priority)

    # 优先按"挂的属性多"排序（high-leverage class 在前）
    domain_order = sorted(
        by_domain,
        key=lambda d: (-len(by_domain[d]), d),
    )

    running_text = "\n".join(lines)
    truncated = 0

    for d_iri in domain_order:
        cls = tbox.classes.get(d_iri)
        d_label = cls.labels.primary if cls and cls.labels.primary else ""
        d_label_part = f" [{d_label}]" if d_label else ""
        d_compact = tbox.compact(d_iri)
        props = by_domain[d_iri]

        block_lines = [
            f"\n### {d_compact}{d_label_part} ({len(props)} props)",
        ]
        shown = props[:max_per_class]
        for iri, dp in shown:
            block_lines.append(_format_dp_line(tbox, iri, dp))
        if len(props) > max_per_class:
            block_lines.append(f"  … ({len(props) - max_per_class} more)")
        block_text = "\n".join(block_lines)

        # Token guard：如果加上后总 token > budget，停止加新 domain block
        if _estimate_tokens(running_text + block_text) > token_budget:
            truncated = len(domain_order) - domain_order.index(d_iri)
            break

        running_text += block_text

    if truncated:
        running_text += (
            f"\n\n_… {truncated} more domain blocks omitted "
            f"(exceeded {token_budget} token budget)_"
        )

    return running_text.rstrip()


def _format_dp_line(tbox: TBox, iri: str, dp: DataProperty) -> str:
    name = tbox.compact(iri)
    if dp.has_type_conflict:
        types = "/".join(sorted(t.split("#")[-1] for t in dp.range_xsds))
        type_part = f"({types}⚠)"
    else:
        rng = dp.range_xsd
        type_part = f"({rng.split('#')[-1]})" if rng else "(?)"
    label = dp.labels.primary or dp.labels.standard_name or ""
    cmt = dp.labels.comment or ""
    # 跳过导入工具产出的 boilerplate 注释（无语义价值）
    if cmt.startswith("自 schema 导入") or cmt.startswith("自schema导入"):
        cmt = ""
    # 优先显 comment（更语义）；fallback label；都为空或与 IRI 同名则不显
    note = cmt.split("。")[0] if cmt else ""
    if not note and label and label != name.lstrip(":"):
        note = label
    note_part = f" — {note}" if note else ""
    return f"- {name} {type_part}{note_part}"


__all__ = [
    "DerivedProperty",
    "DEFAULT_DERIVED",
    "summarize_tbox",
]

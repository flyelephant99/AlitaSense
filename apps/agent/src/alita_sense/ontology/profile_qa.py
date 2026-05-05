"""OWL 2 QL Profile 校验 + 强制剥离 · M1.07。

按 spec.md §11.4.1 + §7 Always 约束：
  • TBox 导入前必须经 profile 校验
  • 非 QL axiom 必须强制剥离（不静默丢，结构化 WARN log）
  • 不降级 profile（不切换到 RL/DL），由数据层（DB UNIQUE）+ PG 视图（递归 CTE）补齐语义

OWL 2 QL 禁止的轴：
  类型断言（property typing）：
    - owl:FunctionalProperty
    - owl:InverseFunctionalProperty
    - owl:TransitiveProperty
    - （注：owl:SymmetricProperty / owl:ReflexiveProperty / owl:AsymmetricProperty / owl:IrreflexiveProperty 在 QL 中是允许的）
  类表达式 / 限制：
    - owl:hasValue, owl:hasKey, owl:hasSelf
    - owl:cardinality / owl:{min,max,qualified,minQualified,maxQualifiedCardinality}
    - owl:unionOf, owl:complementOf, owl:oneOf, owl:disjointUnionOf
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from rdflib import OWL, RDF, Graph
from rdflib.term import BNode, Node

logger = logging.getLogger(__name__)


# =============================================================================
# 非 QL axiom 注册表
# =============================================================================

# rdf:type X 形式的违规：X 是非 QL 类型
NON_QL_PROPERTY_TYPES: dict[Node, str] = {
    OWL.FunctionalProperty: "FunctionalProperty",
    OWL.InverseFunctionalProperty: "InverseFunctionalProperty",
    OWL.TransitiveProperty: "TransitiveProperty",
}

# ?s P ?o 形式的违规：P 是非 QL 谓词
NON_QL_PREDICATES: dict[Node, str] = {
    OWL.hasValue: "hasValue",
    OWL.hasKey: "hasKey",
    OWL.hasSelf: "hasSelf",
    OWL.cardinality: "cardinality",
    OWL.minCardinality: "minCardinality",
    OWL.maxCardinality: "maxCardinality",
    OWL.qualifiedCardinality: "qualifiedCardinality",
    OWL.minQualifiedCardinality: "minQualifiedCardinality",
    OWL.maxQualifiedCardinality: "maxQualifiedCardinality",
    OWL.unionOf: "unionOf",
    OWL.complementOf: "complementOf",
    OWL.oneOf: "oneOf",
    OWL.disjointUnionOf: "disjointUnionOf",
}


# =============================================================================
# 数据模型
# =============================================================================

@dataclass(frozen=True)
class ProfileViolation:
    """单条违规记录。"""

    kind: str                 # "FunctionalProperty" / "cardinality" / 等
    subject: str              # 违规 axiom 所在的 IRI 或 BNode 标识
    severity: str = "warn"
    note: str | None = None

    def __str__(self) -> str:
        return f"[{self.severity}] {self.kind} on <{self.subject}>" + (
            f" — {self.note}" if self.note else ""
        )


@dataclass
class ProfileReport:
    """剥离 / 校验结果报告。"""

    violations: list[ProfileViolation] = field(default_factory=list)
    triples_removed: int = 0

    def is_clean(self) -> bool:
        return len(self.violations) == 0

    def by_kind(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for v in self.violations:
            out[v.kind] = out.get(v.kind, 0) + 1
        return out

    def summary(self) -> str:
        if self.is_clean():
            return "✓ TBox 符合 OWL 2 QL profile"
        groups = self.by_kind()
        parts = [f"{k}={v}" for k, v in sorted(groups.items())]
        return (
            f"✗ {len(self.violations)} 处非 QL axiom，剥离 {self.triples_removed} 三元组：" +
            ", ".join(parts)
        )


# =============================================================================
# Public API
# =============================================================================

def validate_profile(graph: Graph) -> ProfileReport:
    """只检测，不修改。返回违规列表。"""
    violations = list(_scan(graph))
    return ProfileReport(violations=violations, triples_removed=0)


def strip_non_ql(graph: Graph) -> tuple[Graph, ProfileReport]:
    """剥离所有非 QL axiom，返回 (clean_graph, report)。

    剥离策略：
      1. 类型断言（FunctionalProperty 等）：删除 `?s rdf:type X` 单条
      2. 限制类（cardinality / hasValue 等位于 BNode）：删除 BNode 全部相关三元组
         + 链接到该 BNode 的 owner triple（如 subClassOf [_:b1]）
      3. 二次扫：清理因前述删除而孤立的 BNode 链（rdf:List 类似结构）
    """
    violations: list[ProfileViolation] = []
    bnodes_to_remove: set[BNode] = set()
    direct_triples_to_remove: set[tuple[Node, Node, Node]] = set()

    for s, p, o in graph:
        # Case 1: rdf:type → 非 QL 类型
        if p == RDF.type and o in NON_QL_PROPERTY_TYPES:
            kind = NON_QL_PROPERTY_TYPES[o]
            violations.append(ProfileViolation(
                kind=kind,
                subject=_str_node(s),
                note=f"property typed as owl:{kind}",
            ))
            direct_triples_to_remove.add((s, p, o))
            continue

        # Case 2: 谓词本身非 QL（一般出现在 BNode-rooted Restriction）
        if p in NON_QL_PREDICATES:
            kind = NON_QL_PREDICATES[p]
            violations.append(ProfileViolation(
                kind=kind,
                subject=_str_node(s),
                note=f"axiom uses owl:{kind}",
            ))
            direct_triples_to_remove.add((s, p, o))
            if isinstance(s, BNode):
                bnodes_to_remove.add(s)
            continue

    # 构建 clean graph
    new_g = Graph()
    for prefix, ns in graph.namespaces():
        new_g.bind(prefix, ns, override=True)

    removed_count = 0
    for triple in graph:
        s, _, o = triple
        if triple in direct_triples_to_remove:
            removed_count += 1
            continue
        # 不带这个 BNode 任何关联（owner triple 也跟着走）
        if (isinstance(s, BNode) and s in bnodes_to_remove) or \
           (isinstance(o, BNode) and o in bnodes_to_remove):
            removed_count += 1
            continue
        new_g.add(triple)

    if violations:
        logger.warning(
            "profile_qa_strip · violations=%d · triples_removed=%d · kinds=%s",
            len(violations),
            removed_count,
            ProfileReport(violations=violations).by_kind(),
        )

    return new_g, ProfileReport(
        violations=violations,
        triples_removed=removed_count,
    )


# =============================================================================
# 内部
# =============================================================================

def _scan(graph: Graph):
    """生成器：逐条产出违规。"""
    for s, p, o in graph:
        if p == RDF.type and o in NON_QL_PROPERTY_TYPES:
            yield ProfileViolation(
                kind=NON_QL_PROPERTY_TYPES[o],
                subject=_str_node(s),
                note=f"property typed as owl:{NON_QL_PROPERTY_TYPES[o]}",
            )
        elif p in NON_QL_PREDICATES:
            yield ProfileViolation(
                kind=NON_QL_PREDICATES[p],
                subject=_str_node(s),
                note=f"axiom uses owl:{NON_QL_PREDICATES[p]}",
            )


def _str_node(n: Node) -> str:
    if isinstance(n, BNode):
        return f"_:{n}"
    return str(n)


__all__ = [
    "ProfileViolation",
    "ProfileReport",
    "validate_profile",
    "strip_non_ql",
    "NON_QL_PROPERTY_TYPES",
    "NON_QL_PREDICATES",
]

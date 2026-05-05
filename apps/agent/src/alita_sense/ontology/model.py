"""TBox 内部数据模型 · M1.06。

设计目标：
  • 把 OWL 2 QL TBox 解析成 typed 数据结构，供下游模块（M1.07 profile 校验、
    M1.11 schema summarizer、M1.13 SPARQL generator）共享使用。
  • 类层级闭包计算用于"VIP 客户" → 自动展开到所有子类的语义。
  • 保留原始 rdflib Graph 以便 M1.07 做 profile 级别的 raw axiom 扫描。

约定：
  • IRI 用 full URI 字符串；下游通过 namespaces 做 compact 渲染（如 lx:Enterprise）
  • 多语言标签：rdfs:label (中文优先) + ontofly:standardName (英文) + skos:altLabel (别名)
  • 域/值域用 frozenset：处理多 domain 情况
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rdflib import Graph


@dataclass(frozen=True)
class Labels:
    """多语言标签集合。"""

    primary: str | None = None       # rdfs:label (中文优先)
    standard_name: str | None = None # ontofly:standardName (英文标识)
    alt_labels: frozenset[str] = field(default_factory=frozenset)
    comment: str | None = None       # rdfs:comment (描述)

    def best(self) -> str:
        """选最适合 prompt 展示的标签：中文 → 英文 → IRI fallback 由调用方处理。"""
        return self.primary or self.standard_name or ""


@dataclass(frozen=True)
class OntoClass:
    iri: str
    labels: Labels
    parents: frozenset[str]   # 直接父类（rdfs:subClassOf）


@dataclass(frozen=True)
class ObjectProperty:
    iri: str
    labels: Labels
    domains: frozenset[str]   # rdfs:domain
    ranges: frozenset[str]    # rdfs:range
    parents: frozenset[str]   # rdfs:subPropertyOf


@dataclass(frozen=True)
class DataProperty:
    iri: str
    labels: Labels
    domains: frozenset[str]
    range_xsds: frozenset[str]   # 全部声明的 xsd 类型；多于 1 即冲突
    parents: frozenset[str]

    @property
    def range_xsd(self) -> str | None:
        """便利访问：单一 range 时返回它，冲突或缺失时返回 None。"""
        if len(self.range_xsds) == 1:
            return next(iter(self.range_xsds))
        return None

    @property
    def has_type_conflict(self) -> bool:
        return len(self.range_xsds) > 1


@dataclass(frozen=True)
class TBoxStats:
    """与 M1.03 兼容的统计快照。"""

    triples: int
    classes: int
    object_properties: int
    data_properties: int
    sub_class_axioms: int


class TBox:
    """完整的 TBox 模型 + 闭包查询。"""

    def __init__(
        self,
        classes: dict[str, OntoClass],
        object_properties: dict[str, ObjectProperty],
        data_properties: dict[str, DataProperty],
        namespaces: dict[str, str],
        graph: Graph,
    ) -> None:
        self.classes: dict[str, OntoClass] = classes
        self.object_properties: dict[str, ObjectProperty] = object_properties
        self.data_properties: dict[str, DataProperty] = data_properties
        self.namespaces: dict[str, str] = namespaces
        self.graph: Graph = graph

        # 反向索引：parent → set[child]，descendant 查询 O(1) 起点
        self._children: dict[str, set[str]] = {}
        for cls_iri, cls in classes.items():
            for p in cls.parents:
                self._children.setdefault(p, set()).add(cls_iri)

    # ----------------------------------------------------------------
    # 闭包查询
    # ----------------------------------------------------------------

    def class_ancestors(self, iri: str) -> set[str]:
        """所有祖先（不含自身）。"""
        result: set[str] = set()
        stack = [iri]
        while stack:
            cur = stack.pop()
            cls = self.classes.get(cur)
            if cls is None:
                continue
            for p in cls.parents:
                if p not in result:
                    result.add(p)
                    stack.append(p)
        return result

    def class_descendants(self, iri: str) -> set[str]:
        """所有后代（不含自身）。"""
        result: set[str] = set()
        stack = [iri]
        while stack:
            cur = stack.pop()
            for child in self._children.get(cur, ()):
                if child not in result:
                    result.add(child)
                    stack.append(child)
        return result

    def class_with_descendants(self, iri: str) -> set[str]:
        """自身 + 所有后代 — 用于"VIP 客户"自动展开为子类的查询。"""
        return {iri} | self.class_descendants(iri)

    # ----------------------------------------------------------------
    # IRI 紧凑化
    # ----------------------------------------------------------------

    def compact(self, iri: str) -> str:
        """使用已注册的 namespace 把完整 IRI 压成 prefix:local 形式。"""
        for prefix, ns in self.namespaces.items():
            if iri.startswith(ns):
                return f"{prefix}:{iri[len(ns):]}" if prefix else iri[len(ns):]
        return f"<{iri}>"

    # ----------------------------------------------------------------
    # 统计 (M1.03 兼容)
    # ----------------------------------------------------------------

    def stats(self) -> TBoxStats:
        from rdflib import RDFS

        sub_class = sum(1 for _ in self.graph.triples((None, RDFS.subClassOf, None)))
        return TBoxStats(
            triples=len(self.graph),
            classes=len(self.classes),
            object_properties=len(self.object_properties),
            data_properties=len(self.data_properties),
            sub_class_axioms=sub_class,
        )

    # ----------------------------------------------------------------
    # 便利访问
    # ----------------------------------------------------------------

    def __contains__(self, iri: str) -> bool:
        return (
            iri in self.classes
            or iri in self.object_properties
            or iri in self.data_properties
        )

    def __repr__(self) -> str:
        return (
            f"<TBox: {len(self.classes)}C "
            f"{len(self.object_properties)}OP "
            f"{len(self.data_properties)}DP>"
        )

"""TBox 加载器 · M1.06。

升级自 M1.03：把 TTL 解析成完整的 TBox 模型（model.py），含类层级闭包。
"""

from __future__ import annotations

from pathlib import Path

from rdflib import Graph, Literal, Namespace, OWL, RDF, RDFS, URIRef
from rdflib.term import BNode, Node

from .model import DataProperty, Labels, ObjectProperty, OntoClass, TBox, TBoxStats

# ONTOFLY 元模型命名空间（用户 TBox 的源工具 ONTOWING / ontofly.dev）
ONTOFLY = Namespace("http://ontofly.dev/schema/")
SKOS = Namespace("http://www.w3.org/2004/02/skos/core#")


# =============================================================================
# Public API
# =============================================================================

def load_tbox(path: str | Path) -> TBox:
    """从 Turtle 文件加载完整 TBox。

    Raises:
        FileNotFoundError: 文件不存在
        rdflib.exceptions.ParserError: TTL 语法错误
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"TBox file not found: {p}")

    g = Graph()
    g.parse(p, format="turtle")

    classes = _extract_classes(g)
    obj_props = _extract_object_properties(g)
    data_props = _extract_data_properties(g)
    namespaces = {prefix: str(uri) for prefix, uri in g.namespaces()}

    return TBox(
        classes=classes,
        object_properties=obj_props,
        data_properties=data_props,
        namespaces=namespaces,
        graph=g,
    )


def load_tbox_stats(path: str | Path) -> tuple[Graph, TBoxStats]:
    """M1.03 兼容入口，仅做轻量统计。

    保留以避免破坏 verify_inputs.py 等已有调用方。
    """
    tbox = load_tbox(path)
    return tbox.graph, tbox.stats()


# =============================================================================
# 抽取逻辑
# =============================================================================

def _extract_classes(g: Graph) -> dict[str, OntoClass]:
    """提取 owl:Class 定义；跳过 BNode 和 owl:Restriction。"""
    out: dict[str, OntoClass] = {}
    for c in g.subjects(RDF.type, OWL.Class):
        if isinstance(c, BNode):
            continue
        iri = str(c)
        parents = frozenset(
            str(p) for p in g.objects(c, RDFS.subClassOf)
            if not isinstance(p, BNode)  # 跳过匿名父类（owl:Restriction 等）
        )
        out[iri] = OntoClass(iri=iri, labels=_labels_for(g, c), parents=parents)
    return out


def _extract_object_properties(g: Graph) -> dict[str, ObjectProperty]:
    out: dict[str, ObjectProperty] = {}
    for p in g.subjects(RDF.type, OWL.ObjectProperty):
        if isinstance(p, BNode):
            continue
        iri = str(p)
        domains = frozenset(
            str(d) for d in g.objects(p, RDFS.domain) if not isinstance(d, BNode)
        )
        ranges = frozenset(
            str(r) for r in g.objects(p, RDFS.range) if not isinstance(r, BNode)
        )
        parents = frozenset(
            str(par) for par in g.objects(p, RDFS.subPropertyOf)
            if not isinstance(par, BNode)
        )
        out[iri] = ObjectProperty(
            iri=iri,
            labels=_labels_for(g, p),
            domains=domains,
            ranges=ranges,
            parents=parents,
        )
    return out


def _extract_data_properties(g: Graph) -> dict[str, DataProperty]:
    out: dict[str, DataProperty] = {}
    for p in g.subjects(RDF.type, OWL.DatatypeProperty):
        if isinstance(p, BNode):
            continue
        iri = str(p)
        domains = frozenset(
            str(d) for d in g.objects(p, RDFS.domain) if not isinstance(d, BNode)
        )
        # data property 的 range 是 xsd 类型（URIRef）
        range_xsd: str | None = None
        for r in g.objects(p, RDFS.range):
            if not isinstance(r, BNode):
                range_xsd = str(r)
                break
        parents = frozenset(
            str(par) for par in g.objects(p, RDFS.subPropertyOf)
            if not isinstance(par, BNode)
        )
        out[iri] = DataProperty(
            iri=iri,
            labels=_labels_for(g, p),
            domains=domains,
            range_xsd=range_xsd,
            parents=parents,
        )
    return out


def _labels_for(g: Graph, subject: Node) -> Labels:
    """读取该 IRI 的多语言标签。"""
    primary: str | None = None
    standard_name: str | None = None
    alt_labels: list[str] = []
    comment: str | None = None

    for o in g.objects(subject, RDFS.label):
        if isinstance(o, Literal):
            primary = str(o)
            break

    for o in g.objects(subject, ONTOFLY.standardName):
        if isinstance(o, Literal):
            standard_name = str(o)
            break

    for o in g.objects(subject, SKOS.altLabel):
        if isinstance(o, Literal):
            alt_labels.append(str(o))

    for o in g.objects(subject, RDFS.comment):
        if isinstance(o, Literal):
            comment = str(o)
            break

    return Labels(
        primary=primary,
        standard_name=standard_name,
        alt_labels=frozenset(alt_labels),
        comment=comment,
    )


__all__ = ["load_tbox", "load_tbox_stats", "TBox", "TBoxStats"]

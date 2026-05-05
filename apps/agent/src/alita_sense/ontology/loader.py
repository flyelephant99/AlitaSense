"""TBox 加载器 (M1.03 阶段) — 仅做存在性 + 基础解析校验，完整模型在 M1.06 实现。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from rdflib import Graph, RDF, RDFS, OWL


@dataclass(frozen=True)
class TBoxStats:
    """TBox 加载后的统计快照。"""

    triples: int
    classes: int
    object_properties: int
    data_properties: int
    sub_class_axioms: int


def load_tbox(path: str | Path) -> tuple[Graph, TBoxStats]:
    """从 Turtle 文件加载 TBox 并返回图 + 统计。

    Raises:
        FileNotFoundError: 文件不存在
        rdflib.exceptions.ParserError: TTL 语法错误
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"TBox file not found: {p}")

    g = Graph()
    g.parse(p, format="turtle")

    classes = sum(1 for _ in g.subjects(RDF.type, OWL.Class))
    obj_props = sum(1 for _ in g.subjects(RDF.type, OWL.ObjectProperty))
    data_props = sum(1 for _ in g.subjects(RDF.type, OWL.DatatypeProperty))
    sub_class = sum(1 for _ in g.triples((None, RDFS.subClassOf, None)))

    return g, TBoxStats(
        triples=len(g),
        classes=classes,
        object_properties=obj_props,
        data_properties=data_props,
        sub_class_axioms=sub_class,
    )

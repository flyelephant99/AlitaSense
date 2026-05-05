"""M1.07 OWL 2 QL profile validator/stripper 测试。

覆盖：
  • 真实蓝象 TBox：0 违规（验证 ONTOWING 已遵循 QL）
  • 合成 TBox：每种非 QL axiom 单独测试 detect + strip
  • 复合违规 + 剥离后图的清洁性
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from rdflib import Graph

from alita_sense.ontology.profile_qa import (
    ProfileReport,
    ProfileViolation,
    strip_non_ql,
    validate_profile,
)

TBOX_PATH = Path(__file__).resolve().parents[4] / "tests" / "蓝象工商数据0503.ttl"


# ============================================================================
# Helper：从字符串构造 graph
# ============================================================================

PREFIXES = """
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
@prefix lx:   <http://lanxiang.com/ore/ontology#> .
"""


def graph_from(ttl: str) -> Graph:
    g = Graph()
    g.parse(data=PREFIXES + textwrap.dedent(ttl), format="turtle")
    return g


# ============================================================================
# 蓝象 TBox 实测：0 违规
# ============================================================================

@pytest.mark.skipif(not TBOX_PATH.exists(), reason="TBox 用户输入文件未就位")
def test_real_tbox_is_clean() -> None:
    """ONTOWING 导出的蓝象 TBox 应当 0 违规（spec §11.4.1 假设）。"""
    g = Graph()
    g.parse(TBOX_PATH, format="turtle")
    report = validate_profile(g)
    assert report.is_clean(), f"蓝象 TBox 出现非 QL axiom: {report.summary()}"


@pytest.mark.skipif(not TBOX_PATH.exists(), reason="TBox 用户输入文件未就位")
def test_real_tbox_strip_is_noop() -> None:
    g = Graph()
    g.parse(TBOX_PATH, format="turtle")
    cleaned, report = strip_non_ql(g)
    assert report.triples_removed == 0
    assert len(cleaned) == len(g)


# ============================================================================
# 类型断言型违规（FunctionalProperty / TransitiveProperty / InverseFunctional）
# ============================================================================

def test_detects_functional_property() -> None:
    g = graph_from("""
        lx:actsOnBehalfOf rdf:type owl:ObjectProperty , owl:FunctionalProperty .
    """)
    report = validate_profile(g)
    assert not report.is_clean()
    kinds = report.by_kind()
    assert kinds.get("FunctionalProperty") == 1


def test_detects_transitive_property() -> None:
    g = graph_from("""
        lx:inheritsRole rdf:type owl:ObjectProperty , owl:TransitiveProperty .
    """)
    report = validate_profile(g)
    assert report.by_kind().get("TransitiveProperty") == 1


def test_detects_inverse_functional() -> None:
    g = graph_from("""
        lx:hasUniqueId rdf:type owl:ObjectProperty , owl:InverseFunctionalProperty .
    """)
    report = validate_profile(g)
    assert report.by_kind().get("InverseFunctionalProperty") == 1


def test_strip_functional_keeps_property_intact() -> None:
    """剥离 FunctionalProperty 应保留 ObjectProperty 类型，删除 functional 类型断言。"""
    g = graph_from("""
        lx:actsOnBehalfOf rdf:type owl:ObjectProperty , owl:FunctionalProperty ;
            rdfs:domain lx:Agent ;
            rdfs:range  lx:Participant .
    """)
    cleaned, report = strip_non_ql(g)
    assert report.triples_removed == 1
    # 仍是 ObjectProperty
    obj_prop_triples = list(cleaned.triples((None, None, None)))
    assert any(
        "ObjectProperty" in str(o) and str(s).endswith("actsOnBehalfOf")
        for s, _, o in obj_prop_triples
    )
    # FunctionalProperty 类型已剥离
    assert not any(
        "FunctionalProperty" in str(o) for _, _, o in obj_prop_triples
    )


# ============================================================================
# 限制类违规（cardinality / hasValue / unionOf / oneOf / hasKey）
# ============================================================================

def test_detects_cardinality_restriction() -> None:
    g = graph_from("""
        lx:VIPCustomer rdfs:subClassOf [
            rdf:type owl:Restriction ;
            owl:onProperty lx:hasContract ;
            owl:cardinality "1"^^xsd:nonNegativeInteger
        ] .
    """)
    report = validate_profile(g)
    assert report.by_kind().get("cardinality") == 1


def test_detects_min_max_qualified_cardinality() -> None:
    g = graph_from("""
        lx:VIPCustomer rdfs:subClassOf [
            rdf:type owl:Restriction ;
            owl:onProperty lx:hasContract ;
            owl:minCardinality "1"^^xsd:nonNegativeInteger ;
            owl:maxCardinality "5"^^xsd:nonNegativeInteger ;
            owl:qualifiedCardinality "2"^^xsd:nonNegativeInteger
        ] .
    """)
    report = validate_profile(g)
    kinds = report.by_kind()
    assert kinds.get("minCardinality") == 1
    assert kinds.get("maxCardinality") == 1
    assert kinds.get("qualifiedCardinality") == 1


def test_detects_has_value() -> None:
    g = graph_from("""
        lx:GoldCustomer rdfs:subClassOf [
            rdf:type owl:Restriction ;
            owl:onProperty lx:tier ;
            owl:hasValue "GOLD"
        ] .
    """)
    report = validate_profile(g)
    assert report.by_kind().get("hasValue") == 1


def test_detects_union_of() -> None:
    g = graph_from("""
        lx:Subject rdfs:subClassOf [
            rdf:type owl:Class ;
            owl:unionOf ( lx:Person lx:Organization )
        ] .
    """)
    report = validate_profile(g)
    assert report.by_kind().get("unionOf") == 1


def test_detects_has_key() -> None:
    g = graph_from("""
        lx:Enterprise owl:hasKey ( lx:creditCode ) .
    """)
    report = validate_profile(g)
    assert report.by_kind().get("hasKey") == 1


def test_detects_one_of() -> None:
    g = graph_from("""
        lx:CountryCode rdf:type owl:Class ;
            owl:oneOf ( lx:CN lx:US lx:JP ) .
    """)
    report = validate_profile(g)
    assert report.by_kind().get("oneOf") == 1


# ============================================================================
# 剥离的图清洁性
# ============================================================================

def test_strip_cardinality_removes_bnode_subgraph() -> None:
    """剥离 cardinality 后，整个 BNode-rooted Restriction 都应消失，
    包括链接到它的 owner triple (subClassOf [_:b])。"""
    g = graph_from("""
        lx:VIPCustomer rdf:type owl:Class ;
            rdfs:subClassOf [
                rdf:type owl:Restriction ;
                owl:onProperty lx:hasContract ;
                owl:cardinality "1"^^xsd:nonNegativeInteger
            ] .
    """)
    cleaned, report = strip_non_ql(g)
    # VIPCustomer 仍是 owl:Class
    assert any(
        s.endswith("VIPCustomer") and o.endswith("Class")
        for s, _, o in ((str(s), str(p), str(o)) for s, p, o in cleaned)
    )
    # 不再有任何 owl:Restriction 痕迹
    assert not any(
        "Restriction" in str(o) or "cardinality" in str(p) or "onProperty" in str(p)
        for s, p, o in cleaned
    )
    assert report.triples_removed >= 1


def test_strip_idempotent() -> None:
    """剥离后再剥离应当 0 变化。"""
    g = graph_from("""
        lx:p rdf:type owl:ObjectProperty , owl:FunctionalProperty .
    """)
    g1, _ = strip_non_ql(g)
    g2, report2 = strip_non_ql(g1)
    assert report2.is_clean()
    assert report2.triples_removed == 0
    assert len(g1) == len(g2)


# ============================================================================
# 复合违规
# ============================================================================

def test_multiple_violations_aggregated() -> None:
    g = graph_from("""
        lx:p1 rdf:type owl:ObjectProperty , owl:FunctionalProperty .
        lx:p2 rdf:type owl:ObjectProperty , owl:TransitiveProperty .
        lx:p3 rdf:type owl:ObjectProperty , owl:InverseFunctionalProperty .
        lx:C rdfs:subClassOf [
            rdf:type owl:Restriction ;
            owl:onProperty lx:p1 ;
            owl:hasValue "X"
        ] .
    """)
    report = validate_profile(g)
    kinds = report.by_kind()
    assert kinds == {
        "FunctionalProperty": 1,
        "TransitiveProperty": 1,
        "InverseFunctionalProperty": 1,
        "hasValue": 1,
    }
    assert len(report.violations) == 4


# ============================================================================
# 报告数据结构
# ============================================================================

def test_report_summary_clean() -> None:
    g = graph_from("lx:Foo rdf:type owl:Class .")
    report = validate_profile(g)
    assert "OWL 2 QL" in report.summary()
    assert report.is_clean()


def test_report_summary_dirty() -> None:
    g = graph_from("lx:p rdf:type owl:FunctionalProperty .")
    report = validate_profile(g)
    assert "FunctionalProperty=1" in report.summary()


def test_violation_str_format() -> None:
    v = ProfileViolation(kind="cardinality", subject="lx:VIP", note="axiom uses owl:cardinality")
    s = str(v)
    assert "cardinality" in s
    assert "lx:VIP" in s


def test_validate_does_not_modify_graph() -> None:
    """validate_profile 是只读的；strip_non_ql 才是修改。"""
    g = graph_from("lx:p rdf:type owl:FunctionalProperty .")
    n_before = len(g)
    validate_profile(g)
    assert len(g) == n_before

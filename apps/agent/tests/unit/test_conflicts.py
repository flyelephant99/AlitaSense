"""M1.09-fix TBox 多 range 冲突检测测试。"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from rdflib import Graph

from alita_sense.ontology.conflicts import find_type_conflicts, format_conflict_report
from alita_sense.ontology.loader import load_tbox
from alita_sense.ontology.model import DataProperty, Labels, TBox

TBOX_PATH = Path(__file__).resolve().parents[4] / "tests" / "蓝象工商数据0503.ttl"


# ============================================================================
# 实测：蓝象 TBox 的已知冲突（M1.09-fix 用户活体验证发现）
# ============================================================================

KNOWN_CONFLICTS = {
    # 用户在活体验证后从 TBox 中移除了 subscribed_capital / actual_capital /
    # contributed_capital 的重复定义，剩余 5 个冲突。
    "subscribed_capital_cny",   # decimal × string
    "is_history",               # boolean × string
    "is_valid",                 # boolean × string
    "start_date",               # date × string
    "date",                     # date × string
}


@pytest.mark.skipif(not TBOX_PATH.exists(), reason="TBox 用户输入文件未就位")
def test_lanxiang_tbox_has_known_conflicts() -> None:
    """蓝象 TBox 当前实测：5 个 datatype property 多 range 冲突。

    若数字变化（用户继续编辑 TBox），更新 KNOWN_CONFLICTS 并在 commit 中说明原因。
    """
    tbox = load_tbox(TBOX_PATH)
    conflicts = find_type_conflicts(tbox)
    found_short = {c.short_property for c in conflicts}
    assert KNOWN_CONFLICTS == found_short, (
        f"TBox 冲突清单变化：\n"
        f"  expected = {sorted(KNOWN_CONFLICTS)}\n"
        f"  found    = {sorted(found_short)}"
    )


@pytest.mark.skipif(not TBOX_PATH.exists(), reason="TBox 用户输入文件未就位")
def test_each_conflict_has_at_least_two_types() -> None:
    tbox = load_tbox(TBOX_PATH)
    for c in find_type_conflicts(tbox):
        assert len(c.declared_xsd_types) >= 2, c


# ============================================================================
# 合成：单 range 不算冲突
# ============================================================================

PREFIXES = """
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
@prefix lx:   <http://lanxiang.com/ore/ontology#> .
"""


def _tbox_from(ttl: str) -> TBox:
    """工具：从 inline TTL 构造 TBox。"""
    g = Graph()
    g.parse(data=PREFIXES + textwrap.dedent(ttl), format="turtle")
    # 利用 loader 内部抽取（绕过文件读）
    from alita_sense.ontology.loader import (
        _extract_classes,
        _extract_data_properties,
        _extract_object_properties,
    )
    return TBox(
        classes=_extract_classes(g),
        object_properties=_extract_object_properties(g),
        data_properties=_extract_data_properties(g),
        namespaces={p: str(u) for p, u in g.namespaces()},
        graph=g,
    )


def test_single_range_no_conflict() -> None:
    tbox = _tbox_from("""
        lx:age a owl:DatatypeProperty ;
            rdfs:domain lx:Person ;
            rdfs:range xsd:integer .
    """)
    assert find_type_conflicts(tbox) == []


def test_two_ranges_one_conflict() -> None:
    tbox = _tbox_from("""
        lx:price a owl:DatatypeProperty ;
            rdfs:range xsd:decimal ;
            rdfs:range xsd:string .
    """)
    conflicts = find_type_conflicts(tbox)
    assert len(conflicts) == 1
    assert conflicts[0].short_property == "price"
    assert set(conflicts[0].short_types) == {"decimal", "string"}


def test_no_range_no_conflict() -> None:
    """没有任何 range 声明 — 不算冲突，只是缺信息。"""
    tbox = _tbox_from("""
        lx:opaque a owl:DatatypeProperty .
    """)
    assert find_type_conflicts(tbox) == []


def test_three_ranges() -> None:
    tbox = _tbox_from("""
        lx:weird a owl:DatatypeProperty ;
            rdfs:range xsd:string ;
            rdfs:range xsd:integer ;
            rdfs:range xsd:decimal .
    """)
    conflicts = find_type_conflicts(tbox)
    assert len(conflicts) == 1
    assert set(conflicts[0].short_types) == {"decimal", "integer", "string"}


# ============================================================================
# Report 格式
# ============================================================================

def test_report_clean() -> None:
    assert "未发现" in format_conflict_report([])


def test_report_dirty_lists_each() -> None:
    tbox = _tbox_from("""
        lx:price a owl:DatatypeProperty ;
            rdfs:domain lx:Product ;
            rdfs:range xsd:decimal ;
            rdfs:range xsd:string .
    """)
    report = format_conflict_report(find_type_conflicts(tbox))
    assert "price" in report
    assert "decimal" in report and "string" in report


# ============================================================================
# DataProperty 扩展属性
# ============================================================================

def test_data_property_range_xsd_single() -> None:
    dp = DataProperty(
        iri="http://x/p",
        labels=Labels(),
        domains=frozenset(),
        range_xsds=frozenset({"http://www.w3.org/2001/XMLSchema#string"}),
        parents=frozenset(),
    )
    assert dp.range_xsd == "http://www.w3.org/2001/XMLSchema#string"
    assert not dp.has_type_conflict


def test_data_property_range_xsd_conflict_returns_none() -> None:
    dp = DataProperty(
        iri="http://x/p",
        labels=Labels(),
        domains=frozenset(),
        range_xsds=frozenset({
            "http://www.w3.org/2001/XMLSchema#string",
            "http://www.w3.org/2001/XMLSchema#decimal",
        }),
        parents=frozenset(),
    )
    assert dp.range_xsd is None
    assert dp.has_type_conflict


def test_data_property_no_range() -> None:
    dp = DataProperty(
        iri="http://x/p",
        labels=Labels(),
        domains=frozenset(),
        range_xsds=frozenset(),
        parents=frozenset(),
    )
    assert dp.range_xsd is None
    assert not dp.has_type_conflict

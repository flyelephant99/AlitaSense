"""M1.06 OWL TBox Parser 测试 — 覆盖蓝象 TBox 解析。"""

from __future__ import annotations

from pathlib import Path

import pytest

from alita_sense.ontology.loader import load_tbox
from alita_sense.ontology.model import OntoClass, ObjectProperty

TBOX_PATH = Path(__file__).resolve().parents[4] / "tests" / "蓝象工商数据0503.ttl"

pytestmark = pytest.mark.skipif(
    not TBOX_PATH.exists(), reason="蓝象 TBox 用户输入文件未就位"
)


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture(scope="module")
def tbox():  # type: ignore[no-untyped-def]
    return load_tbox(TBOX_PATH)


# ============================================================================
# 基础统计：与 M1.03 实测对齐
# ============================================================================

def test_class_count(tbox) -> None:  # type: ignore[no-untyped-def]
    assert len(tbox.classes) >= 30, "M1.03 实测 41，留 30 下限抗本体微调"


def test_object_property_count(tbox) -> None:  # type: ignore[no-untyped-def]
    assert len(tbox.object_properties) >= 40


def test_data_property_count(tbox) -> None:  # type: ignore[no-untyped-def]
    assert len(tbox.data_properties) >= 200


# ============================================================================
# Class 解析正确性
# ============================================================================

def test_enterprise_class_present(tbox) -> None:  # type: ignore[no-untyped-def]
    """:Enterprise 类应能被找到（无论 IRI 完整形式）。"""
    enterprise = next(
        (cls for iri, cls in tbox.classes.items() if iri.endswith("Enterprise")), None
    )
    assert enterprise is not None
    assert isinstance(enterprise, OntoClass)


def test_enterprise_has_label(tbox) -> None:  # type: ignore[no-untyped-def]
    """Enterprise 应有 label '企业' + standardName 'Enterprise'。"""
    enterprise = next(
        (cls for iri, cls in tbox.classes.items() if iri.endswith("/Enterprise")), None
    )
    assert enterprise is not None
    assert enterprise.labels.primary == "企业"
    assert enterprise.labels.standard_name == "Enterprise"
    assert enterprise.labels.comment is not None


def test_enterprise_subclass_of_participant(tbox) -> None:  # type: ignore[no-untyped-def]
    """Enterprise 应在 Participant 之下。"""
    ent_iri = next(iri for iri in tbox.classes if iri.endswith("/Enterprise"))
    parents = tbox.classes[ent_iri].parents
    assert any(p.endswith("Participant") for p in parents)


# ============================================================================
# 闭包计算
# ============================================================================

def test_class_ancestors_traverses(tbox) -> None:  # type: ignore[no-untyped-def]
    """Enterprise 的祖先应至少含 Participant（间接也算）。"""
    ent_iri = next(iri for iri in tbox.classes if iri.endswith("/Enterprise"))
    ancestors = tbox.class_ancestors(ent_iri)
    assert any(a.endswith("Participant") for a in ancestors)


def test_class_descendants_finds_subclasses(tbox) -> None:  # type: ignore[no-untyped-def]
    """Participant 应有 ≥ 2 个后代（含 Enterprise / Person 等）。"""
    part_iri = next(
        (iri for iri in tbox.classes if iri.endswith("/Participant")), None
    )
    if part_iri is None:
        pytest.skip("Participant 不在 TBox 中")
    descendants = tbox.class_descendants(part_iri)
    assert len(descendants) >= 2


def test_class_with_descendants_includes_self(tbox) -> None:  # type: ignore[no-untyped-def]
    ent_iri = next(iri for iri in tbox.classes if iri.endswith("/Enterprise"))
    closure = tbox.class_with_descendants(ent_iri)
    assert ent_iri in closure


def test_no_self_in_ancestors(tbox) -> None:  # type: ignore[no-untyped-def]
    """祖先集合不应含自身。"""
    for iri in tbox.classes:
        assert iri not in tbox.class_ancestors(iri)


# ============================================================================
# Property 解析
# ============================================================================

def test_object_property_has_domain_or_range(tbox) -> None:  # type: ignore[no-untyped-def]
    """至少有些 ObjectProperty 应有 domain 与 range；并非要求每个都有。"""
    props_with_dr = [
        p for p in tbox.object_properties.values()
        if p.domains and p.ranges
    ]
    assert len(props_with_dr) > 0


def test_data_property_has_xsd_range(tbox) -> None:  # type: ignore[no-untyped-def]
    """数据属性多数应有 xsd 类型 range。"""
    props_with_range = [
        p for p in tbox.data_properties.values() if p.range_xsd
    ]
    # 246 数据属性中至少 50% 有 range
    assert len(props_with_range) >= len(tbox.data_properties) // 2


def test_property_iri_is_string(tbox) -> None:  # type: ignore[no-untyped-def]
    """所有 IRI 都应是 str（非 URIRef）— 内部模型要解耦 rdflib。"""
    for prop in tbox.object_properties.values():
        assert isinstance(prop.iri, str)
        for d in prop.domains:
            assert isinstance(d, str)
    for prop in tbox.data_properties.values():
        assert isinstance(prop.iri, str)


# ============================================================================
# Namespaces & compact
# ============================================================================

def test_namespaces_loaded(tbox) -> None:  # type: ignore[no-untyped-def]
    """rdflib 应识别出 :, owl:, rdfs:, xsd:, skos:, ontofly: 等前缀。"""
    expected = {"owl", "rdfs", "xsd", "skos", "ontofly"}
    assert expected <= set(tbox.namespaces.keys())


def test_compact_round_trip(tbox) -> None:  # type: ignore[no-untyped-def]
    """compact(IRI) 应给出 prefix:local 形式。"""
    ent_iri = next(iri for iri in tbox.classes if iri.endswith("/Enterprise"))
    compacted = tbox.compact(ent_iri)
    # 应当是 ":Enterprise" 或 "ontofly:..." 或 "<http...>"
    assert "Enterprise" in compacted


# ============================================================================
# 健全性
# ============================================================================

def test_no_blank_node_iris(tbox) -> None:  # type: ignore[no-untyped-def]
    """提取后不应包含 BNode（rdflib 内部节点）。"""
    for iri in tbox.classes:
        assert not iri.startswith("_:")
    for iri in tbox.object_properties:
        assert not iri.startswith("_:")
    for iri in tbox.data_properties:
        assert not iri.startswith("_:")


def test_repr(tbox) -> None:  # type: ignore[no-untyped-def]
    s = repr(tbox)
    assert "TBox" in s
    assert "C" in s and "OP" in s and "DP" in s

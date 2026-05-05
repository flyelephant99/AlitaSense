"""M1.11 Schema Summarizer 测试。

Snapshot 类比对：
  • 蓝象 TBox 实测：关键 IRI / 类层级 / 派生属性 marker 正确
  • Token 大小在合理 budget 内
  • 类型冲突属性带 ⚠ marker
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from rdflib import Graph

from alita_sense.ontology.loader import load_tbox
from alita_sense.ontology.model import TBox
from alita_sense.ontology.summarizer import (
    DEFAULT_DERIVED,
    DerivedProperty,
    _estimate_tokens,
    summarize_tbox,
)

TBOX_PATH = Path(__file__).resolve().parents[4] / "tests" / "蓝象工商数据0503.ttl"


# ============================================================================
# Helpers
# ============================================================================

PREFIXES = """
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
@prefix lx:   <http://lanxiang.com/ore/ontology#> .
"""


def _tbox_from(ttl: str) -> TBox:
    g = Graph()
    g.parse(data=PREFIXES + textwrap.dedent(ttl), format="turtle")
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


# ============================================================================
# 蓝象 TBox 实测
# ============================================================================

@pytest.mark.skipif(not TBOX_PATH.exists(), reason="TBox 用户输入文件未就位")
class TestRealTBox:
    @pytest.fixture(scope="class")
    def text(self):  # type: ignore[no-untyped-def]
        return summarize_tbox(load_tbox(TBOX_PATH))

    def test_has_header(self, text: str) -> None:
        assert "OWL 2 QL Ontology" in text
        assert "Default prefix" in text
        assert "41C / 46OP / 246DP" in text

    def test_classes_section_present(self, text: str) -> None:
        assert "## Classes (41)" in text
        # 关键类必须出现（紧凑形式）
        for key in ["Enterprise", "Participant", "Person", "BiddingInfo"]:
            assert key in text, f"missing class {key}"

    def test_classes_show_chinese_label(self, text: str) -> None:
        """Enterprise 应显示 [企业] 中文 label。"""
        assert "[企业]" in text
        assert "[行政处罚]" in text  # AdministrativePenalty

    def test_classes_hierarchy_indented(self, text: str) -> None:
        """子类应缩进显示（Enterprise 是 Participant 的子类）。"""
        # Find Participant line and Enterprise line; Enterprise should be more indented
        lines = text.splitlines()
        participant_line = next(i for i, line in enumerate(lines) if "Participant " in line)
        # Enterprise 应在 Participant 之后某处，且有多于 Participant 的前导空格
        for line in lines[participant_line + 1: participant_line + 30]:
            if "Enterprise " in line and "Branch" not in line and "Email" not in line:
                p_indent = len(lines[participant_line]) - len(lines[participant_line].lstrip())
                e_indent = len(line) - len(line.lstrip())
                assert e_indent > p_indent
                break
        else:
            pytest.fail("Enterprise not found nested under Participant")

    def test_object_properties_section(self, text: str) -> None:
        assert "## Object Properties (46)" in text
        assert "hasShareholder" in text
        assert "hasHistoryCapital" in text
        assert "Enterprise → " in text or "Enterprise →" in text

    def test_data_properties_section(self, text: str) -> None:
        assert "## Data Properties (246 total" in text
        # 关键 DP 应出现
        assert "credit_code" in text
        assert "regist_capital" in text
        assert "shareholder_percent" in text

    def test_type_conflict_marker(self, text: str) -> None:
        """is_history 是 boolean × string 冲突 → 带 ⚠ marker。"""
        # 形如 "(boolean/string⚠)"
        assert "⚠" in text

    def test_no_boilerplate_comments(self, text: str) -> None:
        """『自 schema 导入：字段 X』这种 boilerplate 注释应被滤掉。"""
        assert "自 schema 导入" not in text

    def test_token_budget_reasonable(self, text: str) -> None:
        """整 TBox 摘要不应过度膨胀；保 ≤ 4500 保守估算 tokens。

        本 estimator 用 3 chars/token 粗估；实际 GPT BPE 对中英混合更紧凑，
        真实 tokens 约 60-70%（即 2700-3150 实际 tokens 约 ≤ 4500 保守）。
        相对 GPT 5.4 100K+ context window 这是九牛一毛。
        """
        n = _estimate_tokens(text)
        assert n <= 4500, f"summary too large: {n} tokens"

    def test_chars_under_15k(self, text: str) -> None:
        """字符数 < 15K（cap on prompt size）。"""
        assert len(text) < 15000

    def test_cdc_metadata_dropped(self, text: str) -> None:
        """CDC 元数据字段（cd_create_time 等）默认不进 prompt — 对 LLM 无价值。"""
        assert "cd_create_time" not in text
        assert "cd_opt_type" not in text
        assert "cd_update_time" not in text


# ============================================================================
# 合成小 TBox · 单元行为
# ============================================================================

def test_minimal_tbox() -> None:
    tbox = _tbox_from("""
        lx:Person a owl:Class .
        lx:Worker a owl:Class ; rdfs:subClassOf lx:Person .
        lx:age a owl:DatatypeProperty ;
            rdfs:domain lx:Person ; rdfs:range xsd:integer .
    """)
    text = summarize_tbox(tbox)
    assert "Person" in text
    assert "Worker" in text
    # Worker 缩进在 Person 之下（被 child 关系连接）
    lines = text.splitlines()
    worker_line = next(line for line in lines if "Worker" in line)
    assert worker_line.startswith("  ")  # 至少 2 空格缩进


def test_class_with_label() -> None:
    tbox = _tbox_from("""
        lx:Foo a owl:Class ;
            rdfs:label "测试类" .
    """)
    assert "[测试类]" in summarize_tbox(tbox)


def test_dp_truncation() -> None:
    """每个 class 的 DP 超过 max_dp_per_class 时应显 '… N more'。"""
    big_props = "\n".join(
        f"lx:p{i} a owl:DatatypeProperty ; rdfs:domain lx:Big ; rdfs:range xsd:string ."
        for i in range(20)
    )
    tbox = _tbox_from(f"lx:Big a owl:Class .\n{big_props}")
    text = summarize_tbox(tbox, max_dp_per_class=3)
    assert "… (17 more)" in text


def test_token_budget_truncates_dp_blocks() -> None:
    """如果 DP 段总量超 budget，应截断并加 omitted 注解。"""
    classes = "\n".join(f"lx:C{i} a owl:Class ." for i in range(40))
    props = "\n".join(
        f"lx:p{i}_{j} a owl:DatatypeProperty ; rdfs:domain lx:C{i} ; rdfs:range xsd:string ."
        for i in range(40) for j in range(3)
    )
    tbox = _tbox_from(classes + "\n" + props)
    text = summarize_tbox(tbox, max_tokens=300)  # 极小 budget 强制截断
    assert "more domain blocks omitted" in text


def test_derived_section_when_provided() -> None:
    tbox = _tbox_from("lx:Enterprise a owl:Class .")
    derived = (
        DerivedProperty(
            iri="http://lanxiang.com/ore/ontology#hasUltimateBeneficiary",
            label="最终受益人",
            domain=":Enterprise",
            range=":Enterprise",
            backed_by="PG view v_shareholder_path_up",
        ),
    )
    text = summarize_tbox(tbox, derived=derived)
    assert "## Derived (Virtual) Properties · 1" in text
    assert "hasUltimateBeneficiary" in text
    assert "[virtual" in text


def test_no_derived_section_when_empty() -> None:
    tbox = _tbox_from("lx:Foo a owl:Class .")
    text = summarize_tbox(tbox, derived=())
    assert "Derived" not in text


def test_default_derived_is_empty() -> None:
    """v1 默认派生属性列表为空（M2 任务）。"""
    assert DEFAULT_DERIVED == ()


# ============================================================================
# DP 类型冲突标记
# ============================================================================

def test_conflict_marker_warning() -> None:
    """同名 DP 多 range 应在 type 后带 ⚠。"""
    tbox = _tbox_from("""
        lx:foo a owl:DatatypeProperty ;
            rdfs:domain lx:Cls ;
            rdfs:range xsd:decimal ;
            rdfs:range xsd:string .
        lx:Cls a owl:Class .
    """)
    text = summarize_tbox(tbox)
    assert "⚠" in text
    assert "decimal/string" in text or "string/decimal" in text


def test_no_conflict_no_marker() -> None:
    tbox = _tbox_from("""
        lx:bar a owl:DatatypeProperty ;
            rdfs:domain lx:Cls ;
            rdfs:range xsd:integer .
        lx:Cls a owl:Class .
    """)
    text = summarize_tbox(tbox)
    assert "⚠" not in text
    assert "(integer)" in text


# ============================================================================
# 边界 / 健壮性
# ============================================================================

def test_empty_tbox() -> None:
    tbox = _tbox_from("")
    text = summarize_tbox(tbox)
    assert "Stats: 0C / 0OP / 0DP" in text


def test_dp_without_domain() -> None:
    """无 domain 的 DP 不应崩溃。"""
    tbox = _tbox_from("lx:orphan a owl:DatatypeProperty ; rdfs:range xsd:string .")
    summarize_tbox(tbox)  # not crashing


def test_token_estimator() -> None:
    assert _estimate_tokens("") == 1     # min 1
    assert _estimate_tokens("abc") >= 1
    assert _estimate_tokens("a" * 30) == 10

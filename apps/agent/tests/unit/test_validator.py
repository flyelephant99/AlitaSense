"""M1.14 SPARQL Validator 测试。"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from rdflib import Graph

from alita_sense.ontology.model import TBox
from alita_sense.sparql.validator import (
    ValidationError,
    ValidationReport,
    validate,
    validate_syntax,
    validate_vocabulary,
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
@prefix :     <http://ontofly.dev/ontology/> .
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


@pytest.fixture(scope="module")
def real_tbox():  # type: ignore[no-untyped-def]
    if not TBOX_PATH.exists():
        pytest.skip("蓝象 TBox 未就位")
    from alita_sense.ontology.loader import load_tbox
    return load_tbox(TBOX_PATH)


# ============================================================================
# 语法 (validate_syntax) — 3 正例 + 3 反例
# ============================================================================

class TestSyntax:
    def test_select_valid(self) -> None:
        report = validate_syntax(
            "PREFIX : <http://x/> SELECT ?s WHERE { ?s a :Foo }"
        )
        assert report.ok

    def test_ask_valid(self) -> None:
        report = validate_syntax("ASK { ?s ?p ?o }")
        assert report.ok

    def test_construct_valid(self) -> None:
        report = validate_syntax(
            "CONSTRUCT { ?s a <http://x/A> } WHERE { ?s a <http://x/B> }"
        )
        assert report.ok

    def test_empty_invalid(self) -> None:
        report = validate_syntax("")
        assert not report.ok
        assert report.errors[0].kind == "syntax"
        assert "empty" in report.errors[0].message.lower()

    def test_unmatched_brace_invalid(self) -> None:
        report = validate_syntax(
            "PREFIX : <http://x/> SELECT ?s WHERE { ?s a :Foo "
        )
        assert not report.ok
        assert report.errors[0].kind == "syntax"

    def test_pure_prose_invalid(self) -> None:
        report = validate_syntax("This is not a SPARQL query")
        assert not report.ok
        assert report.errors[0].kind == "syntax"

    def test_no_where_select_invalid(self) -> None:
        report = validate_syntax("SELECT ?x")
        assert not report.ok


# ============================================================================
# 词表 (validate_vocabulary)
# ============================================================================

class TestVocabulary:
    def test_all_known_iris_pass(self) -> None:
        tbox = _tbox_from("""
            :Person a owl:Class .
            :name a owl:DatatypeProperty ;
                rdfs:domain :Person ; rdfs:range xsd:string .
        """)
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?name WHERE {
              ?p a :Person ;
                 :name ?name .
            }
        """)
        report = validate_vocabulary(q, tbox)
        assert report.ok
        assert "http://ontofly.dev/ontology/Person" in report.iris_known
        assert "http://ontofly.dev/ontology/name" in report.iris_known

    def test_unknown_class_caught(self) -> None:
        tbox = _tbox_from(":Person a owl:Class .")
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            SELECT ?x WHERE { ?x a :NotInTBox }
        """)
        report = validate_vocabulary(q, tbox)
        assert not report.ok
        unknown_iris = report.iris_unknown
        assert any("NotInTBox" in i for i in unknown_iris)

    def test_unknown_property_caught(self) -> None:
        tbox = _tbox_from("""
            :Person a owl:Class .
            :name a owl:DatatypeProperty ; rdfs:domain :Person ; rdfs:range xsd:string .
        """)
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            SELECT ?n WHERE { ?p a :Person ; :hallucinated_prop ?n }
        """)
        report = validate_vocabulary(q, tbox)
        assert not report.ok
        assert any("hallucinated_prop" in i for i in report.iris_unknown)

    def test_xsd_namespace_always_allowed(self) -> None:
        """xsd: 标准命名空间不需要在 TBox 中。"""
        tbox = _tbox_from(":Foo a owl:Class .")
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?x WHERE {
              ?s a :Foo .
              FILTER(xsd:decimal(?x) > 100)
            }
        """)
        report = validate_vocabulary(q, tbox)
        assert report.ok

    def test_data_namespace_always_allowed(self) -> None:
        """蓝象 data: instance namespace（来自 R2RML mapping）允许。"""
        tbox = _tbox_from(":Foo a owl:Class .")
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            SELECT ?s WHERE {
              ?s a :Foo .
              FILTER(?s = <http://lanxiang.com/data/enterprise/E001>)
            }
        """)
        report = validate_vocabulary(q, tbox)
        assert report.ok

    def test_full_iri_in_tbox_passes(self) -> None:
        tbox = _tbox_from(":Foo a owl:Class .")
        q = textwrap.dedent("""
            SELECT ?x WHERE { ?x a <http://ontofly.dev/ontology/Foo> }
        """)
        report = validate_vocabulary(q, tbox)
        assert report.ok

    def test_chinese_iri(self) -> None:
        """中文 IRI 应能被提取并查找。"""
        tbox = _tbox_from("""
            :罚款金额 a owl:DatatypeProperty ; rdfs:range xsd:string .
        """)
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            SELECT ?amt WHERE { ?p :罚款金额 ?amt }
        """)
        report = validate_vocabulary(q, tbox)
        assert report.ok
        assert any("罚款金额" in i for i in report.iris_known)

    def test_string_literal_with_colon_not_extracted(self) -> None:
        """字符串字面量内含冒号（如 'http://...'）不应被当 IRI 提取。"""
        tbox = _tbox_from(":Foo a owl:Class .")
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            SELECT ?x WHERE {
              ?s a :Foo ;
                 :name "this:is:a:string" .
              FILTER(STR(?s) = "url:http://x")
            }
        """)
        report = validate_vocabulary(q, tbox)
        # :name 不在 TBox → 应是唯一 unknown，不应有从字符串里"提取"的 fake IRI
        unknowns = sorted(report.iris_unknown)
        assert all("Foo" not in u for u in unknowns)
        assert not any(u.endswith(":string") for u in unknowns)


# ============================================================================
# validate (语法 + 词表组合)
# ============================================================================

class TestCombined:
    def test_syntax_failure_skips_vocabulary(self) -> None:
        """语法错时不再做词表校验。"""
        tbox = _tbox_from(":Foo a owl:Class .")
        report = validate("SELECT ?x WHERE {", tbox)
        assert not report.ok
        # 只报 syntax，不报 unknown_iri
        kinds = {e.kind for e in report.errors}
        assert kinds == {"syntax"}

    def test_syntax_ok_then_vocab_caught(self) -> None:
        tbox = _tbox_from(":Foo a owl:Class .")
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            SELECT ?x WHERE { ?x a :Bar }
        """)
        report = validate(q, tbox)
        assert not report.ok
        kinds = {e.kind for e in report.errors}
        assert "unknown_iri" in kinds


# ============================================================================
# 蓝象 TBox 真实 SPARQL 通路 (与 M1.12 few-shot 示例对齐)
# ============================================================================

class TestRealLanxiang:
    def test_q002_basic_attr_passes(self, real_tbox) -> None:  # type: ignore[no-untyped-def]
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            SELECT ?regist_capital ?actual_capital ?ccy_code WHERE {
              ?e a :Enterprise ;
                 :entity_name "蓝象智能科技有限公司" ;
                 :actual_capital ?actual_capital ;
                 :hasHistoryCapital ?h .
              ?h :regist_capital ?regist_capital ;
                 :regist_capital_ccy_code ?ccy_code .
            } LIMIT 1
        """)
        report = validate(q, real_tbox)
        assert report.ok, report.summary()

    def test_q022_top_n_passes(self, real_tbox) -> None:  # type: ignore[no-untyped-def]
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?shareholder_name ?shareholder_percent WHERE {
              ?e a :Enterprise ;
                 :entity_name "比亚迪股份有限公司" ;
                 :hasShareholder ?s .
              ?s :shareholder_name ?shareholder_name ;
                 :shareholder_percent ?shareholder_percent ;
                 :is_history ?h .
              FILTER(STR(?h) = "false")
            }
            ORDER BY DESC(xsd:decimal(?shareholder_percent))
            LIMIT 3
        """)
        report = validate(q, real_tbox)
        assert report.ok, report.summary()

    def test_hallucinated_property_caught_on_real_tbox(self, real_tbox) -> None:  # type: ignore[no-untyped-def]
        """LLM 容易幻觉 :registered_capital 在 :Enterprise 上 — TBox 实际不存在；validator 必抓。"""
        q = textwrap.dedent("""
            PREFIX : <http://ontofly.dev/ontology/>
            SELECT ?cap WHERE {
              ?e a :Enterprise ;
                 :registered_capital ?cap .
            }
        """)
        report = validate(q, real_tbox)
        assert not report.ok
        # 应抓到 :registered_capital 不存在
        unknowns = sorted(report.iris_unknown)
        assert any(u.endswith("registered_capital") for u in unknowns)


# ============================================================================
# Report 数据结构
# ============================================================================

class TestReport:
    def test_summary_clean(self) -> None:
        tbox = _tbox_from(":Foo a owl:Class .")
        q = "PREFIX : <http://ontofly.dev/ontology/> SELECT ?x WHERE { ?x a :Foo }"
        report = validate(q, tbox)
        assert "valid" in report.summary().lower() or "✓" in report.summary()

    def test_summary_dirty(self) -> None:
        tbox = _tbox_from(":Foo a owl:Class .")
        q = "PREFIX : <http://ontofly.dev/ontology/> SELECT ?x WHERE { ?x a :MissingClass }"
        report = validate(q, tbox)
        s = report.summary()
        assert "✗" in s or "errors" in s.lower()

    def test_error_str_format(self) -> None:
        e = ValidationError("unknown_iri", "missing", iri="http://x/Y")
        s = str(e)
        assert "unknown_iri" in s
        assert "http://x/Y" in s

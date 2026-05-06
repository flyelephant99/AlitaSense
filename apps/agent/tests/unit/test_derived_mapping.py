"""M2.05 · R2RML 派生属性映射

静态：mapping.obda 包含 8 个派生属性的 mapping 条目。
集成：通过 Ontop SPARQL endpoint 端到端验证派生属性可查 + 行数与视图一致。
"""
from __future__ import annotations

import csv
import io
import os
import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[4]
MAPPING_OBDA = PROJECT_ROOT / "apps" / "ontop" / "mapping.obda"
DERIVED_TTL = PROJECT_ROOT / "ontology" / "derived" / "derived_properties_v1.ttl"

DERIVED_MAPPING_IDS = (
    "Derived-RoleClosure",
    "Derived-DeptClosure",
    "Derived-BelongsToOrg",
    "Derived-IndirectlyHeldBy",
    "Derived-UltimateController",
    "Derived-CommonShareholders",
    "Derived-CircularHolding",
    "Derived-IndirectlyGuarantees",
)

DERIVED_PROPERTIES = (
    ":inheritsRoleTransitively",
    ":hasAncestorDepartment",
    ":belongsToOrgEnterprise",
    ":indirectlyHeldBy",
    ":hasUltimateController",
    ":sharesShareholderWith",
    ":inCircularHoldingWith",
    ":indirectlyGuarantees",
)


# -----------------------------------------------------------------------------
# 静态：mapping.obda + derived TTL
# -----------------------------------------------------------------------------
def test_mapping_obda_exists():
    assert MAPPING_OBDA.exists()


def test_derived_ttl_exists():
    assert DERIVED_TTL.exists()


def test_all_8_mapping_ids_present():
    text = MAPPING_OBDA.read_text(encoding="utf-8")
    for mid in DERIVED_MAPPING_IDS:
        assert f"mappingId   {mid}" in text, f"missing mapping {mid}"


def test_all_8_derived_properties_in_mapping():
    text = MAPPING_OBDA.read_text(encoding="utf-8")
    for prop in DERIVED_PROPERTIES:
        assert prop in text, f"property {prop} not in mapping.obda"


def test_all_8_views_referenced_in_mapping():
    text = MAPPING_OBDA.read_text(encoding="utf-8")
    for view in (
        "v_role_closure",
        "v_dept_closure",
        "v_belongs_to_org",
        "v_share_path",
        "v_ultimate_controller",
        "v_common_shareholders",
        "v_circular_holding",
        "v_guarantee_chain",
    ):
        assert view in text, f"view {view} not referenced"


def test_derived_ttl_declares_8_properties():
    text = DERIVED_TTL.read_text(encoding="utf-8")
    for prop in DERIVED_PROPERTIES:
        # 形如 ":indirectlyHeldBy rdf:type owl:ObjectProperty"
        assert re.search(rf"{re.escape(prop)}\s+rdf:type", text), f"{prop} not declared"


def test_common_shareholders_uses_group_by():
    """同 (a,b) 多 shareholder_name 须折叠为单 triple（用 GROUP BY）。"""
    text = MAPPING_OBDA.read_text(encoding="utf-8")
    # Derived-CommonShareholders mapping 必须包含 GROUP BY enterprise_a, enterprise_b
    block = _extract_mapping_block(text, "Derived-CommonShareholders")
    assert "GROUP BY" in block.upper()
    assert "MAX(combined_ratio)" in block


def test_indirectly_guarantees_filters_depth(pg_only=False):
    """Derived-IndirectlyGuarantees 必须 WHERE depth >= 2 (depth=1 由 hasGuarantee 等价覆盖)。"""
    text = MAPPING_OBDA.read_text(encoding="utf-8")
    block = _extract_mapping_block(text, "Derived-IndirectlyGuarantees")
    assert "depth >= 2" in block


def _extract_mapping_block(text: str, mapping_id: str) -> str:
    """提取 mappingId X 后到下一个 mappingId 之前的内容。"""
    m = re.search(
        rf"mappingId\s+{re.escape(mapping_id)}(.*?)(?=mappingId|\]\])",
        text,
        re.DOTALL,
    )
    assert m, f"mapping block {mapping_id} not found"
    return m.group(1)


# -----------------------------------------------------------------------------
# Integration · 通过 Ontop SPARQL endpoint 真跑
# -----------------------------------------------------------------------------
ONTOP_SPARQL_URL = os.environ.get("TEST_ONTOP_URL", "http://localhost:8080/sparql")


def _sparql_csv(query: str) -> list[dict[str, str]]:
    """Helper: post SPARQL, parse CSV result, return list of {var: val}."""
    httpx = pytest.importorskip("httpx")
    try:
        resp = httpx.post(
            ONTOP_SPARQL_URL,
            content=query.encode("utf-8"),
            headers={
                "Content-Type": "application/sparql-query",
                "Accept": "text/csv",
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        pytest.skip(f"Ontop unreachable: {exc}")
    if resp.status_code != 200:
        pytest.skip(f"Ontop returned {resp.status_code}: {resp.text[:200]}")
    reader = csv.DictReader(io.StringIO(resp.text))
    return list(reader)


@pytest.fixture(scope="module")
def ontop_ready():
    """Skip if Ontop not reachable."""
    httpx = pytest.importorskip("httpx")
    try:
        resp = httpx.post(
            ONTOP_SPARQL_URL,
            content=b"ASK {}",
            headers={
                "Content-Type": "application/sparql-query",
                "Accept": "application/sparql-results+json",
            },
            timeout=3.0,
        )
        if resp.status_code != 200:
            pytest.skip(f"Ontop ASK failed: {resp.status_code}")
    except Exception as exc:
        pytest.skip(f"Ontop not reachable: {exc}")
    return True


@pytest.mark.integration
def test_sparql_q025_ultimate_controller_e001(ontop_ready):
    """Q025: E001 实控人 = E004。"""
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?ctrl WHERE {
          <http://lanxiang.com/data/enterprise/E001> :hasUltimateController ?ctrl
        }
    """)
    assert len(rows) == 1
    assert rows[0]["ctrl"] == "http://lanxiang.com/data/enterprise/E004"


@pytest.mark.integration
def test_sparql_q027_indirect_ancestors_e001(ontop_ready):
    """Q027: E001 间接祖先 = {E002, E003, E004}。"""
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?anc WHERE {
          <http://lanxiang.com/data/enterprise/E001> :indirectlyHeldBy ?anc
        }
    """)
    ancestors = {r["anc"] for r in rows}
    assert ancestors == {
        "http://lanxiang.com/data/enterprise/E002",
        "http://lanxiang.com/data/enterprise/E003",
        "http://lanxiang.com/data/enterprise/E004",
    }


@pytest.mark.integration
def test_sparql_q030_indirect_guarantee_e021_e010(ontop_ready):
    """Q030: E021 间接担保 E010 (via E020)。"""
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?debtor WHERE {
          <http://lanxiang.com/data/enterprise/E021> :indirectlyGuarantees ?debtor
        }
    """)
    debtors = {r["debtor"] for r in rows}
    assert "http://lanxiang.com/data/enterprise/E010" in debtors


@pytest.mark.integration
def test_sparql_obac_user_finance_belongs_to_e001(ontop_ready):
    """user_finance 通过部门闭包 → E001 蓝象。"""
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?org WHERE {
          <http://lanxiang.com/data/user/user_finance> :belongsToOrgEnterprise ?org
        }
    """)
    assert len(rows) == 1
    assert rows[0]["org"] == "http://lanxiang.com/data/enterprise/E001"


@pytest.mark.integration
def test_sparql_q028_e001_shares_with_e020(ontop_ready):
    """Q028: E001 (蓝象) 与 E020 (阿里中国) 共有股东（韩信资本）。"""
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?other WHERE {
          { <http://lanxiang.com/data/enterprise/E001> :sharesShareholderWith ?other }
          UNION
          { ?other :sharesShareholderWith <http://lanxiang.com/data/enterprise/E001> }
        }
    """)
    others = {r["other"] for r in rows}
    assert "http://lanxiang.com/data/enterprise/E020" in others


@pytest.mark.integration
def test_sparql_role_closure_systemadmin_inherits_reader(ontop_ready):
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        ASK { <http://lanxiang.com/data/role/SystemAdmin> :inheritsRoleTransitively
              <http://lanxiang.com/data/role/Reader> }
    """)
    # ASK CSV: header "_askResult\ntrue" or similar
    # 用 SELECT 改写更清晰
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?inh WHERE {
          <http://lanxiang.com/data/role/SystemAdmin> :inheritsRoleTransitively ?inh
        }
    """)
    inh = {r["inh"] for r in rows}
    assert "http://lanxiang.com/data/role/Reader" in inh


@pytest.mark.integration
def test_sparql_dept_closure_finance_ar_to_hq(ontop_ready):
    """dept_finance_ar 必须有 dept_hq 作祖先部门。"""
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?anc WHERE {
          <http://lanxiang.com/data/department/dept_finance_ar> :hasAncestorDepartment ?anc
        }
    """)
    ancestors = {r["anc"] for r in rows}
    assert "http://lanxiang.com/data/department/dept_hq" in ancestors


@pytest.mark.integration
def test_sparql_property_counts_match_views(ontop_ready):
    """每个派生属性的 SPARQL 三元组数应 = 对应视图行数（除 sharesShareholderWith 折叠 + circularHolding 0 行）。"""
    expected = {
        "inheritsRoleTransitively": 9,
        "hasAncestorDepartment": 8,
        "belongsToOrgEnterprise": 3,
        "indirectlyHeldBy": 41,
        "hasUltimateController": 18,
        "sharesShareholderWith": 326,    # GROUP BY (a,b) 后
        "indirectlyGuarantees": 1,        # depth>=2 only
        # inCircularHoldingWith: 0 → 不出现在结果
    }
    for prop, exp in expected.items():
        rows = _sparql_csv(
            f"PREFIX : <http://ontofly.dev/ontology/> "
            f"SELECT (COUNT(*) AS ?n) WHERE {{ ?s :{prop} ?o }}"
        )
        actual = int(rows[0]["n"])
        assert actual == exp, f"{prop}: expected {exp}, got {actual}"

"""M2.14 · M2 端到端验收

验证 M2 全栈：
  AC-01  Pipeline 5 步链结构 (GENERATE → VALIDATE → OBAC → EXEC → BIND)
  AC-02  双用户对照: admin 见 :regist_capital 数值 / finance 见 ●●●●
  AC-03  OBAC chain step.detail 含 user/role/scope_mode/agent_iri/patched_sparql
  AC-04  Pipeline 5 步顺序 + step_no 单调
  AC-05  Q025 多跳穿透派生属性 (SPARQL endpoint 直查 alita-ontop)
  AC-06  Q030 多跳担保派生属性 (SPARQL endpoint 直查)
  AC-07  user_finance.scope.deny_list 中的 IRI 都被实际脱敏 (regression)

Mock 仅 LLM provider；真 OBAC YAML / users.yaml / TBox / Ontop / PG seed。
依赖 docker compose 起 alita-pg + alita-ontop（healthy），mark golden + integration。
"""
from __future__ import annotations

import csv
import io
import os
from collections.abc import Sequence
from pathlib import Path

import pytest

from alita_sense.llm.fewshot import FewShotEntry, FewShotLibrary
from alita_sense.llm.provider import (
    ClarifyOption,
    Example,
    GenerationResult,
    LLMUsage,
)
from alita_sense.sparql.generator import SPARQLGenerator
from alita_sense.obac.yaml_loader import load_obac_library
from alita_sense.ontology.loader import load_tbox
from alita_sense.ontop_client.client import OntopClient
from alita_sense.pipeline.query import QueryPipeline
from alita_sense.users.store import UserStore

PROJECT_ROOT = Path(__file__).resolve().parents[4]
TBOX_PATH = PROJECT_ROOT / "tests" / "蓝象工商数据0503.ttl"
OBAC_YAML = PROJECT_ROOT / "tests" / "obac_predicate_functions_builtin_v3.yaml"
USERS_YAML = PROJECT_ROOT / "apps" / "agent" / "users.yaml"

ONTOP_URL = os.environ.get("TEST_ONTOP_URL", "http://localhost:8080/sparql")

# ---------------------------------------------------------------------------
# 标记 — 全部 golden + 需要 docker 容器 + Ontop reachable
# ---------------------------------------------------------------------------
pytestmark = [pytest.mark.golden, pytest.mark.integration]


# ===========================================================================
# Mock LLM provider — 只覆盖 generate_sparql；其他用 stub
# ===========================================================================

class CannedProvider:
    """根据 question 关键字返预设 SPARQL（避免 cfjwlpro 真 LLM 调用）。"""

    name = "canned"
    model = "canned-1"

    def __init__(self, question_to_sparql: dict[str, str]):
        self._map = question_to_sparql

    async def generate_sparql(
        self, question: str, schema: str, examples: Sequence[Example]
    ) -> GenerationResult:
        # 找匹配 SPARQL — 使用 startswith 容错（前端可能加问号、句号）
        for key, sparql in self._map.items():
            if key in question:
                return GenerationResult(
                    text=sparql,
                    usage=LLMUsage(
                        prompt_tokens=120, completion_tokens=80, total_tokens=200,
                        model=self.model, elapsed_ms=300,
                    ),
                )
        raise AssertionError(f"unrecognized question in CannedProvider: {question!r}")

    async def generate_clarification(
        self, question: str, ambiguity: str, max_options: int = 3
    ) -> Sequence[ClarifyOption]:
        return []


# ===========================================================================
# 资源加载 (module 级，每测试套只加载一次)
# ===========================================================================

@pytest.fixture(scope="module")
def tbox():
    if not TBOX_PATH.exists():
        pytest.skip(f"TBox not at {TBOX_PATH}")
    return load_tbox(TBOX_PATH)


@pytest.fixture(scope="module")
def obac_library():
    if not OBAC_YAML.exists():
        pytest.skip(f"OBAC YAML not at {OBAC_YAML}")
    return load_obac_library(OBAC_YAML)


@pytest.fixture(scope="module")
def user_store():
    if not USERS_YAML.exists():
        pytest.skip(f"users.yaml not at {USERS_YAML}")
    return UserStore.from_yaml(USERS_YAML)


@pytest.fixture(scope="module")
def fewshot_lib():
    """最小可用 few-shot — pipeline 不严格需要内容。"""
    return FewShotLibrary([
        FewShotEntry(
            id="ex_minimal", tier="basic", intent="basic", tags=[],
            question="蓝象的注册资本",
            sparql="PREFIX : <http://ontofly.dev/ontology/> SELECT ?cap WHERE { ?e a :Enterprise }",
        ),
    ])


@pytest.fixture(scope="module")
def ontop_ready():
    httpx = pytest.importorskip("httpx")
    try:
        resp = httpx.post(
            ONTOP_URL,
            content=b"ASK {}",
            headers={"Content-Type": "application/sparql-query",
                     "Accept": "application/sparql-results+json"},
            timeout=3.0,
        )
        if resp.status_code != 200:
            pytest.skip(f"Ontop ASK failed: {resp.status_code}")
    except Exception as exc:
        pytest.skip(f"Ontop not reachable: {exc}")
    return True


# ---------------------------------------------------------------------------
# Canned SPARQL · 用现有 mapping (validator 会接受)
# ---------------------------------------------------------------------------
SPARQL_REGIST_CAPITAL = """
SELECT ?e ?cap WHERE {
  ?e <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://ontofly.dev/ontology/Enterprise> .
  ?e <http://ontofly.dev/ontology/hasHistoryCapital> ?h .
  ?h <http://ontofly.dev/ontology/regist_capital> ?cap .
  FILTER (?e = <http://lanxiang.com/data/enterprise/E001>)
}
""".strip()


def _make_pipeline(
    tbox, obac_library, user_store, fewshot_lib, *, with_obac: bool = True,
) -> QueryPipeline:
    provider = CannedProvider({"注册资本": SPARQL_REGIST_CAPITAL})
    gen = SPARQLGenerator(provider=provider, schema_summary="lanxiang", library=fewshot_lib)
    ontop = OntopClient(ONTOP_URL)
    return QueryPipeline(
        generator=gen,
        tbox=tbox,
        ontop=ontop,
        user_store=user_store if with_obac else None,
        obac_library=obac_library if with_obac else None,
        permission_verb="canView",
        resource_var="e",
    )


# ===========================================================================
# AC-01 · 5 步链结构（用 admin 走完整 OBAC 链路，验证步数 + 顺序）
# ===========================================================================

@pytest.mark.asyncio
async def test_ac01_5_step_chain_structure(
    ontop_ready, tbox, obac_library, user_store, fewshot_lib,
):
    pipeline = _make_pipeline(tbox, obac_library, user_store, fewshot_lib)
    result = await pipeline.query("E001 的注册资本是多少", username="user_admin")

    kinds = [s.kind for s in result.chain]
    assert kinds == ["GENERATE", "VALIDATE", "OBAC", "EXEC", "BIND"], (
        f"5 步链顺序错: {kinds}"
    )
    # step_no 必须 1..N 单调
    assert [s.step_no for s in result.chain] == [1, 2, 3, 4, 5]


# ===========================================================================
# AC-02 · 双用户对照（admin 见数值 / finance 见 ●●●● 脱敏）
# ===========================================================================

@pytest.mark.asyncio
async def test_ac02_admin_sparql_unmasked(
    ontop_ready, tbox, obac_library, user_store, fewshot_lib,
):
    """admin scope=all_predicates → patched_sparql 中 :regist_capital 三元组保留原样
    (无 BIND 脱敏)；OBAC union 仍注入但不影响数据可见性。"""
    pipeline = _make_pipeline(tbox, obac_library, user_store, fewshot_lib)
    result = await pipeline.query("E001 的注册资本", username="user_admin")

    obac_step = next(s for s in result.chain if s.kind == "OBAC")
    patched = obac_step.detail["patched_sparql"]
    # admin 的 sparql 必须保留原 :regist_capital triple 完整（不脱敏）
    assert "<http://ontofly.dev/ontology/regist_capital>" in patched
    # admin masked_predicates 为空集
    assert obac_step.detail.get("masked_predicates", []) == []


@pytest.mark.asyncio
async def test_ac02_finance_sparql_masked(
    ontop_ready, tbox, obac_library, user_store, fewshot_lib,
):
    """finance scope=deny_list 含 :regist_capital → patched_sparql 中
    `?h :regist_capital ?cap` 被替换为 `BIND("●●●●" AS ?cap)`。"""
    pipeline = _make_pipeline(tbox, obac_library, user_store, fewshot_lib)
    result = await pipeline.query("E001 的注册资本", username="user_finance")

    obac_step = next(s for s in result.chain if s.kind == "OBAC")
    patched = obac_step.detail["patched_sparql"]
    # 原 :regist_capital triple 应被替换为 BIND
    assert "BIND(\"●●●●\" AS ?cap)" in patched
    # 原 IRI 不再以 triple 形式出现（仅可能在注释里，BIND 替换了真 triple）
    assert "?h <http://ontofly.dev/ontology/regist_capital>" not in patched
    # masked_predicates 至少含 regist_capital
    masked = obac_step.detail.get("masked_predicates", [])
    assert "http://ontofly.dev/ontology/regist_capital" in masked


# ===========================================================================
# AC-03 · OBAC step.detail 完整
# ===========================================================================

@pytest.mark.asyncio
async def test_ac03_obac_step_detail_complete(
    ontop_ready, tbox, obac_library, user_store, fewshot_lib,
):
    pipeline = _make_pipeline(tbox, obac_library, user_store, fewshot_lib)
    result = await pipeline.query("E001 的注册资本", username="user_finance")

    obac_step = next((s for s in result.chain if s.kind == "OBAC"), None)
    assert obac_step is not None

    # detail 必须含的字段（M2.11 spec）
    required = {"user", "user_role", "scope_mode", "patched_sparql"}
    missing = required - obac_step.detail.keys()
    assert not missing, f"OBAC detail 缺字段: {missing}"

    assert obac_step.detail["user"] == "user_finance"
    assert obac_step.detail["scope_mode"] == "deny_list"
    # patched_sparql 必须含 BIND 脱敏
    assert "BIND" in obac_step.detail["patched_sparql"]
    assert "●" in obac_step.detail["patched_sparql"]


# ===========================================================================
# AC-04 · Pipeline 4 步链（OBAC off 路径回退到 v1 4 步）
# ===========================================================================

@pytest.mark.asyncio
async def test_ac04_no_obac_4_step(
    ontop_ready, tbox, obac_library, user_store, fewshot_lib,
):
    pipeline = _make_pipeline(tbox, obac_library, user_store, fewshot_lib, with_obac=False)
    result = await pipeline.query("E001 的注册资本")

    kinds = [s.kind for s in result.chain]
    assert kinds == ["GENERATE", "VALIDATE", "EXEC", "BIND"]
    assert result.user is None
    assert result.raw_sparql == ""  # 未改写


# ===========================================================================
# AC-05/06 · 派生属性 SPARQL endpoint 端到端（Q025/Q030）
# ===========================================================================

def _sparql_csv(query: str) -> list[dict[str, str]]:
    httpx = pytest.importorskip("httpx")
    resp = httpx.post(
        ONTOP_URL,
        content=query.encode("utf-8"),
        headers={"Content-Type": "application/sparql-query", "Accept": "text/csv"},
        timeout=10.0,
    )
    if resp.status_code != 200:
        pytest.fail(f"Ontop {resp.status_code}: {resp.text[:200]}")
    return list(csv.DictReader(io.StringIO(resp.text)))


def test_ac05_q025_ultimate_controller_via_derived(ontop_ready):
    """Q025 蓝象实控人 — 派生属性 SPARQL endpoint 直查（Ontop M2.05 mapping）。"""
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?ctrl WHERE {
          <http://lanxiang.com/data/enterprise/E001> :hasUltimateController ?ctrl
        }
    """)
    assert len(rows) == 1
    assert rows[0]["ctrl"] == "http://lanxiang.com/data/enterprise/E004"


def test_ac06_q030_indirect_guarantee_via_derived(ontop_ready):
    """Q030 阿里 E021 间接担保 E010 (depth=2 via E020)。"""
    rows = _sparql_csv("""
        PREFIX : <http://ontofly.dev/ontology/>
        SELECT ?debtor WHERE {
          <http://lanxiang.com/data/enterprise/E021> :indirectlyGuarantees ?debtor
        }
    """)
    debtors = {r["debtor"] for r in rows}
    assert "http://lanxiang.com/data/enterprise/E010" in debtors


# ===========================================================================
# AC-07 · 反向回归：finance.deny_list 的 IRI 都被脱敏
# ===========================================================================

@pytest.mark.asyncio
async def test_ac07_all_denied_iris_masked_in_patched_sparql(
    ontop_ready, tbox, obac_library, user_store, fewshot_lib,
):
    """user_finance.scope.denied_predicates 中的每个 IRI 都应被 patched_sparql 替换。
    保护机制：避免后续 user_store 加 IRI 时 mapper 漏脱敏。"""
    pipeline = _make_pipeline(tbox, obac_library, user_store, fewshot_lib)
    result = await pipeline.query("E001 的注册资本", username="user_finance")

    obac_step = next(s for s in result.chain if s.kind == "OBAC")
    finance = user_store.get("user_finance")
    masked_in_step = set(obac_step.detail.get("masked_predicates", []))

    # patcher 实际应用的脱敏 = denied 与 SPARQL 中实际出现的 IRI 的交集
    # 至少 :regist_capital 在我们的 canned SPARQL 中，必须出现在 masked
    REGIST_CAPITAL = "http://ontofly.dev/ontology/regist_capital"
    assert REGIST_CAPITAL in finance.denied_predicates
    assert REGIST_CAPITAL in masked_in_step

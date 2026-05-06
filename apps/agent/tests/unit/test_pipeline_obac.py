"""M2.11 Pipeline OBAC 集成测试。

  • OBAC 启用时 chain 长度 = 5 (GENERATE / VALIDATE / OBAC / EXEC / BIND)
  • 不同 user → patched SPARQL 不同 + OBAC step.detail 不同
  • backward compat：不传 user_store/obac_library 时仍 4 步
  • Error 路径：未知 user → 401 / OBAC 编译失败 → 422
"""

from __future__ import annotations

from typing import Sequence
from unittest.mock import AsyncMock

import pytest

from alita_sense.llm.fewshot import FewShotEntry, FewShotLibrary
from alita_sense.llm.provider import (
    ClarifyOption,
    Example,
    GenerationResult,
    LLMUsage,
)
from alita_sense.obac.model import OBACLibrary, OBACMetadata, PredicateFunction
from alita_sense.ontology.model import TBox
from alita_sense.ontop_client.client import (
    Binding,
    OntopClient,
    SPARQLResults,
)
from alita_sense.pipeline.query import (
    PipelineOBACError,
    PipelineResult,
    PipelineUserError,
    QueryPipeline,
)
from alita_sense.sparql.generator import SPARQLGenerator
from alita_sense.users.store import User, UserStore


# ============================================================================
# Helpers
# ============================================================================

class _MockProvider:
    name = "mock"
    model = "mock-1"

    def __init__(self, sparql: str = "PREFIX : <http://x/> SELECT ?e WHERE { ?e a :E }"):
        self._sparql = sparql

    async def generate_sparql(
        self, question: str, schema: str, examples: Sequence[Example]
    ) -> GenerationResult:
        return GenerationResult(
            text=self._sparql,
            usage=LLMUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150,
                           model="mock-1", elapsed_ms=500),
        )

    async def generate_clarification(
        self, question: str, ambiguity: str, max_options: int = 3
    ) -> Sequence[ClarifyOption]:
        return []


def _make_tbox():  # type: ignore[no-untyped-def]
    import textwrap
    from rdflib import Graph
    from alita_sense.ontology.loader import (
        _extract_classes,
        _extract_data_properties,
        _extract_object_properties,
    )
    g = Graph()
    g.parse(
        data=textwrap.dedent("""
            @prefix owl:  <http://www.w3.org/2002/07/owl#> .
            @prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
            @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
            @prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
            @prefix : <http://x/> .
            :E a owl:Class .
            :name a owl:DatatypeProperty ; rdfs:domain :E ; rdfs:range xsd:string .
            :cap a owl:DatatypeProperty ; rdfs:domain :E ; rdfs:range xsd:decimal .
        """),
        format="turtle",
    )
    return TBox(
        classes=_extract_classes(g),
        object_properties=_extract_object_properties(g),
        data_properties=_extract_data_properties(g),
        namespaces={p: str(u) for p, u in g.namespaces()},
        graph=g,
    )


def _make_obac_lib(*, namespace: str = "http://test/obac#") -> OBACLibrary:
    """最小 OBAC: canView ← createdBy。"""
    return OBACLibrary(
        predicates=[
            PredicateFunction(
                id="X-1", name="canView", alias="", layer="L4", syntax="owl_swrl",
                language="SWRL", version="1.0", status="active",
                entrypoint="lx:canView", summary="",
                source_code="createdBy(?r, ?p) -> canView(?p, ?r)",
                scopes=(),
            ),
        ],
        metadata=OBACMetadata(
            spec_id="t", spec_version="v1", generated_at="x",
            namespace=namespace, source_doc="", changelog="",
        ),
    )


def _make_user_store() -> UserStore:
    """3 用户：admin (no mask) / finance (mask cap) / legal (mask name)。"""
    return UserStore([
        User(
            username="admin", display_name="Admin", initial="A",
            description="", role="SystemAdmin",
            role_iri="http://x/role/Admin",
            agent_iri="http://x/agent/admin",
            scope_mode="all_predicates",
        ),
        User(
            username="finance", display_name="Finance", initial="财",
            description="", role="FinanceViewer",
            role_iri="http://x/role/Finance",
            agent_iri="http://x/agent/finance",
            scope_mode="deny_list",
            denied_predicates=frozenset({"http://x/cap"}),
        ),
        User(
            username="legal", display_name="Legal", initial="法",
            description="", role="LegalAuditor",
            role_iri="http://x/role/Legal",
            agent_iri="http://x/agent/legal",
            scope_mode="deny_list",
            denied_predicates=frozenset({"http://x/name"}),
        ),
    ], default_username="admin")


def _make_library() -> FewShotLibrary:
    return FewShotLibrary([
        FewShotEntry(
            id="ex_1", tier="basic", intent="x", tags=[],
            question="q", sparql="PREFIX : <http://x/> SELECT * WHERE { }",
        ),
    ])


def _ok_results(row: dict | None = None) -> SPARQLResults:
    if row is None:
        row = {"e": {"type": "uri", "value": "http://x/E1"}}
    return SPARQLResults(
        head=("e",),
        bindings=({k: Binding.from_json(v) for k, v in row.items()},),
        elapsed_ms=42,
    )


def _make_obac_pipeline(sparql_to_return: str | None = None) -> QueryPipeline:
    """构造 OBAC 启用的 pipeline；ontop 用 AsyncMock 返 1 行。

    注：默认 SPARQL 用完整 triple 形式（每条结尾 .）— M2.09 patcher 的字段脱敏
    替换不能跨 semicolon 简写（会产生非法 `?s :p ?v ; BIND(...)`）。
    """
    tbox = _make_tbox()
    provider = _MockProvider(
        sparql=sparql_to_return or (
            "PREFIX : <http://x/>\n"
            "SELECT ?e ?cap WHERE {\n"
            "  ?e a :E .\n"
            "  ?e <http://x/cap> ?cap .\n"
            "}"
        ),
    )
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=_make_library())
    ontop = OntopClient("http://localhost:8080/sparql")
    ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

    return QueryPipeline(
        generator=gen,
        tbox=tbox,
        ontop=ontop,
        user_store=_make_user_store(),
        obac_library=_make_obac_lib(),
        permission_verb="canView",
        resource_var="e",
    )


# ============================================================================
# OBAC 启用：5 步链
# ============================================================================

class TestOBACEnabled:
    def test_obac_enabled_property(self) -> None:
        p = _make_obac_pipeline()
        assert p.obac_enabled is True

    def test_obac_disabled_when_user_store_missing(self) -> None:
        tbox = _make_tbox()
        gen = SPARQLGenerator(
            provider=_MockProvider(),
            schema_summary="x",
            library=_make_library(),
        )
        ontop = OntopClient("http://x")
        ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

        p = QueryPipeline(
            generator=gen, tbox=tbox, ontop=ontop,
            user_store=None, obac_library=_make_obac_lib(),
        )
        assert p.obac_enabled is False

    def test_obac_disabled_when_library_missing(self) -> None:
        tbox = _make_tbox()
        gen = SPARQLGenerator(
            provider=_MockProvider(),
            schema_summary="x",
            library=_make_library(),
        )
        ontop = OntopClient("http://x")
        ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

        p = QueryPipeline(
            generator=gen, tbox=tbox, ontop=ontop,
            user_store=_make_user_store(), obac_library=None,
        )
        assert p.obac_enabled is False

    @pytest.mark.asyncio
    async def test_chain_has_5_steps_with_obac(self) -> None:
        """GENERATE / VALIDATE / OBAC / EXEC / BIND = 5 步。"""
        p = _make_obac_pipeline()
        result = await p.query("test", username="admin")

        assert len(result.chain) == 5
        kinds = [s.kind for s in result.chain]
        assert kinds == ["GENERATE", "VALIDATE", "OBAC", "EXEC", "BIND"]

        # step_no 严格 1..5
        assert [s.step_no for s in result.chain] == [1, 2, 3, 4, 5]

    @pytest.mark.asyncio
    async def test_obac_step_metadata_for_admin(self) -> None:
        """admin scope=all_predicates → OBAC step 标记 bypass=True，不注入。"""
        p = _make_obac_pipeline()
        result = await p.query("test", username="admin")

        obac_step = next(s for s in result.chain if s.kind == "OBAC")
        assert obac_step.detail["user"] == "admin"
        assert obac_step.detail["user_role"] == "SystemAdmin"
        assert obac_step.detail["scope_mode"] == "all_predicates"
        assert obac_step.detail["agent_iri"] == "http://x/agent/admin"
        # admin bypass：不调 patcher，不注入 OBAC pattern，不脱敏字段
        assert obac_step.detail["bypass"] is True
        assert obac_step.detail["masked_predicates"] == []
        # patched_sparql == LLM 原生 SPARQL
        assert obac_step.detail["patched_sparql"] == result.sparql

    @pytest.mark.asyncio
    async def test_obac_step_metadata_for_finance(self) -> None:
        p = _make_obac_pipeline()
        result = await p.query("test", username="finance")

        obac_step = next(s for s in result.chain if s.kind == "OBAC")
        assert obac_step.detail["user"] == "finance"
        assert obac_step.detail["user_role"] == "FinanceViewer"
        assert obac_step.detail["scope_mode"] == "deny_list"
        assert "http://x/cap" in obac_step.detail["masked_predicates"]


# ============================================================================
# 不同 user 不同结果
# ============================================================================

class TestUserDifferentiation:
    @pytest.mark.asyncio
    async def test_admin_vs_finance_produce_different_sparql(self) -> None:
        """同一题，admin (bypass) / finance (注入) → SPARQL 不同。"""
        p = _make_obac_pipeline()

        r_admin = await p.query("test", username="admin")
        r_finance = await p.query("test", username="finance")

        # 1. admin SPARQL == LLM 原生（bypass，不注入 agent IRI）
        #    finance SPARQL 含 OBAC 注入 + agent IRI
        assert r_admin.sparql != r_finance.sparql
        assert "http://x/agent/admin" not in r_admin.sparql
        assert "http://x/agent/finance" in r_finance.sparql
        assert "OBAC injected" in r_finance.sparql

        # 2. admin raw_sparql 为空（无改写）；finance 含原 LLM 输出
        assert r_admin.raw_sparql == ""
        assert r_finance.raw_sparql.strip() != ""

    @pytest.mark.asyncio
    async def test_finance_has_bind_mask_admin_does_not(self) -> None:
        """finance 的 SPARQL 应含 BIND 脱敏 cap，admin (bypass) 不应有。"""
        p = _make_obac_pipeline()

        r_admin = await p.query("test", username="admin")
        r_finance = await p.query("test", username="finance")

        # admin bypass: 完全无 BIND
        assert "BIND" not in r_admin.sparql
        # finance: 含 BIND 脱敏
        assert "BIND" in r_finance.sparql

    @pytest.mark.asyncio
    async def test_user_attached_to_result(self) -> None:
        p = _make_obac_pipeline()
        result = await p.query("test", username="finance")
        assert result.user is not None
        assert result.user.username == "finance"
        assert result.user.role == "FinanceViewer"

    @pytest.mark.asyncio
    async def test_default_user_when_no_username(self) -> None:
        """无 username → 用 default (admin)。"""
        p = _make_obac_pipeline()
        result = await p.query("test")
        assert result.user is not None
        assert result.user.username == "admin"

    @pytest.mark.asyncio
    async def test_obac_pattern_in_sparql(self) -> None:
        """非特权用户 patched SPARQL 应含 OBAC 注释 + canView 编译产物。
        (admin bypass 已不再适用此用例，改用 finance)"""
        p = _make_obac_pipeline()
        result = await p.query("test", username="finance")
        assert "OBAC injected: canView" in result.sparql
        assert "createdBy" in result.sparql


# ============================================================================
# Backward compat（无 OBAC）
# ============================================================================

class TestBackwardCompat:
    @pytest.mark.asyncio
    async def test_no_obac_chain_has_4_steps(self) -> None:
        """user_store 与 obac_library 都不传 → 4 步。"""
        tbox = _make_tbox()
        gen = SPARQLGenerator(
            provider=_MockProvider(),
            schema_summary="x",
            library=_make_library(),
        )
        ontop = OntopClient("http://x")
        ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

        p = QueryPipeline(generator=gen, tbox=tbox, ontop=ontop)
        result = await p.query("test")

        assert len(result.chain) == 4
        kinds = [s.kind for s in result.chain]
        assert kinds == ["GENERATE", "VALIDATE", "EXEC", "BIND"]

    @pytest.mark.asyncio
    async def test_no_obac_user_is_none(self) -> None:
        tbox = _make_tbox()
        gen = SPARQLGenerator(provider=_MockProvider(), schema_summary="x", library=_make_library())
        ontop = OntopClient("http://x")
        ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]
        p = QueryPipeline(generator=gen, tbox=tbox, ontop=ontop)
        result = await p.query("test")
        assert result.user is None
        # 无 OBAC 注入：sparql 是 LLM 原生；raw_sparql 为空（语义：无改写）
        assert result.raw_sparql == ""
        assert result.sparql.strip() != ""


# ============================================================================
# Error 路径
# ============================================================================

class TestErrors:
    @pytest.mark.asyncio
    async def test_unknown_user_raises_pipeline_user_error(self) -> None:
        """未知 username → PipelineUserError(http=401)。"""
        p = _make_obac_pipeline()
        with pytest.raises(PipelineUserError) as e:
            await p.query("test", username="ghost")
        assert e.value.http_status == 401

    @pytest.mark.asyncio
    async def test_obac_compile_failure_raises_obac_error(self) -> None:
        """OBAC library 中 canView 无规则 → PipelineOBACError(http=422)。"""
        # 构造一个 canView 没规则的 OBAC lib
        empty_obac = OBACLibrary(
            predicates=[
                PredicateFunction(
                    id="X-1", name="canView", alias="", layer="L4",
                    syntax="owl_swrl", language="SWRL", version="1",
                    status="active", entrypoint="lx:canView", summary="",
                    source_code="# no rules",
                    scopes=(),
                ),
            ],
            metadata=OBACMetadata(
                spec_id="t", spec_version="v1", generated_at="x",
                namespace="http://x/", source_doc="", changelog="",
            ),
        )
        tbox = _make_tbox()
        gen = SPARQLGenerator(provider=_MockProvider(), schema_summary="x", library=_make_library())
        ontop = OntopClient("http://x")
        ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

        p = QueryPipeline(
            generator=gen, tbox=tbox, ontop=ontop,
            user_store=_make_user_store(),
            obac_library=empty_obac,
        )

        # admin scope=all_predicates 会 bypass，不触发 compile_failure;
        # 用 finance (deny_list) 才走 patcher 触发
        with pytest.raises(PipelineOBACError) as e:
            await p.query("test", username="finance")
        assert e.value.http_status == 422


# ============================================================================
# 蓝象真实 OBAC + users 集成
# ============================================================================

class TestRealLanxiang:
    @pytest.mark.asyncio
    async def test_real_obac_pipeline_admin(  # type: ignore[no-untyped-def]
        self, real_obac_library, real_user_store, real_tbox,
    ) -> None:
        """蓝象真 OBAC + 真 user store + 真 TBox 装配后跑 admin (bypass)。"""
        gen = SPARQLGenerator(
            provider=_MockProvider(
                sparql=(
                    "PREFIX : <http://ontofly.dev/ontology/>\n"
                    "SELECT ?e WHERE { ?e a :Enterprise }"
                ),
            ),
            schema_summary="x",
            library=_make_library(),
        )
        ontop = OntopClient("http://x")
        ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

        p = QueryPipeline(
            generator=gen, tbox=real_tbox, ontop=ontop,
            user_store=real_user_store,
            obac_library=real_obac_library,
        )
        result = await p.query("test", username="user_admin")

        assert len(result.chain) == 5
        obac_step = next(s for s in result.chain if s.kind == "OBAC")
        # admin scope=all_predicates → bypass，不注入 OBAC pattern
        assert obac_step.detail["bypass"] is True
        assert "UNION" not in obac_step.detail["patched_sparql"]
        # admin 的 IRI 不出现在 SPARQL 里（bypass 不注入）
        assert "http://lanxiang.com/data/agent/user_admin" not in result.sparql

    @pytest.mark.asyncio
    async def test_real_obac_pipeline_finance_masks_capital(  # type: ignore[no-untyped-def]
        self, real_obac_library, real_user_store, real_tbox,
    ) -> None:
        """finance user → regist_capital triple 被脱敏。"""
        gen = SPARQLGenerator(
            provider=_MockProvider(
                sparql=(
                    "PREFIX : <http://ontofly.dev/ontology/>\n"
                    "SELECT ?e ?cap WHERE {\n"
                    "  ?e a :Enterprise .\n"
                    "  ?e <http://ontofly.dev/ontology/regist_capital> ?cap .\n"
                    "}"
                ),
            ),
            schema_summary="x",
            library=_make_library(),
        )
        ontop = OntopClient("http://x")
        ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

        p = QueryPipeline(
            generator=gen, tbox=real_tbox, ontop=ontop,
            user_store=real_user_store,
            obac_library=real_obac_library,
        )
        result = await p.query("test", username="user_finance")

        # regist_capital 被 BIND 脱敏
        assert "BIND" in result.sparql
        # OBAC step 元数据反映 finance 角色
        obac = next(s for s in result.chain if s.kind == "OBAC")
        assert obac.detail["user_role"] == "FinanceViewer"

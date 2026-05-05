"""M1.20 conftest fixtures 自检。

每个 fixture 都用一个测试触发，证明它能产出可用对象 + 行为正确。
"""

from __future__ import annotations

import pytest

from alita_sense.llm.fewshot import FewShotLibrary
from alita_sense.llm.provider import GenerationResult, LLMProvider, LLMResponseError
from alita_sense.ontology.model import TBox
from alita_sense.ontop_client.client import OntopHTTPError


# ============================================================================
# Real fixtures (session-scoped)
# ============================================================================

class TestRealFixtures:
    def test_real_tbox_loads(self, real_tbox: TBox) -> None:
        assert len(real_tbox.classes) > 30  # 实测 41
        assert len(real_tbox.object_properties) > 30
        assert len(real_tbox.data_properties) > 100

    def test_real_fewshot_loads(self, real_fewshot: FewShotLibrary) -> None:
        assert len(real_fewshot) >= 5

    def test_real_tbox_singleton_per_session(  # type: ignore[no-untyped-def]
        self, real_tbox, request,
    ) -> None:
        """session-scoped 应当是同一对象（不重复加载）。"""
        # 通过 request.session._fixturemanager 获取同名 fixture cached 实例
        # 简化：直接用 id 校验
        again = request.getfixturevalue("real_tbox")
        assert real_tbox is again


# ============================================================================
# Synthetic TBox factory
# ============================================================================

class TestTBoxFactory:
    def test_builds_minimal_tbox(self, tbox_factory) -> None:  # type: ignore[no-untyped-def]
        tbox = tbox_factory(":Foo a owl:Class .")
        assert any(iri.endswith("/Foo") for iri in tbox.classes)

    def test_builds_with_lx_prefix(self, tbox_factory) -> None:  # type: ignore[no-untyped-def]
        tbox = tbox_factory("""
            lx:Bar a owl:Class .
            lx:p a owl:DatatypeProperty ; rdfs:domain lx:Bar ; rdfs:range xsd:string .
        """)
        # lx: → http://lanxiang.com/ore/ontology#  (注意 # 不是 /)
        assert any(iri.endswith("Bar") for iri in tbox.classes)
        assert any(iri.endswith("#p") for iri in tbox.data_properties)

    def test_builds_chinese_iri(self, tbox_factory) -> None:  # type: ignore[no-untyped-def]
        tbox = tbox_factory(":罚款金额 a owl:DatatypeProperty ; rdfs:range xsd:string .")
        assert any("罚款金额" in iri for iri in tbox.data_properties)

    def test_minimal_fixture_is_usable(self, tbox_minimal: TBox) -> None:
        assert any(iri.endswith("/Enterprise") for iri in tbox_minimal.classes)
        assert any(iri.endswith("/name") for iri in tbox_minimal.data_properties)


# ============================================================================
# Mock LLM provider factory
# ============================================================================

class TestMockProviderFactory:
    @pytest.mark.asyncio
    async def test_default_returns_sparql(self, mock_provider_factory) -> None:  # type: ignore[no-untyped-def]
        p = mock_provider_factory()
        result = await p.generate_sparql("q", "schema", [])
        assert isinstance(result, GenerationResult)
        assert "SELECT" in result.text or "PREFIX" in result.text
        assert result.usage.model == "mock-1"

    @pytest.mark.asyncio
    async def test_custom_sparql_response(self, mock_provider_factory) -> None:  # type: ignore[no-untyped-def]
        p = mock_provider_factory(sparql_to_return="ASK { ?s ?p ?o }")
        result = await p.generate_sparql("q", "s", [])
        assert "ASK" in result.text

    @pytest.mark.asyncio
    async def test_raises_when_configured(self, mock_provider_factory) -> None:  # type: ignore[no-untyped-def]
        p = mock_provider_factory(raise_exc=LLMResponseError("rate limited"))
        with pytest.raises(LLMResponseError, match="rate limited"):
            await p.generate_sparql("q", "s", [])

    @pytest.mark.asyncio
    async def test_records_last_call(self, mock_provider_factory) -> None:  # type: ignore[no-untyped-def]
        p = mock_provider_factory()
        await p.generate_sparql("question A", "schema X", [])
        assert p.last_call is not None
        assert p.last_call["question"] == "question A"
        assert p.last_call["schema"] == "schema X"

    def test_satisfies_protocol(self, mock_provider_factory) -> None:  # type: ignore[no-untyped-def]
        p = mock_provider_factory()
        assert isinstance(p, LLMProvider)


# ============================================================================
# Mock few-shot library
# ============================================================================

class TestMockLibrary:
    def test_three_examples(self, mock_library: FewShotLibrary) -> None:
        assert len(mock_library) == 3

    def test_three_tiers(self, mock_library: FewShotLibrary) -> None:
        tiers = {e.tier for e in mock_library}
        assert tiers == {"basic", "intermediate", "advanced"}

    def test_can_filter_by_intent(self, mock_library: FewShotLibrary) -> None:
        out = mock_library.filter(intent="count_filter")
        assert len(out) == 1
        assert out[0].id == "ex_count"


# ============================================================================
# Mock Ontop factory
# ============================================================================

class TestMockOntopFactory:
    @pytest.mark.asyncio
    async def test_returns_configured_rows(self, mock_ontop_factory) -> None:  # type: ignore[no-untyped-def]
        ontop = mock_ontop_factory(
            head=("name", "cap"),
            rows=[
                {"name": {"type": "literal", "value": "蓝象"},
                 "cap": {"type": "literal", "value": "5000000"}},
            ],
        )
        result = await ontop.query("SELECT * WHERE {}")
        assert result.row_count == 1
        assert result.bindings[0]["name"].value == "蓝象"

    @pytest.mark.asyncio
    async def test_raises_when_configured(self, mock_ontop_factory) -> None:  # type: ignore[no-untyped-def]
        ontop = mock_ontop_factory(raise_exc=OntopHTTPError(502, "bad gateway"))
        with pytest.raises(OntopHTTPError):
            await ontop.query("SELECT * WHERE {}")

    @pytest.mark.asyncio
    async def test_ask_returns_true(self, mock_ontop_factory) -> None:  # type: ignore[no-untyped-def]
        ontop = mock_ontop_factory()
        assert await ontop.ask("ASK {}") is True


# ============================================================================
# Pipeline with mocks
# ============================================================================

class TestPipelineFixture:
    @pytest.mark.asyncio
    async def test_pipeline_runs_end_to_end(self, pipeline_with_mocks) -> None:  # type: ignore[no-untyped-def]
        _, _, pipeline = pipeline_with_mocks
        result = await pipeline.query("test question")
        assert result.results.row_count == 1
        assert len(result.chain) == 4

    @pytest.mark.asyncio
    async def test_pipeline_records_question_in_provider(  # type: ignore[no-untyped-def]
        self, pipeline_with_mocks,
    ) -> None:
        provider, _, pipeline = pipeline_with_mocks
        await pipeline.query("foo question")
        assert provider.last_call["question"] == "foo question"


# ============================================================================
# ASGI client factory
# ============================================================================

class TestAsgiClientFactory:
    @pytest.mark.asyncio
    async def test_can_call_health(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        from alita_sense.api.main import AppState, create_app
        app = create_app()
        # 给个最小 state 让 /health 不崩
        state = AppState()
        state.tbox = None
        state.library = None
        state.ontop = None
        state.llm_status = "unconfigured"
        app.state.alita = state

        async with asgi_client_factory(app) as client:
            resp = await client.get("/health")
        assert resp.status_code == 200


# ============================================================================
# Integration marker behavior (验证 conftest 中的 hook)
# ============================================================================

@pytest.mark.integration
def test_integration_skipped_by_default() -> None:
    """这测试本身不该跑（除非 RUN_INTEGRATION=1）。"""
    raise AssertionError("此测试不应当被执行（应被 conftest 跳过）")

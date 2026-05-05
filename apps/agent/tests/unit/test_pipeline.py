"""M1.15 Query Pipeline 测试 (mock generator + mock ontop)。"""

from __future__ import annotations

from typing import Sequence
from unittest.mock import AsyncMock

import pytest

from alita_sense.llm.fewshot import FewShotEntry, FewShotLibrary
from alita_sense.llm.provider import (
    ClarifyOption,
    Example,
    GenerationResult,
    LLMProvider,
    LLMUsage,
)
from alita_sense.ontology.model import TBox
from alita_sense.ontop_client.client import (
    Binding,
    OntopClient,
    OntopHTTPError,
    OntopNetworkError,
    SPARQLResults,
)
from alita_sense.pipeline.query import (
    ChainStep,
    PipelineExecutionError,
    PipelineGenerationError,
    PipelineResult,
    PipelineValidationError,
    QueryPipeline,
)
from alita_sense.sparql.generator import (
    SPARQLGenerationError,
    SPARQLGenerator,
)


# ============================================================================
# Helpers
# ============================================================================

class _MockProvider:
    name = "mock"
    model = "mock-1"

    def __init__(self, sparql: str = "PREFIX : <http://x/> SELECT ?s WHERE { ?s a :E }"):
        self._sparql = sparql

    async def generate_sparql(
        self, question: str, schema: str, examples: Sequence[Example]
    ) -> GenerationResult:
        return GenerationResult(
            text=self._sparql,
            usage=LLMUsage(
                prompt_tokens=100, completion_tokens=50, total_tokens=150,
                model="mock-1", elapsed_ms=500,
            ),
        )

    async def generate_clarification(
        self, question: str, ambiguity: str, max_options: int = 3
    ) -> Sequence[ClarifyOption]:
        return []


def _make_tbox(ttl: str = ""):  # type: ignore[no-untyped-def]
    import textwrap
    from rdflib import Graph
    from alita_sense.ontology.loader import (
        _extract_classes,
        _extract_data_properties,
        _extract_object_properties,
    )
    g = Graph()
    g.parse(
        data=textwrap.dedent(f"""
            @prefix owl:  <http://www.w3.org/2002/07/owl#> .
            @prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
            @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
            @prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
            @prefix : <http://x/> .
            :E a owl:Class .
            :name a owl:DatatypeProperty ; rdfs:domain :E ; rdfs:range xsd:string .
            {ttl}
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


def _make_library() -> FewShotLibrary:
    return FewShotLibrary([
        FewShotEntry(
            id="ex_1", tier="basic", intent="attr", tags=[],
            question="placeholder", sparql="PREFIX : <x> SELECT * WHERE { }",
        ),
    ])


def _make_pipeline(sparql: str, ontop_result: SPARQLResults | Exception) -> QueryPipeline:
    tbox = _make_tbox()
    provider = _MockProvider(sparql=sparql)
    schema = "compact-schema"
    library = _make_library()
    generator = SPARQLGenerator(provider=provider, schema_summary=schema, library=library)

    ontop = OntopClient("http://localhost:8080/sparql")
    if isinstance(ontop_result, Exception):
        ontop.query = AsyncMock(side_effect=ontop_result)  # type: ignore[method-assign]
    else:
        ontop.query = AsyncMock(return_value=ontop_result)  # type: ignore[method-assign]
    return QueryPipeline(generator=generator, tbox=tbox, ontop=ontop)


def _ok_results() -> SPARQLResults:
    return SPARQLResults(
        head=("s",),
        bindings=(
            {"s": Binding(type="uri", value="http://x/E1")},
        ),
        elapsed_ms=42,
    )


# ============================================================================
# Happy path
# ============================================================================

@pytest.mark.asyncio
async def test_pipeline_happy_path() -> None:
    pipeline = _make_pipeline(
        sparql="PREFIX : <http://x/> SELECT ?s WHERE { ?s a :E } LIMIT 1",
        ontop_result=_ok_results(),
    )
    result = await pipeline.query("any question")

    assert isinstance(result, PipelineResult)
    assert result.question == "any question"
    assert "SELECT" in result.sparql
    assert result.results.row_count == 1

    # 4 步骤都到位
    assert len(result.chain) == 4
    kinds = [s.kind for s in result.chain]
    assert kinds == ["GENERATE", "VALIDATE", "EXEC", "BIND"]
    # step_no 单调递增 1..4
    assert [s.step_no for s in result.chain] == [1, 2, 3, 4]


@pytest.mark.asyncio
async def test_pipeline_chain_carries_metadata() -> None:
    pipeline = _make_pipeline(
        sparql="PREFIX : <http://x/> SELECT ?s WHERE { ?s a :E }",
        ontop_result=_ok_results(),
    )
    result = await pipeline.query("test")

    gen_step = result.chain[0]
    assert gen_step.kind == "GENERATE"
    assert "model" in gen_step.detail
    assert gen_step.detail["model"] == "mock-1"
    assert "sparql" in gen_step.detail

    val_step = result.chain[1]
    assert val_step.kind == "VALIDATE"
    assert val_step.detail["ok"] is True
    assert "iris_used" in val_step.detail

    exec_step = result.chain[2]
    assert exec_step.kind == "EXEC"
    assert exec_step.detail["row_count"] == 1
    assert exec_step.detail["columns"] == ["s"]

    bind_step = result.chain[3]
    assert bind_step.kind == "BIND"


@pytest.mark.asyncio
async def test_pipeline_total_ms_sum() -> None:
    pipeline = _make_pipeline(
        sparql="PREFIX : <http://x/> SELECT ?s WHERE { ?s a :E }",
        ontop_result=_ok_results(),
    )
    result = await pipeline.query("test")
    assert result.total_ms == sum(s.elapsed_ms for s in result.chain)


@pytest.mark.asyncio
async def test_pipeline_propagates_llm_usage() -> None:
    pipeline = _make_pipeline(
        sparql="PREFIX : <http://x/> SELECT ?s WHERE { ?s a :E }",
        ontop_result=_ok_results(),
    )
    result = await pipeline.query("test")
    assert result.llm_usage.model == "mock-1"
    assert result.llm_usage.prompt_tokens == 100


# ============================================================================
# Error paths
# ============================================================================

@pytest.mark.asyncio
async def test_pipeline_empty_question_rejected() -> None:
    pipeline = _make_pipeline(
        sparql="SELECT * WHERE {}",
        ontop_result=_ok_results(),
    )
    with pytest.raises(ValueError, match="question"):
        await pipeline.query("")


@pytest.mark.asyncio
async def test_pipeline_generate_failure_typed() -> None:
    """SPARQLGenerationError → PipelineGenerationError(http=422)。"""
    # Mock SPARQLGenerator to raise
    tbox = _make_tbox()
    provider = _MockProvider(sparql="not a query")
    library = _make_library()
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=library)
    ontop = OntopClient("http://x")
    ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

    pipeline = QueryPipeline(generator=gen, tbox=tbox, ontop=ontop)
    with pytest.raises(PipelineGenerationError) as e:
        await pipeline.query("test")
    assert e.value.http_status == 422


@pytest.mark.asyncio
async def test_pipeline_validation_failure_typed() -> None:
    """SPARQL 含未知 IRI → PipelineValidationError。"""
    pipeline = _make_pipeline(
        sparql="PREFIX : <http://x/> SELECT ?x WHERE { ?x a :NotInTBox }",
        ontop_result=_ok_results(),
    )
    with pytest.raises(PipelineValidationError) as e:
        await pipeline.query("test")
    assert e.value.http_status == 422
    assert "NotInTBox" in str(e.value.report.errors[0])


@pytest.mark.asyncio
async def test_pipeline_validation_failure_does_not_call_ontop() -> None:
    """语法/词表错误时不应调用 Ontop（节省成本 + 避免无效请求）。"""
    tbox = _make_tbox()
    provider = _MockProvider(sparql="PREFIX : <http://x/> SELECT ?x WHERE { ?x a :Hallucination }")
    library = _make_library()
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=library)
    ontop = OntopClient("http://x")
    ontop.query = AsyncMock(return_value=_ok_results())  # type: ignore[method-assign]

    pipeline = QueryPipeline(generator=gen, tbox=tbox, ontop=ontop)
    with pytest.raises(PipelineValidationError):
        await pipeline.query("test")
    ontop.query.assert_not_called()


@pytest.mark.asyncio
async def test_pipeline_ontop_4xx_typed() -> None:
    """Ontop 4xx → PipelineExecutionError(http=502)。"""
    pipeline = _make_pipeline(
        sparql="PREFIX : <http://x/> SELECT ?s WHERE { ?s a :E }",
        ontop_result=OntopHTTPError(400, "syntax"),
    )
    with pytest.raises(PipelineExecutionError) as e:
        await pipeline.query("test")
    assert e.value.http_status == 502
    assert e.value.ontop_status == 400


@pytest.mark.asyncio
async def test_pipeline_ontop_network_typed() -> None:
    pipeline = _make_pipeline(
        sparql="PREFIX : <http://x/> SELECT ?s WHERE { ?s a :E }",
        ontop_result=OntopNetworkError("connection refused"),
    )
    with pytest.raises(PipelineExecutionError) as e:
        await pipeline.query("test")
    assert e.value.http_status == 502


# ============================================================================
# Chain log structure
# ============================================================================

class TestChainStep:
    def test_chain_step_required_fields(self) -> None:
        s = ChainStep(
            step_no=1, kind="GENERATE", title="t", summary="s",
            elapsed_ms=10, detail={"x": 1},
        )
        assert s.step_no == 1
        assert s.detail["x"] == 1

    def test_chain_step_default_detail_empty(self) -> None:
        s = ChainStep(step_no=1, kind="EXEC", title="", summary="", elapsed_ms=0)
        assert s.detail == {}


# ============================================================================
# Pipeline error 类型层级
# ============================================================================

class TestErrorHierarchy:
    def test_all_pipeline_errors_have_http_status(self) -> None:
        from alita_sense.pipeline.query import PipelineError
        for cls in (PipelineGenerationError, PipelineValidationError, PipelineExecutionError):
            assert issubclass(cls, PipelineError)
            assert hasattr(cls, "http_status")

    def test_generation_validation_are_422(self) -> None:
        assert PipelineGenerationError.http_status == 422
        assert PipelineValidationError.http_status == 422

    def test_execution_is_502(self) -> None:
        assert PipelineExecutionError.http_status == 502

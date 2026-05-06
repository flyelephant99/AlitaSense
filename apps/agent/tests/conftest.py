"""共享 pytest fixtures · M1.20。

集中存放：
  • 真实蓝象 TBox + few-shot library 的 session-scoped 加载（避免每测试重读）
  • 合成 TBox 工厂（function-scoped，inline TTL 字符串构造）
  • Mock LLMProvider 工厂（模拟 SPARQL 输出 + 错误注入）
  • Mock few-shot library（小尺寸，3 档示例各 1）
  • FastAPI ASGI 测试客户端工厂
  • 整线流水线 fixture（mocked generator + ontop）

集成测试 (mark `integration`) 默认跳过，需 RUN_INTEGRATION=1 启用。
"""

from __future__ import annotations

import os
import textwrap
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI

# ============================================================================
# 项目路径
# ============================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]
TBOX_PATH = PROJECT_ROOT / "tests" / "蓝象工商数据0503.ttl"
EXAMPLES_DIR = PROJECT_ROOT / "ontology" / "examples" / "business"

INLINE_PREFIXES = textwrap.dedent("""
    @prefix owl:  <http://www.w3.org/2002/07/owl#> .
    @prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
    @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
    @prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
    @prefix lx:   <http://lanxiang.com/ore/ontology#> .
    @prefix :     <http://ontofly.dev/ontology/> .
""")


# ============================================================================
# 真实 TBox / 真实 few-shot — session 级加载
# ============================================================================

@pytest.fixture(scope="session")
def real_tbox():  # type: ignore[no-untyped-def]
    """加载用户提供的蓝象 TBox（41C/46OP/246DP）；缺失则跳过。"""
    if not TBOX_PATH.exists():
        pytest.skip(f"real TBox not at {TBOX_PATH}")
    from alita_sense.ontology.loader import load_tbox
    return load_tbox(TBOX_PATH)


@pytest.fixture(scope="session")
def real_fewshot():  # type: ignore[no-untyped-def]
    """加载 ontology/examples/business/ 下所有 .jsonl。"""
    if not EXAMPLES_DIR.exists():
        pytest.skip(f"examples dir not at {EXAMPLES_DIR}")
    from alita_sense.llm.fewshot import FewShotLibrary
    return FewShotLibrary.from_dir(EXAMPLES_DIR)


@pytest.fixture(scope="session")
def real_obac_library():  # type: ignore[no-untyped-def]
    """加载用户提供的 OBAC YAML（实测 62 条 predicate_functions）。"""
    obac_path = PROJECT_ROOT / "tests" / "obac_predicate_functions_builtin_v3.yaml"
    if not obac_path.exists():
        pytest.skip(f"OBAC YAML not at {obac_path}")
    from alita_sense.obac.yaml_loader import load_obac_library
    return load_obac_library(obac_path)


@pytest.fixture(scope="session")
def real_user_store():  # type: ignore[no-untyped-def]
    """加载 apps/agent/users.yaml（M2.10 硬编码 3 用户）。"""
    users_path = PROJECT_ROOT / "apps" / "agent" / "users.yaml"
    if not users_path.exists():
        pytest.skip(f"users.yaml not at {users_path}")
    from alita_sense.users.store import UserStore
    return UserStore.from_yaml(users_path)


# ============================================================================
# 合成 TBox 工厂
# ============================================================================

@pytest.fixture
def tbox_factory() -> Callable[[str], Any]:
    """返回一个 build(ttl_string) -> TBox 工厂。

    用法：
        def test_xxx(tbox_factory):
            tbox = tbox_factory(":Person a owl:Class . ...")
    """
    def _build(ttl: str):  # type: ignore[no-untyped-def]
        from rdflib import Graph

        from alita_sense.ontology.loader import (
            _extract_classes,
            _extract_data_properties,
            _extract_object_properties,
        )
        from alita_sense.ontology.model import TBox

        g = Graph()
        g.parse(data=INLINE_PREFIXES + textwrap.dedent(ttl), format="turtle")
        return TBox(
            classes=_extract_classes(g),
            object_properties=_extract_object_properties(g),
            data_properties=_extract_data_properties(g),
            namespaces={p: str(u) for p, u in g.namespaces()},
            graph=g,
        )

    return _build


@pytest.fixture
def tbox_minimal(tbox_factory):  # type: ignore[no-untyped-def]
    """最小可用 TBox：1 类 + 1 数据属性。"""
    return tbox_factory("""
        :Enterprise a owl:Class ;
            rdfs:label "企业" .
        :name a owl:DatatypeProperty ;
            rdfs:domain :Enterprise ;
            rdfs:range xsd:string .
    """)


# ============================================================================
# Mock LLMProvider
# ============================================================================

@pytest.fixture
def mock_provider_factory():  # type: ignore[no-untyped-def]
    """返回一个 _MockProvider 类，构造时可指定行为。

    用法：
        def test_xxx(mock_provider_factory):
            provider = mock_provider_factory(sparql_to_return="...")
            provider = mock_provider_factory(raise_exc=LLMResponseError("..."))
    """
    from alita_sense.llm.provider import (
        ClarifyOption,
        Example,
        GenerationResult,
        LLMUsage,
    )

    class _MockProvider:
        name = "mock"
        model = "mock-1"

        def __init__(
            self,
            sparql_to_return: str = "SELECT ?s WHERE { ?s ?p ?o }",
            raise_exc: Exception | None = None,
            prompt_tokens: int = 100,
            completion_tokens: int = 50,
        ):
            self._sparql = sparql_to_return
            self._raise = raise_exc
            self._t_in = prompt_tokens
            self._t_out = completion_tokens
            self.last_call: dict[str, Any] | None = None

        async def generate_sparql(
            self, question: str, schema: str, examples: Sequence[Example]
        ) -> GenerationResult:
            self.last_call = {
                "question": question,
                "schema": schema,
                "examples": list(examples),
            }
            if self._raise:
                raise self._raise
            return GenerationResult(
                text=self._sparql,
                usage=LLMUsage(
                    prompt_tokens=self._t_in,
                    completion_tokens=self._t_out,
                    total_tokens=self._t_in + self._t_out,
                    model="mock-1",
                    elapsed_ms=500,
                ),
            )

        async def generate_clarification(
            self, question: str, ambiguity: str, max_options: int = 3
        ) -> Sequence[ClarifyOption]:
            return []

    return _MockProvider


# ============================================================================
# Mock few-shot library
# ============================================================================

@pytest.fixture
def mock_library():  # type: ignore[no-untyped-def]
    """3 档代表性示例的 small library。"""
    from alita_sense.llm.fewshot import FewShotEntry, FewShotLibrary

    return FewShotLibrary([
        FewShotEntry(
            id="ex_basic", tier="basic", intent="attribute_query",
            tags=["basic-attr"],
            question="蓝象注册资本",
            sparql="PREFIX : <http://x/> SELECT ?cap WHERE { ?e :cap ?cap }",
        ),
        FewShotEntry(
            id="ex_count", tier="intermediate", intent="count_filter",
            tags=["count"],
            question="股东数量",
            sparql="PREFIX : <http://x/> SELECT (COUNT(?s) AS ?n) WHERE { ?e :s ?s }",
        ),
        FewShotEntry(
            id="ex_multi", tier="advanced", intent="multihop",
            tags=["chain"],
            question="二级股东",
            sparql="PREFIX : <http://x/> SELECT ?x WHERE { ?e :p/:p ?x }",
        ),
    ])


# ============================================================================
# Mock OntopClient
# ============================================================================

@pytest.fixture
def mock_ontop_factory():  # type: ignore[no-untyped-def]
    """返回一个工厂：mock_ontop_factory(rows=[...]) -> mocked OntopClient。"""
    from alita_sense.ontop_client.client import Binding, OntopClient, SPARQLResults

    def _make(
        head: tuple[str, ...] = ("s",),
        rows: list[dict[str, dict[str, str]]] | None = None,
        raise_exc: Exception | None = None,
    ):  # type: ignore[no-untyped-def]
        ontop = OntopClient("http://localhost:8080/sparql")
        if raise_exc:
            ontop.query = AsyncMock(side_effect=raise_exc)  # type: ignore[method-assign]
            ontop.ask = AsyncMock(side_effect=raise_exc)  # type: ignore[method-assign]
        else:
            bindings = tuple(
                {var: Binding.from_json(cell) for var, cell in row.items()}
                for row in (rows or [])
            )
            results = SPARQLResults(head=head, bindings=bindings, elapsed_ms=42)
            ontop.query = AsyncMock(return_value=results)  # type: ignore[method-assign]
            ontop.ask = AsyncMock(return_value=True)  # type: ignore[method-assign]
        ontop.close = AsyncMock()  # type: ignore[method-assign]
        return ontop

    return _make


# ============================================================================
# 整线流水线（fully wired with mocks）
# ============================================================================

@pytest.fixture
def pipeline_with_mocks(  # type: ignore[no-untyped-def]
    tbox_minimal,
    mock_library,
    mock_provider_factory,
    mock_ontop_factory,
):
    """返回一个 (provider, ontop, pipeline) 三元组。

    测试中可直接：
        async def test_x(pipeline_with_mocks):
            _, _, pipeline = pipeline_with_mocks
            result = await pipeline.query("...")
    """
    from alita_sense.pipeline.query import QueryPipeline
    from alita_sense.sparql.generator import SPARQLGenerator

    provider = mock_provider_factory()
    ontop = mock_ontop_factory(
        head=("s",),
        rows=[{"s": {"type": "uri", "value": "http://x/E1"}}],
    )
    generator = SPARQLGenerator(
        provider=provider,
        schema_summary="compact-schema",
        library=mock_library,
    )
    pipeline = QueryPipeline(generator=generator, tbox=tbox_minimal, ontop=ontop)
    return provider, ontop, pipeline


# ============================================================================
# FastAPI ASGI 客户端
# ============================================================================

@pytest.fixture
def asgi_client_factory():  # type: ignore[no-untyped-def]
    """返回一个 (app) → httpx.AsyncClient 的工厂。"""
    def _make(app: FastAPI) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        )
    return _make


# ============================================================================
# Integration markers
# ============================================================================

def pytest_collection_modifyitems(  # type: ignore[no-untyped-def]
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    """integration / golden 测试默认跳过，需 env 启用。"""
    run_integration = bool(os.environ.get("RUN_INTEGRATION"))
    run_golden = bool(os.environ.get("RUN_GOLDEN"))

    skip_integration = pytest.mark.skip(reason="integration: set RUN_INTEGRATION=1 to run")
    skip_golden = pytest.mark.skip(reason="golden: set RUN_GOLDEN=1 to run")

    for item in items:
        if "integration" in item.keywords and not run_integration:
            item.add_marker(skip_integration)
        if "golden" in item.keywords and not run_golden:
            item.add_marker(skip_golden)

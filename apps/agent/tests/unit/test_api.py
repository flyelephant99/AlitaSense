"""M1.16 FastAPI /chat /health 测试 (httpx ASGI transport)。

零网络：app 创建后注入 mock pipeline；不跑真 lifespan。
"""

from __future__ import annotations

from typing import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI

from alita_sense.api.main import (
    AppState,
    PipelineNotReadyError,
    create_app,
    get_pipeline,
    get_state,
)
from alita_sense.llm.fewshot import FewShotEntry, FewShotLibrary
from alita_sense.llm.provider import LLMUsage
from alita_sense.ontop_client.client import (
    Binding,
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
)
from alita_sense.sparql.validator import ValidationError, ValidationReport


# ============================================================================
# Helpers
# ============================================================================

def _ok_pipeline_result() -> PipelineResult:
    """构造一个完整的 happy-path 流水线结果。"""
    return PipelineResult(
        question="蓝象的注册资本是多少？",
        sparql="PREFIX : <http://x/> SELECT ?cap WHERE { ?e :cap ?cap }",
        results=SPARQLResults(
            head=("cap",),
            bindings=(
                {"cap": Binding(type="literal", value="5000000.00",
                                datatype="http://www.w3.org/2001/XMLSchema#decimal")},
            ),
            elapsed_ms=412,
        ),
        chain=(
            ChainStep(1, "GENERATE", "SPARQL 生成", "OK", 1234, {"model": "gpt-5.4"}),
            ChainStep(2, "VALIDATE", "校验", "OK", 3, {"ok": True}),
            ChainStep(3, "EXEC",     "Ontop", "1 行", 412, {"row_count": 1}),
            ChainStep(4, "BIND",     "绑定", "OK", 0, {}),
        ),
        llm_usage=LLMUsage(
            prompt_tokens=100, completion_tokens=50, total_tokens=150,
            model="gpt-5.4", elapsed_ms=1234,
        ),
    )


def _make_state(pipeline_result: PipelineResult | Exception | None = None) -> AppState:
    """构造一个完整 AppState；pipeline 行为通过 pipeline_result 控制。"""
    state = AppState()
    state.tbox = MagicMock()
    state.tbox.classes = {f"http://x/C{i}": None for i in range(41)}
    state.schema = "compact"
    state.library = FewShotLibrary([
        FewShotEntry(id="ex_1", tier="basic", intent="x",
                     tags=[], question="q", sparql="s")
    ])
    state.llm_status = "configured"

    state.ontop = MagicMock()
    state.ontop.ask = AsyncMock(return_value=True)
    state.ontop.close = AsyncMock()

    if pipeline_result is None:
        state.pipeline = None
        return state

    state.pipeline = MagicMock()
    if isinstance(pipeline_result, Exception):
        state.pipeline.query = AsyncMock(side_effect=pipeline_result)
    else:
        state.pipeline.query = AsyncMock(return_value=pipeline_result)
    return state


def _make_app(pipeline_result: PipelineResult | Exception | None = None) -> FastAPI:
    """绕 lifespan 创建 app，直接注入 state。"""
    app = create_app()
    state = _make_state(pipeline_result)
    app.state.alita = state
    return app


@pytest.fixture
def asgi_client():  # type: ignore[no-untyped-def]
    """工厂 fixture：返回一个 (app) → AsyncClient 的工厂。"""
    clients: list[httpx.AsyncClient] = []

    def _factory(app: FastAPI) -> httpx.AsyncClient:
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        clients.append(c)
        return c

    yield _factory

    # cleanup 由 GC 处理（每个 client 是 short-lived）


# ============================================================================
# /chat happy path
# ============================================================================

@pytest.mark.asyncio
async def test_chat_happy_path(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(_ok_pipeline_result())
    async with asgi_client(app) as client:
        resp = await client.post("/chat", json={"question": "蓝象的注册资本是多少？"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["question"] == "蓝象的注册资本是多少？"
    assert "SELECT" in data["sparql"]
    assert data["row_count"] == 1
    assert data["columns"] == ["cap"]
    assert data["table"] == [{"cap": "5000000.00"}]
    assert len(data["chain"]) == 4
    assert data["chain"][0]["kind"] == "GENERATE"
    assert data["chain"][2]["kind"] == "EXEC"
    assert data["llm_usage"]["model"] == "gpt-5.4"
    assert data["total_ms"] == 1234 + 3 + 412 + 0


@pytest.mark.asyncio
async def test_chat_passes_intent_hint_and_k(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(_ok_pipeline_result())
    async with asgi_client(app) as client:
        await client.post("/chat", json={
            "question": "Q",
            "intent_hint": "attribute_query",
            "few_shot_k": 5,
        })
    state = app.state.alita
    state.pipeline.query.assert_awaited_once()
    kwargs = state.pipeline.query.await_args.kwargs
    assert kwargs["intent_hint"] == "attribute_query"
    assert kwargs["few_shot_k"] == 5


# ============================================================================
# /chat 错误路径
# ============================================================================

@pytest.mark.asyncio
async def test_chat_empty_question_422(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(_ok_pipeline_result())
    async with asgi_client(app) as client:
        resp = await client.post("/chat", json={"question": ""})
    # pydantic min_length=1 触发 422
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_chat_generation_error_422(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(PipelineGenerationError("LLM hallucinated"))
    async with asgi_client(app) as client:
        resp = await client.post("/chat", json={"question": "test"})
    assert resp.status_code == 422
    body = resp.json()
    assert body["kind"] == "PipelineGenerationError"
    assert "hallucinated" in body["error"]


@pytest.mark.asyncio
async def test_chat_validation_error_422_includes_unknown_iris(asgi_client) -> None:  # type: ignore[no-untyped-def]
    report = ValidationReport(
        ok=False,
        errors=[
            ValidationError(
                kind="unknown_iri",
                message="IRI 不在 TBox",
                iri="http://ontofly.dev/ontology/registered_capital",
            ),
        ],
        iris_unknown=frozenset({"http://ontofly.dev/ontology/registered_capital"}),
    )
    app = _make_app(PipelineValidationError(report))
    async with asgi_client(app) as client:
        resp = await client.post("/chat", json={"question": "test"})
    assert resp.status_code == 422
    body = resp.json()
    assert body["kind"] == "PipelineValidationError"
    assert "iris_unknown" in body["detail"]
    assert any("registered_capital" in i for i in body["detail"]["iris_unknown"])


@pytest.mark.asyncio
async def test_chat_execution_error_502_with_ontop_status(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(PipelineExecutionError("ontop 502 bad gateway", ontop_status=502))
    async with asgi_client(app) as client:
        resp = await client.post("/chat", json={"question": "test"})
    assert resp.status_code == 502
    body = resp.json()
    assert body["kind"] == "PipelineExecutionError"
    assert body["detail"]["ontop_status"] == 502


@pytest.mark.asyncio
async def test_chat_pipeline_not_ready_503(asgi_client) -> None:  # type: ignore[no-untyped-def]
    """pipeline=None（LLM 未配置）应返 503 而非 500。"""
    app = _make_app(pipeline_result=None)  # state.pipeline = None
    async with asgi_client(app) as client:
        resp = await client.post("/chat", json={"question": "test"})
    assert resp.status_code == 503
    assert resp.json()["kind"] == "PipelineNotReadyError"


# ============================================================================
# /health
# ============================================================================

@pytest.mark.asyncio
async def test_health_ok(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(_ok_pipeline_result())
    async with asgi_client(app) as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["ontop"] == "online"
    assert data["llm"] == "configured"
    assert data["tbox"].startswith("loaded:")
    assert data["fewshot_examples"] == 1


@pytest.mark.asyncio
async def test_health_degraded_when_ontop_offline(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(_ok_pipeline_result())
    state = app.state.alita
    state.ontop.ask = AsyncMock(side_effect=OntopNetworkError("connection refused"))
    async with asgi_client(app) as client:
        resp = await client.get("/health")
    data = resp.json()
    assert data["status"] == "degraded"
    assert data["ontop"] == "offline"


@pytest.mark.asyncio
async def test_health_degraded_when_pipeline_not_ready(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(pipeline_result=None)
    state = app.state.alita
    state.llm_status = "unconfigured"
    async with asgi_client(app) as client:
        resp = await client.get("/health")
    data = resp.json()
    assert data["status"] == "degraded"
    assert data["llm"] == "unconfigured"


@pytest.mark.asyncio
async def test_health_includes_version(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(_ok_pipeline_result())
    async with asgi_client(app) as client:
        resp = await client.get("/health")
    assert resp.json()["version"]  # 非空


# ============================================================================
# OpenAPI 文档
# ============================================================================

@pytest.mark.asyncio
async def test_openapi_docs_generated(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(_ok_pipeline_result())
    async with asgi_client(app) as client:
        resp = await client.get("/openapi.json")
    assert resp.status_code == 200
    spec = resp.json()
    assert spec["info"]["title"] == "AlitaSense Agent"
    paths = spec["paths"]
    assert "/chat" in paths
    assert "/health" in paths
    # /chat 应有 422 / 502 / 503 错误响应文档
    chat_responses = paths["/chat"]["post"]["responses"]
    assert "422" in chat_responses
    assert "502" in chat_responses
    assert "503" in chat_responses


@pytest.mark.asyncio
async def test_swagger_ui_served(asgi_client) -> None:  # type: ignore[no-untyped-def]
    app = _make_app(_ok_pipeline_result())
    async with asgi_client(app) as client:
        resp = await client.get("/docs")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]

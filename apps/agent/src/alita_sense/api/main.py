"""FastAPI app · M1.16 · /chat + /health。

启动时 lifespan 装载：
  • TBox (M1.06)
  • Schema summary (M1.11)
  • Few-shot library (M1.12)
  • LLMProvider (M1.10)
  • SPARQLGenerator (M1.13)
  • OntopClient (M1.15)
  • QueryPipeline (M1.15)

关闭时释放 httpx 连接池。

异常映射：PipelineError 子类 .http_status → HTTP 响应码（M1.15 设计）。
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from .. import __version__
from ..llm import LLMNotConfiguredError, make_provider_from_env
from ..llm.fewshot import FewShotLibrary
from ..ontology.loader import load_tbox
from ..ontology.summarizer import summarize_tbox
from ..ontop_client.client import OntopClient, OntopError
from ..pipeline.query import (
    PipelineError,
    PipelineResult,
    QueryPipeline,
)
from ..sparql.generator import SPARQLGenerator
from .schemas import (
    ChainStepDTO,
    ChatRequest,
    ChatResponse,
    ErrorResponse,
    HealthResponse,
    LLMUsageDTO,
)

logger = logging.getLogger(__name__)


# ============================================================================
# 配置
# ============================================================================

# 项目根（容器内 /app；本机 src 跑时回溯到 .../AlitaSense/）
def _project_root() -> Path:
    here = Path(__file__).resolve()
    # apps/agent/src/alita_sense/api/main.py → 4 层上是 apps/agent/，再往上是 AlitaSense/
    for parent in here.parents:
        if (parent / "tests").exists() and (parent / "ontology").exists():
            return parent
    return Path("/app")  # docker 容器默认


TBOX_PATH_ENV = os.environ.get("TBOX_PATH")
EXAMPLES_DIR_ENV = os.environ.get("FEWSHOT_DIR")
ONTOP_URL_ENV = os.environ.get("ONTOP_URL", "http://localhost:8080/sparql")


def _default_tbox_path() -> Path:
    if TBOX_PATH_ENV:
        return Path(TBOX_PATH_ENV)
    return _project_root() / "tests" / "蓝象工商数据0503.ttl"


def _default_examples_dir() -> Path:
    if EXAMPLES_DIR_ENV:
        return Path(EXAMPLES_DIR_ENV)
    return _project_root() / "ontology" / "examples" / "business"


# ============================================================================
# Lifespan
# ============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """启动时构造各模块；关闭时释放连接池。"""
    state = AppState()

    try:
        tbox_path = _default_tbox_path()
        if not tbox_path.exists():
            raise RuntimeError(f"TBox not found: {tbox_path} (set TBOX_PATH env)")
        logger.info("loading TBox: %s", tbox_path)
        state.tbox = load_tbox(tbox_path)
        state.schema = summarize_tbox(state.tbox)

        fewshot_dir = _default_examples_dir()
        logger.info("loading few-shot from: %s", fewshot_dir)
        state.library = FewShotLibrary.from_dir(fewshot_dir)

        try:
            state.provider = make_provider_from_env()
            state.llm_status = "configured"
        except LLMNotConfiguredError as e:
            logger.warning("LLM not configured at boot: %s", e)
            state.llm_status = "unconfigured"
            state.provider = None

        if state.provider is not None:
            state.generator = SPARQLGenerator(
                provider=state.provider,
                schema_summary=state.schema,
                library=state.library,
            )

        state.ontop = OntopClient(ONTOP_URL_ENV)

        if state.generator is not None:
            state.pipeline = QueryPipeline(
                generator=state.generator,
                tbox=state.tbox,
                ontop=state.ontop,
            )

        app.state.alita = state
        logger.info(
            "boot complete: %dC / %d examples / llm=%s",
            len(state.tbox.classes),
            len(state.library),
            state.llm_status,
        )
        yield
    finally:
        if state.ontop is not None:
            await state.ontop.close()
        logger.info("shutdown complete")


class AppState:
    """启动时构造的全局状态容器（per-app singleton）。"""

    tbox: Any = None
    schema: str = ""
    library: FewShotLibrary | None = None
    provider: Any = None
    generator: SPARQLGenerator | None = None
    ontop: OntopClient | None = None
    pipeline: QueryPipeline | None = None
    llm_status: str = "unconfigured"


# ============================================================================
# Dependency injection
# ============================================================================

def get_state(request: Request) -> AppState:
    state = getattr(request.app.state, "alita", None)
    if state is None:
        raise RuntimeError("app not booted (lifespan未跑？)")
    return state


def get_pipeline(state: AppState = Depends(get_state)) -> QueryPipeline:
    if state.pipeline is None:
        raise PipelineNotReadyError(
            "pipeline 未就绪：LLM 未配置（检查 OPENAI_API_KEY / LLM_PROVIDER 等环境变量）"
        )
    return state.pipeline


class PipelineNotReadyError(RuntimeError):
    """pipeline 未就绪（如 LLM 未配置）— 映射到 503 Service Unavailable。"""


# ============================================================================
# App
# ============================================================================

def create_app() -> FastAPI:
    app = FastAPI(
        title="AlitaSense Agent",
        description="基于 OWL 2 QL 本体的智能问数 Agent · 蓝象工商数据",
        version=__version__,
        lifespan=lifespan,
    )

    # ---- /chat ----
    @app.post(
        "/chat",
        response_model=ChatResponse,
        responses={
            422: {"model": ErrorResponse, "description": "SPARQL 生成或校验失败"},
            502: {"model": ErrorResponse, "description": "Ontop / DB 执行失败"},
            503: {"model": ErrorResponse, "description": "Pipeline 未就绪"},
        },
    )
    async def chat(
        req: ChatRequest,
        pipeline: QueryPipeline = Depends(get_pipeline),
    ) -> ChatResponse:
        result: PipelineResult = await pipeline.query(
            req.question,
            intent_hint=req.intent_hint,
            few_shot_k=req.few_shot_k,
        )
        return ChatResponse(
            question=result.question,
            sparql=result.sparql,
            table=result.results.to_table(),
            columns=list(result.results.head),
            row_count=result.results.row_count,
            chain=[
                ChainStepDTO(
                    step_no=s.step_no,
                    kind=s.kind,
                    title=s.title,
                    summary=s.summary,
                    elapsed_ms=s.elapsed_ms,
                    detail=s.detail,
                )
                for s in result.chain
            ],
            total_ms=result.total_ms,
            llm_usage=LLMUsageDTO(
                prompt_tokens=result.llm_usage.prompt_tokens,
                completion_tokens=result.llm_usage.completion_tokens,
                total_tokens=result.llm_usage.total_tokens,
                model=result.llm_usage.model,
                elapsed_ms=result.llm_usage.elapsed_ms,
            ),
        )

    # ---- /health ----
    @app.get("/health", response_model=HealthResponse)
    async def health(state: AppState = Depends(get_state)) -> HealthResponse:
        # Ontop 探活（ASK { } 是空查询，最轻）
        ontop_status = "unknown"
        if state.ontop is not None:
            try:
                await state.ontop.ask("ASK { }")
                ontop_status = "online"
            except OntopError:
                ontop_status = "offline"

        tbox_str = (
            f"loaded:{len(state.tbox.classes)}C"
            if state.tbox is not None else "not_loaded"
        )

        ok = (
            state.pipeline is not None
            and ontop_status == "online"
        )

        return HealthResponse(
            status="ok" if ok else "degraded",
            version=__version__,
            ontop=ontop_status,
            llm=state.llm_status,
            tbox=tbox_str,
            fewshot_examples=len(state.library) if state.library else 0,
        )

    # ---- Exception handlers ----
    @app.exception_handler(PipelineError)
    async def _pipeline_error_handler(_req: Request, exc: PipelineError) -> JSONResponse:
        detail: dict[str, Any] = {}
        # PipelineValidationError 带 report；PipelineExecutionError 带 ontop_status
        if hasattr(exc, "report"):
            detail["validation_errors"] = [str(e) for e in exc.report.errors]  # type: ignore[attr-defined]
            detail["iris_unknown"] = sorted(exc.report.iris_unknown)  # type: ignore[attr-defined]
        if hasattr(exc, "ontop_status") and exc.ontop_status is not None:  # type: ignore[attr-defined]
            detail["ontop_status"] = exc.ontop_status  # type: ignore[attr-defined]

        return JSONResponse(
            status_code=exc.http_status,
            content=ErrorResponse(
                error=str(exc),
                kind=type(exc).__name__,
                detail=detail or None,
            ).model_dump(),
        )

    @app.exception_handler(PipelineNotReadyError)
    async def _not_ready_handler(_req: Request, exc: PipelineNotReadyError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content=ErrorResponse(
                error=str(exc),
                kind="PipelineNotReadyError",
            ).model_dump(),
        )

    return app


# 默认实例（uvicorn alita_sense.api.main:app 启动）
app = create_app()


__all__ = [
    "app",
    "create_app",
    "AppState",
    "PipelineNotReadyError",
    "get_pipeline",
    "get_state",
]

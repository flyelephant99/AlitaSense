"""FastAPI app · M1.16 + M2.12 · /chat /health /users。

启动时 lifespan 装载：
  • TBox (M1.06) + Schema summary (M1.11) + Few-shot library (M1.12)
  • LLMProvider (M1.10) + SPARQLGenerator (M1.13)
  • OntopClient (M1.15) + QueryPipeline (M1.15)
  • OBAC 启用：UserStore (M2.10) + OBACLibrary (M2.06) — 找得到则装载

关闭时释放 httpx 连接池。

异常映射：PipelineError 子类 .http_status → HTTP 响应码（M1.15 设计）。
HTTP 头：X-AlitaSense-User（M2.12）→ pipeline.query(username=...)。
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse

from .. import __version__
from ..db import close_pool, init_pool
from ..db.user_loader import load_user_store_from_db
from ..llm import LLMNotConfiguredError, make_provider_from_env
from ..llm.fewshot import FewShotLibrary
from ..obac.swrl_compiler import load_closure_json, load_fingerprint
from ..obac.yaml_loader import load_obac_library
from ..ontology.loader import load_tbox
from ..ontology.summarizer import summarize_tbox
from ..ontop_client.client import OntopClient, OntopError
from ..pipeline.query import (
    PipelineError,
    PipelineResult,
    QueryPipeline,
)
from ..sparql.generator import SPARQLGenerator
from ..users.store import UserStore
from .admin import router as admin_router
from .mcp import router as mcp_router
from .ontology import router as ontology_router
from .pipeline import router as pipeline_router
from .projects import router as projects_router
from .sources import router as sources_router
from .auth import HEADER_NAME, AuthError
from .schemas import (
    ChainStepDTO,
    ChatRequest,
    ChatResponse,
    ErrorResponse,
    HealthResponse,
    LLMUsageDTO,
    UserDTO,
    UsersResponse,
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
OBAC_YAML_ENV = os.environ.get("OBAC_YAML")
USERS_YAML_ENV = os.environ.get("USERS_YAML")


def _default_tbox_path() -> Path:
    if TBOX_PATH_ENV:
        return Path(TBOX_PATH_ENV)
    # 优先 ProjectRegistry 默认项目；回退到旧路径（向后兼容）
    from ..projects import get_registry
    p = get_registry().default()
    if p is not None:
        return p.tbox_path
    return _project_root() / "tests" / "蓝象工商数据0503.ttl"


def _default_examples_dir() -> Path:
    if EXAMPLES_DIR_ENV:
        return Path(EXAMPLES_DIR_ENV)
    from ..projects import get_registry
    p = get_registry().default()
    if p is not None and p.fewshot_dir is not None:
        return p.fewshot_dir
    return _project_root() / "ontology" / "examples" / "business"


def _default_obac_yaml_path() -> Path:
    if OBAC_YAML_ENV:
        return Path(OBAC_YAML_ENV)
    from ..projects import get_registry
    p = get_registry().default()
    if p is not None and p.obac_path is not None:
        return p.obac_path
    return _project_root() / "tests" / "obac_predicate_functions_builtin_v3.yaml"


def _default_derived_dir() -> Path:
    """OBAC v2 lint 产物目录（M-OBAC2.1 produces, M-OBAC2.5 consumes）。"""
    return _project_root() / "ontology" / "derived"


def _load_obac_v2_artifacts(yaml_path: Path) -> tuple[
    dict[str, list[str]] | None,
    list[dict] | None,  # type: ignore[type-arg]
    str | None,
]:
    """读 lint 产出的 closure / deny_rules / fingerprint。
    任何文件缺失只 warn，不阻塞启动（agent 仍能启起来，但 patcher 退化为 v1 行为）。
    """
    derived = _default_derived_dir()
    closure_path = derived / "l4_subprop_closure.json"
    fp_path = derived / "policy_fingerprint.txt"

    closure: dict[str, list[str]] | None = None
    fingerprint: str | None = None
    deny_rules: list[dict] | None = None  # type: ignore[type-arg]

    if closure_path.exists():
        try:
            closure = load_closure_json(closure_path)
        except Exception as e:  # noqa: BLE001
            logger.warning("failed to load closure %s: %s", closure_path, e)
    else:
        logger.warning(
            "closure not found at %s — run `make lint-obac` to enable v2 子属性 UNION",
            closure_path,
        )

    if fp_path.exists():
        try:
            fingerprint = load_fingerprint(fp_path)
        except Exception as e:  # noqa: BLE001
            logger.warning("failed to load fingerprint %s: %s", fp_path, e)

    if yaml_path.exists():
        try:
            import yaml as _yaml  # 局部 import，避免影响其它路径
            raw = _yaml.safe_load(yaml_path.read_text("utf-8")) or {}
            deny_rules = raw.get("deny_rules") or None
        except Exception as e:  # noqa: BLE001
            logger.warning("failed to extract deny_rules from %s: %s", yaml_path, e)

    return closure, deny_rules, fingerprint


def _default_users_yaml_path() -> Path:
    if USERS_YAML_ENV:
        return Path(USERS_YAML_ENV)
    # 容器内：/app/users.yaml；本机：apps/agent/users.yaml
    here_users = Path(__file__).resolve().parents[3] / "users.yaml"
    if here_users.exists():
        return here_users
    return Path("/app/users.yaml")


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

        # MySQL 连接池（M3.04）
        try:
            state.db_pool = await init_pool()
            logger.info("MySQL pool initialised")
        except Exception as e:  # noqa: BLE001
            logger.warning("MySQL pool init failed (skipping): %s", e)
            state.db_pool = None

        # OBAC + UserStore — 优先从 DB 加载，DB 不可用时回退 YAML
        obac_path = _default_obac_yaml_path()
        users_path = _default_users_yaml_path()
        try:
            if obac_path.exists():
                logger.info("loading OBAC library: %s", obac_path)
                state.obac_library = load_obac_library(obac_path)
            if state.db_pool is not None:
                logger.info("loading user store from MySQL")
                state.user_store = await load_user_store_from_db(
                    state.db_pool, users_yaml_path=users_path
                )
            elif users_path.exists():
                logger.info("MySQL unavailable — loading user store from YAML: %s", users_path)
                state.user_store = UserStore.from_yaml(users_path)
        except Exception as e:  # noqa: BLE001
            logger.warning("OBAC/users load failed (skipping): %s", e)

        obac_on = state.obac_library is not None and state.user_store is not None

        # v2 (M-OBAC2.5)：加载 lint 产出物，让 patcher 启用子属性 UNION + deny FILTER + fingerprint
        obac_closure: dict[str, list[str]] | None = None
        obac_deny_rules: list[dict] | None = None  # type: ignore[type-arg]
        obac_fingerprint: str | None = None
        if obac_on:
            obac_closure, obac_deny_rules, obac_fingerprint = _load_obac_v2_artifacts(obac_path)

        if state.generator is not None:
            state.pipeline = QueryPipeline(
                generator=state.generator,
                tbox=state.tbox,
                ontop=state.ontop,
                user_store=state.user_store if obac_on else None,
                obac_library=state.obac_library if obac_on else None,
                llm_provider=state.provider,
                obac_closure=obac_closure,
                obac_deny_rules=obac_deny_rules,
                obac_policy_fingerprint=obac_fingerprint,
            )

        app.state.alita = state
        logger.info(
            "boot complete: %dC / %d examples / llm=%s / obac=%s "
            "(closure=%s deny=%d fp=%s) / users=%d",
            len(state.tbox.classes),
            len(state.library),
            state.llm_status,
            "on" if obac_on else "off",
            "on" if obac_closure else "off",
            len(obac_deny_rules or []),
            (obac_fingerprint[:18] + "…") if obac_fingerprint else "off",
            len(state.user_store) if state.user_store else 0,
        )
        yield
    finally:
        if state.ontop is not None:
            await state.ontop.close()
        await close_pool()
        logger.info("shutdown complete")


class AppState:
    """启动时构造的全局状态容器（per-app singleton）。"""

    tbox: Any = None
    schema: str = ""
    library: FewShotLibrary | None = None
    provider: Any = None
    obac_library: Any = None
    user_store: UserStore | None = None
    generator: SPARQLGenerator | None = None
    ontop: OntopClient | None = None
    pipeline: QueryPipeline | None = None
    llm_status: str = "unconfigured"
    db_pool: Any = None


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

    app.include_router(admin_router)
    app.include_router(mcp_router)
    app.include_router(ontology_router)
    app.include_router(pipeline_router)
    app.include_router(projects_router)
    app.include_router(sources_router)

    # ---- /chat ----
    @app.post(
        "/chat",
        response_model=ChatResponse,
        responses={
            401: {"model": ErrorResponse, "description": "X-AlitaSense-User 未知"},
            422: {"model": ErrorResponse, "description": "SPARQL 生成或校验失败"},
            502: {"model": ErrorResponse, "description": "Ontop / DB 执行失败"},
            503: {"model": ErrorResponse, "description": "Pipeline 未就绪"},
        },
    )
    async def chat(
        req: ChatRequest,
        pipeline: QueryPipeline = Depends(get_pipeline),
        x_alitasense_user: str | None = Header(None, alias=HEADER_NAME),
        state: AppState = Depends(get_state),
    ) -> ChatResponse:
        # 提前校验 username（OBAC 启用且传了 header 时）— 给 401 而非 422
        if x_alitasense_user and state.user_store is not None:
            if x_alitasense_user not in state.user_store:
                raise AuthError(f"unknown user: {x_alitasense_user!r}")

        result: PipelineResult = await pipeline.query(
            req.question,
            intent_hint=req.intent_hint,
            few_shot_k=req.few_shot_k,
            username=x_alitasense_user,
        )
        return ChatResponse(
            question=result.question,
            sparql=result.sparql,
            answer=result.answer,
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

    # ---- /users (M2.12) ----
    @app.get(
        "/users",
        response_model=UsersResponse,
        responses={
            503: {"model": ErrorResponse, "description": "User store 未配置"},
        },
    )
    async def list_users(
        state: AppState = Depends(get_state),
        x_alitasense_user: str | None = Header(None, alias=HEADER_NAME),
    ) -> UsersResponse:
        if state.user_store is None:
            raise PipelineNotReadyError("user_store 未配置")

        store = state.user_store
        # 解析当前用户（缺 header 用 default）
        current = store.default_username
        if x_alitasense_user:
            if x_alitasense_user not in store:
                raise AuthError(f"unknown user: {x_alitasense_user!r}")
            current = x_alitasense_user

        return UsersResponse(
            users=[
                UserDTO(
                    username=u.username,
                    display_name=u.display_name,
                    initial=u.initial,
                    description=u.description,
                    role=u.role,
                    is_default=(u.username == store.default_username),
                )
                for u in store
            ],
            default_username=store.default_username,
            current_user=current,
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

    # AuthError 是 HTTPException 子类；FastAPI 默认会处理，这里显式给统一格式
    @app.exception_handler(AuthError)
    async def _auth_error_handler(_req: Request, exc: AuthError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error=str(exc.detail),
                kind="AuthError",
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

"""M2.12 /users endpoint + X-AlitaSense-User header 测试。

acceptance:
  • GET /users 返回 3 用户
  • POST /chat 带 X-AlitaSense-User header → 用对应 user
  • POST /chat 不带 header → default user
  • POST /chat 含未知 user → 401
  • GET /users 时 user_store 未配置 → 503
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import FastAPI

from alita_sense.api.auth import HEADER_NAME
from alita_sense.api.main import AppState, create_app
from alita_sense.llm.fewshot import FewShotEntry, FewShotLibrary
from alita_sense.llm.provider import LLMUsage
from alita_sense.ontop_client.client import Binding, SPARQLResults
from alita_sense.pipeline.query import (
    ChainStep,
    PipelineResult,
    PipelineUserError,
)
from alita_sense.users.store import User, UserStore


# ============================================================================
# Helpers
# ============================================================================

def _users() -> list[User]:
    return [
        User(
            username="admin", display_name="管理员", initial="管",
            description="完整访问", role="SystemAdmin",
            role_iri="http://x/role/Admin",
            agent_iri="http://x/agent/admin",
            scope_mode="all_predicates",
        ),
        User(
            username="finance", display_name="财务查看", initial="财",
            description="财务脱敏", role="FinanceViewer",
            role_iri="http://x/role/Finance",
            agent_iri="http://x/agent/finance",
            scope_mode="deny_list",
            denied_predicates=frozenset({"http://x/cap"}),
        ),
        User(
            username="legal", display_name="法务审计", initial="法",
            description="法务", role="LegalAuditor",
            role_iri="http://x/role/Legal",
            agent_iri="http://x/agent/legal",
            scope_mode="deny_list",
        ),
    ]


def _ok_pipeline_result(user: User | None = None) -> PipelineResult:
    return PipelineResult(
        question="test",
        sparql="SELECT ?e WHERE { ?e a :E }",
        results=SPARQLResults(
            head=("e",),
            bindings=({"e": Binding(type="uri", value="http://x/E1")},),
            elapsed_ms=42,
        ),
        chain=(
            ChainStep(1, "GENERATE", "g", "ok", 100),
            ChainStep(2, "VALIDATE", "v", "ok", 5),
            ChainStep(3, "OBAC", "o", "ok", 20, {"user": user.username if user else None}),
            ChainStep(4, "EXEC", "e", "ok", 412),
            ChainStep(5, "BIND", "b", "ok", 1),
        ),
        llm_usage=LLMUsage(prompt_tokens=100, completion_tokens=50, model="mock-1"),
        user=user,
    )


def _make_state(*, with_user_store: bool = True) -> AppState:
    state = AppState()
    state.tbox = MagicMock()
    state.tbox.classes = {"http://x/E": None}
    state.library = FewShotLibrary([
        FewShotEntry(id="ex_1", tier="basic", intent="x", tags=[],
                     question="q", sparql="s"),
    ])
    state.llm_status = "configured"

    state.ontop = MagicMock()
    state.ontop.ask = AsyncMock(return_value=True)
    state.ontop.close = AsyncMock()

    if with_user_store:
        state.user_store = UserStore(_users(), default_username="admin")

    state.pipeline = MagicMock()
    return state


def _attach_pipeline_query(state: AppState, on_query):  # type: ignore[no-untyped-def]
    """让 pipeline.query 调用 on_query(question, **kwargs) 决定行为。"""
    async def _q(question, **kwargs):  # type: ignore[no-untyped-def]
        return on_query(question, **kwargs)
    state.pipeline.query = _q


def _make_app(state: AppState) -> FastAPI:
    app = create_app()
    app.state.alita = state
    return app


@pytest.fixture
def asgi_client_factory():  # type: ignore[no-untyped-def]
    def _make(app: FastAPI) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return _make


# ============================================================================
# GET /users
# ============================================================================

class TestListUsers:
    @pytest.mark.asyncio
    async def test_returns_three_users(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/users")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["users"]) == 3
        usernames = [u["username"] for u in data["users"]]
        assert usernames == ["admin", "finance", "legal"]

    @pytest.mark.asyncio
    async def test_user_dto_fields(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/users")
        admin = resp.json()["users"][0]
        assert admin["username"] == "admin"
        assert admin["display_name"] == "管理员"
        assert admin["initial"] == "管"
        assert admin["role"] == "SystemAdmin"
        assert admin["is_default"] is True
        # scope 配置不应暴露
        assert "scope_mode" not in admin
        assert "denied_predicates" not in admin

    @pytest.mark.asyncio
    async def test_default_username(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/users")
        assert resp.json()["default_username"] == "admin"

    @pytest.mark.asyncio
    async def test_current_user_with_header(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/users", headers={HEADER_NAME: "finance"})
        assert resp.json()["current_user"] == "finance"

    @pytest.mark.asyncio
    async def test_current_user_without_header_falls_back(  # type: ignore[no-untyped-def]
        self, asgi_client_factory,
    ) -> None:
        state = _make_state()
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/users")
        assert resp.json()["current_user"] == "admin"  # default

    @pytest.mark.asyncio
    async def test_unknown_user_in_header_401(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/users", headers={HEADER_NAME: "ghost"})
        assert resp.status_code == 401
        assert resp.json()["kind"] == "AuthError"
        assert "ghost" in resp.json()["error"]

    @pytest.mark.asyncio
    async def test_503_when_user_store_not_configured(  # type: ignore[no-untyped-def]
        self, asgi_client_factory,
    ) -> None:
        state = _make_state(with_user_store=False)
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/users")
        assert resp.status_code == 503
        assert "user_store" in resp.json()["error"]


# ============================================================================
# POST /chat 带 X-AlitaSense-User header
# ============================================================================

class TestChatWithHeader:
    @pytest.mark.asyncio
    async def test_chat_uses_default_when_no_header(  # type: ignore[no-untyped-def]
        self, asgi_client_factory,
    ) -> None:
        """无 header → pipeline.query 收到 username=None。"""
        state = _make_state()
        seen_kwargs: dict = {}

        def _on_query(question, **kwargs):  # type: ignore[no-untyped-def]
            seen_kwargs.update(kwargs)
            return _ok_pipeline_result(state.user_store.default)
        _attach_pipeline_query(state, _on_query)

        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.post("/chat", json={"question": "test"})
        assert resp.status_code == 200
        # 无 header → username 应为 None（pipeline 自己 fallback default）
        assert seen_kwargs.get("username") is None

    @pytest.mark.asyncio
    async def test_chat_passes_header_username(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        seen_kwargs: dict = {}

        def _on_query(question, **kwargs):  # type: ignore[no-untyped-def]
            seen_kwargs.update(kwargs)
            return _ok_pipeline_result(state.user_store.get("finance"))
        _attach_pipeline_query(state, _on_query)

        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.post(
                "/chat",
                json={"question": "test"},
                headers={HEADER_NAME: "finance"},
            )
        assert resp.status_code == 200
        assert seen_kwargs.get("username") == "finance"

    @pytest.mark.asyncio
    async def test_chat_unknown_user_401(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        # pipeline.query 不应被调用（前置校验拦截）
        called = MagicMock()
        async def _q(question, **kwargs):  # type: ignore[no-untyped-def]
            called()
            return _ok_pipeline_result()
        state.pipeline.query = _q

        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.post(
                "/chat",
                json={"question": "test"},
                headers={HEADER_NAME: "ghost"},
            )
        assert resp.status_code == 401
        assert resp.json()["kind"] == "AuthError"
        assert "ghost" in resp.json()["error"]
        # pipeline 不应被调（401 在 endpoint 入口直接挡）
        called.assert_not_called()

    @pytest.mark.asyncio
    async def test_chat_pipeline_user_error_also_401(  # type: ignore[no-untyped-def]
        self, asgi_client_factory,
    ) -> None:
        """pipeline 内部抛 PipelineUserError 也应映射 401（异常处理一致性）。

        正常路径上 endpoint 入口已挡；本测试 mock 让 pipeline 抛 UserError
        模拟极端场景（user_store 在请求中途变化）。
        """
        state = _make_state()
        async def _q(question, **kwargs):  # type: ignore[no-untyped-def]
            raise PipelineUserError("user vanished")
        state.pipeline.query = _q

        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.post("/chat", json={"question": "test"})
        assert resp.status_code == 401
        assert resp.json()["kind"] == "PipelineUserError"

    @pytest.mark.asyncio
    async def test_chat_no_user_store_passes_through(  # type: ignore[no-untyped-def]
        self, asgi_client_factory,
    ) -> None:
        """user_store 未配置（OBAC 禁用）→ header 被忽略，照常走 pipeline。"""
        state = _make_state(with_user_store=False)

        seen_kwargs: dict = {}
        def _on_query(question, **kwargs):  # type: ignore[no-untyped-def]
            seen_kwargs.update(kwargs)
            return _ok_pipeline_result()
        _attach_pipeline_query(state, _on_query)

        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            # 即使带未知 user，user_store=None 时也不强制校验
            resp = await c.post(
                "/chat",
                json={"question": "test"},
                headers={HEADER_NAME: "ghost"},
            )
        # 不被 401，进入 pipeline (username 透传)
        assert resp.status_code == 200
        assert seen_kwargs.get("username") == "ghost"


# ============================================================================
# OpenAPI doc 含 /users 与 X-AlitaSense-User
# ============================================================================

class TestOpenAPIDocs:
    @pytest.mark.asyncio
    async def test_openapi_includes_users(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/openapi.json")
        spec = resp.json()
        assert "/users" in spec["paths"]
        # /chat 应当含 401 响应
        chat_responses = spec["paths"]["/chat"]["post"]["responses"]
        assert "401" in chat_responses

    @pytest.mark.asyncio
    async def test_openapi_documents_header_param(self, asgi_client_factory) -> None:  # type: ignore[no-untyped-def]
        state = _make_state()
        app = _make_app(state)
        async with asgi_client_factory(app) as c:
            resp = await c.get("/openapi.json")
        spec = resp.json()
        chat_post = spec["paths"]["/chat"]["post"]
        # 参数清单含 X-AlitaSense-User
        params = chat_post.get("parameters", [])
        names = {p.get("name", "").lower() for p in params}
        assert "x-alitasense-user" in names

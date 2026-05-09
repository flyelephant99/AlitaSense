"""AlitaSense SDK 客户端 · 同步 + 异步两套。

底层走 /mcp/call，向 /mcp/tools 看齐的契约。未来 v2 可一键切换到真正的
MCP SDK 客户端（spec §15）。
"""

from __future__ import annotations

from typing import Any

import httpx

from .types import (
    AskResult,
    PermissionResult,
    Project,
    ProjectDetail,
    SparqlResult,
)


class _BaseMixin:
    """共享的 URL 构建 + 错误处理。"""

    base_url: str
    api_key: str | None
    timeout: float

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    @staticmethod
    def _unwrap(resp_json: dict[str, Any]) -> Any:
        """从 ToolCallResponse {ok, result, error} 取 result，或抛错。"""
        if not resp_json.get("ok"):
            raise AlitaSenseError(resp_json.get("error") or "tool call failed")
        return resp_json.get("result")


class AlitaSenseError(RuntimeError):
    """SDK 调用错误（来自 server 的 error 字段或 HTTP 异常）。"""


class Client(_BaseMixin):
    """同步客户端 · 适合脚本 / 测试 / 简单 Agent。"""

    def __init__(
        self,
        base_url: str = "http://localhost:8800",
        api_key: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout, headers=self._headers())

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    # ───── tools ─────

    def list_projects(self) -> list[Project]:
        r = self._client.post("/mcp/call", json={"name": "list_projects", "arguments": {}})
        r.raise_for_status()
        return [Project(**p) for p in self._unwrap(r.json())]

    def describe_project(self, project_id: str) -> ProjectDetail:
        r = self._client.post(
            "/mcp/call",
            json={"name": "describe_project", "arguments": {"project_id": project_id}},
        )
        r.raise_for_status()
        return ProjectDetail(**self._unwrap(r.json()))

    def ask(
        self,
        project_id: str,
        question: str,
        as_user: str = "user_admin",
    ) -> AskResult:
        r = self._client.post(
            "/mcp/call",
            json={
                "name": "ask",
                "arguments": {"project_id": project_id, "question": question, "as_user": as_user},
            },
        )
        r.raise_for_status()
        result = self._unwrap(r.json())
        if not result.get("ok"):
            return AskResult(ok=False, error=result.get("error"))
        return AskResult(**result)

    def query_sparql(
        self,
        project_id: str,
        sparql: str,
        as_user: str = "user_admin",
    ) -> SparqlResult:
        r = self._client.post(
            "/mcp/call",
            json={
                "name": "query_sparql",
                "arguments": {"project_id": project_id, "sparql": sparql, "as_user": as_user},
            },
        )
        r.raise_for_status()
        result = self._unwrap(r.json())
        if not result.get("ok"):
            return SparqlResult(ok=False, error=result.get("error"))
        return SparqlResult(**result)

    def check_permission(
        self,
        project_id: str,
        user: str,
        resource: str,
        action: str = "view",
    ) -> PermissionResult:
        r = self._client.post(
            "/mcp/call",
            json={
                "name": "check_permission",
                "arguments": {
                    "project_id": project_id,
                    "user": user,
                    "resource": resource,
                    "action": action,
                },
            },
        )
        r.raise_for_status()
        return PermissionResult(**self._unwrap(r.json()))

    # ───── meta ─────

    def server_info(self) -> dict[str, Any]:
        r = self._client.get("/mcp/info")
        r.raise_for_status()
        return r.json()


class AsyncClient(_BaseMixin):
    """异步客户端 · 适合 LangGraph / FastAPI 等异步运行时。"""

    def __init__(
        self,
        base_url: str = "http://localhost:8800",
        api_key: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._client = httpx.AsyncClient(
            base_url=self.base_url, timeout=timeout, headers=self._headers()
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "AsyncClient":
        return self

    async def __aexit__(self, *_args: Any) -> None:
        await self.close()

    async def list_projects(self) -> list[Project]:
        r = await self._client.post("/mcp/call", json={"name": "list_projects", "arguments": {}})
        r.raise_for_status()
        return [Project(**p) for p in self._unwrap(r.json())]

    async def describe_project(self, project_id: str) -> ProjectDetail:
        r = await self._client.post(
            "/mcp/call",
            json={"name": "describe_project", "arguments": {"project_id": project_id}},
        )
        r.raise_for_status()
        return ProjectDetail(**self._unwrap(r.json()))

    async def ask(
        self, project_id: str, question: str, as_user: str = "user_admin",
    ) -> AskResult:
        r = await self._client.post(
            "/mcp/call",
            json={
                "name": "ask",
                "arguments": {"project_id": project_id, "question": question, "as_user": as_user},
            },
        )
        r.raise_for_status()
        result = self._unwrap(r.json())
        if not result.get("ok"):
            return AskResult(ok=False, error=result.get("error"))
        return AskResult(**result)

    async def query_sparql(
        self, project_id: str, sparql: str, as_user: str = "user_admin",
    ) -> SparqlResult:
        r = await self._client.post(
            "/mcp/call",
            json={
                "name": "query_sparql",
                "arguments": {"project_id": project_id, "sparql": sparql, "as_user": as_user},
            },
        )
        r.raise_for_status()
        result = self._unwrap(r.json())
        if not result.get("ok"):
            return SparqlResult(ok=False, error=result.get("error"))
        return SparqlResult(**result)

    async def check_permission(
        self, project_id: str, user: str, resource: str, action: str = "view",
    ) -> PermissionResult:
        r = await self._client.post(
            "/mcp/call",
            json={
                "name": "check_permission",
                "arguments": {
                    "project_id": project_id,
                    "user": user,
                    "resource": resource,
                    "action": action,
                },
            },
        )
        r.raise_for_status()
        return PermissionResult(**self._unwrap(r.json()))

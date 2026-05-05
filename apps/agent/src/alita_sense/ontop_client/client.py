"""Ontop SPARQL endpoint HTTP 客户端 · M1.15。

Ontop 5.1.3 暴露标准 SPARQL 1.1 Protocol：
  POST /sparql
    Content-Type: application/x-www-form-urlencoded
    Accept: application/sparql-results+json
    body: query=<urlencoded SPARQL>

  → response: { "head": {"vars": [...]}, "results": {"bindings": [...]} }

我们走 POST 表单（兼容长查询），用 httpx + trust_env=False 与
HttpxProvider 一致避免代理污染。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx


# ============================================================================
# 数据模型
# ============================================================================

@dataclass(frozen=True)
class Binding:
    """SPARQL 单元格 binding：含 type (uri/literal/bnode/typed-literal) 与 value。"""

    type: str
    value: str
    datatype: str | None = None
    lang: str | None = None

    @classmethod
    def from_json(cls, obj: dict[str, Any]) -> Binding:
        return cls(
            type=obj.get("type", ""),
            value=obj.get("value", ""),
            datatype=obj.get("datatype"),
            lang=obj.get("xml:lang"),
        )


@dataclass(frozen=True)
class SPARQLResults:
    """SPARQL JSON 结果包装。"""

    head: tuple[str, ...]                       # 列名顺序，如 ("?cap", "?ccy")
    bindings: tuple[dict[str, Binding], ...]    # 每行 var → Binding
    elapsed_ms: int = 0
    raw: dict[str, Any] | None = None           # 原始 JSON（debug）

    @property
    def row_count(self) -> int:
        return len(self.bindings)

    def to_table(self) -> list[dict[str, str | None]]:
        """扁平化成普通 list[dict[str, str]]，便于前端 / 日志展示。"""
        return [
            {col: (row[col].value if col in row else None) for col in self.head}
            for row in self.bindings
        ]


# ============================================================================
# 异常
# ============================================================================

class OntopError(Exception):
    """Ontop 调用根异常。"""


class OntopHTTPError(OntopError):
    """Ontop 返回非 2xx (含 4xx 语法/mapping 错误 + 5xx)。"""

    def __init__(self, status_code: int, body: str) -> None:
        self.status_code = status_code
        self.body = body
        super().__init__(f"HTTP {status_code}: {body[:200]}")


class OntopNetworkError(OntopError):
    """连接失败 / 超时。"""


class OntopResponseError(OntopError):
    """响应不是合法 SPARQL JSON 结果。"""


# ============================================================================
# Client
# ============================================================================

class OntopClient:
    """Ontop SPARQL endpoint 客户端。"""

    def __init__(
        self,
        base_url: str = "http://localhost:8080/sparql",
        *,
        timeout: float = 60.0,
        trust_env: bool = False,
    ) -> None:
        """
        Args:
            base_url: 完整 endpoint URL（含 /sparql 路径）；docker compose 下
                Agent 容器内 = http://ontop:8080/sparql
            timeout: 单次请求超时（秒）
            trust_env: 是否走系统代理；与 HttpxProvider 一致默认 False
        """
        self.base_url = base_url
        self._client = httpx.AsyncClient(
            timeout=timeout,
            trust_env=trust_env,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def query(self, sparql: str) -> SPARQLResults:
        """提交 SPARQL 查询，返回结构化结果。

        Raises:
            OntopHTTPError: 4xx/5xx 状态
            OntopNetworkError: 连接 / 超时失败
            OntopResponseError: 响应 JSON 无效
        """
        if not sparql or not sparql.strip():
            raise ValueError("sparql 不能为空")

        t0 = time.perf_counter()
        try:
            resp = await self._client.post(
                self.base_url,
                data={"query": sparql},
                headers={
                    "Accept": "application/sparql-results+json",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
        except httpx.TimeoutException as e:
            raise OntopNetworkError(f"timeout: {e}") from e
        except httpx.RequestError as e:
            raise OntopNetworkError(f"request failed: {e}") from e

        if resp.status_code >= 400:
            raise OntopHTTPError(resp.status_code, resp.text)

        try:
            data = resp.json()
        except ValueError as e:
            raise OntopResponseError(f"non-JSON response: {resp.text[:200]}") from e

        return _parse_sparql_json(data, elapsed_ms=int((time.perf_counter() - t0) * 1000))

    async def ask(self, sparql: str) -> bool:
        """ASK 查询专用，返回 boolean。Ontop ASK 响应形如 {"head": {}, "boolean": true}。"""
        if not sparql or not sparql.strip():
            raise ValueError("sparql 不能为空")
        try:
            resp = await self._client.post(
                self.base_url,
                data={"query": sparql},
                headers={
                    "Accept": "application/sparql-results+json",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
        except httpx.RequestError as e:
            raise OntopNetworkError(f"request failed: {e}") from e

        if resp.status_code >= 400:
            raise OntopHTTPError(resp.status_code, resp.text)

        try:
            data = resp.json()
        except ValueError as e:
            raise OntopResponseError(f"non-JSON response: {resp.text[:200]}") from e

        if "boolean" not in data:
            raise OntopResponseError(f"ASK response missing 'boolean': {data}")
        return bool(data["boolean"])


# ============================================================================
# JSON 解析
# ============================================================================

def _parse_sparql_json(data: dict[str, Any], *, elapsed_ms: int) -> SPARQLResults:
    """SPARQL 1.1 results JSON → SPARQLResults。"""
    head_obj = data.get("head", {})
    vars_list = head_obj.get("vars", [])
    if not isinstance(vars_list, list):
        raise OntopResponseError(f"bad head.vars: {head_obj}")

    results_obj = data.get("results", {})
    bindings_list = results_obj.get("bindings", [])
    if not isinstance(bindings_list, list):
        raise OntopResponseError(f"bad results.bindings: {results_obj}")

    parsed_bindings = []
    for row in bindings_list:
        if not isinstance(row, dict):
            raise OntopResponseError(f"binding row not dict: {row}")
        parsed_bindings.append(
            {var: Binding.from_json(cell) for var, cell in row.items()}
        )

    return SPARQLResults(
        head=tuple(vars_list),
        bindings=tuple(parsed_bindings),
        elapsed_ms=elapsed_ms,
        raw=data,
    )


__all__ = [
    "Binding",
    "SPARQLResults",
    "OntopClient",
    "OntopError",
    "OntopHTTPError",
    "OntopNetworkError",
    "OntopResponseError",
]

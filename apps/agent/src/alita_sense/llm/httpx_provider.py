"""Httpx provider · 使用 httpx 直接调用 OpenAI 兼容 API，避免代理问题。"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Sequence

import httpx

from ..sparql.prompt_template import (
    SPARQL_SYSTEM_PROMPT,
    build_clarify_system_prompt,
    build_clarify_user_prompt,
    build_sparql_user_prompt,
)
from .provider import (
    ClarifyOption,
    Example,
    GenerationResult,
    LLMResponseError,
    LLMUsage,
)


class HttpxProvider:
    """使用 httpx 直接调用 OpenAI 兼容 API，绕过 openai 库的代理问题。"""

    name: str = "httpx"

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-5.4",
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self.model = model
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            trust_env=False,  # 禁用系统代理
            timeout=120.0,
        )

    async def close(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------------
    # generate_sparql
    # ------------------------------------------------------------------------

    async def generate_sparql(
        self,
        question: str,
        schema: str,
        examples: Sequence[Example],
    ) -> GenerationResult:
        prompt = build_sparql_user_prompt(question, schema, examples)
        t0 = time.perf_counter()
        try:
            resp = await self._client.post(
                "/chat/completions",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": SPARQL_SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                    # 注意：某些 API 服务器不支持 temperature 参数
                    # 如果需要确定性输出，可以省略此参数
                },
            )
            resp.raise_for_status()
        except httpx.HTTPStatusError as e:
            raise LLMResponseError(f"HTTP {e.response.status_code}: {e.response.text[:200]}") from e
        except httpx.RequestError as e:
            raise LLMResponseError(f"Request failed: {e}") from e

        data = resp.json()
        text = data["choices"][0]["message"]["content"] or ""

        sparql = _strip_sparql_fence(text)
        if not sparql.strip():
            raise LLMResponseError("API returned empty SPARQL")

        usage = data.get("usage", {})
        return GenerationResult(
            text=sparql,
            usage=LLMUsage(
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
                total_tokens=usage.get("total_tokens", 0),
                model=self.model,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
            ),
        )

    # ------------------------------------------------------------------------
    # generate_clarification
    # ------------------------------------------------------------------------

    async def generate_clarification(
        self,
        question: str,
        ambiguity: str,
        max_options: int = 3,
    ) -> Sequence[ClarifyOption]:
        system = build_clarify_system_prompt(max_options)
        user_prompt = build_clarify_user_prompt(question, ambiguity, max_options)

        try:
            resp = await self._client.post(
                "/chat/completions",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            resp.raise_for_status()
        except (httpx.HTTPStatusError, httpx.RequestError) as e:
            raise LLMResponseError(f"API call failed: {e}") from e

        data = resp.json()
        text = data["choices"][0]["message"]["content"].strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMResponseError(f"clarification not JSON: {text[:200]}") from e

        if not isinstance(data, list):
            raise LLMResponseError("clarification JSON must be a list")

        options = [ClarifyOption.model_validate(item) for item in data[:max_options]]
        return options


# ============================================================================
# 工具函数
# ============================================================================

_SPARQL_FENCE_RE = re.compile(
    r"```(?:sparql)?\s*\n?(.*?)\n?```",
    re.DOTALL | re.IGNORECASE,
)


def _strip_sparql_fence(text: str) -> str:
    """LLM 输出常含 ```sparql ... ``` — 提取内部 SPARQL。"""
    m = _SPARQL_FENCE_RE.search(text)
    if m:
        return m.group(1).strip()
    return text.strip()


__all__ = ["HttpxProvider"]

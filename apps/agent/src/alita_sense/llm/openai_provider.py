"""OpenAI provider · M1.10 · GPT 5.4 实现。"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Sequence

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


# ============================================================================
# OpenAIProvider
# ============================================================================

class OpenAIProvider:
    """OpenAI 实现；通过 dependency injection 接受 AsyncOpenAI 客户端便于测试。"""

    name: str = "openai"

    def __init__(self, client: Any, model: str = "gpt-5.4") -> None:
        """
        Args:
            client: openai.AsyncOpenAI 实例（运行时）或 mock（测试时）
            model: GPT 模型 id；默认 gpt-5.4 (spec §12 / plan v1.1)
        """
        self._client = client
        self.model = model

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
            resp = await self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": SPARQL_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
            )
        except Exception as e:  # noqa: BLE001 — 边界统一包成 LLMError
            raise LLMResponseError(f"OpenAI API call failed: {e}") from e

        text = _extract_message_text(resp)
        sparql = _strip_sparql_fence(text)
        if not sparql.strip():
            raise LLMResponseError("OpenAI returned empty SPARQL")

        return GenerationResult(
            text=sparql,
            usage=_usage_from_response(resp, self.model, t0),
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
            resp = await self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
            )
        except Exception as e:  # noqa: BLE001
            raise LLMResponseError(f"OpenAI API call failed: {e}") from e

        text = _extract_message_text(resp).strip()
        # LLM 可能仍包了 ```json ... ``` — 兜底剥离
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


def _extract_message_text(resp: Any) -> str:
    """从 OpenAI ChatCompletion response 抽 message.content。"""
    try:
        return resp.choices[0].message.content or ""
    except (AttributeError, IndexError) as e:
        raise LLMResponseError(f"unexpected OpenAI response shape: {e}") from e


def _usage_from_response(resp: Any, model: str, t0: float) -> LLMUsage:
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    usage = getattr(resp, "usage", None)
    return LLMUsage(
        prompt_tokens=getattr(usage, "prompt_tokens", 0) if usage else 0,
        completion_tokens=getattr(usage, "completion_tokens", 0) if usage else 0,
        total_tokens=getattr(usage, "total_tokens", 0) if usage else 0,
        model=model,
        elapsed_ms=elapsed_ms,
    )


__all__ = ["OpenAIProvider"]

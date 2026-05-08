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

_INTENT_SYSTEM_PROMPT = """\
你是一个意图分类器。判断用户的问题是否需要查询企业数据库。

如果问题是以下类型，回答 "DATA"：
- 查询企业信息（注册资本、股东、地址、规模等）
- 查询企业关系（投资、融资、诉讼、专利等）
- 统计、排名、比较企业数据
- 任何需要从数据库检索结构化数据的问题

如果问题是以下类型，回答 "CHAT"：
- 闲聊、问候
- 询问系统功能或使用方法
- 解释性问题（"为什么"、"怎么理解"、"什么意思"等，不涉及具体数据查询）
- 对话上下文中的元问题，例如：
  - "为什么两次结果不同"
  - "上面的结果是什么意思"
  - "为何查出来的企业不一样"
  - "这是什么原因"
  - "你能解释一下吗"
- 无法用数据库查询回答的问题

关键判断规则：
- 如果问题包含"为何"、"为什么"、"怎么"、"什么意思"、"解释"等词，且不是在问具体数据，则回答 "CHAT"
- 如果问题引用了"上面"、"之前"、"刚才"等上下文，通常是元问题，回答 "CHAT"

只回答 "DATA" 或 "CHAT"，不要有其他内容。\
"""

_CHAT_SYSTEM_PROMPT = """\
你是 AlitaSense 智能问数助手，专注于企业工商数据分析。
用简洁、友好的中文回答用户的问题。
如果用户在问关于数据查询结果的元问题（如"为什么两次结果不同"），
请解释 OBAC（基于本体的访问控制）机制：不同用户角色对数据有不同的访问权限，
因此相同问题对不同用户可能返回不同结果。\
"""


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
    # classify_intent
    # ------------------------------------------------------------------------

    async def classify_intent(self, question: str) -> str:
        """返回 'DATA' 或 'CHAT'。"""
        q = question.strip()

        # 启发式：上下文引用 + 解释性词 → CHAT
        _EXPLAIN_WORDS = ("为何", "为什么", "怎么会", "什么原因", "什么意思", "解释")
        _CONTEXT_REFS = ("上面", "之前", "刚才", "两次")
        _GREETING_WORDS = ("你好", "您好", "hi", "hello", "能做什么", "有什么功能",
                           "怎么用", "使用方法", "帮助", "help")
        q_lower = q.lower()
        if (any(w in q for w in _EXPLAIN_WORDS)
                or any(w in q for w in _CONTEXT_REFS)
                or any(w in q_lower for w in _GREETING_WORDS)):
            return "CHAT"

        try:
            resp = await self._client.post(
                "/chat/completions",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": _INTENT_SYSTEM_PROMPT},
                        {"role": "user", "content": question},
                    ],
                },
            )
            resp.raise_for_status()
        except (httpx.HTTPStatusError, httpx.RequestError):
            return "DATA"

        text = resp.json()["choices"][0]["message"]["content"].strip().upper()
        return "CHAT" if "CHAT" in text else "DATA"

    # ------------------------------------------------------------------------
    # generate_chat
    # ------------------------------------------------------------------------

    async def generate_chat(self, question: str) -> GenerationResult:
        """直接生成自然语言回答（非数据查询路径）。"""
        t0 = time.perf_counter()
        try:
            resp = await self._client.post(
                "/chat/completions",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": _CHAT_SYSTEM_PROMPT},
                        {"role": "user", "content": question},
                    ],
                },
            )
            resp.raise_for_status()
        except (httpx.HTTPStatusError, httpx.RequestError) as e:
            raise LLMResponseError(f"chat generation failed: {e}") from e

        data = resp.json()
        text = data["choices"][0]["message"]["content"] or ""
        usage = data.get("usage", {})
        return GenerationResult(
            text=text,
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

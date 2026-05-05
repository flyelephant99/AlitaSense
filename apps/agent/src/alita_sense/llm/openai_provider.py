"""OpenAI provider · M1.10 · GPT 5.4 实现。"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Sequence

from .provider import (
    ClarifyOption,
    Example,
    GenerationResult,
    LLMResponseError,
    LLMUsage,
)

# ============================================================================
# Prompt 模板（v1 简洁版；M1.13 SPARQL Generator 会进一步包装 schema/few-shot）
# ============================================================================

_SPARQL_SYSTEM = """\
You are an expert in OWL 2 QL ontologies and SPARQL 1.1.
Generate a single SPARQL query that answers the user's question.

Rules:
- Output ONLY the SPARQL query, wrapped in a single ```sparql code block. No prose, no commentary.
- Use the IRIs from the provided ontology schema verbatim. Do not invent properties.
- Prefer SELECT queries; only use ASK if the user asks a yes/no question.
- For "类层级"展开（如 'VIP customers'），rely on subClassOf reasoning if the schema marks
  a class as a parent — write the parent class IRI; Ontop will expand subclasses.
- Don't add ORDER BY / LIMIT unless the user implies it.
"""

_CLARIFY_SYSTEM = """\
You are a clarification assistant for a Chinese-language ontology-based data query agent.
The user's question is ambiguous in some way (specified in the input).
Generate up to {max_options} candidate interpretations as clarification options.

Output ONLY a JSON array of objects. No prose. Example:
[
  {{"label": "按注册资本排序的前 10 家", "rationale": "用户问头部公司，未指定口径", "canonical_term": "registered_capital"}},
  ...
]

Each object has:
  - label: 12-30 字的简短中文描述（用户点选时看到的）
  - rationale: 选这个口径的理由（可选）
  - canonical_term: 对应的本体术语 IRI 局部名（可选）
"""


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
        prompt = _build_sparql_user_prompt(question, schema, examples)
        t0 = time.perf_counter()
        try:
            resp = await self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": _SPARQL_SYSTEM},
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
        system = _CLARIFY_SYSTEM.format(max_options=max_options)
        user_prompt = (
            f"用户问题：{question}\n"
            f"歧义类型：{ambiguity}\n"
            f"请生成最多 {max_options} 个澄清选项。"
        )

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

def _build_sparql_user_prompt(
    question: str,
    schema: str,
    examples: Sequence[Example],
) -> str:
    """组装 SPARQL 生成的 user prompt（schema + few-shot + question）。"""
    parts: list[str] = []
    if schema:
        parts.append("# Ontology Schema (compact)\n" + schema)
    if examples:
        parts.append("# Few-shot Examples")
        for i, ex in enumerate(examples, 1):
            note = f" — {ex.note}" if ex.note else ""
            parts.append(f"## Example {i}{note}\nQ: {ex.question}\nA:\n```sparql\n{ex.sparql}\n```")
    parts.append(f"# User Question\n{question}\n\nNow generate the SPARQL:")
    return "\n\n".join(parts)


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

"""SPARQL Generator · M1.13。

把 LLMProvider (M1.10) + Schema Summarizer (M1.11) + Few-shot Library (M1.12)
串成 NL→SPARQL 流水线。

  • 输入：自然语言问题 + 可选的 intent_hint
  • 输出：GenerationResult（含 SPARQL 字符串 + LLM usage 元数据）

后续：
  • M1.14 SPARQL Validator 接住此处输出做语法+词表二次校验
  • M1.15 Pipeline 把这一步嵌入到完整的 NL→SQL→结果链路
  • M2.09 SPARQL Patcher 在送给 Ontop 前再注入 OBAC FILTER
"""

from __future__ import annotations

import re

from ..llm.fewshot import FewShotLibrary
from ..llm.provider import GenerationResult, LLMProvider


# ============================================================================
# 异常
# ============================================================================

class SPARQLGenerationError(Exception):
    """LLM 输出无法识别为 SPARQL 形态。"""


# ============================================================================
# 形态校验（轻量正则；M1.14 做完整 SPARQL 解析）
# ============================================================================

_QUERY_VERB_RE = re.compile(r"\b(SELECT|ASK|CONSTRUCT|DESCRIBE)\b", re.IGNORECASE)
_PREFIX_RE = re.compile(r"^\s*PREFIX\s+\S*:\s*<[^>]+>", re.IGNORECASE | re.MULTILINE)
_WHERE_RE = re.compile(r"\bWHERE\s*[{\n]", re.IGNORECASE)


def looks_like_sparql(text: str) -> tuple[bool, str | None]:
    """快速形态校验。返回 (是否合规, 错误消息或 None)。

    检查项（不替代 M1.14 严格校验）：
      1. 非空
      2. 含 SELECT / ASK / CONSTRUCT / DESCRIBE 之一
      3. SELECT/CONSTRUCT/DESCRIBE 应有 WHERE（ASK 可省）
    """
    if not text or not text.strip():
        return False, "empty output"

    verb_match = _QUERY_VERB_RE.search(text)
    if not verb_match:
        return False, "no query verb (SELECT/ASK/CONSTRUCT/DESCRIBE)"

    verb = verb_match.group(1).upper()
    if verb in ("SELECT", "CONSTRUCT", "DESCRIBE") and not _WHERE_RE.search(text):
        return False, f"{verb} query missing WHERE clause"

    return True, None


# ============================================================================
# Generator
# ============================================================================

class SPARQLGenerator:
    """编排 LLM provider + schema + few-shot 的高层 API。"""

    def __init__(
        self,
        provider: LLMProvider,
        schema_summary: str,
        library: FewShotLibrary,
    ) -> None:
        """
        Args:
            provider: LLM 实现（M1.10）
            schema_summary: 已生成的 schema 摘要文本（M1.11 输出）
            library: 已加载的 few-shot 示例库（M1.12）
        """
        if not schema_summary or not schema_summary.strip():
            raise ValueError("schema_summary 不能为空")
        self._provider = provider
        self._schema = schema_summary
        self._library = library

    async def generate(
        self,
        question: str,
        *,
        intent_hint: str | None = None,
        k: int = 3,
        prefer_tags: set[str] | None = None,
    ) -> GenerationResult:
        """生成 SPARQL。

        Args:
            question: 用户原始 NL 问题
            intent_hint: 意图分类（M1.15 Pipeline 的 STEP 01 INTENT 产物；
                v1 可由调用方启发式给）；为 None 时不做 intent 过滤
            k: 注入 few-shot 数量（默认 3）
            prefer_tags: tag 偏好（如 {"basic-attr"} 优先 basic 类示例）

        Returns:
            GenerationResult（text 是纯 SPARQL，code fence 已剥）

        Raises:
            SPARQLGenerationError: LLM 输出不像 SPARQL
            LLMResponseError: LLM 调用失败 / 响应格式错误（来自 provider）
        """
        if not question or not question.strip():
            raise ValueError("question 不能为空")

        entries = self._library.select(
            intent=intent_hint, k=k, prefer_tags=prefer_tags
        )
        provider_examples = self._library.to_examples(entries)

        result = await self._provider.generate_sparql(
            question=question,
            schema=self._schema,
            examples=provider_examples,
        )

        ok, err = looks_like_sparql(result.text)
        if not ok:
            raise SPARQLGenerationError(
                f"generated text is not valid-shaped SPARQL: {err}\n"
                f"--- LLM output (first 300 chars) ---\n{result.text[:300]}"
            )
        return result


__all__ = [
    "SPARQLGenerationError",
    "SPARQLGenerator",
    "looks_like_sparql",
]

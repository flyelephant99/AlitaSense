"""LLMProvider 抽象 · M1.10。

所有 LLM 实现必须满足本模块的 Protocol。spec §12.3 多 provider seam：
v1 仅 OpenAI 实装，Anthropic / 通义 / DeepSeek 留 stub 抛 NotImplementedError。

设计要点：
  • Protocol 而非 ABC — 结构化 typing，便于 mock 和未来扩展
  • async-first（CPU 调用 LLM 必走网络 IO）
  • Provider 不耦合 prompt 模板（prompt 在 sparql/prompt_template.py · M1.13）
  • Provider 不做 SPARQL 校验（校验在 sparql/validator.py · M1.14）
"""

from __future__ import annotations

from typing import Protocol, Sequence, runtime_checkable

from pydantic import BaseModel, Field


# ============================================================================
# 数据模型（跨 provider 共享）
# ============================================================================

class Example(BaseModel):
    """Few-shot NL → SPARQL 示例（用于 prompt 注入）。"""

    question: str = Field(..., description="自然语言问句")
    sparql: str = Field(..., description="对应的 SPARQL 查询")
    note: str | None = Field(None, description="可选：题型/技巧标签")


class ClarifyOption(BaseModel):
    """澄清反问的一个候选选项。"""

    label: str = Field(..., description="给用户看的简短描述（如『按注册资本排序的前 N 家』）")
    rationale: str | None = Field(None, description="选这个口径的理由（可选）")
    canonical_term: str | None = Field(None, description="若选定，对应的本体术语（可选）")


class LLMUsage(BaseModel):
    """单次 LLM 调用的资源消耗（用于思维链 §10.2 + 成本核算）。"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    model: str = ""
    elapsed_ms: int = 0


class GenerationResult(BaseModel):
    """generate_* 方法的返回值（含主输出 + 元数据）。"""

    text: str
    usage: LLMUsage = Field(default_factory=LLMUsage)


# ============================================================================
# Protocol
# ============================================================================

@runtime_checkable
class LLMProvider(Protocol):
    """所有 LLM 实现的统一接口。"""

    name: str   # 标识："openai" / "anthropic" / "tongyi" / "deepseek"
    model: str  # 具体模型 id（如 "gpt-5.4"）

    async def generate_sparql(
        self,
        question: str,
        schema: str,
        examples: Sequence[Example],
    ) -> GenerationResult:
        """从自然语言问题生成 SPARQL。

        Args:
            question: 用户原始问题
            schema: 紧凑的本体 schema 摘要（M1.11 Schema Summarizer 产物）
            examples: Few-shot 示例（按相似度筛选过的）

        Returns:
            GenerationResult.text 是纯 SPARQL（已剥 code fence）
        """
        ...

    async def generate_clarification(
        self,
        question: str,
        ambiguity: str,
        max_options: int = 3,
    ) -> Sequence[ClarifyOption]:
        """生成澄清反问选项。

        Args:
            question: 用户原始问题
            ambiguity: 检测到的歧义描述（如『头部公司缺少排序口径』）
            max_options: 最多返回几个选项

        Returns:
            ClarifyOption 列表，给前端 clarify-card 渲染
        """
        ...


# ============================================================================
# 异常
# ============================================================================

class LLMError(Exception):
    """所有 LLM 调用失败的根异常；保边界类型化。"""


class LLMNotConfiguredError(LLMError):
    """env 未设置 / API key 缺失。"""


class LLMResponseError(LLMError):
    """API 返回了，但内容无法解析（如生成的 SPARQL 找不到）。"""


__all__ = [
    "Example",
    "ClarifyOption",
    "LLMUsage",
    "GenerationResult",
    "LLMProvider",
    "LLMError",
    "LLMNotConfiguredError",
    "LLMResponseError",
]

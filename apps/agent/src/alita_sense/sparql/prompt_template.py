"""SPARQL prompt 模板 · M1.13。

所有 prompt 字面量集中在本模块，与 LLM provider 解耦。
generator.py / openai_provider.py 都从这里取文本。
"""

from __future__ import annotations

from typing import Sequence

from ..llm.provider import Example


# ============================================================================
# System prompts
# ============================================================================

SPARQL_SYSTEM_PROMPT = """\
You are an expert in OWL 2 QL ontologies and SPARQL 1.1.
Generate a single SPARQL query that answers the user's question.

Rules:
- Output ONLY the SPARQL query, wrapped in a single ```sparql code block. \
No prose, no commentary.
- Use the IRIs from the provided ontology schema verbatim. Do not invent properties.
- The default prefix `:` maps to the ontology namespace shown in the schema.
- Prefer SELECT queries; only use ASK if the user asks a yes/no question.
- For "类层级"展开（如 'VIP customers'），rely on subClassOf reasoning if the schema marks
  a class as a parent — write the parent class IRI; Ontop will expand subclasses.
- Multi-range datatype properties (marked with ⚠ in schema) — wrap value comparisons \
with STR() to avoid type mismatch.
- Don't add ORDER BY / LIMIT unless the user implies it (e.g., "前 N 名" / "最大").
- For history-like属性（注册资本/法人/股东等），use the linker (如 :hasHistoryCapital → \
:EnterpriseRegisteredCapitalHistory.regist_capital）— direct property may not exist on Enterprise.
"""


CLARIFY_SYSTEM_PROMPT_TEMPLATE = """\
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
# User prompt builders
# ============================================================================

def build_sparql_user_prompt(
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
            parts.append(
                f"## Example {i}{note}\n"
                f"Q: {ex.question}\n"
                f"A:\n```sparql\n{ex.sparql}\n```"
            )
    parts.append(f"# User Question\n{question}\n\nNow generate the SPARQL:")
    return "\n\n".join(parts)


def build_clarify_user_prompt(
    question: str,
    ambiguity: str,
    max_options: int = 3,
) -> str:
    return (
        f"用户问题：{question}\n"
        f"歧义类型：{ambiguity}\n"
        f"请生成最多 {max_options} 个澄清选项。"
    )


def build_clarify_system_prompt(max_options: int = 3) -> str:
    return CLARIFY_SYSTEM_PROMPT_TEMPLATE.format(max_options=max_options)


__all__ = [
    "SPARQL_SYSTEM_PROMPT",
    "CLARIFY_SYSTEM_PROMPT_TEMPLATE",
    "build_sparql_user_prompt",
    "build_clarify_user_prompt",
    "build_clarify_system_prompt",
]

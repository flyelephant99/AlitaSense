"""3 个 stub provider · M1.10。

spec §12.3 v2 seam：v1 仅 OpenAI 实装，其他 provider 留接口位但抛
NotImplementedError，避免假装支持。
"""

from __future__ import annotations

from typing import Any, Sequence

from .provider import (
    ClarifyOption,
    Example,
    GenerationResult,
    LLMNotConfiguredError,
)

_STUB_MSG = (
    "{provider} provider 未实装 — v1 仅 OpenAI；切换 LLM_PROVIDER=openai 或"
    "等 v2 多 provider 落地。"
)


class _StubBase:
    name: str = "stub"

    def __init__(self, *_: Any, **__: Any) -> None:
        raise LLMNotConfiguredError(_STUB_MSG.format(provider=self.name))

    async def generate_sparql(
        self, question: str, schema: str, examples: Sequence[Example]
    ) -> GenerationResult:
        raise NotImplementedError

    async def generate_clarification(
        self, question: str, ambiguity: str, max_options: int = 3
    ) -> Sequence[ClarifyOption]:
        raise NotImplementedError


class AnthropicProvider(_StubBase):
    name = "anthropic"


class TongyiProvider(_StubBase):
    """阿里云通义千问 — v2 实装。"""

    name = "tongyi"


class DeepSeekProvider(_StubBase):
    name = "deepseek"


__all__ = ["AnthropicProvider", "TongyiProvider", "DeepSeekProvider"]

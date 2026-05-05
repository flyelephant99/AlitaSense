"""LLM provider 包入口 · M1.10。

env 切换示例：
    LLM_PROVIDER=openai  LLM_MODEL=gpt-5.4  OPENAI_API_KEY=sk-...
"""

from __future__ import annotations

import os
from typing import Any

from .httpx_provider import HttpxProvider
from .openai_provider import OpenAIProvider
from .provider import (
    ClarifyOption,
    Example,
    GenerationResult,
    LLMError,
    LLMNotConfiguredError,
    LLMProvider,
    LLMResponseError,
    LLMUsage,
)
from .stubs import AnthropicProvider, DeepSeekProvider, TongyiProvider

_REGISTRY: dict[str, Any] = {
    "openai": OpenAIProvider,
    "httpx": HttpxProvider,  # httpx 直接调用，绕过代理问题
    "anthropic": AnthropicProvider,
    "tongyi": TongyiProvider,
    "deepseek": DeepSeekProvider,
}


def make_provider_from_env(env: dict[str, str] | None = None) -> LLMProvider:
    """根据 env 变量构造 provider。

    env 优先级：传入 env > os.environ。

    Raises:
        LLMNotConfiguredError: provider 未知 / API key 缺失
    """
    e = env if env is not None else os.environ

    name = (e.get("LLM_PROVIDER") or "openai").lower()
    model = e.get("LLM_MODEL") or "gpt-5.4"

    cls = _REGISTRY.get(name)
    if cls is None:
        raise LLMNotConfiguredError(
            f"unknown LLM_PROVIDER={name!r}; valid: {sorted(_REGISTRY)}"
        )

    if name in ("openai", "httpx"):
        api_key = e.get("OPENAI_API_KEY")
        if not api_key:
            raise LLMNotConfiguredError(
                "OPENAI_API_KEY env not set; required when LLM_PROVIDER=openai|httpx"
            )
        # 第三方 OpenAI 兼容聚合 API 通过 OPENAI_BASE_URL 切换 endpoint
        # 例：https://www.cfjwlpro.com/v1 — 不设则走官方 https://api.openai.com/v1
        base_url = e.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"

        if name == "httpx":
            # httpx provider: 直接使用 httpx 绕过代理问题
            return HttpxProvider(api_key=api_key, base_url=base_url, model=model)

        # openai provider: 使用官方 AsyncOpenAI
        from openai import AsyncOpenAI
        import httpx

        http_client = httpx.AsyncClient(trust_env=False, timeout=120.0)
        client_kwargs: dict[str, Any] = {
            "api_key": api_key,
            "http_client": http_client,
        }
        if base_url:
            client_kwargs["base_url"] = base_url

        return OpenAIProvider(
            client=AsyncOpenAI(**client_kwargs),
            model=model,
        )

    # 其他 provider：调用 ctor 自然抛 NotConfigured (stubs.py 设计)
    return cls()


__all__ = [
    "AnthropicProvider",
    "ClarifyOption",
    "DeepSeekProvider",
    "Example",
    "GenerationResult",
    "HttpxProvider",
    "LLMError",
    "LLMNotConfiguredError",
    "LLMProvider",
    "LLMResponseError",
    "LLMUsage",
    "OpenAIProvider",
    "TongyiProvider",
    "make_provider_from_env",
]

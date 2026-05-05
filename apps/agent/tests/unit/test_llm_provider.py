"""M1.10 LLMProvider 测试 — 用 mock OpenAI 客户端，不打真 API。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from alita_sense.llm import (
    AnthropicProvider,
    ClarifyOption,
    DeepSeekProvider,
    Example,
    GenerationResult,
    LLMError,
    LLMNotConfiguredError,
    LLMProvider,
    LLMResponseError,
    OpenAIProvider,
    TongyiProvider,
    make_provider_from_env,
)


# ============================================================================
# Mock OpenAI client（最小复刻 chat.completions.create）
# ============================================================================

@dataclass
class _MockUsage:
    prompt_tokens: int = 1234
    completion_tokens: int = 56
    total_tokens: int = 1290


@dataclass
class _MockMessage:
    content: str = ""


@dataclass
class _MockChoice:
    message: _MockMessage = field(default_factory=_MockMessage)


@dataclass
class _MockResponse:
    choices: list[_MockChoice] = field(default_factory=list)
    usage: _MockUsage | None = field(default_factory=_MockUsage)


class _MockChatCompletions:
    def __init__(self, response_text: str = "", raise_exc: Exception | None = None):
        self.response_text = response_text
        self.raise_exc = raise_exc
        self.last_call: dict[str, Any] | None = None

    async def create(self, **kwargs: Any) -> _MockResponse:
        self.last_call = kwargs
        if self.raise_exc:
            raise self.raise_exc
        return _MockResponse(
            choices=[_MockChoice(message=_MockMessage(content=self.response_text))],
        )


class _MockOpenAI:
    """与 openai.AsyncOpenAI 鸭子兼容的最小 mock。"""

    def __init__(self, response_text: str = "", raise_exc: Exception | None = None):
        self._completions = _MockChatCompletions(response_text, raise_exc)

    @property
    def chat(self):
        outer = self
        class _Chat:
            @property
            def completions(_self):
                return outer._completions
        return _Chat()


# ============================================================================
# OpenAIProvider · generate_sparql
# ============================================================================

@pytest.mark.asyncio
async def test_generate_sparql_strips_code_fence() -> None:
    mock = _MockOpenAI(response_text="""```sparql
PREFIX : <http://ontofly.dev/ontology/>
SELECT ?s WHERE { ?s a :Enterprise } LIMIT 5
```""")
    provider = OpenAIProvider(client=mock, model="gpt-5.4")
    result = await provider.generate_sparql(
        question="所有企业前 5 家",
        schema=":Enterprise a owl:Class .",
        examples=[],
    )
    assert isinstance(result, GenerationResult)
    assert result.text.startswith("PREFIX")
    assert "SELECT" in result.text
    assert "```" not in result.text  # fence 已剥
    assert result.usage.model == "gpt-5.4"


@pytest.mark.asyncio
async def test_generate_sparql_without_fence() -> None:
    """LLM 偶尔不带 ```sparql ``` 包裹，应原样返回。"""
    mock = _MockOpenAI(response_text="SELECT ?x WHERE { ?x a :Foo }")
    provider = OpenAIProvider(client=mock)
    result = await provider.generate_sparql("test", "schema", [])
    assert result.text.startswith("SELECT")


@pytest.mark.asyncio
async def test_generate_sparql_passes_few_shot() -> None:
    """Few-shot 示例应被拼入 user prompt。"""
    mock = _MockOpenAI(response_text="```sparql\nSELECT * { ?s ?p ?o } LIMIT 1\n```")
    provider = OpenAIProvider(client=mock)
    examples = [
        Example(question="谁是最大股东", sparql="SELECT ?s WHERE {...}", note="basic"),
        Example(question="多跳穿透", sparql="SELECT ?u WHERE {...}", note="advanced"),
    ]
    await provider.generate_sparql("foo", "schema", examples)

    call = mock._completions.last_call
    assert call is not None
    user_msg = call["messages"][1]["content"]
    assert "Example 1" in user_msg
    assert "谁是最大股东" in user_msg
    assert "Example 2" in user_msg
    assert "多跳穿透" in user_msg


@pytest.mark.asyncio
async def test_generate_sparql_empty_response_errors() -> None:
    mock = _MockOpenAI(response_text="")
    provider = OpenAIProvider(client=mock)
    with pytest.raises(LLMResponseError, match="empty SPARQL"):
        await provider.generate_sparql("q", "s", [])


@pytest.mark.asyncio
async def test_generate_sparql_api_failure_wrapped() -> None:
    """API 失败应被包成 LLMResponseError，不让 raw exception 漏到 caller。"""
    mock = _MockOpenAI(raise_exc=RuntimeError("connection refused"))
    provider = OpenAIProvider(client=mock)
    with pytest.raises(LLMResponseError, match="API call failed"):
        await provider.generate_sparql("q", "s", [])


@pytest.mark.asyncio
async def test_generate_sparql_uses_low_temperature() -> None:
    """生成 SPARQL 用低 temperature（保稳定性）。"""
    mock = _MockOpenAI(response_text="```sparql\nASK {}\n```")
    provider = OpenAIProvider(client=mock)
    await provider.generate_sparql("foo", "schema", [])
    assert mock._completions.last_call["temperature"] <= 0.2


# ============================================================================
# OpenAIProvider · generate_clarification
# ============================================================================

@pytest.mark.asyncio
async def test_generate_clarification_parses_json() -> None:
    mock = _MockOpenAI(response_text="""[
  {"label": "按注册资本排序的前 N 家", "rationale": "用户没指定", "canonical_term": "registered_capital"},
  {"label": "按从业人数排序", "rationale": null, "canonical_term": "employee_cnt"}
]""")
    provider = OpenAIProvider(client=mock)
    options = await provider.generate_clarification(
        question="头部公司有哪些",
        ambiguity="缺少排序口径",
    )
    assert len(options) == 2
    assert isinstance(options[0], ClarifyOption)
    assert options[0].label == "按注册资本排序的前 N 家"
    assert options[1].canonical_term == "employee_cnt"


@pytest.mark.asyncio
async def test_generate_clarification_strips_json_fence() -> None:
    mock = _MockOpenAI(response_text="""```json
[{"label": "选项A"}]
```""")
    provider = OpenAIProvider(client=mock)
    options = await provider.generate_clarification("q", "ambig")
    assert len(options) == 1
    assert options[0].label == "选项A"


@pytest.mark.asyncio
async def test_generate_clarification_caps_options() -> None:
    """超出 max_options 部分应被截掉。"""
    mock = _MockOpenAI(response_text="""[
  {"label": "A"},{"label": "B"},{"label": "C"},{"label": "D"},{"label": "E"}
]""")
    provider = OpenAIProvider(client=mock)
    options = await provider.generate_clarification("q", "ambig", max_options=3)
    assert len(options) == 3


@pytest.mark.asyncio
async def test_generate_clarification_invalid_json_errors() -> None:
    mock = _MockOpenAI(response_text="not json at all")
    provider = OpenAIProvider(client=mock)
    with pytest.raises(LLMResponseError, match="not JSON"):
        await provider.generate_clarification("q", "ambig")


# ============================================================================
# Protocol 一致性
# ============================================================================

def test_openai_satisfies_protocol() -> None:
    """OpenAIProvider 应能被 isinstance(x, LLMProvider) 通过。"""
    mock = _MockOpenAI()
    p = OpenAIProvider(client=mock)
    assert isinstance(p, LLMProvider)


# ============================================================================
# Stub providers 全抛 NotConfigured
# ============================================================================

@pytest.mark.parametrize("cls", [AnthropicProvider, TongyiProvider, DeepSeekProvider])
def test_stub_providers_raise_not_configured(cls) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(LLMNotConfiguredError, match="未实装"):
        cls()


# ============================================================================
# Factory · make_provider_from_env
# ============================================================================

def test_factory_unknown_provider_errors() -> None:
    with pytest.raises(LLMNotConfiguredError, match="unknown LLM_PROVIDER"):
        make_provider_from_env({"LLM_PROVIDER": "invalid_xyz"})


def test_factory_openai_without_key_errors() -> None:
    with pytest.raises(LLMNotConfiguredError, match="OPENAI_API_KEY"):
        make_provider_from_env({"LLM_PROVIDER": "openai"})


def test_factory_anthropic_returns_stub_error() -> None:
    """anthropic stub 在 ctor 阶段就抛 — factory 透传。"""
    with pytest.raises(LLMNotConfiguredError, match="anthropic"):
        make_provider_from_env({"LLM_PROVIDER": "anthropic"})


def test_factory_default_is_openai() -> None:
    """env 为空时默认 openai；缺 key 仍报 OPENAI_API_KEY 错。"""
    with pytest.raises(LLMNotConfiguredError, match="OPENAI_API_KEY"):
        make_provider_from_env({})


def test_factory_passes_base_url_to_client() -> None:
    """OPENAI_BASE_URL 应当透传给 AsyncOpenAI client（第三方聚合 API）。"""
    import openai

    captured: dict[str, object] = {}
    real_ctor = openai.AsyncOpenAI.__init__

    def fake_init(self, **kwargs):  # type: ignore[no-untyped-def]
        captured.update(kwargs)
        # 不真初始化网络客户端
        self.api_key = kwargs.get("api_key")

    openai.AsyncOpenAI.__init__ = fake_init  # type: ignore[method-assign]
    try:
        make_provider_from_env({
            "LLM_PROVIDER": "openai",
            "OPENAI_API_KEY": "sk-fake",
            "OPENAI_BASE_URL": "https://www.cfjwlpro.com/v1",
            "LLM_MODEL": "gpt-5.4",
        })
    finally:
        openai.AsyncOpenAI.__init__ = real_ctor  # type: ignore[method-assign]

    assert captured["api_key"] == "sk-fake"
    assert captured["base_url"] == "https://www.cfjwlpro.com/v1"


def test_factory_default_base_url_is_openai_official() -> None:
    """不设 OPENAI_BASE_URL 时 factory 用官方 endpoint 兜底。"""
    import openai

    captured: dict[str, object] = {}
    real_ctor = openai.AsyncOpenAI.__init__

    def fake_init(self, **kwargs):  # type: ignore[no-untyped-def]
        captured.update(kwargs)
        self.api_key = kwargs.get("api_key")

    openai.AsyncOpenAI.__init__ = fake_init  # type: ignore[method-assign]
    try:
        make_provider_from_env({
            "LLM_PROVIDER": "openai",
            "OPENAI_API_KEY": "sk-fake",
        })
    finally:
        openai.AsyncOpenAI.__init__ = real_ctor  # type: ignore[method-assign]

    assert captured["api_key"] == "sk-fake"
    assert captured["base_url"] == "https://api.openai.com/v1"


def test_factory_httpx_provider_constructed() -> None:
    """LLM_PROVIDER=httpx 应直接 new HttpxProvider；不走 AsyncOpenAI。"""
    from alita_sense.llm.httpx_provider import HttpxProvider
    p = make_provider_from_env({
        "LLM_PROVIDER": "httpx",
        "OPENAI_API_KEY": "sk-fake",
        "OPENAI_BASE_URL": "https://www.cfjwlpro.com/v1",
        "LLM_MODEL": "gpt-5.4",
    })
    assert isinstance(p, HttpxProvider)
    assert p.model == "gpt-5.4"


# ============================================================================
# 异常层次
# ============================================================================

def test_exception_hierarchy() -> None:
    assert issubclass(LLMNotConfiguredError, LLMError)
    assert issubclass(LLMResponseError, LLMError)
    assert not issubclass(LLMError, NotImplementedError)

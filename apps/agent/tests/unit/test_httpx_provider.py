"""HttpxProvider 测试 · 用户 M1.13 sanity 验证后新增。

HttpxProvider 用 httpx 直接调 OpenAI 兼容 API，解决两个真实问题：
  • 系统代理（trust_env=False 绕过）
  • 第三方聚合 API 不接受 temperature 参数（不传）

用 respx mock httpx，零网络依赖。
"""

from __future__ import annotations

import httpx
import pytest
import respx

from alita_sense.llm import (
    ClarifyOption,
    GenerationResult,
    LLMProvider,
    LLMResponseError,
)
from alita_sense.llm.httpx_provider import HttpxProvider


BASE_URL = "https://www.cfjwlpro.com/v1"


def _completion(content: str, prompt_tokens: int = 100, completion_tokens: int = 50) -> dict:
    """OpenAI chat.completions 标准响应骨架。"""
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "model": "gpt-5.4",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            },
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


# ============================================================================
# generate_sparql
# ============================================================================

@pytest.mark.asyncio
@respx.mock
async def test_generate_sparql_strips_fence() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json=_completion("```sparql\nPREFIX : <x> SELECT ?s WHERE { ?s a :E } LIMIT 1\n```"),
        ),
    )
    p = HttpxProvider(api_key="sk-fake", base_url=BASE_URL, model="gpt-5.4")
    try:
        result = await p.generate_sparql("test", "schema", [])
    finally:
        await p.close()
    assert isinstance(result, GenerationResult)
    assert "PREFIX" in result.text and "SELECT" in result.text
    assert "```" not in result.text   # fence 已剥
    assert result.usage.model == "gpt-5.4"
    assert result.usage.prompt_tokens == 100
    assert result.usage.elapsed_ms >= 0


@pytest.mark.asyncio
@respx.mock
async def test_generate_sparql_without_fence() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(200, json=_completion("SELECT * WHERE { ?s ?p ?o }")),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        result = await p.generate_sparql("q", "s", [])
    finally:
        await p.close()
    assert result.text.startswith("SELECT")


@pytest.mark.asyncio
@respx.mock
async def test_generate_sparql_502_wrapped() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(502, text="Bad Gateway"),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        with pytest.raises(LLMResponseError, match="HTTP 502"):
            await p.generate_sparql("q", "s", [])
    finally:
        await p.close()


@pytest.mark.asyncio
@respx.mock
async def test_generate_sparql_network_error_wrapped() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        side_effect=httpx.ConnectError("connection refused"),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        with pytest.raises(LLMResponseError, match="Request failed"):
            await p.generate_sparql("q", "s", [])
    finally:
        await p.close()


@pytest.mark.asyncio
@respx.mock
async def test_generate_sparql_empty_response_wrapped() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(200, json=_completion("")),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        with pytest.raises(LLMResponseError, match="empty SPARQL"):
            await p.generate_sparql("q", "s", [])
    finally:
        await p.close()


@pytest.mark.asyncio
@respx.mock
async def test_does_not_send_temperature() -> None:
    """关键：第三方聚合 API（如 cfjwlpro）不接受 temperature → 不应在 body 出现。"""
    captured: dict = {}

    def _capture(request: httpx.Request) -> httpx.Response:
        import json
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion("SELECT * WHERE {}"))

    respx.post(f"{BASE_URL}/chat/completions").mock(side_effect=_capture)
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        await p.generate_sparql("q", "s", [])
    finally:
        await p.close()
    assert "temperature" not in captured["body"]
    assert captured["body"]["model"] == "gpt-5.4"
    assert len(captured["body"]["messages"]) == 2   # system + user


@pytest.mark.asyncio
@respx.mock
async def test_sends_authorization_header() -> None:
    """API key 应在 Authorization: Bearer 头。"""
    captured: dict = {}

    def _capture(request: httpx.Request) -> httpx.Response:
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json=_completion("SELECT * WHERE {}"))

    respx.post(f"{BASE_URL}/chat/completions").mock(side_effect=_capture)
    p = HttpxProvider(api_key="sk-secret-123", base_url=BASE_URL)
    try:
        await p.generate_sparql("q", "s", [])
    finally:
        await p.close()
    assert captured["auth"] == "Bearer sk-secret-123"


@pytest.mark.asyncio
@respx.mock
async def test_strips_trailing_slash_from_base_url() -> None:
    """构造时 base_url 尾部 / 应被剥；POST 后路径正确。"""
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(200, json=_completion("SELECT * WHERE {}")),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL + "//")
    try:
        result = await p.generate_sparql("q", "s", [])
        assert result.text.startswith("SELECT")
    finally:
        await p.close()


# ============================================================================
# generate_clarification
# ============================================================================

@pytest.mark.asyncio
@respx.mock
async def test_generate_clarification_parses_json() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json=_completion('[{"label": "按注册资本排序", "rationale": "用户没指定"}]'),
        ),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        opts = await p.generate_clarification("头部公司", "缺排序口径")
    finally:
        await p.close()
    assert len(opts) == 1
    assert isinstance(opts[0], ClarifyOption)
    assert opts[0].label == "按注册资本排序"


@pytest.mark.asyncio
@respx.mock
async def test_generate_clarification_strips_json_fence() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json=_completion('```json\n[{"label": "X"}]\n```'),
        ),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        opts = await p.generate_clarification("q", "ambig")
    finally:
        await p.close()
    assert opts[0].label == "X"


@pytest.mark.asyncio
@respx.mock
async def test_generate_clarification_invalid_json_errors() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(200, json=_completion("not json")),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        with pytest.raises(LLMResponseError, match="not JSON"):
            await p.generate_clarification("q", "ambig")
    finally:
        await p.close()


@pytest.mark.asyncio
@respx.mock
async def test_generate_clarification_caps_options() -> None:
    respx.post(f"{BASE_URL}/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json=_completion('[{"label":"A"},{"label":"B"},{"label":"C"},{"label":"D"}]'),
        ),
    )
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    try:
        opts = await p.generate_clarification("q", "ambig", max_options=2)
    finally:
        await p.close()
    assert len(opts) == 2


# ============================================================================
# Protocol 兼容
# ============================================================================

def test_satisfies_llm_provider_protocol() -> None:
    p = HttpxProvider(api_key="sk", base_url=BASE_URL)
    assert isinstance(p, LLMProvider)

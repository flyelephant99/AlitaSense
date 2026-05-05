"""M1.15 OntopClient 测试 (respx mock)。"""

from __future__ import annotations

import httpx
import pytest
import respx

from alita_sense.ontop_client.client import (
    Binding,
    OntopClient,
    OntopHTTPError,
    OntopNetworkError,
    OntopResponseError,
    SPARQLResults,
)

ENDPOINT = "http://localhost:8080/sparql"


def _select_response(vars_list: list[str], rows: list[dict]) -> dict:
    """构造 SPARQL 1.1 JSON results 骨架。"""
    return {
        "head": {"vars": vars_list},
        "results": {"bindings": rows},
    }


# ============================================================================
# query() — SELECT
# ============================================================================

@pytest.mark.asyncio
@respx.mock
async def test_query_basic_select() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json=_select_response(
                ["cap", "ccy"],
                [
                    {
                        "cap": {"type": "literal", "value": "5000000",
                                "datatype": "http://www.w3.org/2001/XMLSchema#decimal"},
                        "ccy": {"type": "literal", "value": "CNY"},
                    }
                ],
            ),
        )
    )
    c = OntopClient(ENDPOINT)
    try:
        result = await c.query("SELECT ?cap ?ccy WHERE {} LIMIT 1")
    finally:
        await c.close()

    assert isinstance(result, SPARQLResults)
    assert result.head == ("cap", "ccy")
    assert result.row_count == 1
    assert result.bindings[0]["cap"].value == "5000000"
    assert result.bindings[0]["cap"].datatype == "http://www.w3.org/2001/XMLSchema#decimal"
    assert result.bindings[0]["ccy"].value == "CNY"
    assert result.elapsed_ms >= 0


@pytest.mark.asyncio
@respx.mock
async def test_query_empty_result() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(200, json=_select_response(["x"], []))
    )
    c = OntopClient(ENDPOINT)
    try:
        result = await c.query("SELECT ?x WHERE { }")
    finally:
        await c.close()
    assert result.row_count == 0
    assert result.head == ("x",)


@pytest.mark.asyncio
@respx.mock
async def test_query_to_table() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json=_select_response(
                ["a", "b"],
                [
                    {"a": {"type": "literal", "value": "1"}, "b": {"type": "literal", "value": "x"}},
                    {"a": {"type": "literal", "value": "2"}, "b": {"type": "literal", "value": "y"}},
                ],
            ),
        )
    )
    c = OntopClient(ENDPOINT)
    try:
        result = await c.query("?")
    finally:
        await c.close()
    table = result.to_table()
    assert table == [{"a": "1", "b": "x"}, {"a": "2", "b": "y"}]


@pytest.mark.asyncio
@respx.mock
async def test_query_uri_binding() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json=_select_response(
                ["e"],
                [{"e": {"type": "uri", "value": "http://lanxiang.com/data/enterprise/E001"}}],
            ),
        )
    )
    c = OntopClient(ENDPOINT)
    try:
        result = await c.query("?")
    finally:
        await c.close()
    assert result.bindings[0]["e"].type == "uri"
    assert result.bindings[0]["e"].value == "http://lanxiang.com/data/enterprise/E001"


@pytest.mark.asyncio
@respx.mock
async def test_query_4xx_wrapped() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(400, text="syntax error in SPARQL")
    )
    c = OntopClient(ENDPOINT)
    try:
        with pytest.raises(OntopHTTPError) as exc_info:
            await c.query("SELECT ?x WHERE {")
    finally:
        await c.close()
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
@respx.mock
async def test_query_502_wrapped() -> None:
    respx.post(ENDPOINT).mock(return_value=httpx.Response(502, text="Bad Gateway"))
    c = OntopClient(ENDPOINT)
    try:
        with pytest.raises(OntopHTTPError) as exc_info:
            await c.query("SELECT ?x WHERE {}")
    finally:
        await c.close()
    assert exc_info.value.status_code == 502


@pytest.mark.asyncio
@respx.mock
async def test_query_network_error_wrapped() -> None:
    respx.post(ENDPOINT).mock(side_effect=httpx.ConnectError("connection refused"))
    c = OntopClient(ENDPOINT)
    try:
        with pytest.raises(OntopNetworkError, match="request failed"):
            await c.query("?")
    finally:
        await c.close()


@pytest.mark.asyncio
@respx.mock
async def test_query_timeout_wrapped() -> None:
    respx.post(ENDPOINT).mock(side_effect=httpx.TimeoutException("timed out"))
    c = OntopClient(ENDPOINT)
    try:
        with pytest.raises(OntopNetworkError, match="timeout"):
            await c.query("?")
    finally:
        await c.close()


@pytest.mark.asyncio
@respx.mock
async def test_query_invalid_json_wrapped() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(200, text="not json at all")
    )
    c = OntopClient(ENDPOINT)
    try:
        with pytest.raises(OntopResponseError, match="non-JSON"):
            await c.query("?")
    finally:
        await c.close()


@pytest.mark.asyncio
async def test_query_empty_rejected() -> None:
    c = OntopClient(ENDPOINT)
    try:
        with pytest.raises(ValueError, match="不能为空"):
            await c.query("")
    finally:
        await c.close()


@pytest.mark.asyncio
@respx.mock
async def test_query_form_encoded_payload() -> None:
    """Ontop 1.1 Protocol 走 form-urlencoded query 字段。"""
    captured: dict = {}

    def _capture(request: httpx.Request) -> httpx.Response:
        captured["body"] = request.content.decode()
        captured["content_type"] = request.headers.get("content-type", "")
        captured["accept"] = request.headers.get("accept", "")
        return httpx.Response(200, json=_select_response([], []))

    respx.post(ENDPOINT).mock(side_effect=_capture)
    c = OntopClient(ENDPOINT)
    try:
        await c.query("ASK { ?s ?p ?o }")
    finally:
        await c.close()
    assert "query=ASK" in captured["body"]
    assert "x-www-form-urlencoded" in captured["content_type"]
    assert "sparql-results+json" in captured["accept"]


# ============================================================================
# ask()
# ============================================================================

@pytest.mark.asyncio
@respx.mock
async def test_ask_true() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(200, json={"head": {}, "boolean": True})
    )
    c = OntopClient(ENDPOINT)
    try:
        result = await c.ask("ASK { ?s ?p ?o }")
    finally:
        await c.close()
    assert result is True


@pytest.mark.asyncio
@respx.mock
async def test_ask_false() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(200, json={"head": {}, "boolean": False})
    )
    c = OntopClient(ENDPOINT)
    try:
        result = await c.ask("ASK { }")
    finally:
        await c.close()
    assert result is False


@pytest.mark.asyncio
@respx.mock
async def test_ask_missing_boolean_errors() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(200, json={"head": {}})
    )
    c = OntopClient(ENDPOINT)
    try:
        with pytest.raises(OntopResponseError, match="missing 'boolean'"):
            await c.ask("ASK { }")
    finally:
        await c.close()


# ============================================================================
# Binding 单元
# ============================================================================

class TestBinding:
    def test_from_json_uri(self) -> None:
        b = Binding.from_json({"type": "uri", "value": "http://x/Y"})
        assert b.type == "uri"
        assert b.value == "http://x/Y"
        assert b.datatype is None

    def test_from_json_typed_literal(self) -> None:
        b = Binding.from_json({
            "type": "literal", "value": "5000",
            "datatype": "http://www.w3.org/2001/XMLSchema#decimal",
        })
        assert b.type == "literal"
        assert b.datatype == "http://www.w3.org/2001/XMLSchema#decimal"

    def test_from_json_with_lang(self) -> None:
        b = Binding.from_json({
            "type": "literal", "value": "蓝象", "xml:lang": "zh",
        })
        assert b.lang == "zh"

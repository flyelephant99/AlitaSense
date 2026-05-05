"""M1.13 SPARQL Generator 测试 (mock LLM)。"""

from __future__ import annotations

from typing import Any, Sequence

import pytest

from alita_sense.llm.fewshot import FewShotEntry, FewShotLibrary
from alita_sense.llm.provider import (
    ClarifyOption,
    Example,
    GenerationResult,
    LLMResponseError,
    LLMUsage,
)
from alita_sense.sparql.generator import (
    SPARQLGenerationError,
    SPARQLGenerator,
    looks_like_sparql,
)
from alita_sense.sparql.prompt_template import (
    SPARQL_SYSTEM_PROMPT,
    build_sparql_user_prompt,
)


# ============================================================================
# looks_like_sparql 形态校验
# ============================================================================

class TestLooksLikeSparql:
    def test_select_with_where(self) -> None:
        ok, _ = looks_like_sparql("PREFIX : <x> SELECT ?s WHERE { ?s a :Foo }")
        assert ok

    def test_ask_without_where(self) -> None:
        ok, _ = looks_like_sparql("ASK { ?s ?p ?o }")
        assert ok

    def test_construct_with_where(self) -> None:
        ok, _ = looks_like_sparql(
            "CONSTRUCT { ?s a :X } WHERE { ?s a :Y }"
        )
        assert ok

    def test_describe_with_where(self) -> None:
        ok, _ = looks_like_sparql("DESCRIBE ?x WHERE { ?x a :Y }")
        assert ok

    def test_empty_rejected(self) -> None:
        ok, msg = looks_like_sparql("")
        assert not ok
        assert msg and "empty" in msg

    def test_no_verb_rejected(self) -> None:
        ok, msg = looks_like_sparql("PREFIX : <x>\nthis is not a query")
        assert not ok
        assert msg and "verb" in msg

    def test_select_without_where_rejected(self) -> None:
        ok, msg = looks_like_sparql("SELECT ?x")
        assert not ok
        assert "WHERE" in (msg or "")

    def test_pure_prose_rejected(self) -> None:
        ok, _ = looks_like_sparql("Sure, here is what I think...")
        assert not ok


# ============================================================================
# Mock provider — 满足 LLMProvider Protocol
# ============================================================================

class _MockProvider:
    name = "mock"
    model = "mock-1"

    def __init__(
        self,
        sparql_to_return: str = "PREFIX : <x> SELECT * WHERE { ?s ?p ?o } LIMIT 1",
        *,
        raise_exc: Exception | None = None,
    ):
        self._return = sparql_to_return
        self._raise = raise_exc
        self.last_call: dict[str, Any] | None = None

    async def generate_sparql(
        self, question: str, schema: str, examples: Sequence[Example]
    ) -> GenerationResult:
        if self._raise:
            raise self._raise
        self.last_call = {"question": question, "schema": schema, "examples": list(examples)}
        return GenerationResult(
            text=self._return,
            usage=LLMUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150, model="mock-1"),
        )

    async def generate_clarification(
        self, question: str, ambiguity: str, max_options: int = 3
    ) -> Sequence[ClarifyOption]:
        return []


# ============================================================================
# Fixtures
# ============================================================================

@pytest.fixture
def small_library() -> FewShotLibrary:
    return FewShotLibrary([
        FewShotEntry(
            id="ex_a", tier="basic", intent="attribute_query",
            tags=["basic-attr"], question="蓝象注册资本", sparql="PREFIX : <x> SELECT ?cap WHERE { }",
        ),
        FewShotEntry(
            id="ex_b", tier="intermediate", intent="count_filter",
            tags=["count"], question="股东数量", sparql="PREFIX : <x> SELECT (COUNT(?s) AS ?n) WHERE { }",
        ),
        FewShotEntry(
            id="ex_c", tier="advanced", intent="multihop",
            tags=["chain"], question="二级股东", sparql="PREFIX : <x> SELECT ?s WHERE { ?e :p/:p ?s }",
        ),
    ])


# ============================================================================
# SPARQLGenerator
# ============================================================================

@pytest.mark.asyncio
async def test_generator_happy_path(small_library: FewShotLibrary) -> None:
    provider = _MockProvider(
        sparql_to_return="PREFIX : <http://x/> SELECT ?cap WHERE { ?e :cap ?cap } LIMIT 1"
    )
    gen = SPARQLGenerator(provider=provider, schema_summary="# schema", library=small_library)
    result = await gen.generate("蓝象注册资本是多少")
    assert "SELECT" in result.text
    assert "WHERE" in result.text
    assert result.usage.model == "mock-1"


@pytest.mark.asyncio
async def test_generator_passes_schema_to_provider(small_library: FewShotLibrary) -> None:
    provider = _MockProvider(sparql_to_return="SELECT * WHERE { }")
    gen = SPARQLGenerator(
        provider=provider,
        schema_summary="THIS_IS_THE_SCHEMA_HEADER",
        library=small_library,
    )
    await gen.generate("test q")
    assert provider.last_call is not None
    assert provider.last_call["schema"] == "THIS_IS_THE_SCHEMA_HEADER"


@pytest.mark.asyncio
async def test_generator_selects_examples_by_intent(small_library: FewShotLibrary) -> None:
    """intent_hint 应当导致命中示例优先注入。"""
    provider = _MockProvider(sparql_to_return="SELECT * WHERE { }")
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=small_library)
    await gen.generate("counting", intent_hint="count_filter", k=1)
    examples = provider.last_call["examples"]
    assert len(examples) == 1
    assert "COUNT" in examples[0].sparql


@pytest.mark.asyncio
async def test_generator_raises_on_invalid_sparql(small_library: FewShotLibrary) -> None:
    provider = _MockProvider(sparql_to_return="Sure, here's the SPARQL you asked for.")
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=small_library)
    with pytest.raises(SPARQLGenerationError, match="not valid-shaped"):
        await gen.generate("test")


@pytest.mark.asyncio
async def test_generator_raises_on_empty_response(small_library: FewShotLibrary) -> None:
    provider = _MockProvider(sparql_to_return="")
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=small_library)
    with pytest.raises(SPARQLGenerationError):
        await gen.generate("test")


@pytest.mark.asyncio
async def test_generator_propagates_llm_error(small_library: FewShotLibrary) -> None:
    """provider 抛 LLMResponseError 时应原样上抛，不被吞。"""
    provider = _MockProvider(raise_exc=LLMResponseError("rate limited"))
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=small_library)
    with pytest.raises(LLMResponseError, match="rate limited"):
        await gen.generate("test")


@pytest.mark.asyncio
async def test_generator_empty_question_rejected(small_library: FewShotLibrary) -> None:
    provider = _MockProvider()
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=small_library)
    with pytest.raises(ValueError, match="question"):
        await gen.generate("")


def test_generator_empty_schema_rejected(small_library: FewShotLibrary) -> None:
    provider = _MockProvider()
    with pytest.raises(ValueError, match="schema_summary"):
        SPARQLGenerator(provider=provider, schema_summary="", library=small_library)


@pytest.mark.asyncio
async def test_generator_k_caps_examples(small_library: FewShotLibrary) -> None:
    provider = _MockProvider(sparql_to_return="SELECT * WHERE { }")
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=small_library)
    await gen.generate("any", k=2)
    assert len(provider.last_call["examples"]) <= 2


@pytest.mark.asyncio
async def test_generator_prefer_tags_passed(small_library: FewShotLibrary) -> None:
    """prefer_tags 应当影响示例排序（M1.12 select 行为）。"""
    provider = _MockProvider(sparql_to_return="SELECT * WHERE { }")
    gen = SPARQLGenerator(provider=provider, schema_summary="x", library=small_library)
    await gen.generate("foo", k=3, prefer_tags={"chain"})
    # 没有 intent_hint 时所有示例都进 candidate；有 prefer_tags 影响 ordering
    examples = provider.last_call["examples"]
    assert len(examples) == 3


# ============================================================================
# Prompt template 解耦校验
# ============================================================================

class TestPromptTemplate:
    def test_user_prompt_includes_question(self) -> None:
        p = build_sparql_user_prompt("蓝象的注册资本", "schema X", [])
        assert "蓝象的注册资本" in p

    def test_user_prompt_includes_schema(self) -> None:
        p = build_sparql_user_prompt("q", "MY_SCHEMA_BLOCK", [])
        assert "MY_SCHEMA_BLOCK" in p

    def test_user_prompt_includes_each_example(self) -> None:
        examples = [
            Example(question="Q1", sparql="S1", note="basic"),
            Example(question="Q2", sparql="S2", note="advanced"),
        ]
        p = build_sparql_user_prompt("user q", "schema", examples)
        assert "Example 1" in p and "Example 2" in p
        assert "Q1" in p and "Q2" in p
        assert "S1" in p and "S2" in p

    def test_user_prompt_no_schema_omitted(self) -> None:
        p = build_sparql_user_prompt("q", "", [])
        assert "Ontology Schema" not in p
        assert "q" in p

    def test_system_prompt_mentions_owl_ql(self) -> None:
        assert "OWL 2 QL" in SPARQL_SYSTEM_PROMPT
        assert "SPARQL" in SPARQL_SYSTEM_PROMPT

    def test_system_prompt_warns_on_history_link(self) -> None:
        """系统 prompt 要明确 history 类属性走 linker (避免 LLM 直接挂 :Enterprise.regist_capital)。"""
        assert "history" in SPARQL_SYSTEM_PROMPT.lower() or "hasHistory" in SPARQL_SYSTEM_PROMPT

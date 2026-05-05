"""M1.12 Few-shot Library 测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from alita_sense.llm.fewshot import FewShotEntry, FewShotLibrary
from alita_sense.llm.provider import Example

EXAMPLES_DIR = Path(__file__).resolve().parents[4] / "ontology" / "examples" / "business"


# ============================================================================
# 真实示例库
# ============================================================================

@pytest.mark.skipif(not EXAMPLES_DIR.exists(), reason="examples dir 未就位")
class TestRealLibrary:
    @pytest.fixture(scope="class")
    def lib(self):  # type: ignore[no-untyped-def]
        return FewShotLibrary.from_dir(EXAMPLES_DIR)

    def test_loads_entries(self, lib: FewShotLibrary) -> None:
        assert len(lib) >= 5, "M1.12 acceptance: ≥ 5 examples"

    def test_unique_ids(self, lib: FewShotLibrary) -> None:
        ids = [e.id for e in lib]
        assert len(ids) == len(set(ids))

    def test_covers_basic_attribute(self, lib: FewShotLibrary) -> None:
        """覆盖 basic 属性查询（acceptance 必有）。"""
        basic = lib.filter(intent="attribute_query")
        assert len(basic) >= 1

    def test_covers_aggregate(self, lib: FewShotLibrary) -> None:
        """覆盖聚合（count / top_n）。"""
        agg_intents = {"count_filter", "top_n", "outbound_summary"}
        match = [e for e in lib if e.intent in agg_intents]
        assert len(match) >= 1, "至少 1 条聚合示例"

    def test_covers_multihop(self, lib: FewShotLibrary) -> None:
        """覆盖多跳（acceptance 必有）。"""
        multi = lib.filter(tags={"multihop-2"})
        assert len(multi) >= 1, "至少 1 条多跳示例"

    def test_three_tiers_present(self, lib: FewShotLibrary) -> None:
        tiers = {e.tier for e in lib}
        assert {"basic", "intermediate", "advanced"} <= tiers

    def test_each_sparql_has_prefix(self, lib: FewShotLibrary) -> None:
        """每个示例 SPARQL 都应有 PREFIX 声明（M1.13 prompt injection 时不会孤立）。"""
        for e in lib:
            assert "PREFIX" in e.sparql, f"{e.id} missing PREFIX"

    def test_each_sparql_uses_default_namespace(self, lib: FewShotLibrary) -> None:
        """所有示例都用蓝象 TBox 默认 namespace。"""
        for e in lib:
            assert "ontofly.dev/ontology" in e.sparql, f"{e.id} not using lanxiang namespace"

    def test_to_example_yields_provider_compatible(self, lib: FewShotLibrary) -> None:
        """转换后是 LLMProvider.Example，能直接喂给 generate_sparql。"""
        sample = lib.entries[0].to_example()
        assert isinstance(sample, Example)
        assert sample.question
        assert sample.sparql


# ============================================================================
# 选择 / 筛选
# ============================================================================

def _make_lib(entries_data: list[dict]) -> FewShotLibrary:
    return FewShotLibrary([FewShotEntry.model_validate(d) for d in entries_data])


def test_filter_by_intent() -> None:
    lib = _make_lib([
        {"id": "a", "tier": "basic", "intent": "attr", "tags": [], "question": "q1", "sparql": "s1"},
        {"id": "b", "tier": "basic", "intent": "count", "tags": [], "question": "q2", "sparql": "s2"},
        {"id": "c", "tier": "advanced", "intent": "attr", "tags": [], "question": "q3", "sparql": "s3"},
    ])
    out = lib.filter(intent="attr")
    assert {e.id for e in out} == {"a", "c"}


def test_filter_by_tier() -> None:
    lib = _make_lib([
        {"id": "a", "tier": "basic", "intent": "x", "tags": [], "question": "", "sparql": ""},
        {"id": "b", "tier": "advanced", "intent": "x", "tags": [], "question": "", "sparql": ""},
    ])
    assert {e.id for e in lib.filter(tier="basic")} == {"a"}


def test_filter_by_tags_subset() -> None:
    lib = _make_lib([
        {"id": "a", "tier": "basic", "intent": "x", "tags": ["multihop-2", "shareholder"], "question": "", "sparql": ""},
        {"id": "b", "tier": "basic", "intent": "x", "tags": ["multihop-2"], "question": "", "sparql": ""},
        {"id": "c", "tier": "basic", "intent": "x", "tags": ["sort"], "question": "", "sparql": ""},
    ])
    out = lib.filter(tags={"multihop-2"})
    assert {e.id for e in out} == {"a", "b"}


def test_select_prefers_intent_match() -> None:
    lib = _make_lib([
        {"id": "a", "tier": "basic", "intent": "x", "tags": [], "question": "", "sparql": ""},
        {"id": "b", "tier": "basic", "intent": "y", "tags": [], "question": "", "sparql": ""},
        {"id": "c", "tier": "basic", "intent": "x", "tags": [], "question": "", "sparql": ""},
    ])
    out = lib.select(intent="x", k=2)
    assert {e.id for e in out} == {"a", "c"}


def test_select_pads_with_others_when_short() -> None:
    """匹配不足 k 时应用其他示例补齐。"""
    lib = _make_lib([
        {"id": "a", "tier": "basic", "intent": "x", "tags": [], "question": "", "sparql": ""},
        {"id": "b", "tier": "basic", "intent": "y", "tags": [], "question": "", "sparql": ""},
    ])
    out = lib.select(intent="x", k=3)
    assert len(out) == 2  # 一共就 2 条；intent="x" 1 条 + others 1 条


def test_select_prefer_tags_orders() -> None:
    lib = _make_lib([
        {"id": "a", "tier": "basic", "intent": "x", "tags": ["t1"],         "question": "", "sparql": ""},
        {"id": "b", "tier": "basic", "intent": "x", "tags": ["t1", "t2"],   "question": "", "sparql": ""},
        {"id": "c", "tier": "basic", "intent": "x", "tags": [],             "question": "", "sparql": ""},
    ])
    out = lib.select(intent="x", k=3, prefer_tags={"t1", "t2"})
    # b 命中 2 个 tag → 应在前
    assert out[0].id == "b"


def test_by_id() -> None:
    lib = _make_lib([
        {"id": "alpha", "tier": "basic", "intent": "x", "tags": [], "question": "", "sparql": ""},
    ])
    assert lib.by_id("alpha").id == "alpha"
    with pytest.raises(KeyError):
        lib.by_id("missing")


def test_to_examples() -> None:
    lib = _make_lib([
        {"id": "a", "tier": "basic", "intent": "x", "tags": [], "question": "Q1", "sparql": "S1", "rationale": "R1"},
    ])
    examples = lib.to_examples(lib.entries)
    assert len(examples) == 1
    assert isinstance(examples[0], Example)
    assert examples[0].question == "Q1"
    assert examples[0].sparql == "S1"
    assert "R1" in (examples[0].note or "")


# ============================================================================
# 加载与错误处理
# ============================================================================

def test_duplicate_id_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        _make_lib([
            {"id": "x", "tier": "basic", "intent": "y", "tags": [], "question": "", "sparql": ""},
            {"id": "x", "tier": "basic", "intent": "y", "tags": [], "question": "", "sparql": ""},
        ])


def test_from_dir_not_exist() -> None:
    with pytest.raises(FileNotFoundError):
        FewShotLibrary.from_dir("/no/such/path")


def test_from_file_bad_json(tmp_path: Path) -> None:
    f = tmp_path / "bad.jsonl"
    f.write_text("not a json line\n", encoding="utf-8")
    with pytest.raises(ValueError, match="bad JSON"):
        FewShotLibrary.from_file(f)


def test_from_file_schema_mismatch(tmp_path: Path) -> None:
    f = tmp_path / "bad.jsonl"
    f.write_text(json.dumps({"id": "a"}) + "\n", encoding="utf-8")  # 缺必填字段
    with pytest.raises(ValueError, match="schema mismatch"):
        FewShotLibrary.from_file(f)


def test_from_file_skips_blank_and_comments(tmp_path: Path) -> None:
    f = tmp_path / "ok.jsonl"
    f.write_text(
        "\n"
        "// 这是注释\n"
        + json.dumps({
            "id": "a", "tier": "basic", "intent": "x",
            "tags": [], "question": "Q", "sparql": "S",
        }) + "\n"
        + "\n",
        encoding="utf-8",
    )
    lib = FewShotLibrary.from_file(f)
    assert len(lib) == 1

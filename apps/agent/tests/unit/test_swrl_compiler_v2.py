"""M-OBAC2.4 · swrl_compiler v2 enhancements 测试。

覆盖：
  - compile_predicate_with_closure: 子属性 UNION expansion
  - cache hit / 不带 fingerprint 不缓存
  - compile_deny_pattern: arity-2 head, arity-1 head, 无匹配时 empty
  - load_closure_json / load_fingerprint
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from alita_sense.obac.model import OBACLibrary, OBACMetadata, PredicateFunction
from alita_sense.obac.swrl_compiler import (
    cache_clear,
    cache_size,
    compile_deny_pattern,
    compile_predicate,
    compile_predicate_with_closure,
    load_closure_json,
    load_fingerprint,
)

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_YAML = REPO_ROOT / "tests" / "obac_predicate_functions_builtin_v3.yaml"
CLOSURE_PATH = REPO_ROOT / "ontology" / "derived" / "l4_subprop_closure.json"
FP_PATH = REPO_ROOT / "ontology" / "derived" / "policy_fingerprint.txt"


# ============================================================================
# Helpers · 合成 library
# ============================================================================


def _make_lib(predicates: list[PredicateFunction]) -> OBACLibrary:
    return OBACLibrary(
        predicates=predicates,
        metadata=OBACMetadata(
            spec_id="t", spec_version="v1", generated_at="x",
            namespace="http://test/obac#", source_doc="", changelog="",
        ),
    )


def _pf(
    pid: str, name: str, layer: str, syntax: str, source_code: str,
    *, status: str = "active",
) -> PredicateFunction:
    return PredicateFunction(
        id=pid, name=name, alias="", layer=layer, syntax=syntax,
        language="SWRL" if syntax == "owl_swrl" else "OWL2",
        version="1.0", status=status, entrypoint=f"lx:{name}",
        summary="", source_code=source_code, scopes=(),
    )


@pytest.fixture(autouse=True)
def _isolate_cache() -> None:
    """Each test starts with empty cache."""
    cache_clear()


# ============================================================================
# 子属性闭包 expansion
# ============================================================================


def test_closure_expands_canview_to_include_canedit() -> None:
    """canView with closure {canEdit: [canView]} → UNION 含 canEdit body。"""
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
        _pf("L4-E", "canEdit", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) ^ status(?r, \"active\") -> canEdit(?p, ?r)"),
    ])
    closure = {"canEdit": ["canView"]}
    cp = compile_predicate_with_closure(lib, "canView", closure=closure)
    assert "canView" in cp.expansion_trace[0] or "verb=canView" in cp.pattern
    assert "verb=canEdit" in cp.pattern
    # 两条规则的关键谓词都应在 used_predicates
    assert "isOwnerOf" in cp.used_predicates
    assert "status" in cp.used_predicates


def test_closure_skips_disabled_subordinate() -> None:
    """closure 含 disabled 谓词时默认不进 UNION。"""
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
        _pf("L4-E", "canEdit", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) ^ status(?r, \"active\") -> canEdit(?p, ?r)",
            status="disabled"),
    ])
    closure = {"canEdit": ["canView"]}
    cp = compile_predicate_with_closure(lib, "canView", closure=closure)
    assert "verb=canEdit" not in cp.pattern
    assert "status" not in cp.used_predicates


def test_closure_include_disabled_when_requested() -> None:
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
        _pf("L4-E", "canEdit", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) ^ status(?r, \"active\") -> canEdit(?p, ?r)",
            status="disabled"),
    ])
    closure = {"canEdit": ["canView"]}
    cp = compile_predicate_with_closure(
        lib, "canView", closure=closure, include_disabled=True,
    )
    assert "verb=canEdit" in cp.pattern


def test_closure_empty_falls_back_to_plain_compile() -> None:
    """target 没有任何子属性 → 退化为 compile_predicate。"""
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
    ])
    cp_with = compile_predicate_with_closure(lib, "canView", closure={})
    cp_plain = compile_predicate(lib, "canView")
    # 两者 pattern 等价（plain compile 不带 verb= 注释）
    assert "isOwnerOf" in cp_with.pattern
    assert cp_with.pattern.count("UNION") == cp_plain.pattern.count("UNION")


# ============================================================================
# 缓存
# ============================================================================


def test_cache_hit_with_fingerprint() -> None:
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
    ])
    fp = "sha256:test123"
    cp1 = compile_predicate_with_closure(lib, "canView", closure={}, fingerprint=fp)
    assert cache_size() == 1
    cp2 = compile_predicate_with_closure(lib, "canView", closure={}, fingerprint=fp)
    assert cache_size() == 1
    assert cp1 is cp2  # exact same object → cache hit


def test_no_cache_without_fingerprint() -> None:
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
    ])
    cp1 = compile_predicate_with_closure(lib, "canView", closure={})
    cp2 = compile_predicate_with_closure(lib, "canView", closure={})
    assert cache_size() == 0
    assert cp1 is not cp2  # fresh compile each call


def test_cache_distinguishes_targets() -> None:
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
        _pf("L4-E", "canEdit", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) ^ status(?r, \"active\") -> canEdit(?p, ?r)"),
    ])
    fp = "sha256:t"
    compile_predicate_with_closure(lib, "canView", closure={}, fingerprint=fp)
    compile_predicate_with_closure(lib, "canEdit", closure={}, fingerprint=fp)
    assert cache_size() == 2


def test_cache_distinguishes_closure() -> None:
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
    ])
    fp = "sha256:t"
    compile_predicate_with_closure(lib, "canView", closure={}, fingerprint=fp)
    compile_predicate_with_closure(
        lib, "canView", closure={"canEdit": ["canView"]}, fingerprint=fp,
    )
    assert cache_size() == 2


# ============================================================================
# Deny pattern
# ============================================================================


def test_deny_arity2_emits_filter_not_exists() -> None:
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
    ])
    deny = [
        {
            "id": "DENY-X",
            "summary": "test",
            "applies_to": "canView",
            "rule": "hasRole(?p, :TempRole) -> denyView(?p, ?r)",
        }
    ]
    out = compile_deny_pattern(deny, "canView", lib)
    assert "FILTER NOT EXISTS" in out
    assert "DENY-X" in out
    assert "hasRole" in out
    assert "?agent" in out  # subject_var


def test_deny_arity1_only_subject_bound() -> None:
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
    ])
    deny = [
        {
            "id": "DENY-A1",
            "summary": "agent-only",
            "applies_to": "canView",
            "rule": "hasRole(?a, :BadRole) -> denyView(?a)",
        }
    ]
    out = compile_deny_pattern(deny, "canView", lib)
    assert "FILTER NOT EXISTS" in out
    assert "?agent" in out
    # arity-1: ?resource 不应出现在 body
    assert "?resource" not in out


def test_deny_no_matching_returns_empty() -> None:
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
    ])
    deny = [
        {
            "id": "DENY-X",
            "summary": "test",
            "applies_to": "canEdit",
            "rule": "hasRole(?p, :TempRole) -> denyEdit(?p, ?r)",
        }
    ]
    out = compile_deny_pattern(deny, "canView", lib)
    assert out == ""


def test_deny_class_membership_atom_emitted_as_rdftype() -> None:
    """SWRL 单参类成员 :SalaryRecord(?r) → SPARQL ?resource a <SalaryRecord>。"""
    lib = _make_lib([
        _pf("L4-V", "canView", "L4", "owl_swrl",
            "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
    ])
    deny = [
        {
            "id": "DENY-CLASS",
            "summary": "class-membership",
            "applies_to": "canView",
            "rule": ":Sensitive(?r) -> denyView(?p, ?r)",
        }
    ]
    out = compile_deny_pattern(deny, "canView", lib)
    assert "rdf-syntax-ns#type" in out
    assert "Sensitive" in out


# ============================================================================
# 真实 YAML 端到端
# ============================================================================


@pytest.mark.skipif(not REAL_YAML.exists(), reason="real OBAC YAML 不在")
@pytest.mark.skipif(
    not CLOSURE_PATH.exists(),
    reason="closure JSON 不在 (run: make lint-obac)",
)
def test_real_yaml_canview_closure_includes_v2_subverbs() -> None:
    """跑过 lint 后的真实数据：canView 的 closure UNION 必含 canEdit/canDelete/canExport/canSubscribe。"""
    from alita_sense.obac.yaml_loader import load_obac_library
    lib = load_obac_library(REAL_YAML)
    closure = load_closure_json(CLOSURE_PATH)
    fp = load_fingerprint(FP_PATH) if FP_PATH.exists() else None
    cp = compile_predicate_with_closure(lib, "canView", closure=closure, fingerprint=fp)
    for v in ("canView", "canEdit", "canDelete", "canExport", "canSubscribe"):
        assert f"verb={v}" in cp.pattern, f"missing branch verb={v}"


@pytest.mark.skipif(not REAL_YAML.exists(), reason="real OBAC YAML 不在")
def test_real_yaml_deny_canview_works() -> None:
    """真实 deny_rules 中 DENY-01 (canView) 能成功发射 FILTER NOT EXISTS。"""
    from alita_sense.obac.yaml_loader import load_obac_library
    lib = load_obac_library(REAL_YAML)
    deny_rules = yaml.safe_load(REAL_YAML.read_text("utf-8")).get("deny_rules", [])
    out = compile_deny_pattern(deny_rules, "canView", lib)
    assert "DENY-01" in out
    assert "FILTER NOT EXISTS" in out
    assert "SalaryRecord" in out

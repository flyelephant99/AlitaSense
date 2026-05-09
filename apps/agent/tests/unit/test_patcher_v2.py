"""M-OBAC2.5 · patcher v2 增强测试。

覆盖：
  - permission_verbs 列表 + combinator AND/OR
  - closure 集成（自动 UNION 子属性）
  - deny_rules 集成（FILTER NOT EXISTS）
  - agent_iri_whitelist 校验（spec §5.6 关后门）
  - PatchResult chain_detail 含 fingerprint / library_version / active_l4_count
  - inject_ownership 已彻底删除（v1 兼容性 break）
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from alita_sense.obac.swrl_compiler import cache_clear, load_closure_json, load_fingerprint
from alita_sense.obac.yaml_loader import load_obac_library
from alita_sense.sparql.patcher import PatchError, PatchResult, patch_sparql

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_YAML = REPO_ROOT / "tests" / "obac_predicate_functions_builtin_v3.yaml"
CLOSURE_PATH = REPO_ROOT / "ontology" / "derived" / "l4_subprop_closure.json"
FP_PATH = REPO_ROOT / "ontology" / "derived" / "policy_fingerprint.txt"

BASE_SPARQL = """PREFIX : <http://lanxiang.com/obac/ontology/v1#>
SELECT ?e ?cap WHERE {
  ?e a :Enterprise .
  ?e :name ?cap .
}"""


@pytest.fixture(autouse=True)
def _reset_cache() -> None:
    cache_clear()


@pytest.fixture
def real_lib():  # type: ignore[no-untyped-def]
    return load_obac_library(REAL_YAML)


@pytest.fixture
def real_closure():  # type: ignore[no-untyped-def]
    if not CLOSURE_PATH.exists():
        pytest.skip("run `make lint-obac` first to produce closure JSON")
    return load_closure_json(CLOSURE_PATH)


@pytest.fixture
def real_deny_rules():  # type: ignore[no-untyped-def]
    return yaml.safe_load(REAL_YAML.read_text("utf-8")).get("deny_rules", [])


@pytest.fixture
def real_fp():  # type: ignore[no-untyped-def]
    return load_fingerprint(FP_PATH) if FP_PATH.exists() else None


# ============================================================================
# 多动词 + combinator
# ============================================================================


def test_single_verb_string_works(real_lib) -> None:  # type: ignore[no-untyped-def]
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs="canView", agent_iri="http://x/u1", resource_var="e",
    )
    assert isinstance(res, PatchResult)
    assert res.permission_verbs == ("canView",)
    assert res.combinator == "AND"


def test_multi_verb_and(real_lib) -> None:  # type: ignore[no-untyped-def]
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs=["canView", "canEdit"],
        combinator="AND",
        agent_iri="http://x/u1", resource_var="e",
    )
    assert res.permission_verbs == ("canView", "canEdit")
    # AND 模式：两个 pattern 直接拼接，不用 UNION 包裹整体
    assert "OBAC injected: canView+canEdit (AND)" in res.sparql


def test_multi_verb_or_uses_union(real_lib) -> None:  # type: ignore[no-untyped-def]
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs=["canView", "canEdit"],
        combinator="OR",
        agent_iri="http://x/u1", resource_var="e",
    )
    assert res.combinator == "OR"
    assert "OBAC injected: canView+canEdit (OR)" in res.sparql
    # OR 模式注入了 UNION
    assert "UNION" in res.sparql


def test_invalid_combinator_rejected(real_lib) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(PatchError, match="combinator"):
        patch_sparql(
            BASE_SPARQL, library=real_lib,
            permission_verbs="canView", combinator="XOR",
            agent_iri="http://x/u1", resource_var="e",
        )


def test_empty_verbs_rejected(real_lib) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(PatchError, match="empty"):
        patch_sparql(
            BASE_SPARQL, library=real_lib,
            permission_verbs=[], agent_iri="http://x/u1", resource_var="e",
        )


# ============================================================================
# Closure 集成
# ============================================================================


def test_closure_integration_expands_canview(real_lib, real_closure) -> None:  # type: ignore[no-untyped-def]
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs="canView", agent_iri="http://x/u1", resource_var="e",
        closure=real_closure,
    )
    assert res.closure_used
    # closure 展开后，canView 注入产物应含子属性 verb 注释
    for v in ("canView", "canEdit", "canDelete", "canExport", "canSubscribe"):
        assert f"verb={v}" in res.sparql, f"missing branch verb={v}"


def test_no_closure_means_plain_compile(real_lib) -> None:  # type: ignore[no-untyped-def]
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs="canView", agent_iri="http://x/u1", resource_var="e",
    )
    assert not res.closure_used
    # 不带 closure 时不应有 verb= 注释
    assert "verb=canEdit" not in res.sparql


# ============================================================================
# Deny rules 集成
# ============================================================================


def test_deny_rules_emit_filter_not_exists(real_lib, real_deny_rules) -> None:  # type: ignore[no-untyped-def]
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs="canView", agent_iri="http://x/u1", resource_var="e",
        deny_rules=real_deny_rules,
    )
    assert "FILTER NOT EXISTS" in res.sparql
    assert "DENY-01" in res.sparql
    assert "DENY-01" in res.deny_rules_applied


def test_deny_only_for_matching_verb(real_lib, real_deny_rules) -> None:  # type: ignore[no-untyped-def]
    """canEdit 没有匹配的 deny rule → 无 FILTER NOT EXISTS。"""
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs="canEdit", agent_iri="http://x/u1", resource_var="e",
        deny_rules=real_deny_rules,
    )
    assert "FILTER NOT EXISTS" not in res.sparql
    assert res.deny_rules_applied == ()


# ============================================================================
# IRI 校验（spec §5.6 关后门）
# ============================================================================


def test_iri_whitelist_blocks_unknown_agent(real_lib) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(PatchError, match="not in whitelist"):
        patch_sparql(
            BASE_SPARQL, library=real_lib,
            permission_verbs="canView", agent_iri="http://evil/x", resource_var="e",
            agent_iri_whitelist=frozenset({"http://x/u1", "http://x/u2"}),
        )


def test_iri_whitelist_allows_known_agent(real_lib) -> None:  # type: ignore[no-untyped-def]
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs="canView", agent_iri="http://x/u1", resource_var="e",
        agent_iri_whitelist=frozenset({"http://x/u1"}),
    )
    assert res.agent_iri == "http://x/u1"


def test_iri_whitelist_none_skips_check(real_lib) -> None:  # type: ignore[no-untyped-def]
    """whitelist=None 时不校验（向后兼容）。"""
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs="canView", agent_iri="http://random/whatever", resource_var="e",
    )
    assert res.agent_iri == "http://random/whatever"


def test_iri_whitelist_empty_blocks_all(real_lib) -> None:  # type: ignore[no-untyped-def]
    """空 whitelist 拒所有 IRI。"""
    with pytest.raises(PatchError):
        patch_sparql(
            BASE_SPARQL, library=real_lib,
            permission_verbs="canView", agent_iri="http://x/u1", resource_var="e",
            agent_iri_whitelist=frozenset(),
        )


# ============================================================================
# Fingerprint / 元数据 chain_detail
# ============================================================================


def test_chain_detail_carries_v2_metadata(real_lib, real_closure, real_deny_rules, real_fp) -> None:  # type: ignore[no-untyped-def]
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs="canView", agent_iri="http://x/u1", resource_var="e",
        closure=real_closure, deny_rules=real_deny_rules,
        policy_fingerprint=real_fp,
    )
    detail = res.chain_detail()
    # v2 字段
    assert detail["combinator"] == "AND"
    assert detail["closure_used"] is True
    assert detail["library_version"] == "v3.1"
    assert detail["active_l4_count"] == 8  # spec.obac.v2.md §4.1
    assert detail["policy_fingerprint"].startswith("sha256:")
    assert "DENY-01" in detail["deny_rules_applied"]
    # v1 兼容字段
    assert detail["permission_verb"] == "canView"
    assert detail["agent_iri"] == "http://x/u1"


def test_v1_alias_permission_verb_still_works(real_lib) -> None:  # type: ignore[no-untyped-def]
    """PatchResult.permission_verb (单数) 返回 verbs 首项。"""
    res = patch_sparql(
        BASE_SPARQL, library=real_lib,
        permission_verbs=["canView", "canEdit"], agent_iri="http://x/u1", resource_var="e",
    )
    assert res.permission_verb == "canView"


# ============================================================================
# inject_ownership 后门已彻底删除（spec §5.6）
# ============================================================================


def test_inject_ownership_kwarg_no_longer_accepted(real_lib) -> None:  # type: ignore[no-untyped-def]
    """v2 删除 inject_ownership 后门 → 旧调用应当 TypeError。"""
    with pytest.raises(TypeError, match="inject_ownership"):
        patch_sparql(
            BASE_SPARQL, library=real_lib,
            permission_verbs="canView", agent_iri="http://x/u1", resource_var="e",
            inject_ownership=False,  # type: ignore[call-arg]
        )

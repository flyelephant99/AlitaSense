"""M2.09 SPARQL Patcher 测试。"""

from __future__ import annotations

import pytest

from alita_sense.obac.model import OBACLibrary, OBACMetadata, PredicateFunction
from alita_sense.sparql.patcher import (
    PatchError,
    PatchResult,
    patch_sparql,
)


# ============================================================================
# Helpers (合成 OBAC library)
# ============================================================================

def _mk_lib(*pred_specs: tuple[str, str], namespace: str = "http://test/obac#") -> OBACLibrary:
    """快速合成 library。每个 spec = (name, source_code)。"""
    preds = [
        PredicateFunction(
            id=f"X-{i:02d}", name=name, alias="", layer="L4", syntax="owl_swrl",
            language="SWRL", version="1.0", status="active",
            entrypoint=f"lx:{name}", summary="",
            source_code=source, scopes=(),
        )
        for i, (name, source) in enumerate(pred_specs)
    ]
    return OBACLibrary(
        predicates=preds,
        metadata=OBACMetadata(
            spec_id="t", spec_version="v1", generated_at="x",
            namespace=namespace, source_doc="", changelog="",
        ),
    )


def _simple_canview_lib() -> OBACLibrary:
    """canView ← createdBy 的最简 OBAC。"""
    return _mk_lib(
        ("canView", "createdBy(?r, ?p) -> canView(?p, ?r)"),
    )


# ============================================================================
# 基础注入
# ============================================================================

class TestBasicInjection:
    def test_injection_into_simple_where(self) -> None:
        original = (
            "PREFIX : <http://x/>\n"
            "SELECT ?e WHERE {\n"
            "  ?e a :Enterprise .\n"
            "}\n"
            "LIMIT 10"
        )
        result = patch_sparql(
            original,
            library=_simple_canview_lib(),
            permission_verbs="canView",
            agent_iri="http://x/agent/u1",
            resource_var="e",
        )
        # 原 triple 保留
        assert "?e a :Enterprise" in result.sparql
        # OBAC 注释 + pattern 出现
        assert "OBAC injected: canView" in result.sparql
        assert "createdBy" in result.sparql
        # ?_obac_agent 已替为完整 IRI
        assert "<http://x/agent/u1>" in result.sparql
        assert "?_obac_agent" not in result.sparql
        # 资源变量保留
        assert "?e" in result.sparql

    def test_limit_clause_preserved(self) -> None:
        original = "SELECT ?e WHERE { ?e a <http://x/E> } LIMIT 5"
        result = patch_sparql(
            original,
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
        )
        assert "LIMIT 5" in result.sparql

    def test_multiple_triples_preserved(self) -> None:
        original = (
            "SELECT ?e ?name WHERE {\n"
            "  ?e a <http://x/E> ;\n"
            "     <http://x/name> ?name .\n"
            "}"
        )
        result = patch_sparql(
            original,
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
        )
        assert "<http://x/name>" in result.sparql
        assert "?name" in result.sparql
        assert "createdBy" in result.sparql

    def test_default_resource_var_is_e(self) -> None:
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
        )
        # 默认 resource_var="e"，OBAC pattern 中应有 ?e
        assert "?e" in result.obac_pattern

    def test_resource_var_with_custom_name(self) -> None:
        result = patch_sparql(
            "SELECT ?company WHERE { ?company a <http://x/E> }",
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="company",
        )
        assert "?company" in result.obac_pattern
        # 默认 ?e 不应出现
        assert "?e " not in result.obac_pattern


# ============================================================================
# Agent IRI 替换
# ============================================================================

class TestAgentIRISubstitution:
    def test_agent_iri_appears_as_full_iri(self) -> None:
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=_simple_canview_lib(),
            agent_iri="http://test.com/agent/user_admin",
            resource_var="e",
        )
        assert "<http://test.com/agent/user_admin>" in result.sparql

    def test_different_agents_produce_different_sparql(self) -> None:
        lib = _simple_canview_lib()
        r1 = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=lib, agent_iri="http://x/agent/admin", resource_var="e",
        )
        r2 = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=lib, agent_iri="http://x/agent/finance", resource_var="e",
        )
        assert r1.sparql != r2.sparql
        assert "agent/admin" in r1.sparql
        assert "agent/finance" in r2.sparql

    def test_iri_with_existing_brackets(self) -> None:
        """如果 agent_iri 已带 <>，patcher 不应再加。"""
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=_simple_canview_lib(),
            agent_iri="<http://x/agent/u1>",
            resource_var="e",
        )
        assert "<<" not in result.sparql

    def test_obac_agent_var_completely_replaced(self) -> None:
        """注入后不应残留 ?_obac_agent。"""
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
        )
        assert "?_obac_agent" not in result.sparql


# ============================================================================
# UNION 注入
# ============================================================================

class TestUnionInjection:
    def test_union_pattern_injected(self) -> None:
        """canView 含 2 规则 → 注入的 pattern 应有 UNION。"""
        lib = _mk_lib(
            ("canView", """
                isOwnerOf(?p, ?r) -> canView(?p, ?r)
                hasAdminOver(?p, ?r) -> canView(?p, ?r)
            """),
            ("isOwnerOf", "createdBy(?r, ?p) -> isOwnerOf(?p, ?r)"),
        )
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=lib,
            agent_iri="http://x/agent/u1",
            resource_var="e",
        )
        assert "UNION" in result.sparql


# ============================================================================
# 字段脱敏
# ============================================================================

class TestFieldMasking:
    def test_masked_predicate_replaced_with_bind(self) -> None:
        original = (
            "SELECT ?e ?cap WHERE {\n"
            "  ?e a <http://x/E> .\n"
            "  ?e <http://x/registered_capital> ?cap .\n"
            "}"
        )
        result = patch_sparql(
            original,
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
            masked_predicates=frozenset({"http://x/registered_capital"}),
            mask_token="●●●",
        )
        # 原 triple 已替换
        assert "?e <http://x/registered_capital> ?cap" not in result.sparql
        assert 'BIND("●●●" AS ?cap)' in result.sparql
        # ?cap 仍在 SELECT (列保留，值脱敏)
        assert "SELECT ?e ?cap" in result.sparql

    def test_unmasked_predicate_unchanged(self) -> None:
        """非 masked 谓词应原样保留。"""
        original = (
            "SELECT ?e ?name WHERE {\n"
            "  ?e a <http://x/E> .\n"
            "  ?e <http://x/name> ?name .\n"
            "}"
        )
        result = patch_sparql(
            original,
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
            masked_predicates=frozenset({"http://x/registered_capital"}),
        )
        assert "?e <http://x/name> ?name" in result.sparql
        assert "BIND" not in result.sparql or "name" not in result.sparql.split("BIND")[1].split(")")[0]

    def test_multiple_masked_predicates(self) -> None:
        original = (
            "SELECT ?e ?a ?b WHERE {\n"
            "  ?e a <http://x/E> .\n"
            "  ?e <http://x/p1> ?a .\n"
            "  ?e <http://x/p2> ?b .\n"
            "}"
        )
        result = patch_sparql(
            original,
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
            masked_predicates=frozenset({"http://x/p1", "http://x/p2"}),
            mask_token="●",
        )
        assert 'BIND("●" AS ?a)' in result.sparql
        assert 'BIND("●" AS ?b)' in result.sparql

    def test_no_masked_predicates_no_bind(self) -> None:
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
        )
        assert "BIND" not in result.sparql


# ============================================================================
# PatchResult metadata
# ============================================================================

class TestPatchResult:
    def test_result_carries_metadata(self) -> None:
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=_simple_canview_lib(),
            permission_verbs="canView",
            agent_iri="http://x/agent/u1",
            resource_var="e",
        )
        assert isinstance(result, PatchResult)
        assert result.permission_verb == "canView"
        assert result.agent_iri == "http://x/agent/u1"
        assert "createdBy" in result.obac_pattern

    def test_chain_detail_for_logging(self) -> None:
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
            masked_predicates=frozenset({"http://x/cap"}),
            mask_token="●●",
        )
        detail = result.chain_detail()
        assert detail["permission_verb"] == "canView"
        assert detail["agent_iri"] == "http://x/agent/u1"
        assert detail["mask_token"] == "●●"
        assert "http://x/cap" in detail["masked_predicates"]
        assert "obac_pattern_preview" in detail


# ============================================================================
# 错误处理
# ============================================================================

class TestErrors:
    def test_empty_sparql_rejected(self) -> None:
        with pytest.raises(PatchError, match="empty"):
            patch_sparql("", library=_simple_canview_lib(),
                          agent_iri="http://x/u1", resource_var="e")

    def test_missing_agent_iri_rejected(self) -> None:
        with pytest.raises(PatchError, match="agent_iri"):
            patch_sparql(
                "SELECT ?e WHERE { ?e a <http://x/E> }",
                library=_simple_canview_lib(),
                agent_iri="",
                resource_var="e",
            )

    def test_no_where_clause_rejected(self) -> None:
        with pytest.raises(PatchError, match="no WHERE"):
            patch_sparql(
                "ASK { <http://x/a> <http://x/p> ?b }",
                library=_simple_canview_lib(),
                agent_iri="http://x/u1",
                resource_var="e",
            )

    def test_compile_error_propagates(self) -> None:
        """OBAC 编译失败（target 无规则）应包成 PatchError。"""
        # canView 无规则的 lib
        empty_lib = _mk_lib(
            ("partOf", "TransitiveObjectProperty( :partOf )"),
        )
        # 但实际我们不让 owl_axiom 在 lib 中跑 compile_predicate
        # 用一个有名字但没规则的:
        lib = _mk_lib(("canView", "# no rules\n"))
        with pytest.raises(PatchError, match="OBAC compile failed"):
            patch_sparql(
                "SELECT ?e WHERE { ?e a <http://x/E> }",
                library=lib,
                agent_iri="http://x/u1",
                resource_var="e",
            )

    def test_unbalanced_braces_rejected(self) -> None:
        with pytest.raises(PatchError, match="unbalanced"):
            patch_sparql(
                "SELECT ?e WHERE { ?e a <http://x/E>",
                library=_simple_canview_lib(),
                agent_iri="http://x/u1",
                resource_var="e",
            )


# ============================================================================
# String-literal 安全
# ============================================================================

class TestStringSafety:
    def test_var_in_string_literal_not_substituted(self) -> None:
        """字符串字面量内的 ?xxx 不应被 IRI 替换误中。"""
        original = (
            'SELECT ?e WHERE {\n'
            '  ?e a <http://x/E> ;\n'
            '     <http://x/note> "see ?_obac_agent in docs" .\n'
            '}'
        )
        result = patch_sparql(
            original,
            library=_simple_canview_lib(),
            agent_iri="http://x/agent/u1",
            resource_var="e",
        )
        # 字符串内的 ?_obac_agent 应保留
        assert "see ?_obac_agent in docs" in result.sparql


# ============================================================================
# 蓝象真实库实测
# ============================================================================

class TestRealLanxiang:
    def test_patches_with_real_canview(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        original = (
            "PREFIX : <http://ontofly.dev/ontology/>\n"
            "SELECT ?e ?name WHERE {\n"
            "  ?e a :Enterprise ;\n"
            "     :entity_name ?name .\n"
            "}\n"
            "LIMIT 10"
        )
        result = patch_sparql(
            original,
            library=real_obac_library,
            permission_verbs="canView",
            agent_iri="http://lanxiang.com/data/agent/user_admin",
            resource_var="e",
        )
        assert "OBAC injected: canView" in result.sparql
        assert "<http://lanxiang.com/data/agent/user_admin>" in result.sparql
        # canView 用 createdBy primitive (来自 isOwnerOf 展开)
        assert "createdBy" in result.sparql
        # canView 有 2 规则 → UNION
        assert "UNION" in result.sparql

    def test_canedit_single_branch(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        result = patch_sparql(
            "SELECT ?e WHERE { ?e a <http://x/E> }",
            library=real_obac_library,
            permission_verbs="canEdit",
            agent_iri="http://x/u1",
            resource_var="e",
        )
        # canEdit 1 rule (实测) → 不应有 UNION
        assert "UNION" not in result.sparql

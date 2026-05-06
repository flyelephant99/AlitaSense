"""M2.08 SWRL → SPARQL FILTER Compiler 测试。

acceptance：canView / canEdit 编译输出符合预期。snapshot 校验式断言。
"""

from __future__ import annotations

import pytest

from alita_sense.obac.model import OBACLibrary, OBACMetadata, PredicateFunction
from alita_sense.obac.swrl_compiler import (
    INFIX_OPS,
    SPARQL_FUNCTIONS,
    SWRLCompileError,
    compile_predicate,
)


# ============================================================================
# 合成 library 工具
# ============================================================================

def _mk_pred(id_: str, name: str, source_code: str, layer: str = "L4",
             syntax: str = "owl_swrl") -> PredicateFunction:
    return PredicateFunction(
        id=id_, name=name, alias="", layer=layer, syntax=syntax,
        language="SWRL", version="1.0", status="active",
        entrypoint=f"lx:{name}", summary="",
        source_code=source_code, scopes=(),
    )


def _mk_lib(*preds: PredicateFunction, namespace: str = "http://test/obac#") -> OBACLibrary:
    return OBACLibrary(
        predicates=list(preds),
        metadata=OBACMetadata(
            spec_id="t", spec_version="v1", generated_at="x",
            namespace=namespace, source_doc="", changelog="",
        ),
    )


# ============================================================================
# 基础 case
# ============================================================================

class TestBasic:
    def test_single_rule_single_atom(self) -> None:
        lib = _mk_lib(
            _mk_pred("X-1", "canView",
                     "createdBy(?p, ?r) -> canView(?p, ?r)"),
        )
        out = compile_predicate(lib, "canView")
        assert "?agent" in out.pattern
        assert "?resource" in out.pattern
        assert "createdBy" in out.pattern
        # caller 变量保留，未被 fresh
        assert "_b0_agent" not in out.pattern

    def test_two_rules_emit_union(self) -> None:
        lib = _mk_lib(
            _mk_pred("X-1", "canView", """
                isOwnerOf(?p, ?r) -> canView(?p, ?r)
                isAdminOf(?p, ?r) -> canView(?p, ?r)
            """),
            _mk_pred("X-2", "isOwnerOf",
                     "createdBy(?r, ?p) -> isOwnerOf(?p, ?r)"),
            _mk_pred("X-3", "isAdminOf",
                     "managesAll(?p) -> isAdminOf(?p, ?r)"),
        )
        # X-3 has free var ?r — that's unsafe, will fail parse...
        # 改成 safe 版
        lib2 = _mk_lib(
            _mk_pred("X-1", "canView", """
                isOwnerOf(?p, ?r) -> canView(?p, ?r)
                hasAdminOver(?p, ?r) -> canView(?p, ?r)
            """),
            _mk_pred("X-2", "isOwnerOf",
                     "createdBy(?r, ?p) -> isOwnerOf(?p, ?r)"),
            # hasAdminOver is primitive (no rules)
        )
        out = compile_predicate(lib2, "canView")
        assert "UNION" in out.pattern
        # branch 1 -> isOwnerOf 展开为 createdBy
        assert "createdBy" in out.pattern
        # branch 2 -> hasAdminOver 是 primitive triple
        assert "hasAdminOver" in out.pattern

    def test_caller_variable_names_preserved(self) -> None:
        lib = _mk_lib(
            _mk_pred("X-1", "canView", "createdBy(?p, ?r) -> canView(?p, ?r)"),
        )
        out = compile_predicate(lib, "canView", subject_var="user", object_var="doc")
        assert "?user" in out.pattern
        assert "?doc" in out.pattern
        # 默认名不应出现
        assert "?agent" not in out.pattern

    def test_body_only_vars_get_fresh_names(self) -> None:
        """?owner 不在 head 中，应该被 fresh-rename。"""
        lib = _mk_lib(
            _mk_pred("X-1", "canView",
                     "hasAuthorityOver(?p, ?owner) ^ createdBy(?r, ?owner) -> canView(?p, ?r)"),
        )
        out = compile_predicate(lib, "canView")
        # ?p ?r → ?agent ?resource
        assert "?agent" in out.pattern
        assert "?resource" in out.pattern
        # ?owner → fresh 名（含 _b 与 owner 提示）
        assert "_b" in out.pattern
        assert "owner" in out.pattern


# ============================================================================
# 递归展开
# ============================================================================

class TestRecursiveExpansion:
    def test_two_level_chain(self) -> None:
        """canView -> isOwnerOf -> createdBy 链式展开。"""
        lib = _mk_lib(
            _mk_pred("L4-1", "canView",
                     "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
            _mk_pred("L3-1", "isOwnerOf",
                     "createdBy(?r, ?p) -> isOwnerOf(?p, ?r)"),
        )
        out = compile_predicate(lib, "canView")
        # 编译后只剩 createdBy（最底层 primitive），isOwnerOf 不再出现作为谓词
        assert "createdBy" in out.pattern
        # 但 IRI 中不应保留 isOwnerOf（被 inline 展开了）
        assert "isOwnerOf" not in out.pattern
        # 期望模式: ?resource <ns/createdBy> ?agent
        assert "?resource" in out.pattern
        assert "?agent" in out.pattern

    def test_three_level_chain(self) -> None:
        lib = _mk_lib(
            _mk_pred("A", "canView", "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
            _mk_pred("B", "isOwnerOf", "isCreatorOf(?p, ?r) -> isOwnerOf(?p, ?r)"),
            _mk_pred("C", "isCreatorOf", "createdBy(?r, ?p) -> isCreatorOf(?p, ?r)"),
        )
        out = compile_predicate(lib, "canView")
        assert "createdBy" in out.pattern
        # 中间层应被全部 inline，不保留
        assert "isOwnerOf" not in out.pattern
        assert "isCreatorOf" not in out.pattern

    def test_max_depth_protection(self) -> None:
        """递归过深应抛 SWRLCompileError（防爆炸）。"""
        # 构造 self-referential rule（不会通过 cycle 检测，因为我们用 stack
        # 检测；但 max_depth 应当兜底）
        # 构造 A -> B -> C -> A 的循环
        lib = _mk_lib(
            _mk_pred("A", "canView", "p1(?p, ?r) -> canView(?p, ?r)"),
            _mk_pred("B", "p1", "p2(?p, ?r) -> p1(?p, ?r)"),
            _mk_pred("C", "p2", "p3(?p, ?r) -> p2(?p, ?r)"),
            _mk_pred("D", "p3", "p4(?p, ?r) -> p3(?p, ?r)"),
            _mk_pred("E", "p4", "p5(?p, ?r) -> p4(?p, ?r)"),
            _mk_pred("F", "p5", "p6(?p, ?r) -> p5(?p, ?r)"),
            _mk_pred("G", "p6", "p7(?p, ?r) -> p6(?p, ?r)"),
            _mk_pred("H", "p7", "p8(?p, ?r) -> p7(?p, ?r)"),
            _mk_pred("I", "p8", "p9(?p, ?r) -> p8(?p, ?r)"),
            _mk_pred("J", "p9", "p10(?p, ?r) -> p9(?p, ?r)"),
        )
        with pytest.raises(SWRLCompileError, match="max recursion"):
            compile_predicate(lib, "canView", max_depth=5)

    def test_cycle_detection_falls_back_to_primitive(self) -> None:
        """直接互递归（A → B → A）应在第二次见 A 时退化为 primitive triple。"""
        lib = _mk_lib(
            _mk_pred("A", "canView", "isOwnerOf(?p, ?r) -> canView(?p, ?r)"),
            # isOwnerOf 引用 canView 自己 — 形成环
            _mk_pred("B", "isOwnerOf", "canView(?p, ?r) -> isOwnerOf(?p, ?r)"),
        )
        out = compile_predicate(lib, "canView")
        # 应当不爆炸；canView 在第二次出现时退化为 primitive triple
        assert "canView" in out.pattern  # 作为 primitive IRI 出现


# ============================================================================
# Builtin → FILTER
# ============================================================================

class TestBuiltinFilter:
    def test_lessThanOrEqual_emits_infix(self) -> None:
        lib = _mk_lib(
            _mk_pred("X", "canApprove",
                     "amount(?r, ?a) ^ approvalLimit(?p, ?l) ^ "
                     "swrlb:lessThanOrEqual(?a, ?l) -> canApprove(?p, ?r)"),
        )
        out = compile_predicate(lib, "canApprove")
        assert "FILTER" in out.pattern
        assert "<=" in out.pattern

    def test_greaterThanOrEqual_emits_infix(self) -> None:
        lib = _mk_lib(
            _mk_pred("X", "canExport",
                     "classificationLevel(?r, ?lvl) ^ clearanceLevel(?p, ?cl) ^ "
                     "swrlb:greaterThanOrEqual(?cl, ?lvl) -> canExport(?p, ?r)"),
        )
        out = compile_predicate(lib, "canExport")
        assert "FILTER" in out.pattern
        assert ">=" in out.pattern

    def test_contains_emits_function_call(self) -> None:
        lib = _mk_lib(
            _mk_pred("X", "canSearch",
                     "label(?r, ?lab) ^ swrlb:contains(?lab, ?q) -> canSearch(?p, ?r)"),
        )
        # ?p 是自由变量; 我们让它保持单独以测函数 builtin
        # 但 ?q 也是自由变量 — 该测试 acceptance 是 head 含自由变量；改成更现实的:
        lib2 = _mk_lib(
            _mk_pred("X", "canSearch",
                     'label(?r, ?lab) ^ swrlb:contains(?lab, "蓝象") -> canSearch(?p, ?r)'),
        )
        # 这条规则 head 含 ?p 但 body 没绑定，违反 Horn safety → parse error
        # 改回更安全的:
        lib3 = _mk_lib(
            _mk_pred("X", "canSearch",
                     'createdBy(?r, ?p) ^ label(?r, ?lab) ^ swrlb:contains(?lab, "ABC") -> canSearch(?p, ?r)'),
        )
        out = compile_predicate(lib3, "canSearch")
        assert "FILTER" in out.pattern
        assert "CONTAINS" in out.pattern


# ============================================================================
# 错误处理
# ============================================================================

class TestErrors:
    def test_target_not_in_library(self) -> None:
        lib = _mk_lib(_mk_pred("X-1", "canView", "createdBy(?p, ?r) -> canView(?p, ?r)"))
        with pytest.raises(SWRLCompileError, match="not in library"):
            compile_predicate(lib, "canEdit")

    def test_target_has_no_swrl_rules(self) -> None:
        """target 是 L1 owl_axiom 谓词（无 SWRL 规则）→ 报错。"""
        lib = _mk_lib(
            _mk_pred("L1-1", "partOf",
                     "TransitiveObjectProperty( :partOf )",
                     layer="L1", syntax="owl_axiom"),
        )
        with pytest.raises(SWRLCompileError, match="no SWRL rules"):
            compile_predicate(lib, "partOf")


# ============================================================================
# 蓝象真实 OBAC v3 实测（关键 baseline）
# ============================================================================

class TestRealLanxiangCompile:
    def test_canview_compiles(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        out = compile_predicate(real_obac_library, "canView")
        # 基本结构断言
        assert "?agent" in out.pattern
        assert "?resource" in out.pattern
        # canView 有 2 条规则 → 必含 UNION
        assert "UNION" in out.pattern
        # createdBy 是底层 primitive（L3 isOwnerOf 展开后）
        assert "createdBy" in out.pattern
        # IRI 形态：完整 <http://...>
        assert "<http://lanxiang.com/obac/ontology/v1#" in out.pattern

    def test_canview_used_predicates(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        out = compile_predicate(real_obac_library, "canView")
        # canView 自身 + 它直接引用的 isOwnerOf / hasAuthorityOver 之类
        assert "canView" in out.used_predicates

    def test_canedit_compiles(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """L4-02 canEdit 实测含 1 rule + 1 axiom（axiom 不参与编译）。"""
        out = compile_predicate(real_obac_library, "canEdit")
        assert "?agent" in out.pattern
        assert "?resource" in out.pattern
        # 单规则 → 无 UNION
        assert "UNION" not in out.pattern

    def test_canexport_uses_filter(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """L4-07 canExport 用 swrlb:greaterThanOrEqual → FILTER。"""
        out = compile_predicate(real_obac_library, "canExport")
        assert "FILTER" in out.pattern
        assert ">=" in out.pattern

    def test_canapprove_uses_filter_and_union(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """L4-05 canApprove 含 builtin + 多规则。"""
        out = compile_predicate(real_obac_library, "canApprove")
        assert "FILTER" in out.pattern  # swrlb:lessThanOrEqual
        # 实测 2 rules → 应含 UNION
        assert "UNION" in out.pattern

    def test_namespace_is_obac(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        out = compile_predicate(real_obac_library, "canView")
        assert out.namespace == "http://lanxiang.com/obac/ontology/v1#"

    def test_all_l4_with_rules_compile(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """L4 中所有有 SWRL 规则的谓词都应可编译（不抛错）。"""
        compiled = []
        skipped = []
        errors = []
        for verb in real_obac_library.permission_verbs():
            try:
                out = compile_predicate(real_obac_library, verb.name)
                compiled.append(verb.name)
            except SWRLCompileError as e:
                if "no SWRL rules" in str(e):
                    skipped.append(verb.name)
                else:
                    errors.append((verb.name, str(e)))
        # 实测：12 个全有规则 → 12 全编译
        assert not errors, f"compile errors: {errors}"
        # 至少 v1 必跑通的几个必须在 compiled
        assert "canView" in compiled
        assert "canEdit" in compiled


# ============================================================================
# 常量
# ============================================================================

class TestConstants:
    def test_infix_ops_includes_comparators(self) -> None:
        for op in ("swrlb:lessThan", "swrlb:lessThanOrEqual",
                   "swrlb:greaterThan", "swrlb:greaterThanOrEqual",
                   "swrlb:equal", "swrlb:notEqual"):
            assert op in INFIX_OPS

    def test_sparql_functions_includes_string_ops(self) -> None:
        for fn in ("swrlb:contains", "swrlb:startsWith"):
            assert fn in SPARQL_FUNCTIONS

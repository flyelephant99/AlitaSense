"""M2.07 SWRL Parser 测试。

正例 / 反例覆盖 + 蓝象真实 23 SWRL 谓词全量解析自检。
"""

from __future__ import annotations

import textwrap

import pytest

from alita_sense.obac.swrl_parser import (
    LIST_BUILTINS,
    Atom,
    InlineOWLAxiom,
    IRIRef,
    Literal,
    ParseResult,
    SWRLParseError,
    SWRLRule,
    Variable,
    parse,
    parse_library,
    parse_predicate,
)


# ============================================================================
# 正例 (≥ 5)
# ============================================================================

class TestPositive:
    def test_single_body_atom(self) -> None:
        result = parse("createdBy(?r, ?p) -> isOwnerOf(?p, ?r)")
        assert result.ok
        assert len(result.rules) == 1
        rule = result.rules[0]
        assert len(rule.body) == 1
        assert rule.body[0].predicate == "createdBy"
        assert rule.head.predicate == "isOwnerOf"

    def test_multi_body_atom(self) -> None:
        """L4-01 canView 第二条规则。"""
        result = parse("hasAuthorityOver(?p, ?owner) ^ createdBy(?r, ?owner) -> canView(?p, ?r)")
        assert result.ok
        rule = result.rules[0]
        assert len(rule.body) == 2
        assert rule.head.predicate == "canView"
        assert rule.body[0].predicate == "hasAuthorityOver"
        assert rule.body[1].predicate == "createdBy"

    def test_with_swrlb_builtin(self) -> None:
        """L4-07 canExport 含 swrlb:greaterThanOrEqual。"""
        result = parse(
            "canView(?p, ?r) ^ classificationLevel(?r, ?lvl) ^ "
            "clearanceLevel(?p, ?cl) ^ swrlb:greaterThanOrEqual(?cl, ?lvl) "
            "-> canExport(?p, ?r)"
        )
        assert result.ok
        rule = result.rules[0]
        assert len(rule.body) == 4
        builtin_atom = rule.body[3]
        assert builtin_atom.is_builtin
        assert builtin_atom.predicate == "swrlb:greaterThanOrEqual"

    def test_with_boolean_literal(self) -> None:
        """L3-04 isDelegateOf 含 isActive(?p1, true)。"""
        result = parse(
            "delegatedFrom(?p1, ?p2) ^ isActive(?p1, true) ^ withinValidPeriod(?p1) "
            "-> isDelegateOf(?p1, ?p2)"
        )
        assert result.ok
        rule = result.rules[0]
        bool_arg = rule.body[1].args[1]
        assert isinstance(bool_arg, Literal)
        assert bool_arg.value == "true"
        assert bool_arg.datatype == "xsd:boolean"

    def test_inline_owl_axiom(self) -> None:
        """SubObjectPropertyOf 与规则混排。"""
        result = parse("SubObjectPropertyOf( :canEdit :canView )")
        assert result.ok
        assert len(result.rules) == 0
        assert len(result.axioms) == 1
        axiom = result.axioms[0]
        assert axiom.keyword == "SubObjectPropertyOf"
        assert ":canEdit" in axiom.body
        assert ":canView" in axiom.body

    def test_mixed_rules_and_axioms(self) -> None:
        """L4-02 canEdit 实战形式：多行 mix。"""
        result = parse(textwrap.dedent("""
            isResponsibleFor(?p, ?r) -> canEdit(?p, ?r)
            isOwnerOf(?p, ?r) -> canEdit(?p, ?r)
            SubObjectPropertyOf( :canEdit :canView )
        """))
        assert result.ok
        assert len(result.rules) == 2
        assert len(result.axioms) == 1
        assert all(r.head.predicate == "canEdit" for r in result.rules)

    def test_skips_blank_and_comments(self) -> None:
        result = parse(textwrap.dedent("""

            # 这是注释
            // 这也是
            createdBy(?r, ?p) -> isOwnerOf(?p, ?r)

        """))
        assert result.ok
        assert len(result.rules) == 1

    def test_string_literal_with_comma(self) -> None:
        """字符串字面量内的逗号不应被当 args 分隔符。"""
        result = parse('p(?x, "hello, world") -> q(?x)')
        assert result.ok
        rule = result.rules[0]
        assert len(rule.body[0].args) == 2
        lit = rule.body[0].args[1]
        assert isinstance(lit, Literal)
        assert lit.value == "hello, world"


# ============================================================================
# 反例 (≥ 5)
# ============================================================================

class TestNegative:
    def test_empty_head(self) -> None:
        result = parse("createdBy(?r, ?p) ->")
        assert not result.ok
        assert "empty head" in result.errors[0].message

    def test_empty_body(self) -> None:
        result = parse("-> canView(?p, ?r)")
        assert not result.ok
        assert "empty body" in result.errors[0].message

    def test_unsafe_free_variable(self) -> None:
        """head 含 body 未绑定的变量（违反 Horn safety）。"""
        result = parse("a(?x) -> head(?z)")
        assert not result.ok
        msg = result.errors[0].message
        assert "unsafe" in msg
        assert "z" in msg

    def test_list_builtin_rejected(self) -> None:
        """SWRL list builtins 不支持。"""
        result = parse("swrlb:length(?lst, ?n) -> hasLen(?lst, ?n)")
        assert not result.ok
        assert "list builtin" in result.errors[0].message.lower()

    def test_builtin_in_head_rejected(self) -> None:
        """builtin 不能作为 head 谓词。"""
        result = parse("a(?x, ?y) -> swrlb:lessThan(?x, ?y)")
        assert not result.ok
        assert "head atom must not be a builtin" in result.errors[0].message

    def test_double_arrow_rejected(self) -> None:
        result = parse("a(?x) -> b(?x) -> c(?x)")
        assert not result.ok
        assert "multiple" in result.errors[0].message.lower()

    def test_malformed_atom(self) -> None:
        result = parse("not an atom -> head(?x)")
        assert not result.ok

    def test_unrecognized_line(self) -> None:
        """非规则非已知公理 → 报错。"""
        result = parse("RandomKeyword( foo bar )")
        assert not result.ok

    def test_strict_mode_raises(self) -> None:
        with pytest.raises(SWRLParseError, match="empty head"):
            parse("a(?x) ->", strict=True)

    def test_invalid_variable_name(self) -> None:
        """? 后必须是合法标识符。"""
        result = parse("a(?123abc) -> b(?123abc)")
        assert not result.ok


# ============================================================================
# Term 解析（变量 / 字面量 / IRI）
# ============================================================================

class TestTermParsing:
    def test_variable_term(self) -> None:
        result = parse("p(?x, ?y) -> q(?x, ?y)")
        rule = result.rules[0]
        assert isinstance(rule.body[0].args[0], Variable)
        assert rule.body[0].args[0].name == "x"

    def test_string_literal_term(self) -> None:
        result = parse('p(?x, "hello") -> q(?x)')
        lit = result.rules[0].body[0].args[1]
        assert isinstance(lit, Literal)
        assert lit.value == "hello"
        assert lit.datatype == "xsd:string"

    def test_integer_literal(self) -> None:
        result = parse("p(?x, 42) -> q(?x)")
        lit = result.rules[0].body[0].args[1]
        assert lit.value == "42"
        assert lit.datatype == "xsd:integer"

    def test_decimal_literal(self) -> None:
        result = parse("p(?x, 3.14) -> q(?x)")
        lit = result.rules[0].body[0].args[1]
        assert lit.value == "3.14"
        assert lit.datatype == "xsd:decimal"

    def test_boolean_literal(self) -> None:
        result = parse("p(?x, false) -> q(?x)")
        lit = result.rules[0].body[0].args[1]
        assert lit.value == "false"
        assert lit.datatype == "xsd:boolean"

    def test_iri_term_prefixed(self) -> None:
        result = parse("p(?x, lx:Foo) -> q(?x)")
        iri = result.rules[0].body[0].args[1]
        assert isinstance(iri, IRIRef)
        assert iri.iri == "lx:Foo"

    def test_iri_term_full(self) -> None:
        result = parse("p(?x, <http://example.com/Foo>) -> q(?x)")
        iri = result.rules[0].body[0].args[1]
        assert isinstance(iri, IRIRef)
        assert iri.iri == "http://example.com/Foo"


# ============================================================================
# AST 结构 + 工具方法
# ============================================================================

class TestASTHelpers:
    def test_atom_variables(self) -> None:
        result = parse("createdBy(?r, ?p) -> isOwnerOf(?p, ?r)")
        atom = result.rules[0].body[0]
        assert atom.variables == {"r", "p"}

    def test_atom_is_builtin(self) -> None:
        result = parse("a(?x, ?y) ^ swrlb:lessThan(?x, ?y) -> b(?x)")
        builtin_atom = result.rules[0].body[1]
        assert builtin_atom.is_builtin

    def test_rule_body_variables(self) -> None:
        result = parse("a(?x, ?y) ^ b(?y, ?z) -> c(?x, ?z)")
        rule = result.rules[0]
        assert rule.body_variables == {"x", "y", "z"}
        assert rule.head_variables == {"x", "z"}
        assert rule.free_variables == set()

    def test_rule_str_round_trip(self) -> None:
        result = parse("a(?x) ^ b(?x, ?y) -> c(?y)")
        rule = result.rules[0]
        s = str(rule)
        assert "a(?x)" in s
        assert "b(?x, ?y)" in s
        assert "->" in s
        assert "c(?y)" in s

    def test_atom_str(self) -> None:
        atom = Atom(
            predicate="canView",
            args=(Variable("p"), Variable("r")),
        )
        assert str(atom) == "canView(?p, ?r)"

    def test_parse_result_summary(self) -> None:
        result = parse(textwrap.dedent("""
            a(?x) -> b(?x)
            SubObjectPropertyOf( :p :q )
        """))
        assert "1 rules" in result.summary()
        assert "1 OWL axioms" in result.summary()


# ============================================================================
# 蓝象真实 OBAC 库全量解析（关键 baseline）
# ============================================================================

class TestRealOBACParse:
    def test_all_swrl_predicates_parse(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """v3.1 SWRL 谓词应全部能解析（0 errors）。"""
        results = parse_library(real_obac_library)
        assert len(results) == 24  # v3.1: +canSubscribe
        all_errors = []
        for pid, r in results.items():
            for err in r.errors:
                all_errors.append(f"{pid}: {err}")
        assert not all_errors, "解析错误：\n" + "\n".join(all_errors)

    def test_canview_parses_correctly(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """v3.1 L4-01 canView 应得到 5 条规则（v3 2 条 + 部门继承 + Agent 委托链 + isStakeholderOf）。"""
        canview = real_obac_library.by_id("L4-01")
        result = parse_predicate(canview)
        assert result.ok
        assert len(result.rules) == 5
        assert all(r.head.predicate == "canView" for r in result.rules)

    def test_canedit_has_axiom(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """L4-02 canEdit source_code 含 SubObjectPropertyOf inline axiom。"""
        canedit = real_obac_library.by_id("L4-02")
        result = parse_predicate(canedit)
        assert result.ok
        assert len(result.axioms) >= 1
        assert any(a.keyword == "SubObjectPropertyOf" for a in result.axioms)

    def test_total_rules_across_library(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """实测总规则行：~27（基于 source_code 含 -> 的行）。"""
        results = parse_library(real_obac_library)
        total_rules = sum(len(r.rules) for r in results.values())
        total_axioms = sum(len(r.axioms) for r in results.values())
        # 实测期望（合理浮动 ±3）
        assert 20 <= total_rules <= 35, f"规则总数 {total_rules} 偏离预期"
        assert total_axioms >= 5, f"OWL axioms {total_axioms} 偏少"

    def test_canexport_uses_builtin(self, real_obac_library) -> None:  # type: ignore[no-untyped-def]
        """L4-07 canExport 应使用 swrlb 比较 builtin。"""
        canexport = real_obac_library.by_id("L4-07")
        result = parse_predicate(canexport)
        assert result.ok
        # 至少一条规则的 body 含 builtin
        has_builtin = any(
            any(atom.is_builtin for atom in r.body)
            for r in result.rules
        )
        assert has_builtin


# ============================================================================
# 常量校验
# ============================================================================

def test_list_builtins_constant() -> None:
    """LIST_BUILTINS 应含核心 list 操作。"""
    assert "swrlb:length" in LIST_BUILTINS
    assert "swrlb:listConcat" in LIST_BUILTINS
    assert "swrlb:lessThanOrEqual" not in LIST_BUILTINS  # 这个是允许的

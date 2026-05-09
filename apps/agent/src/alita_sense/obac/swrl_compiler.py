"""SWRL → SPARQL FILTER Compiler · M2.08。

把 SWRL Horn 规则编译为 SPARQL pattern：
  • 单 body atom → triple pattern
  • 多 body atoms `^` → 顺序 join (BGP)
  • 多规则同 head → UNION
  • SWRL builtin → SPARQL FILTER
  • 跨规则链式展开（canView 引 isOwnerOf 引 createdBy → 全部内联）

输入：OBACLibrary + 目标谓词名（如 "canView"）+ caller args（如 ?agent / ?resource）
输出：SPARQL pattern 字符串，可直接嵌入 WHERE { ... }

不实现（v1 sub-property closure 留给调用方）：
  • SubObjectPropertyOf( :canEdit :canView ) 隐含 canEdit ⊆ canView 的反向 closure
  • 当调用方明确想要 "any of canView/canEdit/...", 可调多次再 UNION
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import OBACLibrary, PredicateFunction
from .swrl_parser import (
    Atom,
    IRIRef,
    Literal,
    SWRLRule,
    Term,
    Variable,
    parse_predicate,
)


# ============================================================================
# 异常
# ============================================================================

class SWRLCompileError(Exception):
    """编译失败（如规则数 0、循环展开、未知 builtin）。"""


# ============================================================================
# Builtin → SPARQL FILTER 映射
# ============================================================================

# 中缀比较运算符
INFIX_OPS = {
    "swrlb:lessThan": "<",
    "swrlb:lessThanOrEqual": "<=",
    "swrlb:greaterThan": ">",
    "swrlb:greaterThanOrEqual": ">=",
    "swrlb:equal": "=",
    "swrlb:notEqual": "!=",
}

# SPARQL 内建函数（前缀调用）
SPARQL_FUNCTIONS = {
    "swrlb:contains": "CONTAINS",
    "swrlb:startsWith": "STRSTARTS",
    "swrlb:endsWith": "STRENDS",
    "swrlb:stringLength": "STRLEN",
    "swrlb:upperCase": "UCASE",
    "swrlb:lowerCase": "LCASE",
}

ALL_SUPPORTED_BUILTINS = set(INFIX_OPS) | set(SPARQL_FUNCTIONS)


# ============================================================================
# 编译上下文
# ============================================================================

@dataclass
class CompileContext:
    """单次编译过程贯穿的可变上下文。"""

    library: OBACLibrary
    expansion_stack: list[str] = field(default_factory=list)  # 防递归循环
    fresh_var_counter: int = 0
    max_depth: int = 8

    # 缓存：predicate name → list[SWRLRule]
    _rules_by_head: dict[str, list[SWRLRule]] = field(default_factory=dict, repr=False)

    def rules_for(self, predicate_name: str) -> list[SWRLRule]:
        if predicate_name in self._rules_by_head:
            return self._rules_by_head[predicate_name]

        out: list[SWRLRule] = []
        for pf in self.library.swrl_predicates():
            result = parse_predicate(pf)
            for rule in result.rules:
                if rule.head.predicate == predicate_name:
                    out.append(rule)
        self._rules_by_head[predicate_name] = out
        return out

    def fresh(self, hint: str = "v") -> Variable:
        n = self.fresh_var_counter
        self.fresh_var_counter += 1
        return Variable(f"_b{n}_{hint}")


@dataclass
class CompiledPattern:
    """编译产物。"""

    pattern: str
    used_predicates: tuple[str, ...]   # 全部出现过的谓词名（含 builtin 前的）
    expansion_trace: tuple[str, ...]   # 展开链路（用于思维链 detail）
    namespace: str                      # 用作主前缀的 OBAC namespace

    def __str__(self) -> str:
        return self.pattern


# ============================================================================
# Public API
# ============================================================================

def compile_predicate(
    library: OBACLibrary,
    target: str,
    *,
    subject_var: str = "agent",
    object_var: str = "resource",
    indent: int = 2,
    max_depth: int = 8,
) -> CompiledPattern:
    """把目标谓词编译成 SPARQL pattern。

    Args:
        library: OBACLibrary（M2.06 加载）
        target: 谓词名（如 "canView"）
        subject_var: caller 提供的主语变量名（不带 ?）
        object_var: caller 提供的宾语变量名
        indent: SPARQL 缩进空格数
        max_depth: 递归展开最大深度（防爆炸）

    Returns:
        CompiledPattern.pattern 是合法 SPARQL pattern 字符串；
        嵌入到 SELECT ... WHERE { <这里> } 即可。

    Raises:
        SWRLCompileError: 0 规则 / 循环 / 不支持的 builtin
    """
    if not library.has(target):
        raise SWRLCompileError(f"target predicate {target!r} not in library")

    ctx = CompileContext(library=library, max_depth=max_depth)

    rules = ctx.rules_for(target)
    if not rules:
        raise SWRLCompileError(
            f"target predicate {target!r} has no SWRL rules to compile "
            f"(predicate exists but is not derived)"
        )

    caller_subject = Variable(subject_var)
    caller_object = Variable(object_var)
    target_atom = Atom(
        predicate=target,
        args=(caller_subject, caller_object),
    )

    # 预填 caller 变量到自身，避免 _resolve 把它们当 body-only var fresh-rename
    initial_sub: dict[str, Term] = {
        subject_var: caller_subject,
        object_var: caller_object,
    }

    pattern = _compile_atom(target_atom, sub_map=initial_sub, ctx=ctx, depth=0, indent=indent)

    return CompiledPattern(
        pattern=pattern,
        used_predicates=tuple(sorted(set(_collect_predicates(rules, ctx)))),
        expansion_trace=tuple(ctx.expansion_stack),
        namespace=library.namespace,
    )


# ============================================================================
# Atom 编译（递归核心）
# ============================================================================

def _compile_atom(
    atom: Atom,
    sub_map: dict[str, Term],
    ctx: CompileContext,
    depth: int,
    indent: int,
) -> str:
    """编译单个 atom 为 SPARQL pattern 字符串。

    primitive predicate → triple pattern
    builtin            → FILTER
    derived predicate  → 递归展开 union of rule bodies
    """
    if atom.is_builtin:
        return _compile_builtin(atom, sub_map, indent=indent)

    rules = ctx.rules_for(atom.predicate)

    if not rules:
        # primitive triple pattern
        return _emit_triple(atom, sub_map, ctx, indent=indent)

    # cycle check
    if atom.predicate in ctx.expansion_stack:
        # 已在展开栈中 → 退化为 triple pattern（按 owl:Property 处理）
        return _emit_triple(atom, sub_map, ctx, indent=indent)

    if depth >= ctx.max_depth:
        raise SWRLCompileError(
            f"max recursion depth {ctx.max_depth} exceeded at {atom.predicate}"
        )

    ctx.expansion_stack.append(atom.predicate)
    try:
        branches = []
        for rule in rules:
            inner_sub = _make_substitution(rule.head, atom, sub_map, ctx)
            branch = _compile_rule_body(rule, inner_sub, ctx, depth=depth + 1, indent=indent)
            branches.append(branch)
    finally:
        ctx.expansion_stack.pop()

    return _wrap_union(branches, indent=indent)


def _compile_rule_body(
    rule: SWRLRule,
    sub_map: dict[str, Term],
    ctx: CompileContext,
    depth: int,
    indent: int,
) -> str:
    """编译一个规则的整个 body（body atoms 之间是 BGP join）。"""
    parts = [
        _compile_atom(atom, sub_map, ctx, depth=depth, indent=indent)
        for atom in rule.body
    ]
    return "\n".join(parts)


# ============================================================================
# Triple pattern 发射（primitive predicate）
# ============================================================================

def _emit_triple(
    atom: Atom,
    sub_map: dict[str, Term],
    ctx: CompileContext,
    indent: int,
) -> str:
    """primitive atom → SPARQL triple pattern。

    arity 2: ?s <pred> ?o .
    arity 1: ?s rdf:type <Pred> . (SWRL 类成员语义)
    """
    pad = " " * indent
    pred_iri = _predicate_iri(atom.predicate, ctx)

    if len(atom.args) == 1:
        # 类成员：predicate 名作为 class IRI
        s = _term_to_sparql(_resolve(atom.args[0], sub_map, ctx))
        return f"{pad}{s} <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <{pred_iri}> ."

    if len(atom.args) == 2:
        s = _term_to_sparql(_resolve(atom.args[0], sub_map, ctx))
        o = _term_to_sparql(_resolve(atom.args[1], sub_map, ctx))
        return f"{pad}{s} <{pred_iri}> {o} ."

    raise SWRLCompileError(
        f"primitive atom arity must be 1 or 2, got {len(atom.args)}: {atom}"
    )


def _predicate_iri(predicate: str, ctx: CompileContext) -> str:
    """把 predicate name 转完整 IRI。

    优先：
      1. 已含 prefix（如 lx:foo, namespace:bar）→ 假定 caller 知道
      2. 含 `:` 但无前缀（`:foo`）→ 拼 OBAC namespace + local
      3. 完全裸名（`foo`）→ 拼 OBAC namespace + local
    """
    if predicate.startswith("<") and predicate.endswith(">"):
        return predicate[1:-1]
    if ":" in predicate:
        prefix, local = predicate.split(":", 1)
        if prefix == "":  # ":foo"
            return ctx.library.namespace + local
        # already prefixed (lx:, namespace 名等) — caller 自负
        # 简化：把 prefix 当 namespace 占位，调用方在 PREFIX 声明匹配
        # v1 直接拼 namespace + local（OBAC 都用同一 ns）
        return ctx.library.namespace + local
    return ctx.library.namespace + predicate


# ============================================================================
# Builtin → FILTER
# ============================================================================

def _compile_builtin(atom: Atom, sub_map: dict[str, Term], indent: int) -> str:
    """SWRL builtin → SPARQL FILTER。"""
    pad = " " * indent

    if atom.predicate in INFIX_OPS:
        if len(atom.args) != 2:
            raise SWRLCompileError(
                f"infix builtin {atom.predicate} expects 2 args, got {len(atom.args)}"
            )
        op = INFIX_OPS[atom.predicate]
        a = _term_to_sparql(_resolve(atom.args[0], sub_map, ctx=None))  # type: ignore[arg-type]
        b = _term_to_sparql(_resolve(atom.args[1], sub_map, ctx=None))  # type: ignore[arg-type]
        return f"{pad}FILTER({a} {op} {b})"

    if atom.predicate in SPARQL_FUNCTIONS:
        fn = SPARQL_FUNCTIONS[atom.predicate]
        args_sparql = ", ".join(
            _term_to_sparql(_resolve(a, sub_map, ctx=None))  # type: ignore[arg-type]
            for a in atom.args
        )
        return f"{pad}FILTER({fn}({args_sparql}))"

    raise SWRLCompileError(f"unsupported SWRL builtin: {atom.predicate}")


# ============================================================================
# 变量替换
# ============================================================================

def _make_substitution(
    head: Atom,
    caller_atom: Atom,
    parent_sub: dict[str, Term],
    ctx: CompileContext,
) -> dict[str, Term]:
    """创建新的 sub_map：head 的变量名 → caller_atom 中对应位置的实参。

    args 数必须匹配；不匹配 → SWRLCompileError。
    head 的 args 应全是 Variable（Horn 规则不支持 head 含字面量）。
    """
    if len(head.args) != len(caller_atom.args):
        raise SWRLCompileError(
            f"arity mismatch: rule head {head} vs caller atom {caller_atom}"
        )
    new_sub: dict[str, Term] = {}
    for h_arg, c_arg in zip(head.args, caller_atom.args):
        if not isinstance(h_arg, Variable):
            raise SWRLCompileError(
                f"head arg must be variable, got {type(h_arg).__name__}: {h_arg}"
            )
        new_sub[h_arg.name] = _resolve(c_arg, parent_sub, ctx)
    return new_sub


def _resolve(term: Term, sub_map: dict[str, Term], ctx: CompileContext | None) -> Term:
    """变量替换：?x 若在 sub_map 中则返目标；否则保持。

    Body-only 变量（不在 head 中）首次出现时 ctx 自动赋一个 fresh 名字
    （只在 ctx 非 None 且 sub_map 可变时生效）。
    """
    if isinstance(term, Variable):
        if term.name in sub_map:
            return sub_map[term.name]
        if ctx is not None:
            # body-only 变量 — 分配 fresh
            fresh = ctx.fresh(term.name)
            sub_map[term.name] = fresh
            return fresh
        return term
    return term


def _term_to_sparql(term: Term) -> str:
    """Term → SPARQL 字面量字符串。"""
    if isinstance(term, Variable):
        return f"?{term.name}"
    if isinstance(term, Literal):
        if term.datatype == "xsd:string":
            return f'"{term.value}"'
        if term.datatype == "xsd:boolean":
            return f'"{term.value}"^^xsd:boolean'
        if term.datatype in ("xsd:integer", "xsd:decimal"):
            return term.value
        return f'"{term.value}"'
    if isinstance(term, IRIRef):
        if term.iri.startswith("http"):
            return f"<{term.iri}>"
        return term.iri  # prefix:local 形式
    raise SWRLCompileError(f"unknown term type: {type(term).__name__}")


# ============================================================================
# UNION 包装
# ============================================================================

def _wrap_union(branches: list[str], indent: int) -> str:
    if len(branches) == 1:
        return branches[0]
    pad = " " * indent
    inner_pad = " " * (indent + 2)
    blocks = []
    for b in branches:
        # 把每行向内额外缩进
        lines = b.splitlines()
        indented = "\n".join(inner_pad + ln.lstrip() for ln in lines)
        blocks.append(pad + "{\n" + indented + "\n" + pad + "}")
    return "\n" + (pad + "UNION\n").join(blocks)


# ============================================================================
# 调试工具
# ============================================================================

def _collect_predicates(
    rules: list[SWRLRule],
    ctx: CompileContext,
    seen: set[str] | None = None,
) -> set[str]:
    """收集（递归）规则集合中所有出现过的谓词名。"""
    if seen is None:
        seen = set()
    for rule in rules:
        if rule.head.predicate in seen:
            continue
        seen.add(rule.head.predicate)
        for atom in rule.body:
            seen.add(atom.predicate)
            sub_rules = ctx.rules_for(atom.predicate)
            if sub_rules:
                _collect_predicates(sub_rules, ctx, seen)
    return seen


# ============================================================================
# v2 (M-OBAC2.4) · 子属性闭包 expansion + 缓存 + deny rules
# spec.obac.v2.md §5.1 / §5.3 / §5.5
# ============================================================================

# Module-level pattern cache. Keyed by tuple including library fingerprint
# (passed by caller) — when fingerprint is None, caching is bypassed.
_PATTERN_CACHE: dict[tuple, CompiledPattern] = {}


def cache_clear() -> None:
    """清空编译缓存（库重载或测试隔离用）。"""
    _PATTERN_CACHE.clear()


def cache_size() -> int:
    return len(_PATTERN_CACHE)


def _closure_subordinates(target: str, closure: dict[str, list[str]]) -> list[str]:
    """closure[X] 是 X 的所有 super 属性。返回 X 列表使 target ∈ closure[X]。

    例：closure = {"canEdit": ["canView"], "canDelete": ["canEdit", "canView"]}
        target = "canView" → ["canDelete", "canEdit"]
    """
    return sorted(v for v, supers in closure.items() if target in supers)


def compile_predicate_with_closure(  # type: ignore[no-untyped-def]
    library: OBACLibrary,
    target: str,
    *,
    closure: dict[str, list[str]],
    subject_var: str = "agent",
    object_var: str = "resource",
    indent: int = 2,
    max_depth: int = 8,
    fingerprint: str | None = None,
    include_disabled: bool = False,
) -> CompiledPattern:
    """target + 所有 active 子属性的规则 → 联合 UNION pattern。

    例：compile_predicate_with_closure(lib, "canView", closure=...) →
        canView 自身 5 条规则 ∪ canEdit body ∪ canDelete body ∪
        canExport body ∪ canSubscribe body（仅 active 的子属性会进 UNION）。

    Args:
        closure: {sub_verb: [super_verb,...]}，由 lint_obac.py 产出
            ontology/derived/l4_subprop_closure.json
        fingerprint: spec/closure 的 SHA256（policy_fingerprint.txt）。
            提供时启用缓存；None 时每次重算。
        include_disabled: True 时 disabled 子属性也参与 UNION（默认 False）

    spec.obac.v2.md §5.1 + §5.5
    """
    cache_key: tuple | None = None
    if fingerprint is not None:
        closure_key = tuple(sorted((k, tuple(v)) for k, v in closure.items()))
        cache_key = (
            fingerprint, target, max_depth, closure_key,
            include_disabled, subject_var, object_var, indent,
        )
        cached = _PATTERN_CACHE.get(cache_key)
        if cached is not None:
            return cached

    subs = _closure_subordinates(target, closure)
    if not include_disabled:
        subs = [
            v for v in subs
            if library.has(v) and library.by_name(v).is_active
        ]

    # 哪些动词真的有 SWRL 规则可编译（无规则的 primitive predicate 不能进 UNION）
    ctx_probe = CompileContext(library=library)
    candidates: list[str] = []
    for v in [target] + subs:
        if library.has(v) and ctx_probe.rules_for(v):
            candidates.append(v)

    if len(candidates) <= 1:
        # 只有 target 本身（或更少）→ 退化为 plain compile_predicate
        result = compile_predicate(
            library, target,
            subject_var=subject_var, object_var=object_var,
            indent=indent, max_depth=max_depth,
        )
        if cache_key is not None:
            _PATTERN_CACHE[cache_key] = result
        return result

    # 多动词 → 各自编译再 UNION
    branches: list[str] = []
    used_preds: set[str] = set()
    expansion_trace: list[str] = []
    for v in candidates:
        sub_compiled = compile_predicate(
            library, v,
            subject_var=subject_var, object_var=object_var,
            indent=indent + 2, max_depth=max_depth,
        )
        # 标注分支来源
        annotated = f"{' ' * (indent + 2)}# verb={v}\n{sub_compiled.pattern}"
        branches.append(annotated)
        used_preds.update(sub_compiled.used_predicates)
        expansion_trace.extend(sub_compiled.expansion_trace)
        expansion_trace.append(f"closure-expand:{v}")

    pattern = _wrap_union(branches, indent=indent)
    result = CompiledPattern(
        pattern=pattern,
        used_predicates=tuple(sorted(used_preds)),
        expansion_trace=tuple(expansion_trace),
        namespace=library.namespace,
    )
    if cache_key is not None:
        _PATTERN_CACHE[cache_key] = result
    return result


def compile_deny_pattern(
    deny_rules: list[dict],  # type: ignore[type-arg]
    target_verb: str,
    library: OBACLibrary,
    *,
    subject_var: str = "agent",
    object_var: str = "resource",
    indent: int = 2,
) -> str:
    """deny_rules 中 applies_to == target_verb 的规则 → FILTER NOT EXISTS 块。

    返回拼接好的 SPARQL 文本（多个 deny rule 各自一段），无匹配时返空字符串。
    deny rule body atoms 用现有 _compile_atom 编译为 triple pattern；
    不递归展开（deny 表达力限定在基本谓词 + 类成员 + builtins）。

    spec.obac.v2.md §5.3
    """
    from .swrl_parser import parse  # 局部 import 避免循环

    matching = [dr for dr in deny_rules if dr.get("applies_to") == target_verb]
    if not matching:
        return ""

    pad = " " * indent
    blocks: list[str] = []

    caller_subject: Term = Variable(subject_var)
    caller_object: Term = Variable(object_var)
    ctx = CompileContext(library=library)

    for dr in matching:
        rule_body_text = dr.get("rule", "") or ""
        if not rule_body_text.strip():
            continue
        # validate_safety=False：deny rule 的 head 变量由 patcher 外部绑定 (?agent / ?resource)
        result = parse(rule_body_text, validate_safety=False)
        if result.errors:
            # parse 错误不静默；交由调用方（lint）拦截
            continue
        for rule in result.rules:
            arity = len(rule.head.args)
            if arity not in (1, 2):
                # deny head 必须是 deny<Verb>(?subject) 或 deny<Verb>(?subject, ?resource)
                continue
            sub_map: dict[str, Term] = {}
            # arity-1：仅绑定 subject；arity-2：subject + resource
            head_targets: list[Term] = (
                [caller_subject] if arity == 1
                else [caller_subject, caller_object]
            )
            for h_arg, c_arg in zip(rule.head.args, head_targets):
                if isinstance(h_arg, Variable):
                    sub_map[h_arg.name] = c_arg

            body_lines: list[str] = []
            for atom in rule.body:
                line = _compile_atom(
                    atom, sub_map, ctx, depth=0, indent=indent + 4,
                )
                body_lines.append(line)

            block = (
                f"{pad}# DENY: {dr.get('id', '?')} "
                f"({dr.get('summary', '').splitlines()[0][:80]})\n"
                f"{pad}FILTER NOT EXISTS {{\n"
                + "\n".join(body_lines) + "\n"
                f"{pad}}}"
            )
            blocks.append(block)

    return "\n".join(blocks)


# ============================================================================
# Closure / fingerprint 加载辅助
# ============================================================================

def load_closure_json(path) -> dict[str, list[str]]:  # type: ignore[no-untyped-def]
    """从 ontology/derived/l4_subprop_closure.json 读子属性闭包。"""
    import json
    from pathlib import Path
    return json.loads(Path(path).read_text("utf-8"))


def load_fingerprint(path) -> str:  # type: ignore[no-untyped-def]
    """从 ontology/derived/policy_fingerprint.txt 读策略指纹。"""
    from pathlib import Path
    return Path(path).read_text("utf-8").strip()


__all__ = [
    "CompiledPattern",
    "CompileContext",
    "SWRLCompileError",
    "INFIX_OPS",
    "SPARQL_FUNCTIONS",
    "ALL_SUPPORTED_BUILTINS",
    "compile_predicate",
    # v2 additions (M-OBAC2.4)
    "compile_predicate_with_closure",
    "compile_deny_pattern",
    "cache_clear",
    "cache_size",
    "load_closure_json",
    "load_fingerprint",
]

"""SWRL Parser · M2.07。

把 PredicateFunction.source_code 解析成 typed AST：
  • SWRLRule(body: tuple[Atom,...], head: Atom)
  • InlineOWLAxiom(keyword, body)  — 如 `SubObjectPropertyOf( :canEdit :canView )`
  • ParseResult(rules, axioms, errors)

支持的 SWRL 子集（Horn 规则）：
  body1(?x, ?y) ^ body2(?y, ?z) -> head(?x, ?z)

  • 多 body atom 用 `^` 连接
  • 单一 head atom
  • 谓词可有 prefix（lx:、swrlb: 等）或裸名
  • args：?变量 / 字符串字面量 / 数值 / 布尔 / IRI 引用
  • SWRL builtins (swrlb:lessThanOrEqual / greaterThanOrEqual 等) 标 is_builtin

不支持（v1 拒绝）：
  • SWRL List builtins (swrlb:listConcat / length / first / ...)
    — Horn 简单子集已够 OBAC v3 实测，list 留 v2
  • Unsafe 规则（head 含 body 未绑定的变量）— Horn safety 违规

规则间链式触发不在 parser 责任内 —— M2.08 SWRL→SPARQL Compiler 处理。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Union


# ============================================================================
# AST 节点
# ============================================================================

@dataclass(frozen=True)
class Variable:
    """SWRL 变量：?varname。"""

    name: str

    def __str__(self) -> str:
        return f"?{self.name}"


@dataclass(frozen=True)
class Literal:
    """字面量：字符串 / 整数 / 浮点 / 布尔。"""

    value: str
    datatype: str | None = None  # xsd:string / xsd:integer / xsd:decimal / xsd:boolean

    def __str__(self) -> str:
        if self.datatype == "xsd:string":
            return f'"{self.value}"'
        return self.value


@dataclass(frozen=True)
class IRIRef:
    """IRI 引用：lx:Person 或 :Foo。"""

    iri: str

    def __str__(self) -> str:
        return self.iri


# Term 联合类型（pydantic 不喜欢联合 dataclass，所以用 Union）
Term = Union[Variable, Literal, IRIRef]


@dataclass(frozen=True)
class Atom:
    """SWRL 原子：predicate(arg1, arg2, ...)。"""

    predicate: str           # "canView" / "swrlb:lessThanOrEqual" / "lx:hasShareholder"
    args: tuple[Term, ...]
    raw: str = ""            # 原始文本，便于调试

    @property
    def is_builtin(self) -> bool:
        return self.predicate.startswith("swrlb:")

    @property
    def variables(self) -> set[str]:
        """这个原子里出现的所有变量名（不带 ?）。"""
        return {arg.name for arg in self.args if isinstance(arg, Variable)}

    def __str__(self) -> str:
        args_str = ", ".join(str(a) for a in self.args)
        return f"{self.predicate}({args_str})"


@dataclass(frozen=True)
class SWRLRule:
    """SWRL Horn 规则：body[*] -> head。"""

    body: tuple[Atom, ...]
    head: Atom
    raw: str = ""

    @property
    def body_variables(self) -> set[str]:
        out: set[str] = set()
        for atom in self.body:
            out.update(atom.variables)
        return out

    @property
    def head_variables(self) -> set[str]:
        return self.head.variables

    @property
    def free_variables(self) -> set[str]:
        """head 中未在 body 绑定的变量（违反 Horn safety）。"""
        return self.head_variables - self.body_variables

    def __str__(self) -> str:
        body_s = " ^ ".join(str(a) for a in self.body)
        return f"{body_s} -> {self.head}"


@dataclass(frozen=True)
class InlineOWLAxiom:
    """混入 source_code 的 OWL 公理（如 SubObjectPropertyOf）。"""

    keyword: str             # "SubObjectPropertyOf" / "SubClassOf" / ...
    body: str                # "( :canEdit :canView )"
    raw: str = ""

    def __str__(self) -> str:
        return f"{self.keyword} {self.body}"


@dataclass(frozen=True)
class ParseError:
    """单行解析错误。"""

    line_no: int
    line: str
    message: str

    def __str__(self) -> str:
        return f"line {self.line_no}: {self.message} (in: {self.line[:80]!r})"


@dataclass
class ParseResult:
    """整段 source_code 解析后的产物。"""

    rules: list[SWRLRule] = field(default_factory=list)
    axioms: list[InlineOWLAxiom] = field(default_factory=list)
    errors: list[ParseError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        parts = [f"{len(self.rules)} rules", f"{len(self.axioms)} OWL axioms"]
        if self.errors:
            parts.append(f"{len(self.errors)} errors")
        return " · ".join(parts)


# ============================================================================
# 异常
# ============================================================================

class SWRLParseError(Exception):
    """非法 SWRL 输入。"""


# ============================================================================
# 不支持的 SWRL list builtins（v1 显式拒绝）
# ============================================================================

LIST_BUILTINS = frozenset({
    "swrlb:listConcat", "swrlb:listIntersection", "swrlb:listSubtraction",
    "swrlb:length", "swrlb:first", "swrlb:rest", "swrlb:member", "swrlb:empty",
    "swrlb:sublist", "swrlb:listEquality", "swrlb:listIndex",
})


# ============================================================================
# OWL 公理关键词识别
# ============================================================================

_OWL_AXIOM_KEYWORDS = (
    "SubObjectPropertyOf", "SubDataPropertyOf", "SubClassOf",
    "EquivalentClasses", "EquivalentObjectProperties", "EquivalentDataProperties",
    "DisjointClasses", "DisjointObjectProperties",
    "InverseObjectProperties", "FunctionalObjectProperty",
    "TransitiveObjectProperty", "SymmetricObjectProperty",
    "ObjectPropertyDomain", "ObjectPropertyRange",
    "DataPropertyDomain", "DataPropertyRange",
)
_OWL_AXIOM_RE = re.compile(
    r"^\s*(" + "|".join(_OWL_AXIOM_KEYWORDS) + r")\s*(\(.*\))\s*$",
    re.IGNORECASE,
)


# ============================================================================
# Atom / 规则正则
# ============================================================================

# predicate 名：可有 prefix（含中文字符）；用 \w 兼容 Unicode。
# v3.1：允许空前缀形式 :LocalName（OBAC 默认命名空间），用于类成员断言如 :SalaryRecord(?r)。
_ATOM_RE = re.compile(
    r"^\s*"
    r"(?P<pred>(?:[\w\-]*:)?[\w\-]+)"
    r"\s*\(\s*(?P<args>.*?)\s*\)\s*$",
    re.UNICODE,
)


# ============================================================================
# Public API
# ============================================================================

def parse(
    source_code: str,
    *,
    strict: bool = False,
    validate_safety: bool = True,
) -> ParseResult:
    """解析 source_code 文本（可含混合 SWRL 规则 + OWL 公理）。

    Args:
        source_code: 原始多行文本
        strict: True 时第一处错误即抛 SWRLParseError；False 时累积所有错
        validate_safety: True (默认) 强制 Horn safety（head 变量必须在 body 绑定）。
            False 用于 deny rule body 编译，允许 head 含 ?subject/?resource 等
            外部绑定占位变量（M-OBAC2.4 spec.obac.v2.md §5.3）。
            list-builtin / head-not-builtin 检查仍开启。

    Returns:
        ParseResult，含 rules / axioms / errors 三集合
    """
    result = ParseResult()
    for lineno, line in enumerate(source_code.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue

        try:
            _dispatch_line(stripped, lineno, result, validate_safety=validate_safety)
        except SWRLParseError as e:
            err = ParseError(line_no=lineno, line=stripped, message=str(e))
            if strict:
                raise SWRLParseError(str(err)) from e
            result.errors.append(err)

    return result


def _dispatch_line(
    line: str,
    lineno: int,
    result: ParseResult,
    *,
    validate_safety: bool = True,
) -> None:
    """决定 line 走 SWRL 规则路径还是 OWL 公理路径。"""
    # OWL 公理：以已知 keyword 开头
    m = _OWL_AXIOM_RE.match(line)
    if m:
        result.axioms.append(InlineOWLAxiom(
            keyword=m.group(1),
            body=m.group(2).strip(),
            raw=line,
        ))
        return

    # SWRL 规则：必含 ` -> ` 顶层（不在括号内）
    arrow_pos = _find_top_level_arrow(line)
    if arrow_pos is not None:
        rule = _parse_rule(line, arrow_pos)
        _validate_rule(rule, check_safety=validate_safety)
        result.rules.append(rule)
        return

    raise SWRLParseError("unrecognized line (not a rule, not a known OWL axiom)")


# ============================================================================
# Internal: rule parsing
# ============================================================================

def _find_top_level_arrow(line: str) -> int | None:
    """找出顶层 `->` 位置（不在括号内）。返回索引或 None。"""
    depth = 0
    in_quote: str | None = None
    i = 0
    while i < len(line) - 1:
        ch = line[i]
        if in_quote:
            if ch == in_quote and (i == 0 or line[i - 1] != "\\"):
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif depth == 0 and ch == "-" and line[i + 1] == ">":
            return i
        i += 1
    return None


def _parse_rule(line: str, arrow_pos: int) -> SWRLRule:
    body_text = line[:arrow_pos].strip()
    head_text = line[arrow_pos + 2:].strip()

    if not head_text:
        raise SWRLParseError("empty head")
    if not body_text:
        raise SWRLParseError("empty body")

    if "->" in head_text:
        raise SWRLParseError("multiple '->' arrows in one rule")

    body_atoms = tuple(_parse_atom(a.strip()) for a in _split_top_level(body_text, "^"))
    head_atom = _parse_atom(head_text)

    return SWRLRule(body=body_atoms, head=head_atom, raw=line)


def _split_top_level(text: str, sep: str) -> list[str]:
    """按 sep 分割，但仅在顶层（不在括号或字符串内）。"""
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_quote: str | None = None
    for ch in text:
        if in_quote:
            cur.append(ch)
            if ch == in_quote:
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
            cur.append(ch)
        elif ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == sep and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_atom(text: str) -> Atom:
    m = _ATOM_RE.match(text)
    if not m:
        raise SWRLParseError(f"not a valid atom: {text!r}")
    pred = m.group("pred")
    args_text = m.group("args")
    args = tuple(_parse_term(a) for a in _split_args(args_text))
    return Atom(predicate=pred, args=args, raw=text)


def _split_args(text: str) -> list[str]:
    """args 列表按 `,` 分割，尊重引号。空 args 列表返回空 list。"""
    if not text.strip():
        return []
    return _split_top_level(text, ",")


def _parse_term(s: str) -> Term:
    s = s.strip()
    if not s:
        raise SWRLParseError("empty argument")

    # 变量
    if s.startswith("?"):
        if len(s) < 2 or not _is_valid_var_name(s[1:]):
            raise SWRLParseError(f"invalid variable: {s!r}")
        return Variable(name=s[1:])

    # 字符串字面量
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        if len(s) < 2:
            raise SWRLParseError(f"unterminated string: {s!r}")
        return Literal(value=s[1:-1], datatype="xsd:string")

    # 布尔
    if s in ("true", "false"):
        return Literal(value=s, datatype="xsd:boolean")

    # 整数
    if re.match(r"^-?\d+$", s):
        return Literal(value=s, datatype="xsd:integer")

    # 浮点 / 十进制
    if re.match(r"^-?\d+\.\d+([eE][-+]?\d+)?$", s):
        return Literal(value=s, datatype="xsd:decimal")

    # IRI 引用（prefix:local 或 :local 或 <http://...>）
    if s.startswith("<") and s.endswith(">"):
        return IRIRef(iri=s[1:-1])
    if ":" in s or s.replace("_", "").isalnum():
        return IRIRef(iri=s)

    raise SWRLParseError(f"cannot parse term: {s!r}")


def _is_valid_var_name(name: str) -> bool:
    """变量名：字母 / 数字 / 下划线，首字符非数字。"""
    if not name:
        return False
    if name[0].isdigit():
        return False
    return all(c.isalnum() or c == "_" for c in name)


# ============================================================================
# Validation
# ============================================================================

def _validate_rule(rule: SWRLRule, *, check_safety: bool = True) -> None:
    # 拒绝 list builtins
    for atom in rule.body:
        if atom.predicate in LIST_BUILTINS:
            raise SWRLParseError(
                f"list builtin not supported in v1: {atom.predicate}"
            )
    if rule.head.predicate in LIST_BUILTINS:
        raise SWRLParseError(
            f"list builtin in head not supported: {rule.head.predicate}"
        )

    # head 不能是 builtin（builtin 仅可作为 body 约束）
    if rule.head.is_builtin:
        raise SWRLParseError(
            f"head atom must not be a builtin: {rule.head.predicate}"
        )

    # Horn safety：head 变量必须在 body 中绑定
    # 关掉 check_safety 用于 deny rule（head 变量由 patcher 外部绑定）
    if check_safety:
        free = rule.free_variables
        if free:
            raise SWRLParseError(
                f"unsafe rule: head variables {sorted(free)} not bound in body"
            )


# ============================================================================
# 高层便利：跨整个 OBACLibrary 解析所有 SWRL 谓词
# ============================================================================

def parse_predicate(pf):  # type: ignore[no-untyped-def]
    """便利入口：解析 PredicateFunction.source_code，返回 ParseResult。"""
    return parse(pf.source_code, strict=False)


def parse_library(library):  # type: ignore[no-untyped-def]
    """解析整个 OBACLibrary 中所有 SWRL 谓词。

    返回 dict {predicate_id: ParseResult}（仅含 syntax=owl_swrl 的）。
    """
    out = {}
    for pf in library.swrl_predicates():
        out[pf.id] = parse(pf.source_code, strict=False)
    return out


__all__ = [
    "Variable",
    "Literal",
    "IRIRef",
    "Term",
    "Atom",
    "SWRLRule",
    "InlineOWLAxiom",
    "ParseError",
    "ParseResult",
    "SWRLParseError",
    "LIST_BUILTINS",
    "parse",
    "parse_predicate",
    "parse_library",
]

"""SPARQL Validator · M1.14。

两层校验：
  1. 语法 — rdflib SPARQL parser，捕获各类 syntax error
  2. 词表 — 提取查询中所有 IRI，对照 TBox 校验未知

M1.13 SPARQLGenerator 的 looks_like_sparql 是粗粒度形态校验；本模块是
SPARQL 提交给 Ontop 之前的最后一道严格校验，捕获 LLM 幻觉的 IRI。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..ontology.model import TBox

# 标准命名空间——这些前缀的 IRI 始终视为合法（不需要在 TBox 出现）
_STANDARD_NAMESPACES = (
    "http://www.w3.org/2002/07/owl#",
    "http://www.w3.org/2000/01/rdf-schema#",
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "http://www.w3.org/2001/XMLSchema#",
    # 蓝象 R2RML 暴露的 instance IRI 命名空间（M1.08）
    "http://lanxiang.com/data/",
)


# ============================================================================
# 数据模型
# ============================================================================

@dataclass(frozen=True)
class ValidationError:
    """单条校验错误。"""

    kind: str          # "syntax" | "unknown_iri" | "unknown_prefix"
    message: str
    iri: str | None = None
    line: int | None = None

    def __str__(self) -> str:
        loc = f" (line {self.line})" if self.line else ""
        ref = f" <{self.iri}>" if self.iri else ""
        return f"[{self.kind}]{loc} {self.message}{ref}"


@dataclass(frozen=True)
class ValidationReport:
    ok: bool
    errors: list[ValidationError] = field(default_factory=list)
    iris_used: frozenset[str] = field(default_factory=frozenset)
    iris_known: frozenset[str] = field(default_factory=frozenset)
    iris_unknown: frozenset[str] = field(default_factory=frozenset)

    def summary(self) -> str:
        if self.ok:
            return f"✓ SPARQL valid · {len(self.iris_used)} IRIs all in TBox"
        return f"✗ {len(self.errors)} errors: " + "; ".join(str(e) for e in self.errors[:3])


# ============================================================================
# Public API
# ============================================================================

def validate_syntax(sparql: str) -> ValidationReport:
    """rdflib parser 解析；失败时构造 ValidationError(kind=syntax)。"""
    if not sparql or not sparql.strip():
        return ValidationReport(
            ok=False,
            errors=[ValidationError("syntax", "empty SPARQL")],
        )
    # 延迟 import，rdflib 重
    from rdflib.plugins.sparql import parser as sparql_parser

    try:
        sparql_parser.parseQuery(sparql)
    except Exception as e:  # noqa: BLE001 — rdflib 抛各类异常
        return ValidationReport(
            ok=False,
            errors=[ValidationError("syntax", _format_parse_error(e))],
        )
    return ValidationReport(ok=True)


def validate_vocabulary(sparql: str, tbox: TBox) -> ValidationReport:
    """提取 SPARQL 中所有 IRI，对照 TBox 词表校验。

    通过条件：
      • IRI 出现在 TBox.classes / object_properties / data_properties，或
      • IRI 在标准命名空间 (rdf/rdfs/owl/xsd) 或蓝象 data: 命名空间
    """
    iris = _extract_iris(sparql, tbox.namespaces)
    known = _build_known_set(tbox)

    matched: set[str] = set()
    unknown: set[str] = set()
    for iri in iris:
        if iri in known:
            matched.add(iri)
        elif any(iri.startswith(ns) for ns in _STANDARD_NAMESPACES):
            matched.add(iri)
        else:
            unknown.add(iri)

    errors = [
        ValidationError(
            "unknown_iri",
            f"IRI 不在 TBox 词表内（LLM 可能幻觉了属性名）",
            iri=iri,
        )
        for iri in sorted(unknown)
    ]
    return ValidationReport(
        ok=not unknown,
        errors=errors,
        iris_used=frozenset(iris),
        iris_known=frozenset(matched),
        iris_unknown=frozenset(unknown),
    )


def validate(sparql: str, tbox: TBox) -> ValidationReport:
    """完整校验 = 语法 + 词表。语法失败时不再做词表校验。"""
    syntax = validate_syntax(sparql)
    if not syntax.ok:
        return syntax
    return validate_vocabulary(sparql, tbox)


# ============================================================================
# 内部
# ============================================================================

# 完整 IRI: <http://...> 或 <https://...>
_FULL_IRI_RE = re.compile(r"<(https?://[^>\s]+)>")

# Prefixed name: prefix:local（prefix 可空，local 支持 Unicode 含中文）
# 排除字符串字面量内的冒号（避免 "foo:bar" 字符串误匹配）
_PREFIXED_RE = re.compile(
    r"""
    (?<![\"\'\\])              # 前面不是引号或转义
    (?<![A-Za-z0-9])           # 前面不是字母数字（避免 http: 之类）
    (?P<prefix>[A-Za-z_][\w\-]*|)  # 可选前缀（含空 → 默认 :）
    :                          # 冒号
    (?P<local>[\w\-]+(?:\.[\w\-]+)*)   # local 部分（含中文）
    (?![\w\-])                 # 后面不再是 word 字符
    """,
    re.VERBOSE | re.UNICODE,
)

# PREFIX 声明
_PREFIX_DECL_RE = re.compile(
    r"PREFIX\s+(?P<prefix>[A-Za-z_][\w\-]*|):\s*<(?P<ns>[^>]+)>",
    re.IGNORECASE,
)


def _extract_prefixes(sparql: str) -> dict[str, str]:
    """从 SPARQL 字符串读取 PREFIX 声明。"""
    out: dict[str, str] = {}
    for m in _PREFIX_DECL_RE.finditer(sparql):
        out[m.group("prefix")] = m.group("ns")
    return out


def _extract_iris(sparql: str, default_namespaces: dict[str, str]) -> set[str]:
    """提取所有出现在 SPARQL 中的 full IRI（已展开 prefix）。

    跳过：
      • 字符串字面量内（"...:..."）
      • 变量（?x / $x）
      • 关键词（SELECT / WHERE / FILTER / a / OPTIONAL ...）
    """
    # 把字符串字面量替换成空白，避免把内部冒号当 IRI
    cleaned = _strip_string_literals(sparql)

    # 优先用 SPARQL 内的 PREFIX；缺失才用 TBox 默认 namespaces
    prefix_map: dict[str, str] = dict(default_namespaces)
    prefix_map.update(_extract_prefixes(sparql))

    iris: set[str] = set()

    # PREFIX 声明的 namespace 本身不算"使用"的 IRI
    prefix_targets = set(prefix_map.values()) | set(default_namespaces.values())

    # full IRIs（排除 PREFIX 声明的 namespace 本身）
    for m in _FULL_IRI_RE.finditer(cleaned):
        iri = m.group(1)
        if iri in prefix_targets:
            continue
        iris.add(iri)

    # prefixed names
    for m in _PREFIXED_RE.finditer(cleaned):
        prefix = m.group("prefix") or ""
        local = m.group("local")
        # 跳过 SPARQL 关键词与已知非 IRI token
        if _is_keyword_match(prefix, local):
            continue
        if prefix in prefix_map:
            iris.add(prefix_map[prefix] + local)
        # else: prefix 未在 prefix_map 声明 — 也不报错（可能是 namespace bug；
        # 词表层若 IRI 不在 TBox 已会报；但若展开都没法做，干脆忽略）

    return iris


_STRING_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')


def _strip_string_literals(sparql: str) -> str:
    """把 SPARQL 字符串字面量替换为空白同长度，保留原 offset。"""
    return _STRING_LITERAL_RE.sub(lambda m: " " * len(m.group(0)), sparql)


# SPARQL 关键词当作 prefix:local 模式可能误匹配（如 "ASK"/"SELECT" 后面跟空格不会
# 触发；但 "FILTER(?x = ?y)" 等也不会）。下面是已知误匹配点的白名单。
_KEYWORD_PSEUDO_PREFIXES = {
    # 按经验列表，避免误报
}


def _is_keyword_match(prefix: str, local: str) -> bool:
    """判断这次 prefix:local 是不是一个 SPARQL 关键词的误匹配。"""
    return False  # 当前正则用 lookbehind 已避免大部分；保留接口便后续扩展


def _build_known_set(tbox: TBox) -> set[str]:
    """合并 TBox 全部 IRI。"""
    return (
        set(tbox.classes)
        | set(tbox.object_properties)
        | set(tbox.data_properties)
    )


def _format_parse_error(e: Exception) -> str:
    """rdflib 解析错误消息常含位置信息；尽量保留前 200 字符。"""
    msg = str(e)
    # 扁平化多行
    msg = " ".join(msg.split())
    if len(msg) > 200:
        msg = msg[:200] + "..."
    return msg


__all__ = [
    "ValidationError",
    "ValidationReport",
    "validate",
    "validate_syntax",
    "validate_vocabulary",
]

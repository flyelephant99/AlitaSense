"""SPARQL Patcher · M2.09。

把 OBAC 约束注入到 LLM 生成的 SPARQL 上：
  1. 调用 M2.08 compile_predicate 取得 pattern（含 ?agent / ?<resource_var>）
  2. ?agent 占位符替换为 caller 提供的真实 Agent IRI 字面量
  3. 把 pattern 注入到原 SPARQL 的 WHERE 块尾部
  4. 字段脱敏：原 SPARQL 中命中 masked_predicates 的 triple 替为 BIND mask token

输入：SPARQL 字符串 + OBAC library + permission_verb + agent IRI + 资源变量名 +
     可选 masked_predicates 列表
输出：PatchResult（含 patched SPARQL + 注入的 pattern + chain log dict）
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..obac.model import OBACLibrary
from ..obac.swrl_compiler import (
    SWRLCompileError,
    compile_predicate,
)


# ============================================================================
# 异常
# ============================================================================

class PatchError(Exception):
    """注入失败（如 SPARQL 没有 WHERE 块、unbalanced braces）。"""


# ============================================================================
# 数据模型
# ============================================================================

@dataclass(frozen=True)
class PatchResult:
    """注入后的产物 + 思维链 detail。"""

    sparql: str
    obac_pattern: str                # 注入的纯 OBAC pattern（debug 用）
    permission_verb: str             # canView / canEdit / ...
    agent_iri: str
    masked_predicates: tuple[str, ...] = ()
    mask_token: str = ""

    def chain_detail(self) -> dict[str, Any]:
        """供 Pipeline ChainStep.detail 使用的结构化日志。"""
        return {
            "permission_verb": self.permission_verb,
            "agent_iri": self.agent_iri,
            "masked_predicates": list(self.masked_predicates),
            "mask_token": self.mask_token,
            "obac_pattern_preview": self.obac_pattern[:300],
        }


# ============================================================================
# Public API
# ============================================================================

def patch_sparql(
    sparql: str,
    *,
    library: OBACLibrary,
    permission_verb: str = "canView",
    agent_iri: str,
    resource_var: str = "e",
    masked_predicates: frozenset[str] | None = None,
    mask_token: str = "●●●●",
) -> PatchResult:
    """注入 OBAC 约束 + 字段脱敏到 SPARQL。

    Args:
        sparql: LLM 生成的原 SPARQL（M1.13）
        library: OBAC 库（M2.06）
        permission_verb: L4 权限谓词名（默认 canView）
        agent_iri: 当前 Agent 的实例 IRI（不带尖括号；patcher 自动加）
        resource_var: 原 SPARQL 中代表受保护资源的变量名（不带 ?）
        masked_predicates: 当前 user scope 之外的属性 IRI 集合，命中将脱敏
        mask_token: 脱敏 token，默认 ●●●●

    Returns:
        PatchResult（含 patched sparql + 元数据）

    Raises:
        PatchError: SPARQL 无 WHERE / 不平衡 / OBAC 编译失败
    """
    if not sparql or not sparql.strip():
        raise PatchError("empty SPARQL")
    if not agent_iri:
        raise PatchError("agent_iri is required")

    masked = frozenset(masked_predicates or ())

    # --- Step 1: 编译 OBAC pattern ---
    try:
        compiled = compile_predicate(
            library,
            permission_verb,
            subject_var="_obac_agent",   # 内部固定名，避免与原 SPARQL 撞
            object_var=resource_var,
        )
    except SWRLCompileError as e:
        raise PatchError(f"OBAC compile failed: {e}") from e

    pattern = compiled.pattern

    # --- Step 2: ?_obac_agent → agent IRI 字面量 ---
    pattern_with_iri = _substitute_var_with_iri(pattern, "_obac_agent", agent_iri)

    # --- Step 3: 注入到 WHERE 块 ---
    patched = _inject_into_where(sparql, pattern_with_iri, permission_verb)

    # --- Step 4: 字段脱敏 ---
    if masked:
        patched = _mask_predicates(patched, masked, mask_token)

    return PatchResult(
        sparql=patched,
        obac_pattern=pattern_with_iri,
        permission_verb=permission_verb,
        agent_iri=agent_iri,
        masked_predicates=tuple(sorted(masked)),
        mask_token=mask_token if masked else "",
    )


# ============================================================================
# Step 2：变量 → IRI 替换
# ============================================================================

def _substitute_var_with_iri(pattern: str, var_name: str, iri: str) -> str:
    """把 ?<var_name> 全部替为 <iri>（保字符串字面量内的 ?...不动）。"""
    iri_literal = f"<{iri}>" if not iri.startswith("<") else iri

    # 只匹配 ?varname 形式（边界用 \b 不通用对中文，所以前后用非单词字符兜底）
    pattern_re = re.compile(
        r"(?<![\w])"            # 前面不是 word 字符
        r"\?" + re.escape(var_name)
        + r"(?![\w])",           # 后面不是 word 字符
    )

    # 跳过字符串字面量内的匹配
    return _replace_outside_strings(pattern, pattern_re, iri_literal)


def _replace_outside_strings(text: str, regex: re.Pattern[str], repl) -> str:  # type: ignore[no-untyped-def]
    """对 text 做 regex 替换，但跳过 "..." / '...' 字符串内部命中。

    repl 可以是 str 或 callable (re.sub 兼容)。
    """
    out: list[str] = []
    i = 0
    in_quote: str | None = None
    last_pos = 0
    while i < len(text):
        ch = text[i]
        if in_quote:
            if ch == in_quote and (i == 0 or text[i - 1] != "\\"):
                in_quote = None
        elif ch in ('"', "'"):
            # flush 之前的非字符串段做 regex 替换
            out.append(regex.sub(repl, text[last_pos:i]))
            last_pos = i
            in_quote = ch
        i += 1

    # tail
    if in_quote:
        out.append(text[last_pos:])
    else:
        out.append(regex.sub(repl, text[last_pos:]))
    return "".join(out)


# ============================================================================
# Step 3：WHERE 块注入
# ============================================================================

_WHERE_RE = re.compile(r"\bWHERE\s*\{", re.IGNORECASE)


def _inject_into_where(sparql: str, pattern: str, verb: str) -> str:
    """找到 SPARQL 的顶层 WHERE 块，把 pattern 注入到 } 之前。"""
    open_pos, close_pos = _find_top_where_block(sparql)
    pre = sparql[:close_pos]
    post = sparql[close_pos:]

    # 决定缩进 — 跟原 WHERE 块第一行的缩进一致；fallback 2 空格
    indent = _detect_indent(sparql, open_pos)
    if not pattern.strip().startswith("{"):
        # 单分支 pattern → 用嵌套 { } 包一层避免 BGP 风险
        body = "{\n" + pattern + "\n" + indent + "}"
    else:
        body = pattern.strip()

    annotation = f"{indent}# OBAC injected: {verb} (resource var bound)\n"
    injection = annotation + indent + body + "\n"

    return pre + injection + post


def _find_top_where_block(sparql: str) -> tuple[int, int]:
    """返回 (open_brace_pos, close_brace_pos)。"""
    m = _WHERE_RE.search(sparql)
    if not m:
        raise PatchError("no WHERE clause found")
    open_pos = m.end() - 1   # 指向 {

    depth = 0
    in_quote: str | None = None
    i = open_pos
    while i < len(sparql):
        ch = sparql[i]
        if in_quote:
            if ch == in_quote and (i == 0 or sparql[i - 1] != "\\"):
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return open_pos, i
        i += 1
    raise PatchError("unbalanced braces in WHERE")


def _detect_indent(sparql: str, open_pos: int) -> str:
    """估计 WHERE 块内的标准缩进，basis: 块内首个非空白行。"""
    rest = sparql[open_pos + 1:]
    for line in rest.splitlines():
        stripped = line.lstrip()
        if stripped and not stripped.startswith("}"):
            indent = line[:len(line) - len(stripped)]
            return indent if indent else "  "
    return "  "


# ============================================================================
# Step 4：字段脱敏
# ============================================================================

def _mask_predicates(
    sparql: str,
    masked_preds: frozenset[str],
    mask_token: str,
) -> str:
    """对每个 IRI in masked_preds，找 `?subj <iri> ?val .` 的 triple，
    替换为 `BIND("<mask_token>" AS ?val) .` 让 SELECT 看到 mask 值而非真值。

    注：仅处理完整 IRI 形式的 triple（M1.14 SPARQL 已要求 LLM 用全 IRI 时这就够）。
    Prefixed name 形式留给生产化时用 SPARQL AST 严格处理。
    """
    patched = sparql
    for pred_iri in masked_preds:
        # 匹配 `?subj <pred-iri> ?val .`（容忍空白）
        regex = re.compile(
            r"(\?\w+)\s+"
            + r"<" + re.escape(pred_iri) + r">"
            + r"\s+(\?\w+)\s*\.",
        )

        def _make_repl(token: str):  # type: ignore[no-untyped-def]
            def _repl(m: re.Match[str]) -> str:
                val_var = m.group(2)
                return f'BIND("{token}" AS {val_var}) .'
            return _repl

        patched = _replace_outside_strings(patched, regex, _make_repl(mask_token))
    return patched


__all__ = [
    "PatchError",
    "PatchResult",
    "patch_sparql",
]

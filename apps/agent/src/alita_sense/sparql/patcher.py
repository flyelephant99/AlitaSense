"""SPARQL Patcher · M2.09 + M-OBAC2.5。

把 OBAC 约束注入到 LLM 生成的 SPARQL 上：
  1. 对 permission_verbs 中每个动词：
     - 若提供 closure：用 compile_predicate_with_closure 自动 UNION 子属性规则
     - 否则用 compile_predicate
  2. 多动词按 combinator (AND|OR) 组合
  3. 调 compile_deny_pattern 把 deny FILTER NOT EXISTS 块拼到 OBAC pattern 末尾
  4. ?agent 占位符替换为 caller 提供的真实 Agent IRI 字面量
  5. 把 pattern 注入到原 SPARQL 的 WHERE 块尾部
  6. 字段脱敏：原 SPARQL 中命中 masked_predicates 的 triple 替为 BIND mask token

v2 改造（spec.obac.v2.md §5）：
  • 删除 inject_ownership=False 后门（§5.6）
  • permission_verb → permission_verbs 列表 + combinator（§5.2）
  • 集成 compile_predicate_with_closure / compile_deny_pattern（§5.1 / §5.3）
  • 新增 agent_iri_whitelist 校验（§5.6）
  • 新增 policy_fingerprint 注入 chain detail（§5.7）
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ..obac.model import OBACLibrary
from ..obac.swrl_compiler import (
    SWRLCompileError,
    compile_deny_pattern,
    compile_predicate,
    compile_predicate_with_closure,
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
    obac_pattern: str                       # 注入的纯 OBAC pattern（debug 用）
    permission_verbs: tuple[str, ...]        # v2: 列表（v1: 单值仍兼容）
    agent_iri: str
    masked_predicates: tuple[str, ...] = ()
    mask_token: str = ""
    # v2 (M-OBAC2.5)：
    combinator: str = "AND"                  # 多动词组合方式
    deny_rules_applied: tuple[str, ...] = ()  # 触发的 deny rule id
    closure_used: bool = False                # 是否做了子属性 UNION 展开
    policy_fingerprint: str = ""              # YAML+closure SHA256
    library_version: str = ""                 # OBAC YAML spec_version
    active_l4_count: int = 0                  # L4 active 动词数

    @property
    def permission_verb(self) -> str:
        """v1 兼容属性：返回 verbs 列表的首项。"""
        return self.permission_verbs[0] if self.permission_verbs else ""

    def chain_detail(self) -> dict[str, Any]:
        """供 Pipeline ChainStep.detail 使用的结构化日志。"""
        return {
            "permission_verb": self.permission_verb,    # v1 兼容
            "permission_verbs": list(self.permission_verbs),
            "combinator": self.combinator,
            "agent_iri": self.agent_iri,
            "masked_predicates": list(self.masked_predicates),
            "mask_token": self.mask_token,
            "obac_pattern_preview": self.obac_pattern[:300],
            "deny_rules_applied": list(self.deny_rules_applied),
            "closure_used": self.closure_used,
            "policy_fingerprint": self.policy_fingerprint,
            "library_version": self.library_version,
            "active_l4_count": self.active_l4_count,
        }


# ============================================================================
# Public API
# ============================================================================

def patch_sparql(
    sparql: str,
    *,
    library: OBACLibrary,
    permission_verbs: str | list[str] | tuple[str, ...] = "canView",
    combinator: str = "AND",
    agent_iri: str,
    resource_var: str = "e",
    closure: dict[str, list[str]] | None = None,
    deny_rules: list[dict] | None = None,  # type: ignore[type-arg]
    masked_predicates: frozenset[str] | None = None,
    mask_token: str = "●●●●",
    agent_iri_whitelist: frozenset[str] | None = None,
    policy_fingerprint: str | None = None,
) -> PatchResult:
    """注入 OBAC 约束 + 字段脱敏到 SPARQL（v2，spec.obac.v2.md §5）。

    Args:
        sparql: LLM 生成的原 SPARQL（M1.13）
        library: OBAC 库（M2.06）
        permission_verbs: L4 权限谓词名（单值或列表）。默认 canView。
        combinator: 多动词组合方式 AND（默认）/OR。AND = 全部满足；OR = 任一满足。
        agent_iri: 当前 Agent 的实例 IRI（不带尖括号；patcher 自动加）
        resource_var: 原 SPARQL 中代表受保护资源的变量名（不带 ?）
        closure: 子属性闭包 {sub: [supers]}，由 lint_obac.py 产出。提供时
            自动 UNION 展开（spec §5.1）。
        deny_rules: deny 规则列表（YAML 顶层 deny_rules section）。提供时
            按 applies_to 匹配，发射 FILTER NOT EXISTS 块（spec §5.3）。
        masked_predicates: 当前 user scope 之外的属性 IRI 集合，命中将脱敏
        mask_token: 脱敏 token，默认 ●●●●
        agent_iri_whitelist: agent IRI 白名单。None=不校验；非 None 时
            agent_iri 必须 ∈ whitelist 否则抛 PatchError（spec §5.6 防 IRI 伪造）
        policy_fingerprint: 策略 SHA256，写入 chain detail 供审计（spec §5.7）

    Returns:
        PatchResult（含 patched sparql + chain log 元数据）

    Raises:
        PatchError: SPARQL 无 WHERE / 不平衡 / OBAC 编译失败 / agent_iri 非法

    v2 变更：
      • 删除 inject_ownership=False 后门（§5.6）：所有非 admin 用户均走完整注入
      • permission_verb → permission_verbs 列表
      • 集成 compile_predicate_with_closure / compile_deny_pattern
    """
    if not sparql or not sparql.strip():
        raise PatchError("empty SPARQL")
    if not agent_iri:
        raise PatchError("agent_iri is required")
    if combinator not in ("AND", "OR"):
        raise PatchError(f"combinator must be AND or OR, got {combinator!r}")

    # 归一化 verbs
    if isinstance(permission_verbs, str):
        verbs: tuple[str, ...] = (permission_verbs,)
    else:
        verbs = tuple(permission_verbs)
    if not verbs:
        raise PatchError("permission_verbs is empty")

    # --- Step 0: agent IRI 校验 ---
    if agent_iri_whitelist is not None and agent_iri not in agent_iri_whitelist:
        raise PatchError(
            f"agent_iri {agent_iri!r} not in whitelist (size={len(agent_iri_whitelist)})"
        )

    masked = frozenset(masked_predicates or ())

    # --- Step 1: 逐动词编译 OBAC pattern ---
    try:
        verb_patterns: list[str] = []
        for verb in verbs:
            if closure:
                cp = compile_predicate_with_closure(
                    library,
                    verb,
                    closure=closure,
                    subject_var="_obac_agent",
                    object_var=resource_var,
                    fingerprint=policy_fingerprint,
                )
            else:
                cp = compile_predicate(
                    library,
                    verb,
                    subject_var="_obac_agent",
                    object_var=resource_var,
                )
            verb_patterns.append(cp.pattern)
    except SWRLCompileError as e:
        raise PatchError(f"OBAC compile failed: {e}") from e

    # --- Step 2: 多动词组合 ---
    if len(verb_patterns) == 1:
        combined_obac = verb_patterns[0]
    elif combinator == "AND":
        combined_obac = "\n".join(verb_patterns)
    else:  # OR
        combined_obac = _combine_or(verb_patterns)

    # --- Step 3: 追加 deny FILTER NOT EXISTS 块 ---
    deny_applied: list[str] = []
    if deny_rules:
        deny_blocks: list[str] = []
        for verb in verbs:
            block = compile_deny_pattern(
                deny_rules,
                verb,
                library,
                subject_var="_obac_agent",
                object_var=resource_var,
            )
            if block:
                deny_blocks.append(block)
                # 记录被触发的 deny rule id
                for dr in deny_rules:
                    if dr.get("applies_to") == verb:
                        deny_applied.append(dr.get("id", "?"))
        if deny_blocks:
            combined_obac = combined_obac + "\n" + "\n".join(deny_blocks)

    # --- Step 4: ?_obac_agent → 真实 agent IRI ---
    pattern_with_iri = _substitute_var_with_iri(combined_obac, "_obac_agent", agent_iri)

    # --- Step 5: 注入到 WHERE 块 ---
    annotation_verb = "+".join(verbs) + (f" ({combinator})" if len(verbs) > 1 else "")
    patched = _inject_into_where(sparql, pattern_with_iri, annotation_verb)

    # --- Step 6: 字段脱敏 ---
    if masked:
        patched = _mask_predicates(patched, masked, mask_token)

    # --- 元数据 ---
    return PatchResult(
        sparql=patched,
        obac_pattern=pattern_with_iri,
        permission_verbs=verbs,
        combinator=combinator,
        agent_iri=agent_iri,
        masked_predicates=tuple(sorted(masked)),
        mask_token=mask_token if masked else "",
        deny_rules_applied=tuple(deny_applied),
        closure_used=bool(closure),
        policy_fingerprint=policy_fingerprint or "",
        library_version=library.spec_version,
        active_l4_count=sum(1 for p in library.permission_verbs() if p.is_active),
    )


def _combine_or(patterns: list[str]) -> str:
    """多动词 OR 组合：用 SPARQL UNION 包裹各动词 pattern。"""
    pad = "  "
    inner_pad = "    "
    blocks: list[str] = []
    for p in patterns:
        lines = p.splitlines()
        indented = "\n".join(inner_pad + ln.lstrip() for ln in lines)
        blocks.append(pad + "{\n" + indented + "\n" + pad + "}")
    return "\n" + (pad + "UNION\n").join(blocks)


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

_PREFIX_DECL_RE = re.compile(
    r"PREFIX\s+(\w*)\s*:\s*<([^>]+)>", re.IGNORECASE,
)


def _build_prefix_map(sparql: str) -> dict[str, str]:
    """解析 SPARQL 顶部的 `PREFIX foo: <ns>` 声明，返回 {prefix_name: namespace}.

    空 prefix（默认）映射 key 为 ""，对应 `:local` 形式。
    """
    return {m.group(1): m.group(2) for m in _PREFIX_DECL_RE.finditer(sparql)}


def _iri_to_prefix_forms(iri: str, prefixes: dict[str, str]) -> list[str]:
    """把 full IRI 翻成所有可用的 prefix:local 短形式。

    e.g. iri="http://x/cap", prefixes={"": "http://x/", "ns": "http://x/"}
         → [":cap", "ns:cap"]
    """
    out: list[str] = []
    for prefix_name, namespace in prefixes.items():
        if iri.startswith(namespace):
            local = iri[len(namespace):]
            # SPARQL PN_LOCAL 要求：字母/数字/_，不含 `/`
            if local and re.match(r"^[A-Za-z_][\w]*$", local):
                out.append(f"{prefix_name}:{local}")
    return out


def _mask_predicates(
    sparql: str,
    masked_preds: frozenset[str],
    mask_token: str,
) -> str:
    """对每个 IRI in masked_preds，找 `?subj <iri> ?val .` 或 `?subj prefix:local ?val .`
    的 triple，替换为 `BIND("<mask_token>" AS ?val) .` 让 SELECT 看到 mask 值。

    支持两种谓词形式：
      • 完整 IRI: `?h <http://x/cap> ?v .`
      • Prefix-shortened: `?h :cap ?v .` 或 `?h ns:cap ?v .`
        （仅当 SPARQL 顶部声明了对应 PREFIX 且 local 部分是合法 PN_LOCAL）

    注：仍不处理 `;` 简写（多 triple 共主语），那需要 SPARQL AST。
    """
    patched = sparql
    prefixes = _build_prefix_map(sparql)

    def _make_repl(token: str):  # type: ignore[no-untyped-def]
        def _repl(m: re.Match[str]) -> str:
            val_var = m.group(2)
            return f'BIND("{token}" AS {val_var}) .'
        return _repl

    for pred_iri in masked_preds:
        # 形式 1：完整 IRI
        full_re = re.compile(
            r"(\?\w+)\s+"
            + r"<" + re.escape(pred_iri) + r">"
            + r"\s+(\?\w+)\s*\.",
        )
        patched = _replace_outside_strings(patched, full_re, _make_repl(mask_token))

        # 形式 2：所有 prefix-shortened 别名
        for short in _iri_to_prefix_forms(pred_iri, prefixes):
            short_re = re.compile(
                r"(\?\w+)\s+"
                + re.escape(short)
                # 紧跟分隔（空格或 ; 或 .），避免匹配 `:capX` 这种部分前缀
                + r"(?=\s)"
                + r"\s+(\?\w+)\s*\.",
            )
            patched = _replace_outside_strings(patched, short_re, _make_repl(mask_token))
    return patched


__all__ = [
    "PatchError",
    "PatchResult",
    "patch_sparql",
]

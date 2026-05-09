#!/usr/bin/env python3
"""OBAC Policy Lint · M-OBAC2.1 · spec.obac.v2.md §3.4.

构建期跑：解析 OBAC YAML，做 schema/链式失活/不可达/零绑定 检查 +
子属性闭包预计算 + 策略指纹生成。

Usage:
    uv run python scripts/lint_obac.py \\
        --yaml ../../tests/obac_predicate_functions_builtin_v3.yaml \\
        [--tbox ../../tests/蓝象工商数据0503.ttl] \\
        --out-dir ../../ontology/derived

Outputs (写入 --out-dir):
    - policy_lint_report.md      人读报告（ERROR/WARN/INFO 分类）
    - l4_subprop_closure.json    子属性闭包，被 swrl_compiler 消费
    - policy_fingerprint.txt     SHA256(YAML + closure)，注入 chain log

Exit code:
    0 = 无 ERROR
    1 = 有 ERROR
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

# 让 src/alita_sense 可被 import（与 verify_inputs.py 同模式）
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from alita_sense.obac.swrl_parser import parse_predicate  # noqa: E402
from alita_sense.obac.yaml_loader import load_obac_library  # noqa: E402


# ============================================================================
# Finding 数据模型
# ============================================================================

SEVERITIES = ("ERROR", "WARN", "INFO")


@dataclass(frozen=True)
class LintFinding:
    severity: str  # ERROR | WARN | INFO
    code: str  # SCH-001, DEP-001, REACH-001, BIND-001, SWRL-001, DENY-001
    message: str
    context: str = ""


# ============================================================================
# 检查项
# ============================================================================

# L1 axioms 不参与 SWRL 推理链，仅声明 TBox 词汇；这些条目的 status
# 含义是"是否激活作为可见词汇"，不参与链式失活检测的引用方一侧。
SKIP_BODY_REF_LAYERS: frozenset[str] = frozenset({"L1"})


def _strip_prefix(name: str) -> str:
    """`lx:canView` / `:canView` / `canView` → `canView`。"""
    return name.split(":", 1)[1] if ":" in name else name


def check_chain_alive(library) -> list[LintFinding]:  # type: ignore[no-untyped-def]
    """active 谓词的 body 引用必须全部 active（链式失活检测）。"""
    findings: list[LintFinding] = []
    for pf in library.active():
        if not pf.is_swrl:
            continue
        result = parse_predicate(pf)
        for rule in result.rules:
            for atom in rule.body:
                if atom.is_builtin:
                    continue
                ref = _strip_prefix(atom.predicate)
                if not library.has(ref):
                    # 可能是 TBox 数据属性 / 类，留给 BIND-001 处理
                    continue
                target = library.by_name(ref)
                if not target.is_active:
                    findings.append(
                        LintFinding(
                            "ERROR",
                            "DEP-001",
                            f"{pf.id} {pf.name} body references inactive "
                            f"{target.id} {target.name}",
                            context=str(rule)[:160],
                        )
                    )
    return findings


def check_swrl_parse(library) -> list[LintFinding]:  # type: ignore[no-untyped-def]
    """SWRL 解析错误上报。"""
    findings: list[LintFinding] = []
    for pf in library:
        if not pf.is_swrl:
            continue
        result = parse_predicate(pf)
        for err in result.errors:
            findings.append(
                LintFinding(
                    "ERROR",
                    "SWRL-001",
                    f"{pf.id} {pf.name}: {err.message}",
                    context=err.line[:120],
                )
            )
    return findings


def check_reachability(library) -> list[LintFinding]:  # type: ignore[no-untyped-def]
    """active L2/L3 谓词若不被任何 active L4 间接引用 → INFO（不阻断）。"""
    findings: list[LintFinding] = []

    refs: dict[str, set[str]] = defaultdict(set)
    for pf in library.active():
        if not pf.is_swrl:
            continue
        result = parse_predicate(pf)
        for rule in result.rules:
            for atom in rule.body:
                if atom.is_builtin:
                    continue
                ref = _strip_prefix(atom.predicate)
                if library.has(ref):
                    refs[pf.name].add(ref)

    reachable: set[str] = set()
    stack = [pf.name for pf in library.permission_verbs() if pf.is_active]
    while stack:
        cur = stack.pop()
        if cur in reachable:
            continue
        reachable.add(cur)
        stack.extend(refs.get(cur, set()))

    for pf in library.active():
        if pf.layer in ("L2", "L3") and pf.name not in reachable:
            findings.append(
                LintFinding(
                    "INFO",
                    "REACH-001",
                    f"{pf.id} {pf.name} active but not transitively referenced "
                    f"by any active L4 (dead code candidate)",
                )
            )
    return findings


def check_zero_binding(library, tbox_path: Path) -> list[LintFinding]:  # type: ignore[no-untyped-def]
    """active 谓词在 TBox 中应有 owl:ObjectProperty / owl:Class / owl:DatatypeProperty 声明。"""
    findings: list[LintFinding] = []
    try:
        from rdflib import OWL, RDF, Graph
    except ImportError:
        findings.append(
            LintFinding(
                "INFO",
                "BIND-000",
                "rdflib unavailable — skipped TBox cross-check",
            )
        )
        return findings

    g = Graph()
    try:
        g.parse(str(tbox_path), format="turtle")
    except Exception as e:  # noqa: BLE001
        findings.append(
            LintFinding(
                "WARN",
                "BIND-002",
                f"failed to parse TBox {tbox_path}: {e}",
            )
        )
        return findings

    declared: set[str] = set()
    for s, _, o in g.triples((None, RDF.type, None)):
        if o in (OWL.ObjectProperty, OWL.DatatypeProperty, OWL.Class):
            iri = str(s)
            local = iri.rsplit("#", 1)[-1].rsplit("/", 1)[-1]
            declared.add(local)

    for pf in library.active():
        if pf.layer in SKIP_BODY_REF_LAYERS:
            # L1 axioms ARE the TBox declarations themselves
            continue
        if pf.name not in declared:
            findings.append(
                LintFinding(
                    "WARN",
                    "BIND-001",
                    f"{pf.id} {pf.name}: no TBox declaration found "
                    f"(checked {len(declared)} declared symbols)",
                )
            )
    return findings


def check_pending_tbox(library) -> list[LintFinding]:  # type: ignore[no-untyped-def]
    """带 pending_tbox_extension 字段的谓词显式提示。"""
    findings: list[LintFinding] = []
    for pf in library:
        # PredicateFunction 是 frozen dataclass，pending_tbox_extension 不在 model
        # 字段中。直接读 yaml 原始 dict 才能拿；这里通过 vars() 兜底，缺则跳过。
        pending = getattr(pf, "pending_tbox_extension", None)
        if not pending:
            continue
        findings.append(
            LintFinding(
                "WARN",
                "BIND-003",
                f"{pf.id} {pf.name}: depends on TBox extensions (M-OBAC2.2)",
                context="; ".join(pending) if isinstance(pending, list) else str(pending),
            )
        )
    return findings


def check_deny_rules(deny_rules: list[dict]) -> list[LintFinding]:
    """deny_rules schema 校验。"""
    findings: list[LintFinding] = []
    required = ("id", "summary", "applies_to", "rule")
    seen_ids: set[str] = set()
    for idx, dr in enumerate(deny_rules):
        if not isinstance(dr, dict):
            findings.append(
                LintFinding("ERROR", "DENY-001", f"deny_rules[{idx}] is not a mapping")
            )
            continue
        missing = [f for f in required if f not in dr]
        if missing:
            findings.append(
                LintFinding(
                    "ERROR",
                    "DENY-001",
                    f"deny_rules[{idx}] (id={dr.get('id')!r}) missing fields: {missing}",
                )
            )
        rid = dr.get("id")
        if rid in seen_ids:
            findings.append(
                LintFinding("ERROR", "DENY-002", f"duplicate deny rule id: {rid!r}")
            )
        if rid:
            seen_ids.add(rid)
    return findings


# ============================================================================
# 子属性闭包
# ============================================================================


def compute_subprop_closure(library) -> dict[str, list[str]]:  # type: ignore[no-untyped-def]
    """从所有 SubObjectPropertyOf 公理推 transitive 子属性闭包。

    例：
      input axioms: SubObjectPropertyOf(:canEdit :canView)
                    SubObjectPropertyOf(:canDelete :canEdit)
      output: {"canDelete": ["canEdit", "canView"], "canEdit": ["canView"]}

    spec.obac.v2.md §3.2 输出物，由 swrl_compiler 消费。
    """
    direct: dict[str, set[str]] = defaultdict(set)
    for pf in library:
        result = parse_predicate(pf)
        for ax in result.axioms:
            if ax.keyword != "SubObjectPropertyOf":
                continue
            inner = ax.body.strip()
            if inner.startswith("("):
                inner = inner[1:]
            if inner.endswith(")"):
                inner = inner[:-1]
            tokens = inner.split()
            if len(tokens) != 2:
                continue
            sub = _strip_prefix(tokens[0].lstrip(":"))
            sup = _strip_prefix(tokens[1].lstrip(":"))
            direct[sub].add(sup)

    # transitive closure（朴素 fixed-point；规模在百级，足够）
    closure: dict[str, set[str]] = {k: set(v) for k, v in direct.items()}
    changed = True
    while changed:
        changed = False
        for k in list(closure):
            for sup in list(closure[k]):
                for super_sup in closure.get(sup, set()):
                    if super_sup not in closure[k]:
                        closure[k].add(super_sup)
                        changed = True

    return {k: sorted(v) for k, v in sorted(closure.items())}


# ============================================================================
# 报告渲染
# ============================================================================


def render_report(  # type: ignore[no-untyped-def]
    library,
    findings: list[LintFinding],
    deny_rules: list[dict],
    closure: dict[str, list[str]],
    fingerprint: str,
) -> str:
    s = library.stats()
    by_sev: dict[str, list[LintFinding]] = defaultdict(list)
    for f in findings:
        by_sev[f.severity].append(f)

    lines: list[str] = []
    lines.append("# OBAC Policy Lint Report")
    lines.append("")
    lines.append(f"- **Spec:** {library.metadata.spec_id} {library.spec_version}")
    lines.append(f"- **Generated:** {library.metadata.generated_at}")
    lines.append(f"- **Fingerprint:** `{fingerprint}`")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(
        f"- **Predicates:** {s['total']} total · "
        f"L1={s.get('layer_L1', 0)} L2={s.get('layer_L2', 0)} "
        f"L3={s.get('layer_L3', 0)} L4={s.get('layer_L4', 0)}"
    )
    lines.append(f"- **Active:** {len(library.active())} / {s['total']}")
    lines.append(f"- **Deny rules:** {len(deny_rules)}")
    lines.append(
        f"- **Sub-property closure:** {len(closure)} subordinate verbs"
        + (f" → {', '.join(sorted(closure))}" if closure else "")
    )
    lines.append("")
    lines.append(
        f"- **Findings:** {len(by_sev['ERROR'])} ERROR · "
        f"{len(by_sev['WARN'])} WARN · {len(by_sev['INFO'])} INFO"
    )
    lines.append("")

    for sev in SEVERITIES:
        items = by_sev.get(sev, [])
        if not items:
            continue
        lines.append(f"## {sev} ({len(items)})")
        lines.append("")
        # 按 code 分组
        by_code: dict[str, list[LintFinding]] = defaultdict(list)
        for f in items:
            by_code[f.code].append(f)
        for code in sorted(by_code):
            lines.append(f"### {code} ({len(by_code[code])})")
            lines.append("")
            for f in by_code[code]:
                lines.append(f"- {f.message}")
                if f.context:
                    lines.append(f"  - `{f.context}`")
            lines.append("")

    if deny_rules:
        lines.append("## Deny Rules")
        lines.append("")
        for dr in deny_rules:
            lines.append(
                f"- **{dr.get('id', '?')}** ({dr.get('applies_to', '?')}"
                f"{', mask=' + dr.get('mask_pattern', '') if dr.get('mask_pattern') else ''}): "
                f"{dr.get('summary', '?')}"
            )
        lines.append("")

    if not findings:
        lines.append("✅ No findings. Policy clean.")
        lines.append("")

    return "\n".join(lines)


# ============================================================================
# CLI
# ============================================================================


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else None)
    ap.add_argument("--yaml", required=True, type=Path, help="OBAC YAML")
    ap.add_argument("--tbox", type=Path, default=None, help="optional TBox TTL")
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)

    # 1. 加载 library + raw deny_rules
    library = load_obac_library(args.yaml)
    raw = yaml.safe_load(args.yaml.read_text("utf-8"))
    deny_rules = raw.get("deny_rules", []) or []

    # PendingTBox 字段不在 PredicateFunction model 里 → 把原始 dict 挂到 pf 上（hack）
    raw_by_id = {p["id"]: p for p in raw.get("predicate_functions", [])}
    for pf in library:
        rd = raw_by_id.get(pf.id, {})
        if "pending_tbox_extension" in rd:
            object.__setattr__(pf, "pending_tbox_extension", rd["pending_tbox_extension"])

    # 2. 检查
    findings: list[LintFinding] = []
    findings += check_swrl_parse(library)
    findings += check_chain_alive(library)
    findings += check_reachability(library)
    findings += check_pending_tbox(library)
    findings += check_deny_rules(deny_rules)
    if args.tbox:
        findings += check_zero_binding(library, args.tbox)

    # 3. 子属性闭包
    closure = compute_subprop_closure(library)
    closure_path = args.out_dir / "l4_subprop_closure.json"
    closure_path.write_text(
        json.dumps(closure, indent=2, ensure_ascii=False) + "\n", "utf-8"
    )

    # 4. 指纹
    yaml_bytes = args.yaml.read_bytes()
    closure_bytes = closure_path.read_bytes()
    fp_input = yaml_bytes + b"\n---closure---\n" + closure_bytes
    fingerprint = "sha256:" + hashlib.sha256(fp_input).hexdigest()
    (args.out_dir / "policy_fingerprint.txt").write_text(fingerprint + "\n", "utf-8")

    # 5. 报告
    report = render_report(library, findings, deny_rules, closure, fingerprint)
    (args.out_dir / "policy_lint_report.md").write_text(report, "utf-8")

    # 6. stdout
    sev_count = Counter(f.severity for f in findings)
    print(
        f"OBAC lint: {sev_count.get('ERROR', 0)} ERROR · "
        f"{sev_count.get('WARN', 0)} WARN · {sev_count.get('INFO', 0)} INFO"
    )
    print(f"  → {args.out_dir}/policy_lint_report.md")
    print(f"  → {args.out_dir}/l4_subprop_closure.json")
    print(f"  → {args.out_dir}/policy_fingerprint.txt")
    print(f"  fingerprint: {fingerprint[:24]}…")

    return 1 if sev_count.get("ERROR", 0) > 0 else 0


if __name__ == "__main__":
    sys.exit(main())

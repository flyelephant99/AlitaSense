#!/usr/bin/env python3
"""静态校验 OBDA mapping 与 TBox 词汇 + 类型对齐 (M1.09-fix)。

  • 解析 apps/ontop/mapping.obda
  • 抽取每个 mapping 中 target 里出现的 IRI（class & property）+ ^^xsd:type
  • 对照 TBox：
      1. IRI 是否在词汇表
      2. 数据属性的 ^^xsd:type 是否在 TBox 声明的 range 内
  • 同时报告 TBox 自身的多 range 冲突（M1.09-fix）
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from alita_sense.ontology.conflicts import find_type_conflicts, format_conflict_report  # noqa: E402
from alita_sense.ontology.loader import load_tbox  # noqa: E402

PROJECT_ROOT = ROOT.parent.parent
TBOX_PATH = PROJECT_ROOT / "tests" / "蓝象工商数据0503.ttl"
MAPPING_PATH = PROJECT_ROOT / "apps" / "ontop" / "mapping.obda"

NS_DEFAULT = "http://ontofly.dev/ontology/"
NS_XSD = "http://www.w3.org/2001/XMLSchema#"

GREEN, RED, YELLOW, DIM, BOLD, RESET = (
    "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[1m", "\033[0m"
)


def _ok(m: str) -> None:
    print(f"{GREEN}✓{RESET} {m}")


def _err(m: str) -> None:
    print(f"{RED}✗{RESET} {m}", file=sys.stderr)


def _warn(m: str) -> None:
    print(f"{YELLOW}!{RESET} {m}")


def _info(label: str, value: object) -> None:
    print(f"  {DIM}{label:<28}{RESET} {value}")


# ============================================================================
# OBDA 解析
# ============================================================================

# 匹配形如 `:property "{col}"^^xsd:type` 或不带 ^^xsd: 的赋值
PROP_TYPE_RE = re.compile(
    r":(?P<prop>[^\s,;.\)\]]+)\s+\"\{[^}]+\}\"\s*\^\^xsd:(?P<xsd>[A-Za-z]+)"
)
# `a :Class` 形式
CLASS_RE = re.compile(r"\b a \s+ :(?P<cls>[^\s,;.\)\]]+)", re.VERBOSE)
# 通用 `:LocalName` (作为 backup, 不含 type 信息)
ANY_IRI_RE = re.compile(r"[\s\(\[]:([^\s,;.\)\]]+)")


def parse_target_blocks(text: str) -> dict[str, dict]:
    """每个 mappingId 块提取：classes, props_with_type, all_iris。"""
    blocks: dict[str, dict] = {}
    current_id: str | None = None
    in_target = False
    target_buf: list[str] = []

    def _flush():
        nonlocal current_id, target_buf
        if current_id and target_buf:
            target_text = " ".join(target_buf)
            blocks[current_id] = {
                "classes": [m.group("cls") for m in CLASS_RE.finditer(target_text)],
                "props_with_type": [
                    (m.group("prop"), m.group("xsd"))
                    for m in PROP_TYPE_RE.finditer(target_text)
                ],
                "all_iris": _dedup_iris(target_text),
            }

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("mappingId"):
            _flush()
            current_id = line.split(None, 1)[1].strip()
            target_buf = []
            in_target = False
        elif line.startswith("target"):
            in_target = True
            target_buf.append(line[len("target"):].strip())
        elif line.startswith("source"):
            in_target = False
        elif in_target and line:
            target_buf.append(line)
    _flush()
    return blocks


def _dedup_iris(text: str) -> list[str]:
    skip = {"a"}
    seen: dict[str, None] = {}
    for r in ANY_IRI_RE.findall(" " + text):
        if r and r not in skip:
            seen.setdefault(r, None)
    return list(seen)


# ============================================================================
# 校验
# ============================================================================

def main() -> int:
    print(f"{BOLD}AlitaSense · Mapping × TBox 静态对齐校验 (含类型){RESET}")

    if not MAPPING_PATH.exists() or not TBOX_PATH.exists():
        _err("missing input files")
        return 1

    tbox = load_tbox(TBOX_PATH)

    # 0. TBox 自身冲突（参考信息）
    print(f"\n{BOLD}0. TBox 自身多 range 冲突{RESET}")
    conflicts = find_type_conflicts(tbox)
    print(format_conflict_report(conflicts))
    conflict_props = {c.short_property for c in conflicts}

    classes_local = {iri.removeprefix(NS_DEFAULT) for iri in tbox.classes}
    op_local = {iri.removeprefix(NS_DEFAULT) for iri in tbox.object_properties}
    dp_index = {iri.removeprefix(NS_DEFAULT): dp for iri, dp in tbox.data_properties.items()}
    all_known = classes_local | op_local | set(dp_index)

    blocks = parse_target_blocks(MAPPING_PATH.read_text())
    print(f"\n{BOLD}1. mapping 18 块的 IRI / 类型对齐{RESET}")

    type_mismatches: list[tuple[str, str, str, list[str]]] = []  # (mid, prop, mapping_type, declared_types)
    iri_unknown: list[tuple[str, list[str]]] = []

    for mid, b in blocks.items():
        unknown = [i for i in b["all_iris"] if i not in all_known]
        mismatches: list[tuple[str, str, list[str]]] = []
        for prop, xsd_type in b["props_with_type"]:
            if prop not in dp_index:
                continue  # 已被 unknown 列表覆盖
            dp = dp_index[prop]
            declared_short = sorted(t.removeprefix(NS_XSD) for t in dp.range_xsds)
            if declared_short and xsd_type not in declared_short:
                mismatches.append((prop, xsd_type, declared_short))

        status = f"{GREEN}✓{RESET}" if not unknown and not mismatches else f"{RED}✗{RESET}"
        n_props = len(b["props_with_type"])
        msg = f"{status} {mid:<32} ({n_props} typed props)"
        if mismatches:
            msg += f"  {RED}× {len(mismatches)} 类型不符{RESET}"
            for prop, mt, dt in mismatches:
                conflict_marker = " 🔥conflict" if prop in conflict_props else ""
                msg += f"\n    :{prop:<28} mapping=xsd:{mt}  TBox={dt}{conflict_marker}"
                type_mismatches.append((mid, prop, mt, dt))
        if unknown:
            msg += f"  {RED}× {len(unknown)} 未知 IRI{RESET}: {unknown}"
            iri_unknown.append((mid, unknown))
        print(msg)

    print()
    if not type_mismatches and not iri_unknown:
        _ok(f"{BOLD}所有 mapping 与 TBox 完全对齐 ✓{RESET}")
        return 0
    if type_mismatches:
        _err(f"{len(type_mismatches)} 处 mapping 类型与 TBox 声明 range 不符 — Ontop 会拒绝")
    if iri_unknown:
        _warn(f"{sum(len(u) for _, u in iri_unknown)} 个 IRI 未在 TBox 中声明")
    return 1


if __name__ == "__main__":
    sys.exit(main())

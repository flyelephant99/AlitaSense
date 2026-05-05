#!/usr/bin/env python3
"""静态校验 OBDA mapping 与 TBox 词汇对齐。

  • 解析 apps/ontop/mapping.obda
  • 抽取每个 mapping 中 target 模板里出现的 IRI（class & property）
  • 对照 TBox 词汇表，标记未声明的 IRI（→ 这些 IRI 在 SPARQL 时会被 M1.14 校验拒绝）
  • 不需 Ontop 启动；不需 PG 数据
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from alita_sense.ontology.loader import load_tbox  # noqa: E402

PROJECT_ROOT = ROOT.parent.parent
TBOX_PATH = PROJECT_ROOT / "tests" / "蓝象工商数据0503.ttl"
MAPPING_PATH = PROJECT_ROOT / "apps" / "ontop" / "mapping.obda"

# 命名空间前缀（与 mapping.obda 的 PrefixDeclaration 同步）
NS_DEFAULT = "http://ontofly.dev/ontology/"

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


def parse_mapping(text: str) -> dict[str, list[str]]:
    """从 OBDA 文本抽取每个 mappingId 块的 target 中出现的 :IRI 引用。

    返回 {mappingId: [iri_local_part, ...]}.
    粗粒度提取：匹配形如 `:identifier` 或 `a :Class` 的本地部分。
    """
    blocks: dict[str, list[str]] = {}
    current_id: str | None = None
    in_target = False
    target_buf: list[str] = []

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("mappingId"):
            if current_id and target_buf:
                blocks[current_id] = _extract_iris(" ".join(target_buf))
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

    if current_id and target_buf:
        blocks[current_id] = _extract_iris(" ".join(target_buf))

    return blocks


def _extract_iris(target_text: str) -> list[str]:
    """提取 target 模板里所有 `:LocalName` 形式的本体 IRI 引用。"""
    # 排除 RDF/OWL/XSD 关键词（已知合法）
    skip = {"a"}  # `a` 是 rdf:type 缩写
    # `:` 后面可以是中英文字符
    pattern = re.compile(r"[\s\(\[]:([^\s,;.\)\]]+)")
    raw = pattern.findall(" " + target_text)
    seen: dict[str, None] = {}
    for r in raw:
        if r and r not in skip:
            seen.setdefault(r, None)
    return list(seen)


def main() -> int:
    print(f"{BOLD}AlitaSense · Mapping × TBox 静态对齐校验{RESET}")

    if not MAPPING_PATH.exists():
        _err(f"mapping not found: {MAPPING_PATH}")
        return 1
    if not TBOX_PATH.exists():
        _err(f"TBox not found: {TBOX_PATH}")
        return 1

    tbox = load_tbox(TBOX_PATH)
    print()
    _info("TBox", f"{len(tbox.classes)}C / {len(tbox.object_properties)}OP / {len(tbox.data_properties)}DP")

    # 词汇表（local names 作为 quick lookup）
    classes_local = {iri.removeprefix(NS_DEFAULT) for iri in tbox.classes}
    op_local = {iri.removeprefix(NS_DEFAULT) for iri in tbox.object_properties}
    dp_local = {iri.removeprefix(NS_DEFAULT) for iri in tbox.data_properties}
    all_known = classes_local | op_local | dp_local

    text = MAPPING_PATH.read_text()
    blocks = parse_mapping(text)
    _info("mappingId 块数", len(blocks))
    print()

    # 校验
    overall_unknown: dict[str, list[str]] = {}
    for mid, iris in blocks.items():
        unknown = [i for i in iris if i not in all_known]
        if not unknown:
            _ok(f"{mid:<32} 全部 {len(iris)} IRI 命中 TBox")
        else:
            _warn(f"{mid:<32} {len(iris) - len(unknown)} 命中 / {len(unknown)} 未声明: {unknown}")
            overall_unknown[mid] = unknown

    print()
    if not overall_unknown:
        _ok(f"{BOLD}所有 mapping IRI 都在 TBox 词汇内 ✓{RESET}")
        return 0

    _warn(f"共 {sum(len(v) for v in overall_unknown.values())} 个 IRI 未在 TBox 中声明")
    print(f"{DIM}（M1.14 SPARQL validator 会拒绝包含这些 IRI 的查询；可在 M2 派生属性补齐）{RESET}")
    return 0  # 不阻塞 — 仅为信息


if __name__ == "__main__":
    sys.exit(main())

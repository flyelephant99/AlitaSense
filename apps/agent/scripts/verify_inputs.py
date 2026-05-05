#!/usr/bin/env python3
"""验证用户提供的 TBox + OBAC YAML 可解析。

Usage:
    uv run python scripts/verify_inputs.py [--tbox PATH] [--obac PATH]

默认从 ../../tests/ 读用户 drop 的两个文件。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 让 src/alita_sense 可被 import（uv sync 后正常情况下不需要，但脚本直接跑也能工作）
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from alita_sense.obac.yaml_loader import load_obac_yaml  # noqa: E402
from alita_sense.ontology.loader import load_tbox  # noqa: E402


PROJECT_ROOT = ROOT.parent.parent
DEFAULT_TBOX = PROJECT_ROOT / "tests" / "蓝象工商数据0503.ttl"
DEFAULT_OBAC = PROJECT_ROOT / "tests" / "obac_predicate_functions_builtin_v3.yaml"


GREEN = "\033[32m"
RED = "\033[31m"
YELLOW = "\033[33m"
DIM = "\033[2m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _ok(msg: str) -> None:
    print(f"{GREEN}✓{RESET} {msg}")


def _err(msg: str) -> None:
    print(f"{RED}✗{RESET} {msg}", file=sys.stderr)


def _info(label: str, value: object) -> None:
    print(f"  {DIM}{label:<22}{RESET} {value}")


def verify_tbox(path: Path) -> bool:
    print(f"\n{BOLD}TBox{RESET}  {DIM}{path}{RESET}")
    if not path.exists():
        _err(f"文件不存在: {path}")
        return False
    try:
        tbox = load_tbox(path)
    except Exception as e:  # noqa: BLE001
        _err(f"解析失败: {e}")
        return False

    stats = tbox.stats()
    _ok("解析成功")
    _info("triples", stats.triples)
    _info("owl:Class", stats.classes)
    _info("owl:ObjectProperty", stats.object_properties)
    _info("owl:DatatypeProperty", stats.data_properties)
    _info("rdfs:subClassOf 公理", stats.sub_class_axioms)

    # M1.06 增量：演示一个闭包查询
    enterprise_iri = next(
        (iri for iri in tbox.classes if iri.endswith("Enterprise")),
        None,
    )
    if enterprise_iri is not None:
        descendants = tbox.class_descendants(enterprise_iri)
        _info("Enterprise 子类（闭包）", f"{len(descendants)} 个")
    return True


def verify_obac(path: Path) -> bool:
    print(f"\n{BOLD}OBAC YAML{RESET}  {DIM}{path}{RESET}")
    if not path.exists():
        _err(f"文件不存在: {path}")
        return False
    try:
        _, stats = load_obac_yaml(path)
    except Exception as e:  # noqa: BLE001
        _err(f"解析失败: {e}")
        return False

    _ok("解析成功")
    _info("size", f"{stats.raw_size_bytes} bytes")
    _info("top-level keys", ", ".join(stats.top_keys) if stats.top_keys else "(none)")
    _info("谓词条目数", stats.predicate_count)
    _info("规则条目数", stats.rule_count)
    if stats.predicate_count == 0 and stats.rule_count == 0:
        print(f"  {YELLOW}!{RESET} 未在常见 key 下找到 predicates / rules — 等 M2.06 拿到完整 schema 再细化")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tbox", type=Path, default=DEFAULT_TBOX)
    parser.add_argument("--obac", type=Path, default=DEFAULT_OBAC)
    args = parser.parse_args()

    print(f"{BOLD}AlitaSense · M1.03 Input Verify{RESET}")

    ok_tbox = verify_tbox(args.tbox)
    ok_obac = verify_obac(args.obac)

    print()
    if ok_tbox and ok_obac:
        _ok(f"{BOLD}全部输入文件可解析{RESET}")
        return 0
    _err("有输入文件解析失败，详见上文")
    return 1


if __name__ == "__main__":
    sys.exit(main())

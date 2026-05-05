#!/usr/bin/env python3
"""静态校验 seed SQL 的 FK 一致性、行数、Q-题 fixture 完整性。

不需要 PG 跑起来，只读 .sql 文件做正则提取。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parents[3] / "data" / "seed"

GREEN, RED, YELLOW, DIM, BOLD, RESET = (
    "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[1m", "\033[0m"
)


def _ok(m: str) -> None:
    print(f"{GREEN}✓{RESET} {m}")


def _err(m: str) -> None:
    print(f"{RED}✗{RESET} {m}", file=sys.stderr)


def _info(label: str, value: object) -> None:
    print(f"  {DIM}{label:<32}{RESET} {value}")


def main() -> int:
    if not SEED_DIR.exists():
        _err(f"seed dir not found: {SEED_DIR}")
        return 1

    print(f"{BOLD}AlitaSense · Seed 静态校验{RESET}")

    # 1. 读取所有 seed 文件
    files = {p.name: p.read_text() for p in sorted(SEED_DIR.glob("*.sql"))}
    print(f"\n{BOLD}文件清单{RESET}")
    for name, content in files.items():
        _info(name, f"{len(content.splitlines())} 行")

    # 2. 提取所有定义的企业 ID（仅来自 10_companies.sql）
    companies = files.get("10_companies.sql", "")
    defined_ids: set[str] = set()
    # 命名实体：'E001' 形式
    for m in re.finditer(r"\('(E\d{3})',\s*'", companies):
        defined_ids.add(m.group(1))
    # 生成段：generate_series(100, 299) → E100..E299
    if "generate_series(100, 299)" in companies:
        for i in range(100, 300):
            defined_ids.add(f"E{i:03d}")

    print(f"\n{BOLD}企业 ID 定义{RESET}")
    _info("总数", len(defined_ids))
    _info("命名实体（< E100）", sorted(eid for eid in defined_ids if int(eid[1:]) < 100))
    _info("生成段（E100-E299）", f"{sum(1 for eid in defined_ids if int(eid[1:]) >= 100)} 家")

    if len(defined_ids) < 200:
        _err(f"企业总数 {len(defined_ids)} < 200，违反 M1.05 acceptance")
        return 1

    # 3. 提取所有 FK 引用并校验
    referenced: dict[str, set[str]] = {}
    for fname, content in files.items():
        if fname == "10_companies.sql":
            continue
        # 匹配形如 'E001' 的引用（不能简单全文 grep 因为引号内的 shareholder 名字可能含字母）
        # 但我们的 schema 用 VARCHAR(32) 存 enterprise_id，VALUE 中以 'EXXX' 出现
        for eid in re.findall(r"'(E\d{3})'", content):
            referenced.setdefault(fname, set()).add(eid)

    all_ok = True
    print(f"\n{BOLD}FK 引用 → companies{RESET}")
    for fname, refs in sorted(referenced.items()):
        missing = refs - defined_ids
        status = f"{GREEN}✓{RESET}" if not missing else f"{RED}✗{RESET}"
        print(f"  {status} {fname:<28} 引用 {len(refs):>3} 个 ID", end="")
        if missing:
            print(f" — 缺失: {sorted(missing)}")
            all_ok = False
        else:
            print()

    # 4. fixture 检查
    print(f"\n{BOLD}Fixture 完整性{RESET}")
    rels = files.get("11_relationships.sql", "")

    fixtures = {
        "Q025/Q027 蓝象→E002 持股 67%": ("E001', 'E002'", "0.6700"),
        "Q025/Q027 E002→E003 持股 51%": ("E002', 'E003'", "0.5100"),
        "Q025/Q027 E003→E004 持股 80%": ("E003', 'E004'", "0.8000"),
        "Q028 共同股东 韩信资本 持 蓝象": ("'E001', NULL,  '韩信资本'", None),
        "Q028 共同股东 韩信资本 持 阿里": ("'E020', NULL,   '韩信资本'", None),
        "Q029 cycle E072 → E001 (close)": ("'E072', 'E001'", "0.0500"),
        "Q030 蓝象 → 担保 → 阿里子 E031": ("'E001', 'E031'", "GTE-2023-001"),
        "Q030 阿里 → 担保 → 蓝象子 E010": ("'E020', 'E010'", "GTE-2023-002"),
    }
    for name, (needle, sub) in fixtures.items():
        hit = needle in rels
        if hit and sub:
            hit = hit and sub in rels
        if hit:
            _ok(name)
        else:
            _err(name)
            all_ok = False

    # 5. 统计预期行数（不跑 PG，只看 INSERT 行）
    print(f"\n{BOLD}行数估计（手动 VALUES 行）{RESET}")
    for fname, content in files.items():
        # 数 INSERT 中 ('...',  这种行
        rows = len(re.findall(r"^\(['E\d]", content, flags=re.MULTILINE))
        _info(fname, f"~{rows} 直插 VALUES 行 (+ 生成段)")

    print()
    if all_ok:
        _ok(f"{BOLD}全部校验通过{RESET}")
        return 0
    _err("有问题，详见上文")
    return 1


if __name__ == "__main__":
    sys.exit(main())

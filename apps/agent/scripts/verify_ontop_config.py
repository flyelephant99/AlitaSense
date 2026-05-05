#!/usr/bin/env python3
"""静态校验 Ontop 启动配置完整性 (M1.09)。

不需 docker / Ontop 实际启动；只检查：
  • 4 个挂载文件都存在
  • ontop.properties 含必需键
  • mapping.obda 格式合法（PrefixDeclaration + 至少 1 个 mappingId）
  • TBox 文件可被 rdflib 解析
  • docker-compose.yml 中 Ontop 服务的挂载与 env 一致

用户 docker compose up 失败时第一步就跑这个排查。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from alita_sense.ontology.loader import load_tbox  # noqa: E402

PROJECT = ROOT.parent.parent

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
# 文件就位
# ============================================================================

EXPECTED_FILES = {
    "TBox":         PROJECT / "tests" / "蓝象工商数据0503.ttl",
    "Mapping":      PROJECT / "apps" / "ontop" / "mapping.obda",
    "Properties":   PROJECT / "apps" / "ontop" / "ontop.properties",
    "JDBC props":   PROJECT / "apps" / "ontop" / "jdbc.properties",
    "Portal":       PROJECT / "apps" / "ontop" / "portal.toml",
    "JDBC dir":     PROJECT / "apps" / "ontop" / "jdbc",
    "docker-compose": PROJECT / "docker-compose.yml",
}


def check_files() -> bool:
    print(f"\n{BOLD}1. 文件就位{RESET}")
    all_ok = True
    for name, path in EXPECTED_FILES.items():
        if path.exists():
            _ok(f"{name:<14} → {path.relative_to(PROJECT)}")
        else:
            _err(f"{name:<14} 缺失: {path.relative_to(PROJECT)}")
            all_ok = False

    # 检查 JDBC driver jar 是否就位（Ontop 启动必需）
    jdbc_dir = EXPECTED_FILES["JDBC dir"]
    jars = list(jdbc_dir.glob("*.jar")) if jdbc_dir.is_dir() else []
    if jars:
        _ok(f"JDBC driver  → {jars[0].name}")
    else:
        _warn(
            "JDBC driver jar 未下载到 apps/ontop/jdbc/ — "
            "Ontop 启动会失败；按 apps/ontop/jdbc/README.md 下载 PostgreSQL JDBC driver"
        )
    return all_ok


# ============================================================================
# Properties 内容
# ============================================================================

REQUIRED_PROPS = {"jdbc.url", "jdbc.user", "jdbc.password", "jdbc.driver"}


def check_properties() -> bool:
    print(f"\n{BOLD}2. ontop.properties 必需键{RESET}")
    text = EXPECTED_FILES["Properties"].read_text()
    keys = {
        line.split("=")[0].strip()
        for line in text.splitlines()
        if line and not line.strip().startswith("#") and "=" in line
    }
    missing = REQUIRED_PROPS - keys
    for k in sorted(REQUIRED_PROPS):
        if k in keys:
            _ok(f"{k}")
        else:
            _err(f"{k} 缺失")
    return not missing


# ============================================================================
# Mapping 格式
# ============================================================================

def check_mapping() -> bool:
    print(f"\n{BOLD}3. mapping.obda 格式{RESET}")
    text = EXPECTED_FILES["Mapping"].read_text()

    has_prefix = "[PrefixDeclaration]" in text
    has_mapping = "[MappingDeclaration]" in text
    n_blocks = len(re.findall(r"^mappingId\s+", text, flags=re.MULTILINE))

    if has_prefix:
        _ok("[PrefixDeclaration] 存在")
    else:
        _err("[PrefixDeclaration] 缺失 — Ontop 拒绝加载")
        return False

    if has_mapping:
        _ok("[MappingDeclaration] 存在")
    else:
        _err("[MappingDeclaration] 缺失")
        return False

    _info("mappingId 块数", n_blocks)
    return n_blocks > 0


# ============================================================================
# TBox 可解析
# ============================================================================

def check_tbox() -> bool:
    print(f"\n{BOLD}4. TBox 可解析（rdflib）{RESET}")
    try:
        tbox = load_tbox(EXPECTED_FILES["TBox"])
    except Exception as e:  # noqa: BLE001
        _err(f"TBox 解析失败: {e}")
        return False
    stats = tbox.stats()
    _ok("解析成功")
    _info("triples", stats.triples)
    _info("classes / OP / DP", f"{stats.classes} / {stats.object_properties} / {stats.data_properties}")
    return True


# ============================================================================
# docker-compose Ontop 服务一致性
# ============================================================================

def check_compose() -> bool:
    print(f"\n{BOLD}5. docker-compose ontop 服务{RESET}")
    text = EXPECTED_FILES["docker-compose"].read_text()
    checks = {
        "Ontop 镜像锁定 5.1.3":             "ontop/ontop:5.1.3" in text,
        "ONTOP_ONTOLOGY_FILE 设置":         "ONTOP_ONTOLOGY_FILE" in text,
        "ONTOP_MAPPING_FILE 设置":          "ONTOP_MAPPING_FILE" in text,
        "ONTOP_DB_URL 设置":                "ONTOP_DB_URL" in text,
        "TBox 挂载到 ontology.ttl":         "ontology.ttl" in text,
        "mapping.obda 挂载":                "mapping.obda" in text,
        "depends_on pg healthy":            "service_healthy" in text,
        "Ontop healthcheck 配置":           "wget -q -O" in text and "/sparql" in text,
    }
    all_ok = True
    for label, hit in checks.items():
        if hit:
            _ok(label)
        else:
            _err(label)
            all_ok = False
    return all_ok


# ============================================================================
# Main
# ============================================================================

def main() -> int:
    print(f"{BOLD}AlitaSense · M1.09 Ontop 启动配置静态校验{RESET}")

    results = [
        check_files(),
        check_properties(),
        check_mapping(),
        check_tbox(),
        check_compose(),
    ]

    print()
    if all(results):
        _ok(f"{BOLD}所有静态检查通过；可执行 `docker compose up` 真启动{RESET}")
        print(f"  {DIM}活体烟雾测试见：apps/agent/scripts/smoke_ontop.sh{RESET}")
        return 0
    _err("有静态检查失败，详见上文")
    return 1


if __name__ == "__main__":
    sys.exit(main())

"""OBAC 谓词函数库 YAML 加载器 (M1.03 阶段)。

仅做存在性 + YAML 解析校验，完整 SWRL 内部模型在 M2.06 实现。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class OBACYamlStats:
    """OBAC YAML 加载后的统计快照。"""

    top_keys: list[str]
    predicate_count: int
    rule_count: int
    raw_size_bytes: int


def load_obac_yaml(path: str | Path) -> tuple[dict[str, Any], OBACYamlStats]:
    """加载 OBAC YAML 并返回 dict + 统计。

    M1.03 仅做粗粒度统计；不假定具体 schema 结构。
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"OBAC YAML file not found: {p}")

    raw = p.read_bytes()
    data = yaml.safe_load(raw) or {}
    if not isinstance(data, dict):
        raise ValueError(f"YAML root must be mapping, got {type(data).__name__}")

    top_keys = sorted(data.keys())
    pred_count = _count_in_section(data, ("predicates", "predicate_functions"))
    rule_count = _count_in_section(data, ("rules", "swrl_rules", "L4_rules"))

    return data, OBACYamlStats(
        top_keys=top_keys,
        predicate_count=pred_count,
        rule_count=rule_count,
        raw_size_bytes=len(raw),
    )


def _count_in_section(data: dict[str, Any], candidates: tuple[str, ...]) -> int:
    """在多个候选 key 下尝试计数；YAML 结构未敲定时的兼容写法。"""
    for key in candidates:
        section = data.get(key)
        if isinstance(section, list):
            return len(section)
        if isinstance(section, dict):
            return len(section)
    return 0

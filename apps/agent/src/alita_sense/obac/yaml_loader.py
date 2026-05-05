"""OBAC 谓词函数库 YAML 加载器 · M2.06。

  • load_obac_library(path) → OBACLibrary  (typed，全部 62 条 + metadata 索引)
  • load_obac_yaml(path) → (dict, OBACYamlStats)  (M1.03 兼容入口，仅快速统计)

source_code 保留原文，SWRL 解析留 M2.07 SWRL Parser。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .model import OBACLibrary, OBACMetadata, PredicateFunction, VALID_LAYERS, VALID_SYNTAXES

REQUIRED_PREDICATE_FIELDS = ("id", "name", "layer", "syntax", "source_code")


# ============================================================================
# M2.06 主入口 — typed 加载
# ============================================================================

def load_obac_library(path: str | Path) -> OBACLibrary:
    """加载 OBAC YAML 并返回 typed OBACLibrary。

    Raises:
        FileNotFoundError: 文件不存在
        ValueError: YAML 顶层 / predicate 条目 schema 不合规
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"OBAC YAML file not found: {p}")

    raw = p.read_bytes()
    data = yaml.safe_load(raw) or {}
    if not isinstance(data, dict):
        raise ValueError(f"YAML root must be mapping, got {type(data).__name__}")

    metadata = _extract_metadata(data)

    pf_section = data.get("predicate_functions")
    if not isinstance(pf_section, list):
        raise ValueError("predicate_functions section missing or not a list")

    predicates: list[PredicateFunction] = []
    for idx, entry in enumerate(pf_section):
        try:
            predicates.append(_parse_predicate(entry))
        except (ValueError, KeyError) as e:
            raise ValueError(f"predicate_functions[{idx}]: {e}") from e

    return OBACLibrary(predicates=predicates, metadata=metadata)


def _extract_metadata(data: dict[str, Any]) -> OBACMetadata:
    """构造 OBACMetadata；缺字段填空字符串而非崩。"""
    return OBACMetadata(
        spec_id=str(data.get("spec_id", "")),
        spec_version=str(data.get("spec_version", "")),
        generated_at=str(data.get("generated_at", "")),
        namespace=str(data.get("namespace", "")),
        source_doc=str(data.get("source_doc", "")),
        changelog=str(data.get("changelog", "")),
    )


def _parse_predicate(entry: Any) -> PredicateFunction:
    if not isinstance(entry, dict):
        raise ValueError(f"predicate entry must be mapping, got {type(entry).__name__}")

    missing = [f for f in REQUIRED_PREDICATE_FIELDS if f not in entry]
    if missing:
        raise ValueError(f"missing required fields {missing} (id={entry.get('id')!r})")

    layer = str(entry["layer"])
    if layer not in VALID_LAYERS:
        raise ValueError(f"invalid layer {layer!r}; valid: {VALID_LAYERS} (id={entry.get('id')})")

    syntax = str(entry["syntax"])
    if syntax not in VALID_SYNTAXES:
        raise ValueError(f"invalid syntax {syntax!r}; valid: {VALID_SYNTAXES} (id={entry.get('id')})")

    scopes_raw = entry.get("scopes", [])
    if not isinstance(scopes_raw, list):
        scopes_raw = [str(scopes_raw)]
    scopes = tuple(str(s) for s in scopes_raw)

    return PredicateFunction(
        id=str(entry["id"]),
        name=str(entry["name"]),
        alias=str(entry.get("alias", "")),
        layer=layer,
        syntax=syntax,
        language=str(entry.get("language", "")),
        version=str(entry.get("version", "")),
        status=str(entry.get("status", "active")),
        entrypoint=str(entry.get("entrypoint", "")),
        summary=str(entry.get("summary", "")),
        source_code=str(entry["source_code"]),
        scopes=scopes,
        openllet_profile=str(entry.get("openllet_profile", "")),
    )


# ============================================================================
# M1.03 兼容入口 — 不破坏旧调用方
# ============================================================================

@dataclass(frozen=True)
class OBACYamlStats:
    """OBAC YAML 加载后的统计快照（M1.03 兼容数据）。"""

    top_keys: list[str]
    predicate_count: int
    rule_count: int
    raw_size_bytes: int


def load_obac_yaml(path: str | Path) -> tuple[dict[str, Any], OBACYamlStats]:
    """M1.03 入口：加载 YAML 返回 (raw_dict, 粗略统计)。

    M2.06 起更推荐 load_obac_library() 拿到 typed library。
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
    for key in candidates:
        section = data.get(key)
        if isinstance(section, list):
            return len(section)
        if isinstance(section, dict):
            return len(section)
    return 0


__all__ = [
    "load_obac_library",
    "load_obac_yaml",
    "OBACYamlStats",
]

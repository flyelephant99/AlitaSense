"""OBAC 谓词函数 typed model · M2.06。

YAML 实测结构（基于用户提供的 obac_predicate_functions_builtin_v3.yaml）：
  顶层 keys: spec_id / spec_version / generated_at / namespace / source_doc /
            changelog / predicate_functions
  predicate_functions: list[dict]，每条形如：
    id:           "L4-01"
    name:         "canView"
    alias:        "可查看"
    layer:        "L1" | "L2" | "L3" | "L4"
    syntax:       "owl_axiom" | "owl_swrl"
    openllet_profile: "OWL2-RL" | "SWRL"
    language:     "OWL2" | "SWRL"
    version:      "2.0.0"
    status:       "active" | "deprecated"
    entrypoint:   "lx:canView"
    summary:      <一句话描述>
    source_code:  <多行文本：SWRL Horn 规则 + inline OWL 公理混合>
    scopes:       list[str]

L4 12 条全是 owl_swrl（canView/canEdit/canCreate/canDelete/canApprove/canReject/
canExport/canShare/canDelegate/canAudit/canAssign/canArchive），
spec §11.4.2 v1 必跑通的是 canView + canEdit。

source_code 里 SWRL Horn 规则形式：
  body1(?x, ?y) ^ body2(?y, ?z) -> head(?x, ?z)
偶尔混入 inline OWL 公理：
  SubObjectPropertyOf( :canEdit :canView )
parser (M2.07) 会区分两类。
"""

from __future__ import annotations

from dataclasses import dataclass


# ============================================================================
# 单条 predicate function
# ============================================================================

VALID_LAYERS = ("L1", "L2", "L3", "L4")
VALID_SYNTAXES = ("owl_axiom", "owl_swrl")


@dataclass(frozen=True)
class PredicateFunction:
    """OBAC YAML 中单条 predicate_function 的 typed 表示。

    source_code 保留原文，留 M2.07 SWRL Parser 处理。
    """

    id: str
    name: str
    alias: str
    layer: str           # L1 / L2 / L3 / L4
    syntax: str          # owl_axiom | owl_swrl
    language: str        # OWL2 | SWRL
    version: str
    status: str          # active | deprecated
    entrypoint: str      # IRI like "lx:canView"
    summary: str
    source_code: str     # 原始多行文本（含 SWRL 规则与 inline OWL 公理）
    scopes: tuple[str, ...]
    openllet_profile: str = ""

    @property
    def is_swrl(self) -> bool:
        return self.syntax == "owl_swrl"

    @property
    def is_axiom(self) -> bool:
        return self.syntax == "owl_axiom"

    @property
    def is_active(self) -> bool:
        return self.status == "active"


# ============================================================================
# Library 容器
# ============================================================================

@dataclass(frozen=True)
class OBACMetadata:
    """YAML 顶层 metadata。"""

    spec_id: str
    spec_version: str
    generated_at: str
    namespace: str       # IRI like "http://lanxiang.com/obac/ontology/v1#"
    source_doc: str = ""
    changelog: str = ""


class OBACLibrary:
    """加载后的完整 OBAC 谓词库 + 索引。"""

    def __init__(
        self,
        predicates: list[PredicateFunction],
        metadata: OBACMetadata,
    ) -> None:
        # 验唯一 id
        ids = [p.id for p in predicates]
        dups = {i for i in ids if ids.count(i) > 1}
        if dups:
            raise ValueError(f"duplicate predicate IDs in OBAC YAML: {sorted(dups)}")

        self._predicates: list[PredicateFunction] = list(predicates)
        self._metadata: OBACMetadata = metadata
        self._by_id: dict[str, PredicateFunction] = {p.id: p for p in predicates}
        self._by_name: dict[str, PredicateFunction] = {p.name: p for p in predicates}

    # --------- metadata ---------

    @property
    def metadata(self) -> OBACMetadata:
        return self._metadata

    @property
    def namespace(self) -> str:
        return self._metadata.namespace

    @property
    def spec_version(self) -> str:
        return self._metadata.spec_version

    # --------- size / iteration ---------

    def __len__(self) -> int:
        return len(self._predicates)

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self._predicates)

    @property
    def predicates(self) -> list[PredicateFunction]:
        return list(self._predicates)

    # --------- lookup ---------

    def by_id(self, id_: str) -> PredicateFunction:
        if id_ not in self._by_id:
            raise KeyError(f"predicate id not found: {id_}")
        return self._by_id[id_]

    def by_name(self, name: str) -> PredicateFunction:
        if name not in self._by_name:
            raise KeyError(f"predicate name not found: {name}")
        return self._by_name[name]

    def has(self, id_or_name: str) -> bool:
        return id_or_name in self._by_id or id_or_name in self._by_name

    # --------- filtering ---------

    def by_layer(self, layer: str) -> list[PredicateFunction]:
        if layer not in VALID_LAYERS:
            raise ValueError(f"invalid layer {layer!r}; valid: {VALID_LAYERS}")
        return [p for p in self._predicates if p.layer == layer]

    def by_syntax(self, syntax: str) -> list[PredicateFunction]:
        return [p for p in self._predicates if p.syntax == syntax]

    def swrl_predicates(self) -> list[PredicateFunction]:
        return self.by_syntax("owl_swrl")

    def owl_axioms(self) -> list[PredicateFunction]:
        return self.by_syntax("owl_axiom")

    def active(self) -> list[PredicateFunction]:
        return [p for p in self._predicates if p.is_active]

    # --------- L4 权限动词便利 ---------

    def permission_verbs(self) -> list[PredicateFunction]:
        """L4 全部 12 个权限动词（canView/canEdit/...）。"""
        return self.by_layer("L4")

    # --------- 概要 ---------

    def stats(self) -> dict[str, int]:
        from collections import Counter
        layer_counts = Counter(p.layer for p in self._predicates)
        syntax_counts = Counter(p.syntax for p in self._predicates)
        return {
            "total": len(self._predicates),
            **{f"layer_{k}": v for k, v in layer_counts.items()},
            **{f"syntax_{k}": v for k, v in syntax_counts.items()},
        }

    def __repr__(self) -> str:
        s = self.stats()
        return (
            f"<OBACLibrary {s['total']}P · "
            f"L1={s.get('layer_L1', 0)} L2={s.get('layer_L2', 0)} "
            f"L3={s.get('layer_L3', 0)} L4={s.get('layer_L4', 0)}>"
        )


__all__ = [
    "PredicateFunction",
    "OBACMetadata",
    "OBACLibrary",
    "VALID_LAYERS",
    "VALID_SYNTAXES",
]

"""TBox 同名属性多 range 冲突检测 · M1.09-fix。

OWL 允许 datatype property 多 rdfs:range（语义为交集），但实践中：
  • Ontop 加载时只取一个，与 mapping 里 `^^xsd:type` 不一致即 mismatch
  • LLM 生成 SPARQL 时无法预测哪个 range 生效
所以 v1 视为"冲突"统一报告 + 强制 mapping 对齐其中之一。
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import TBox

XSD_NS = "http://www.w3.org/2001/XMLSchema#"


@dataclass(frozen=True)
class TypeConflict:
    """单个属性的多 range 冲突。"""

    property_iri: str
    declared_xsd_types: frozenset[str]   # full xsd IRIs
    domains: frozenset[str]              # 该属性的 domain 类（用于定位）

    @property
    def short_types(self) -> list[str]:
        """xsd 类型的 local part，按字母序：['decimal', 'string']。"""
        return sorted(t.removeprefix(XSD_NS) for t in self.declared_xsd_types)

    @property
    def short_property(self) -> str:
        return self.property_iri.rsplit("/", 1)[-1].rsplit("#", 1)[-1]

    @property
    def short_domains(self) -> list[str]:
        return sorted(d.rsplit("/", 1)[-1].rsplit("#", 1)[-1] for d in self.domains)


def find_type_conflicts(tbox: TBox) -> list[TypeConflict]:
    """返回所有 datatype property 的多 range 冲突，按属性名排序。"""
    out = []
    for iri, dp in sorted(tbox.data_properties.items()):
        if dp.has_type_conflict:
            out.append(TypeConflict(
                property_iri=iri,
                declared_xsd_types=dp.range_xsds,
                domains=dp.domains,
            ))
    return out


def format_conflict_report(conflicts: list[TypeConflict]) -> str:
    """生成可读报告。"""
    if not conflicts:
        return "✓ 未发现 datatype property 多 range 冲突"
    lines = [f"⚠ 发现 {len(conflicts)} 个 datatype property 类型冲突："]
    for c in conflicts:
        lines.append(
            f"  • :{c.short_property:<28} "
            f"types={c.short_types}  "
            f"domains={c.short_domains}"
        )
    return "\n".join(lines)


__all__ = ["TypeConflict", "find_type_conflicts", "format_conflict_report"]

"""Few-shot 示例库 · M1.12。

  • JSONL 文件位于 ontology/examples/{domain}/*.jsonl
  • 每行 1 个示例：id / tier / intent / tags / question / sparql / rationale
  • Loader 提供按 (intent, tier, tags) 筛选 + 排名

供 M1.13 SPARQL Generator 在构建 prompt 时调用：
    lib = FewShotLibrary.from_dir(Path("ontology/examples/business"))
    examples = lib.select(intent="attribute_query", k=3)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel, Field

from .provider import Example


class FewShotEntry(BaseModel):
    """JSONL 一行的完整结构（含 metadata）。"""

    id: str
    tier: str = Field(..., description="basic | intermediate | advanced")
    intent: str = Field(..., description="意图类型，如 attribute_query / count_filter / top_n")
    tags: list[str] = Field(default_factory=list)
    question: str
    sparql: str
    rationale: str | None = None

    def to_example(self) -> Example:
        """转为 LLMProvider.Example（用于 prompt 注入）。"""
        return Example(
            question=self.question,
            sparql=self.sparql,
            note=f"{self.tier} · {self.intent}" + (f" · {self.rationale}" if self.rationale else ""),
        )


class FewShotLibrary:
    """全部示例的容器，提供筛选与选择 API。"""

    def __init__(self, entries: list[FewShotEntry]) -> None:
        self._entries: list[FewShotEntry] = list(entries)
        # 唯一 id 校验
        ids = [e.id for e in self._entries]
        dups = {i for i in ids if ids.count(i) > 1}
        if dups:
            raise ValueError(f"duplicate few-shot ids: {dups}")

    # ------------------------------------------------------------------
    # 加载
    # ------------------------------------------------------------------

    @classmethod
    def from_dir(cls, path: str | Path) -> FewShotLibrary:
        """加载目录下所有 .jsonl 文件。"""
        p = Path(path)
        if not p.exists() or not p.is_dir():
            raise FileNotFoundError(f"not a directory: {p}")

        entries: list[FewShotEntry] = []
        for f in sorted(p.rglob("*.jsonl")):
            entries.extend(cls._parse_jsonl(f))
        return cls(entries)

    @classmethod
    def from_file(cls, path: str | Path) -> FewShotLibrary:
        return cls(list(cls._parse_jsonl(Path(path))))

    @staticmethod
    def _parse_jsonl(f: Path) -> Iterable[FewShotEntry]:
        for lineno, raw in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            stripped = raw.strip()
            if not stripped or stripped.startswith("//"):
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as e:
                raise ValueError(f"{f}:{lineno} bad JSON: {e}") from e
            try:
                yield FewShotEntry.model_validate(obj)
            except Exception as e:  # noqa: BLE001
                raise ValueError(f"{f}:{lineno} schema mismatch: {e}") from e

    # ------------------------------------------------------------------
    # 访问
    # ------------------------------------------------------------------

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self._entries)

    @property
    def entries(self) -> list[FewShotEntry]:
        return list(self._entries)

    def by_id(self, eid: str) -> FewShotEntry:
        for e in self._entries:
            if e.id == eid:
                return e
        raise KeyError(eid)

    # ------------------------------------------------------------------
    # 筛选
    # ------------------------------------------------------------------

    def filter(
        self,
        *,
        intent: str | None = None,
        tier: str | None = None,
        tags: set[str] | None = None,
    ) -> list[FewShotEntry]:
        """按条件过滤；多维条件 AND。tags 是子集匹配。"""
        out = []
        for e in self._entries:
            if intent is not None and e.intent != intent:
                continue
            if tier is not None and e.tier != tier:
                continue
            if tags is not None and not tags.issubset(set(e.tags)):
                continue
            out.append(e)
        return out

    # ------------------------------------------------------------------
    # 选择（供 prompt 注入）
    # ------------------------------------------------------------------

    def select(
        self,
        intent: str | None = None,
        *,
        k: int = 3,
        tier: str | None = None,
        prefer_tags: set[str] | None = None,
    ) -> list[FewShotEntry]:
        """返回最多 k 个最相关示例。

        排名策略（v1 简单）：
          1. intent 匹配优先
          2. 在剩余预算内，按 prefer_tags 重叠度排序
          3. 不足 k 时用同 tier 其它示例补齐
        """
        candidates = self._entries[:]

        # 1) intent 匹配
        if intent is not None:
            matched = [e for e in candidates if e.intent == intent]
            others = [e for e in candidates if e.intent != intent]
        else:
            matched, others = candidates, []

        # 2) 按 tag 重叠度 sort
        if prefer_tags:
            matched.sort(
                key=lambda e: -len(set(e.tags) & prefer_tags),
            )

        # 3) tier 过滤（若指定）
        if tier is not None:
            matched = [e for e in matched if e.tier == tier]
            others = [e for e in others if e.tier == tier]

        result = matched[:k]
        # 不足时用 others 补
        if len(result) < k:
            result.extend(others[: k - len(result)])
        return result

    def to_examples(self, entries: list[FewShotEntry]) -> list[Example]:
        return [e.to_example() for e in entries]


__all__ = ["FewShotEntry", "FewShotLibrary"]

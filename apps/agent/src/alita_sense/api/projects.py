"""Projects API · M6 Phase 1.

返回项目清单（让外部智能体选项目）+ 单项目元数据（本体统计、能力、配置路径）。

端点:
  GET /projects                   项目清单 + 各自摘要
  GET /projects/{id}              项目详情（manifest + 本体类/属性数）
  GET /projects/{id}/aliases      业务别名（口语化短语→精确语义）
  GET /projects/{id}/few-shot     few-shot 示例文件名清单
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..projects import get_registry

router = APIRouter(prefix="/projects", tags=["projects"])


# ─── Schemas ─────────────────────────────────────────────────────────────────


class ProjectSummary(BaseModel):
    id: str
    name: str
    version: str
    description: str
    capabilities: list[str]
    stats: dict[str, int]
    default_source: str
    maintainer: str
    is_default: bool = False


class ProjectDetail(ProjectSummary):
    license: str
    files: dict[str, str]  # { tbox: relative_path, mapping: ..., obac: ..., fewshot_dir: ..., aliases: ... }
    fewshot_files: list[str]
    reference_ui: dict[str, Any]


class AliasesResponse(BaseModel):
    class_aliases: dict[str, list[str]]
    semantic_rules: list[dict[str, Any]]
    unit_aliases: dict[str, int]
    time_aliases: list[dict[str, str]]


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _summary(m: Any, default_id: str | None) -> ProjectSummary:
    return ProjectSummary(
        id=m.id,
        name=m.name,
        version=m.version,
        description=m.description,
        capabilities=m.capabilities,
        stats=m.stats,
        default_source=m.default_source,
        maintainer=m.maintainer,
        is_default=(m.id == default_id),
    )


def _rel(root: Path, p: Path | None) -> str:
    if p is None:
        return ""
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


# ─── Endpoints ───────────────────────────────────────────────────────────────


@router.get("", response_model=list[ProjectSummary])
async def list_projects() -> list[ProjectSummary]:
    """列出所有可用项目（供外部智能体 list_projects MCP 工具使用）。"""
    reg = get_registry()
    items = reg.list()
    default = reg.default()
    default_id = default.id if default else None
    return [_summary(m, default_id) for m in items]


@router.get("/{project_id}", response_model=ProjectDetail)
async def get_project(project_id: str) -> ProjectDetail:
    reg = get_registry()
    m = reg.get(project_id)
    if m is None:
        raise HTTPException(404, f"project '{project_id}' not found")

    fewshot_files: list[str] = []
    if m.fewshot_dir and m.fewshot_dir.exists():
        fewshot_files = sorted(p.name for p in m.fewshot_dir.iterdir() if p.is_file())

    default = reg.default()
    return ProjectDetail(
        id=m.id,
        name=m.name,
        version=m.version,
        description=m.description,
        capabilities=m.capabilities,
        stats=m.stats,
        default_source=m.default_source,
        maintainer=m.maintainer,
        license=m.license,
        is_default=(default is not None and m.id == default.id),
        files={
            "tbox": _rel(m.root, m.tbox_path),
            "mapping": _rel(m.root, m.mapping_path),
            "obac": _rel(m.root, m.obac_path),
            "fewshot_dir": _rel(m.root, m.fewshot_dir),
            "aliases": _rel(m.root, m.aliases_path),
        },
        fewshot_files=fewshot_files,
        reference_ui=m.reference_ui,
    )


@router.get("/{project_id}/aliases", response_model=AliasesResponse)
async def get_project_aliases(project_id: str) -> AliasesResponse:
    reg = get_registry()
    m = reg.get(project_id)
    if m is None:
        raise HTTPException(404, f"project '{project_id}' not found")
    if m.aliases_path is None or not m.aliases_path.exists():
        return AliasesResponse(class_aliases={}, semantic_rules=[], unit_aliases={}, time_aliases=[])
    data = yaml.safe_load(m.aliases_path.read_text(encoding="utf-8")) or {}
    return AliasesResponse(
        class_aliases=dict(data.get("class_aliases") or {}),
        semantic_rules=list(data.get("semantic_rules") or []),
        unit_aliases=dict(data.get("unit_aliases") or {}),
        time_aliases=list(data.get("time_aliases") or []),
    )


@router.get("/{project_id}/few-shot")
async def get_project_fewshot(project_id: str) -> dict[str, list[dict[str, Any]]]:
    """返回 few-shot 示例文件解析后的内容（每个文件 → 例子列表）。"""
    reg = get_registry()
    m = reg.get(project_id)
    if m is None:
        raise HTTPException(404, f"project '{project_id}' not found")
    out: dict[str, list[dict[str, Any]]] = {}
    if m.fewshot_dir and m.fewshot_dir.exists():
        import json
        for p in sorted(m.fewshot_dir.iterdir()):
            if p.suffix != ".jsonl" or not p.is_file():
                continue
            examples: list[dict[str, Any]] = []
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    examples.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
            out[p.stem] = examples
    return out

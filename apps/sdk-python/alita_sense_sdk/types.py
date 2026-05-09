"""SDK 数据类型 · 与 /mcp 工具返回 schema 对齐。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class Project(BaseModel):
    id: str
    name: str
    version: str
    description: str
    capabilities: list[str]
    stats: dict[str, int]
    default_source: str
    is_default: bool = False


class ChainStep(BaseModel):
    step_no: int
    kind: str
    title: str
    summary: str
    elapsed_ms: int


class AskResult(BaseModel):
    ok: bool
    answer: str = ""
    sparql: str = ""
    raw_sparql: str = ""
    row_count: int = 0
    columns: list[str] = []
    table: list[dict[str, Any]] = []
    chain: list[ChainStep] = []
    elapsed_ms: int = 0
    error: str | None = None


class SparqlResult(BaseModel):
    ok: bool
    row_count: int = 0
    columns: list[str] = []
    table: list[dict[str, Any]] = []
    elapsed_ms: int = 0
    obac_injected: bool = False
    error: str | None = None


class ClassSummary(BaseModel):
    iri: str
    label: str | None = None
    standard_name: str | None = None
    comment: str = ""


class ProjectDetail(Project):
    license: str = ""
    files: dict[str, str | None] = {}
    fewshot_files: list[str] = []
    ontology_summary: dict[str, Any] = {}


class PermissionResult(BaseModel):
    allowed: bool
    reason: str
    user: dict[str, str] = {}
    denied_predicates: list[str] = []
    allowed_predicates: list[str] = []
    note: str = ""

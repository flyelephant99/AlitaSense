"""Data Source 管理 API · M5b。

存储格式: apps/agent/sources.yaml（容器内 /app/sources.yaml，RW 挂载）
- 文件不存在时按 MYSQL_* env 变量自动 seed 一个 default source
- 密码字段从不通过 API 响应回传（除显式 reveal 端点 v2 才做）

端点:
  GET    /sources                  → 列表（密码脱敏）
  GET    /sources/{id}             → 详情（密码脱敏）
  POST   /sources                  → 新建
  PUT    /sources/{id}             → 编辑（password 留空则保留原值）
  DELETE /sources/{id}             → 删除（最后一个/默认源拒删）
  POST   /sources/test             → 测试 ad-hoc 配置（用于新建表单）
  POST   /sources/{id}/test        → 测试已存数据源
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Literal

import aiomysql
import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/sources", tags=["sources"])


# ─── Schemas ─────────────────────────────────────────────────────────────────


class DataSource(BaseModel):
    id: str
    name: str
    kind: Literal["mysql", "postgresql"] = "mysql"
    host: str
    port: int = 3306
    database: str
    user: str
    ssl: bool = False
    charset: str = "utf8mb4"
    timezone: str = "Asia/Shanghai"
    is_default: bool = False
    description: str = ""


class SourceCreate(BaseModel):
    name: str = Field(..., min_length=1)
    kind: Literal["mysql", "postgresql"] = "mysql"
    host: str = Field(..., min_length=1)
    port: int = 3306
    database: str = Field(..., min_length=1)
    user: str = Field(..., min_length=1)
    password: str = ""
    ssl: bool = False
    charset: str = "utf8mb4"
    timezone: str = "Asia/Shanghai"
    is_default: bool = False
    description: str = ""


class SourceUpdate(BaseModel):
    name: str | None = None
    host: str | None = None
    port: int | None = None
    database: str | None = None
    user: str | None = None
    password: str | None = None  # 空字符串 → 保留原值；None → 不变；非空 → 更新
    ssl: bool | None = None
    charset: str | None = None
    timezone: str | None = None
    is_default: bool | None = None
    description: str | None = None


class TestRequest(BaseModel):
    """测试 ad-hoc 配置（用于新建表单中的 [测试连接] 按钮）。"""
    kind: Literal["mysql", "postgresql"] = "mysql"
    host: str
    port: int = 3306
    database: str
    user: str
    password: str = ""
    charset: str = "utf8mb4"


class TestResult(BaseModel):
    ok: bool
    latency_ms: int | None = None
    table_count: int | None = None
    error: str | None = None


# ─── Storage ─────────────────────────────────────────────────────────────────


def _sources_file_path() -> Path:
    env = os.environ.get("ALITA_SOURCES_FILE")
    if env:
        return Path(env)
    docker = Path("/app/sources.yaml")
    if docker.parent.exists():
        return docker
    here = Path(__file__).resolve()
    for n in range(3, 8):
        try:
            candidate = here.parents[n] / "apps" / "agent" / "sources.yaml"
            if candidate.parent.exists():
                return candidate
        except IndexError:
            break
    return docker


def _seed_default() -> list[dict[str, Any]]:
    return [{
        "id": "lanxiang_default",
        "name": "蓝象工商数据库",
        "kind": "mysql",
        "host": os.environ.get("MYSQL_HOST", "10.99.83.13"),
        "port": int(os.environ.get("MYSQL_PORT", "3306")),
        "database": os.environ.get("MYSQL_DB", "lanxiang"),
        "user": os.environ.get("MYSQL_USER", "root"),
        "password": os.environ.get("MYSQL_PASSWORD", ""),
        "ssl": False,
        "charset": "utf8mb4",
        "timezone": "Asia/Shanghai",
        "is_default": True,
        "description": "v1 默认数据源 · 由 MYSQL_* 环境变量 seed",
    }]


def _load_sources() -> list[dict[str, Any]]:
    path = _sources_file_path()
    if not path.exists():
        # 首次启动 → seed default + 写盘
        defaults = _seed_default()
        try:
            _save_sources(defaults)
        except OSError:
            pass  # 容器只读 fs 时可能写不了，无所谓
        return defaults
    text = path.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    return data.get("sources", []) or []


def _save_sources(sources: list[dict[str, Any]]) -> None:
    path = _sources_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(
            {"sources": sources},
            f,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )


def _mask(src: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in src.items() if k != "password"}


def _slugify(name: str) -> str:
    s = re.sub(r"[^\w]+", "_", name.strip().lower())
    return s.strip("_") or "src"


def _next_id(name: str, existing_ids: set[str]) -> str:
    base = _slugify(name)
    if base not in existing_ids:
        return base
    i = 2
    while f"{base}_{i}" in existing_ids:
        i += 1
    return f"{base}_{i}"


# ─── Connect / test ──────────────────────────────────────────────────────────


async def _try_connect_mysql(cfg: dict[str, Any]) -> TestResult:
    t0 = time.perf_counter()
    try:
        conn = await aiomysql.connect(
            host=cfg["host"],
            port=int(cfg["port"]),
            db=cfg["database"],
            user=cfg["user"],
            password=cfg.get("password") or "",
            charset=cfg.get("charset") or "utf8mb4",
            connect_timeout=8,
        )
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = %s",
                    (cfg["database"],),
                )
                row = await cur.fetchone()
                table_count = int(row[0]) if row else 0
        finally:
            conn.close()
        latency = int((time.perf_counter() - t0) * 1000)
        return TestResult(ok=True, latency_ms=latency, table_count=table_count)
    except Exception as e:
        return TestResult(ok=False, error=str(e)[:300])


# ─── Endpoints ───────────────────────────────────────────────────────────────


@router.get("", response_model=list[DataSource])
async def list_sources() -> list[dict[str, Any]]:
    return [_mask(s) for s in _load_sources()]


@router.get("/{source_id}", response_model=DataSource)
async def get_source(source_id: str) -> dict[str, Any]:
    sources = _load_sources()
    s = next((x for x in sources if x["id"] == source_id), None)
    if s is None:
        raise HTTPException(404, f"Source '{source_id}' not found")
    return _mask(s)


@router.post("", response_model=DataSource)
async def create_source(body: SourceCreate) -> dict[str, Any]:
    sources = _load_sources()
    existing_ids = {s["id"] for s in sources}
    new_id = _next_id(body.name, existing_ids)

    src = body.model_dump()
    src["id"] = new_id

    if src.get("is_default"):
        for s in sources:
            s["is_default"] = False

    # 若库里现在还没有 default，强制把这条设为 default
    if not any(s.get("is_default") for s in sources):
        src["is_default"] = True

    sources.append(src)
    _save_sources(sources)
    return _mask(src)


@router.put("/{source_id}", response_model=DataSource)
async def update_source(source_id: str, body: SourceUpdate) -> dict[str, Any]:
    sources = _load_sources()
    idx = next((i for i, s in enumerate(sources) if s["id"] == source_id), -1)
    if idx == -1:
        raise HTTPException(404, f"Source '{source_id}' not found")

    cur = sources[idx]
    updates = body.model_dump(exclude_none=True)

    # 空 password 表示保留原值
    if "password" in updates and updates["password"] == "":
        del updates["password"]

    cur.update(updates)

    if updates.get("is_default") is True:
        for i, s in enumerate(sources):
            if i != idx:
                s["is_default"] = False

    _save_sources(sources)
    return _mask(cur)


@router.delete("/{source_id}")
async def delete_source(source_id: str) -> dict[str, bool]:
    sources = _load_sources()
    idx = next((i for i, s in enumerate(sources) if s["id"] == source_id), -1)
    if idx == -1:
        raise HTTPException(404, f"Source '{source_id}' not found")

    if len(sources) == 1:
        raise HTTPException(400, "无法删除唯一数据源")
    if sources[idx].get("is_default"):
        raise HTTPException(400, "无法删除默认数据源；请先把其他数据源设为默认")

    sources.pop(idx)
    _save_sources(sources)
    return {"ok": True}


@router.post("/test", response_model=TestResult)
async def test_adhoc(body: TestRequest) -> TestResult:
    """测试 ad-hoc 配置（新建表单的 [测试连接] 按钮）。"""
    if body.kind != "mysql":
        return TestResult(ok=False, error=f"v1 暂不支持 {body.kind}（仅 mysql）")
    return await _try_connect_mysql(body.model_dump())


@router.post("/{source_id}/test", response_model=TestResult)
async def test_existing(source_id: str) -> TestResult:
    sources = _load_sources()
    cfg = next((s for s in sources if s["id"] == source_id), None)
    if cfg is None:
        raise HTTPException(404, f"Source '{source_id}' not found")
    if cfg.get("kind") != "mysql":
        return TestResult(ok=False, error=f"v1 暂不支持 {cfg.get('kind')}（仅 mysql）")
    return await _try_connect_mysql(cfg)

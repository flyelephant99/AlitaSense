"""MySQL 连接池 · M3.04。

提供全局 aiomysql 连接池，供 admin API 和 UserStore DB 加载使用。
连接参数从环境变量读取（MYSQL_HOST / MYSQL_PORT / MYSQL_DB / MYSQL_USER / MYSQL_PASSWORD）。
"""

from __future__ import annotations

import os
from typing import Any

import aiomysql


_pool: aiomysql.Pool | None = None


def _cfg() -> dict[str, Any]:
    return {
        "host": os.environ.get("MYSQL_HOST", "10.99.83.13"),
        "port": int(os.environ.get("MYSQL_PORT", "3306")),
        "db": os.environ.get("MYSQL_DB", "lanxiang"),
        "user": os.environ.get("MYSQL_USER", "root"),
        "password": os.environ.get("MYSQL_PASSWORD", "Root1234"),
        "charset": "utf8mb4",
        "autocommit": True,
    }


async def init_pool(minsize: int = 2, maxsize: int = 10) -> aiomysql.Pool:
    global _pool
    if _pool is None or _pool.closed:
        _pool = await aiomysql.create_pool(minsize=minsize, maxsize=maxsize, **_cfg())
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None and not _pool.closed:
        _pool.close()
        await _pool.wait_closed()
        _pool = None


def get_pool() -> aiomysql.Pool:
    if _pool is None or _pool.closed:
        raise RuntimeError("MySQL pool not initialised — call init_pool() first")
    return _pool


__all__ = ["init_pool", "close_pool", "get_pool"]

"""M2.02 · 穿透路径视图静态 + 集成校验

静态：SQL 文件 + DDL 关键字（不依赖 PG）
集成：v_share_path / v_ultimate_controller 行为（需 alita-pg）
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[4]
SHARE_PATH_SQL = PROJECT_ROOT / "data" / "seed" / "18_share_path_views.sql"


# -----------------------------------------------------------------------------
# 静态校验
# -----------------------------------------------------------------------------
def test_file_exists():
    assert SHARE_PATH_SQL.exists()


def test_two_views_defined():
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    assert "CREATE OR REPLACE VIEW v_share_path" in sql
    assert "CREATE OR REPLACE VIEW v_ultimate_controller" in sql


def test_uses_recursive_cte():
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    assert sql.upper().count("WITH RECURSIVE") >= 1


def test_path_ids_array_typed():
    """path_ids 必须是 text[] 数组类型。"""
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    # ARRAY[..]::text[] 在基线
    assert re.search(r"ARRAY\[.+\]::text\[\]", sql)


def test_effective_ratio_multiplicative():
    """effective_ratio 必须是累乘语义（递归步进有 sp.effective_ratio * s.share_ratio）。"""
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    assert re.search(r"effective_ratio\s*\*\s*s\.share_ratio", sql)


def test_cycle_protection_present():
    """递归 CTE 必须有 ANY(path_ids) 环路检测。"""
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    # ANY (sp.path_ids) 或 = ANY(sp.path_ids)
    assert re.search(r"ANY\s*\(\s*sp\.path_ids\s*\)", sql)


def test_depth_guard_present():
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    assert re.search(r"depth\s*<\s*\d+", sql)


def test_ultimate_controller_uses_distinct_on():
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    assert "DISTINCT ON (descendant_id)" in sql


def test_terminal_uses_not_exists():
    """v_ultimate_controller 应该用 NOT EXISTS 找链尽头。"""
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    assert "NOT EXISTS" in sql.upper()


def test_share_ratio_cast_to_numeric():
    """基线必须 CAST share_ratio 到 numeric，否则 PG 报递归 CTE 类型不一致。"""
    sql = SHARE_PATH_SQL.read_text(encoding="utf-8")
    assert "share_ratio::numeric" in sql or re.search(r"CAST\s*\(\s*s\.share_ratio", sql, re.IGNORECASE)


# -----------------------------------------------------------------------------
# Integration · PG 真跑
# -----------------------------------------------------------------------------
@pytest.fixture(scope="module")
def pg_conn():
    psycopg = pytest.importorskip("psycopg")
    dsn = os.environ.get(
        "TEST_PG_DSN",
        "host=localhost port=5432 dbname=lanxiang_business user=alitasense password=changeme",
    )
    try:
        conn = psycopg.connect(dsn, connect_timeout=2)
    except Exception as exc:
        pytest.skip(f"PG not reachable: {exc}")
    try:
        yield conn
    finally:
        conn.close()


@pytest.mark.integration
def test_pg_view_nonempty(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_share_path")
        assert cur.fetchone()[0] > 0


@pytest.mark.integration
def test_pg_e001_chain_3_hops(pg_conn):
    """E001 (蓝象智能) 应该有 3 跳链：→E002→E003→E004。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT depth, ancestor_id FROM v_share_path WHERE descendant_id=%s ORDER BY depth",
            ("E001",),
        )
        rows = cur.fetchall()
    assert rows == [(1, "E002"), (2, "E003"), (3, "E004")]


@pytest.mark.integration
def test_pg_e001_effective_ratio_accumulates(pg_conn):
    """E001 → E004 累计比例 = 0.67 × 0.51 × 0.80 ≈ 0.2734。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT effective_ratio FROM v_share_path WHERE descendant_id=%s AND ancestor_id=%s",
            ("E001", "E004"),
        )
        ratio = float(cur.fetchone()[0])
    expected = 0.67 * 0.51 * 0.80
    assert abs(ratio - expected) < 1e-6


@pytest.mark.integration
def test_pg_e001_path_ids_correct(pg_conn):
    """E001 → E004 path_ids = ['E001', 'E002', 'E003', 'E004']。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT path_ids FROM v_share_path WHERE descendant_id=%s AND ancestor_id=%s",
            ("E001", "E004"),
        )
        path = cur.fetchone()[0]
    assert path == ["E001", "E002", "E003", "E004"]


@pytest.mark.integration
def test_pg_q025_e001_ultimate_controller_e004(pg_conn):
    """Q025: E001 的实控人是 E004（蓝海控股，链尽头 + 最大累计）。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT controller_id, depth FROM v_ultimate_controller WHERE descendant_id=%s",
            ("E001",),
        )
        row = cur.fetchone()
    assert row == ("E004", 3)


@pytest.mark.integration
def test_pg_q026_e021_indirect_holdings(pg_conn):
    """Q026: 阿里 E021 通过多跳间接持股 E031（depth=2 via E020）。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT depth, path_ids FROM v_share_path "
            "WHERE ancestor_id=%s AND descendant_id=%s",
            ("E021", "E031"),
        )
        row = cur.fetchone()
    assert row is not None
    assert row[0] == 2
    assert row[1] == ["E031", "E020", "E021"]


@pytest.mark.integration
def test_pg_q027_path_contains_intermediate(pg_conn):
    """Q027: E005 → E004 路径必须含中间节点 E001/E002/E003。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT path_ids FROM v_share_path "
            "WHERE descendant_id=%s AND ancestor_id=%s",
            ("E005", "E004"),
        )
        row = cur.fetchone()
    assert row is not None
    path = row[0]
    assert path == ["E005", "E001", "E002", "E003", "E004"]


@pytest.mark.integration
def test_pg_one_controller_per_enterprise(pg_conn):
    """v_ultimate_controller 每 descendant 必须最多 1 行（DISTINCT ON 保障）。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT descendant_id, count(*) AS c
            FROM v_ultimate_controller
            GROUP BY descendant_id
            HAVING count(*) > 1
        """)
        dups = cur.fetchall()
    assert not dups, f"duplicate ultimate controllers: {dups}"


@pytest.mark.integration
def test_pg_no_self_in_path(pg_conn):
    """任何路径都不能 ancestor==descendant（自环防护）。"""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_share_path WHERE descendant_id = ancestor_id")
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_path_consistent_with_depth(pg_conn):
    """depth = array_length(path_ids, 1) - 1（节点数 - 1 = 边数）。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT count(*) FROM v_share_path
            WHERE depth <> array_length(path_ids, 1) - 1
        """)
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_path_endpoints_match(pg_conn):
    """path_ids[1] = descendant_id 且 path_ids[last] = ancestor_id。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT count(*) FROM v_share_path
            WHERE path_ids[1] <> descendant_id
               OR path_ids[array_length(path_ids,1)] <> ancestor_id
        """)
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_max_depth_4_in_seed(pg_conn):
    """当前 seed 最长链 4 跳（蓝象生态 + 阿里链）。如果以后 seed 加深，更新此值。"""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT max(depth) FROM v_share_path")
        assert cur.fetchone()[0] == 4

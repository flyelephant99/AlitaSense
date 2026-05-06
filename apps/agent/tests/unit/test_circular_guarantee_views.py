"""M2.04 · 循环持股 + 担保链路视图静态 + 集成校验。"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[4]
SQL_FILE = PROJECT_ROOT / "data" / "seed" / "20_circular_and_guarantee_views.sql"


# -----------------------------------------------------------------------------
# 静态
# -----------------------------------------------------------------------------
def test_file_exists():
    assert SQL_FILE.exists()


def test_two_views_defined():
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert "CREATE OR REPLACE VIEW v_circular_holding" in sql
    assert "CREATE OR REPLACE VIEW v_guarantee_chain" in sql


def test_circular_holding_uses_share_path():
    """v_circular_holding 必须基于 v_share_path 自连。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert sql.count("v_share_path") >= 2


def test_circular_holding_ordering_constraint():
    """单向: descendant_id < ancestor_id。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"p1\.descendant_id\s*<\s*p1\.ancestor_id", sql)


def test_circular_holding_join_symmetric():
    """对称自连：p1.desc=p2.anc AND p1.anc=p2.desc。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"p1\.descendant_id\s*=\s*p2\.ancestor_id", sql)
    assert re.search(r"p1\.ancestor_id\s*=\s*p2\.descendant_id", sql)


def test_guarantee_chain_uses_recursive_cte():
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert sql.upper().count("WITH RECURSIVE") >= 1


def test_guarantee_chain_min_amount_least():
    """min_amount 必须用 LEAST 取链上最小（瓶颈语义）。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"LEAST\s*\(\s*gc\.min_amount\s*,\s*g\.guarantee_amount", sql)


def test_guarantee_chain_amounts_array():
    """amounts 必须是 numeric[] 数组保留各跳。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"ARRAY\[g\.guarantee_amount\]::numeric\[\]", sql)


def test_guarantee_chain_path_ids_array():
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"ARRAY\[g\.guarantor_enterprise_id,\s*g\.guaranteed_enterprise_id\]::text\[\]", sql)


def test_guarantee_chain_cycle_protection():
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"ANY\s*\(\s*gc\.path_ids\s*\)", sql)


def test_guarantee_chain_depth_guard():
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"gc\.depth\s*<\s*\d+", sql)


# -----------------------------------------------------------------------------
# Integration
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


# ----- v_guarantee_chain -----
@pytest.mark.integration
def test_pg_guarantee_chain_nonempty(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_guarantee_chain")
        assert cur.fetchone()[0] >= 5  # 至少 5 直接边


@pytest.mark.integration
def test_pg_guarantee_chain_depth1_matches_t_guarantee(pg_conn):
    """depth=1 行数应该等于 t_guarantee 行数（每条直接边一行）。"""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_guarantee_chain WHERE depth=1")
        view_d1 = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM t_guarantee")
        total = cur.fetchone()[0]
    assert view_d1 == total


@pytest.mark.integration
def test_pg_q030_e021_to_e010_two_hop(pg_conn):
    """Q030: E021 → E020 → E010 应该有 depth=2 链路，瓶颈金额 3千万。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT depth, min_amount, path_ids, amounts
              FROM v_guarantee_chain
             WHERE originator_id='E021' AND debtor_id='E010'
        """)
        row = cur.fetchone()
    assert row is not None
    depth, min_amount, path, amounts = row
    assert depth == 2
    assert path == ["E021", "E020", "E010"]
    # min(10亿, 3千万) = 3千万
    assert float(min_amount) == 30000000.00


@pytest.mark.integration
def test_pg_guarantee_min_amount_is_least(pg_conn):
    """min_amount 必须等于 amounts[] 中的 MIN。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT count(*) FROM v_guarantee_chain
             WHERE min_amount IS NOT NULL
               AND min_amount <> (SELECT MIN(x) FROM unnest(amounts) AS x)
        """)
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_guarantee_path_endpoints(pg_conn):
    """path_ids 首尾必须匹配 originator/debtor。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT count(*) FROM v_guarantee_chain
             WHERE path_ids[1] <> originator_id
                OR path_ids[array_length(path_ids,1)] <> debtor_id
        """)
        assert cur.fetchone()[0] == 0


# ----- v_circular_holding -----
@pytest.mark.integration
def test_pg_circular_holding_current_state(pg_conn):
    """当前 seed 无循环持股 → 视图为空（数据正确性的健康检查）。"""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_circular_holding")
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_circular_holding_detects_synthetic_cycle(pg_conn):
    """临时注入 E040 → E041 反向持股边（E040 持股 E041）形成 E040↔E041 闭环，
    验证 v_circular_holding 能识别。事务结束 ROLLBACK 不污染 seed。

    现有: E040 child of E041 (E041 持 E040 100%)
    注入: E041 child of E040 (E040 持 E041 50%) → 闭环
    """
    with pg_conn.cursor() as cur:
        cur.execute("BEGIN")
        try:
            cur.execute("""
                INSERT INTO t_shareholder
                  (child_enterprise_id, parent_enterprise_id,
                   shareholder_name, shareholder_kind, share_ratio, is_history)
                VALUES
                  ('E041', 'E040', '__TEST_CYCLE__', '企业法人', 0.5, FALSE)
            """)
            cur.execute("""
                SELECT enterprise_a, enterprise_b, cycle_length, cycle_path
                  FROM v_circular_holding
                 WHERE (enterprise_a='E040' AND enterprise_b='E041')
                    OR (enterprise_a='E041' AND enterprise_b='E040')
            """)
            rows = cur.fetchall()
            assert len(rows) == 1
            a, b, length, path = rows[0]
            # enterprise_a < enterprise_b 单向 → E040, E041
            assert (a, b) == ("E040", "E041")
            assert length == 2  # 两跳
            # 环路: E040 → E041 → E040
            assert path[0] == "E040"
            assert path[-1] == "E040"
            assert "E041" in path
        finally:
            cur.execute("ROLLBACK")


@pytest.mark.integration
def test_pg_circular_holding_pair_ordering(pg_conn):
    """所有行（即使将来有数据）必须 enterprise_a < enterprise_b。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT count(*) FROM v_circular_holding
             WHERE enterprise_a >= enterprise_b
        """)
        assert cur.fetchone()[0] == 0

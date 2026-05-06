"""M2.03 · 共同股东视图静态 + 集成校验。"""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[4]
SQL_FILE = PROJECT_ROOT / "data" / "seed" / "19_common_shareholders_view.sql"


# -----------------------------------------------------------------------------
# 静态
# -----------------------------------------------------------------------------
def test_file_exists():
    assert SQL_FILE.exists()


def test_view_defined():
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert "CREATE OR REPLACE VIEW v_common_shareholders" in sql


def test_self_join_with_ordering_constraint():
    """必须用 enterprise_a < enterprise_b 防双行。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"a\.child_enterprise_id\s*<\s*b\.child_enterprise_id", sql)


def test_self_join_excludes_same_enterprise():
    sql = SQL_FILE.read_text(encoding="utf-8")
    # a.child <> b.child
    assert re.search(r"a\.child_enterprise_id\s*<>\s*b\.child_enterprise_id", sql)


def test_kind_match_required():
    """股东 kind 必须一致（自然人 vs 企业法人 不混淆）。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"a\.shareholder_kind\s*=\s*b\.shareholder_kind", sql)


def test_history_filter():
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert "NOT a.is_history" in sql
    assert "NOT b.is_history" in sql


def test_combined_ratio_uses_coalesce():
    """combined_ratio 用 COALESCE 处理 NULL。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert re.search(r"COALESCE\s*\(\s*a\.share_ratio", sql)
    assert re.search(r"COALESCE\s*\(\s*b\.share_ratio", sql)


def test_parent_enterprise_consistency_check():
    """两侧 parent_enterprise_id 必须同 NULL 或同值（避免同名异企业）。"""
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert "parent_enterprise_id IS NULL AND b.parent_enterprise_id IS NULL" in sql
    assert "a.parent_enterprise_id = b.parent_enterprise_id" in sql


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


@pytest.mark.integration
def test_pg_view_nonempty(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_common_shareholders")
        assert cur.fetchone()[0] > 0


@pytest.mark.integration
def test_pg_no_self_pairs(pg_conn):
    """不能出现 enterprise_a = enterprise_b（自联）。"""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_common_shareholders WHERE enterprise_a = enterprise_b")
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_pairs_ordered(pg_conn):
    """所有 pair 必须 enterprise_a < enterprise_b。"""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_common_shareholders WHERE enterprise_a >= enterprise_b")
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_kind_consistent(pg_conn):
    """每行的 shareholder_name 在两侧 t_shareholder 都应是同 kind。
    通过 view 列只能验证不存在 kind 跨界 — 用 cross-check JOIN 确认。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT count(*)
              FROM v_common_shareholders v
              JOIN t_shareholder a ON a.child_enterprise_id = v.enterprise_a
                                  AND a.shareholder_name   = v.shareholder_name
              JOIN t_shareholder b ON b.child_enterprise_id = v.enterprise_b
                                  AND b.shareholder_name   = v.shareholder_name
             WHERE a.shareholder_kind <> b.shareholder_kind
        """)
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_no_history_rows(pg_conn):
    """视图不能包含历史股东对应行。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT count(*)
              FROM v_common_shareholders v
             WHERE EXISTS (
                SELECT 1 FROM t_shareholder s
                 WHERE s.child_enterprise_id = v.enterprise_a
                   AND s.shareholder_name   = v.shareholder_name
                   AND s.is_history
             )
        """)
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_q028_e005_shares_lanxiang_with_e006(pg_conn):
    """Q028 经典: E005 与 E006 共享股东"蓝象智能科技有限公司"。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT shareholder_name, ROUND(ratio_a::numeric, 4), ROUND(ratio_b::numeric, 4)
              FROM v_common_shareholders
             WHERE enterprise_a='E005' AND enterprise_b='E006'
        """)
        rows = cur.fetchall()
    names = {r[0] for r in rows}
    assert "蓝象智能科技有限公司" in names


@pytest.mark.integration
def test_pg_combined_ratio_computed(pg_conn):
    """combined_ratio 必须等于 ratio_a + ratio_b（COALESCE 0 后）。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT count(*) FROM v_common_shareholders
             WHERE ABS(combined_ratio - (COALESCE(ratio_a, 0) + COALESCE(ratio_b, 0))) > 1e-9
        """)
        assert cur.fetchone()[0] == 0


@pytest.mark.integration
def test_pg_no_dup_triples(pg_conn):
    """同 (enterprise_a, enterprise_b, shareholder_name) 不能重复
    （同名 + 不同 parent_enterprise_id 该被合并约束去除）。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT enterprise_a, enterprise_b, shareholder_name, count(*)
              FROM v_common_shareholders
             GROUP BY enterprise_a, enterprise_b, shareholder_name
            HAVING count(*) > 1
        """)
        dups = cur.fetchall()
    assert not dups, f"duplicate triples: {dups[:5]}"

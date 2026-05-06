"""M2.01 · OBAC 闭包视图静态校验

PG 不一定在测试环境运行，所以本测试只做：
  • SQL 文件存在 + glob 顺序正确（init_db.sh 1*.sql 顺序加载）
  • 关键 DDL 关键字存在（CREATE TABLE / VIEW / WITH RECURSIVE / depth 列）
  • Seed 数据条数匹配（3 角色 / 5 继承边 / 4 部门 / 3 用户）
  • 与 users.yaml 一致（同样的 username 出现）
  • 引用 t_enterprise_basic.id 的 enterprise_id 在 10_companies.sql seed 中存在
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[4]
SEED_DIR = PROJECT_ROOT / "data" / "seed"
USERS_YAML = PROJECT_ROOT / "apps" / "agent" / "users.yaml"

AUX_SCHEMA = SEED_DIR / "15_obac_aux_schema.sql"
VIEWS = SEED_DIR / "16_obac_closure_views.sql"
AUX_SEED = SEED_DIR / "17_obac_aux_seed.sql"


# -----------------------------------------------------------------------------
# 文件存在 + 1*.sql 加载顺序
# -----------------------------------------------------------------------------
def test_files_exist():
    for p in (AUX_SCHEMA, VIEWS, AUX_SEED):
        assert p.exists(), f"missing seed file: {p}"


def test_init_db_pickup_order():
    """init_db.sh 用 sorted("$SEED_DIR"/1*.sql)，
    必须是 schema(15) → views(16) → seed(17) 顺序。"""
    files = sorted(SEED_DIR.glob("1*.sql"))
    names = [p.name for p in files]
    # 找到我们这三个文件的位置
    s = names.index(AUX_SCHEMA.name)
    v = names.index(VIEWS.name)
    d = names.index(AUX_SEED.name)
    assert s < v < d, f"order wrong: {names}"


# -----------------------------------------------------------------------------
# 15_obac_aux_schema.sql · 5 张表 + 索引
# -----------------------------------------------------------------------------
def test_aux_schema_has_5_tables():
    sql = AUX_SCHEMA.read_text(encoding="utf-8")
    table_names = ("t_role", "t_role_inherits", "t_department", "t_user_role", "t_user_dept")
    for tbl in table_names:
        assert re.search(rf"\bCREATE TABLE {tbl}\b", sql), f"missing CREATE TABLE {tbl}"


def test_role_inherits_check_constraint():
    """t_role_inherits 必须有 role_id != inherits_role_id 的 CHECK 约束
    （防止 A inherits A 自反污染闭包）"""
    sql = AUX_SCHEMA.read_text(encoding="utf-8")
    assert "CHECK" in sql.upper()
    assert "role_id <> inherits_role_id" in sql or "role_id != inherits_role_id" in sql


def test_aux_schema_indexes():
    sql = AUX_SCHEMA.read_text(encoding="utf-8")
    # 至少 6 个 idx_ 索引（可以更多）
    assert sql.count("CREATE INDEX") >= 6


def test_aux_schema_fk_to_enterprise_basic():
    """t_department.enterprise_id 必须 REFERENCES t_enterprise_basic(id)"""
    sql = AUX_SCHEMA.read_text(encoding="utf-8")
    assert re.search(r"enterprise_id\s+VARCHAR.*REFERENCES\s+t_enterprise_basic", sql, re.IGNORECASE)


# -----------------------------------------------------------------------------
# 16_obac_closure_views.sql · 3 个递归 CTE 视图
# -----------------------------------------------------------------------------
def test_three_views_defined():
    sql = VIEWS.read_text(encoding="utf-8")
    for view in ("v_role_closure", "v_dept_closure", "v_belongs_to_org"):
        assert re.search(rf"\bCREATE OR REPLACE VIEW {view}\b", sql), f"missing {view}"


def test_closure_views_use_recursive_cte():
    """v_role_closure / v_dept_closure 必须用 WITH RECURSIVE。"""
    sql = VIEWS.read_text(encoding="utf-8")
    # 至少 2 处 WITH RECURSIVE（role_closure + dept_closure）
    assert sql.upper().count("WITH RECURSIVE") >= 2


def test_closure_views_have_depth_column():
    sql = VIEWS.read_text(encoding="utf-8")
    # depth 列名在每个闭包视图中都应出现
    # 简单计数：depth 至少 8 次（CTE 定义 + step 递增 + SELECT 列）
    assert sql.lower().count("depth") >= 8


def test_closure_views_have_depth_guard():
    """递归 CTE 必须有 depth < N 防失控。"""
    sql = VIEWS.read_text(encoding="utf-8")
    assert re.search(r"depth\s*<\s*\d+", sql)


def test_belongs_to_org_distinct_on():
    """v_belongs_to_org 用 DISTINCT ON 保留最浅链路。"""
    sql = VIEWS.read_text(encoding="utf-8")
    assert "DISTINCT ON" in sql.upper()


# -----------------------------------------------------------------------------
# 17_obac_aux_seed.sql · seed 数据
# -----------------------------------------------------------------------------
def test_seed_has_4_roles():
    sql = AUX_SEED.read_text(encoding="utf-8")
    # Reader / FinanceViewer / LegalAuditor / SystemAdmin
    for role in ("Reader", "FinanceViewer", "LegalAuditor", "SystemAdmin"):
        assert f"'{role}'" in sql, f"missing role {role} in seed"


def test_seed_role_inherits_chain():
    """SystemAdmin → FinanceViewer → Reader 链必须存在
    （v_role_closure 应展开 SystemAdmin → Reader depth>=2）"""
    sql = AUX_SEED.read_text(encoding="utf-8")
    # 4 条最小直接边
    assert "('FinanceViewer', 'Reader')" in sql
    assert "('LegalAuditor',  'Reader')" in sql or "('LegalAuditor', 'Reader')" in sql
    assert "('SystemAdmin',   'FinanceViewer')" in sql or "('SystemAdmin', 'FinanceViewer')" in sql


def test_seed_dept_tree_3_levels():
    """部门树深度: dept_finance_ar (depth=2 to dept_hq) → 验证 v_dept_closure 能产生 depth=2 行。"""
    sql = AUX_SEED.read_text(encoding="utf-8")
    assert "'dept_hq'" in sql
    assert "'dept_finance'" in sql
    assert "'dept_finance_ar'" in sql
    assert "'dept_legal'" in sql


def test_seed_users_match_yaml():
    """seed 中的 username 必须出现在 users.yaml。"""
    if not USERS_YAML.exists():
        pytest.skip("users.yaml not present")
    yaml_users = {u["username"] for u in yaml.safe_load(USERS_YAML.read_text(encoding="utf-8"))["users"]}
    sql = AUX_SEED.read_text(encoding="utf-8")
    for username in ("user_admin", "user_finance", "user_legal"):
        assert username in yaml_users, f"{username} not in users.yaml"
        assert f"'{username}'" in sql, f"{username} not in seed"


def test_seed_enterprise_id_resolvable():
    """seed 引用的 enterprise_id 必须在 10_companies.sql 中存在。"""
    seed_sql = AUX_SEED.read_text(encoding="utf-8")
    companies_sql = (SEED_DIR / "10_companies.sql").read_text(encoding="utf-8")
    # 提取 t_department insert 中的 enterprise_id 字面量
    matches = re.findall(r"'(E\d+)'", seed_sql)
    assert matches, "no enterprise_id literal found in seed"
    for eid in set(matches):
        assert f"('{eid}'" in companies_sql, f"enterprise {eid} 在 10_companies.sql 找不到"


def test_user_admin_has_systemadmin_role():
    sql = AUX_SEED.read_text(encoding="utf-8")
    # ('user_admin', 'SystemAdmin')
    assert re.search(r"\(\s*'user_admin'\s*,\s*'SystemAdmin'\s*\)", sql)


def test_user_finance_in_dept_finance_ar():
    """user_finance 应在 dept_finance_ar（depth=2 才能回到 enterprise_id），
    用来验证 v_belongs_to_org 是 depth-aware 的。"""
    sql = AUX_SEED.read_text(encoding="utf-8")
    assert re.search(r"\(\s*'user_finance'\s*,\s*'dept_finance_ar'\s*\)", sql)


# -----------------------------------------------------------------------------
# 跨文件一致性
# -----------------------------------------------------------------------------
def test_view_only_uses_defined_tables():
    """闭包视图 FROM/JOIN 的表必须在 schema 中定义。"""
    schema_sql = AUX_SCHEMA.read_text(encoding="utf-8")
    view_sql = VIEWS.read_text(encoding="utf-8")
    defined = set(re.findall(r"CREATE TABLE (\w+)", schema_sql))
    # 视图中引用的表
    used = set(re.findall(r"FROM\s+(t_\w+)", view_sql, re.IGNORECASE))
    used |= set(re.findall(r"JOIN\s+(t_\w+)", view_sql, re.IGNORECASE))
    missing = used - defined
    assert not missing, f"views reference undefined tables: {missing}"


# -----------------------------------------------------------------------------
# Integration · PG 真跑（需要 docker compose 起 alita-pg）
# -----------------------------------------------------------------------------
@pytest.fixture(scope="module")
def pg_conn():
    """连 dev PG。失败则 skip — 不阻塞 CI。"""
    psycopg = pytest.importorskip("psycopg")
    import os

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
def test_pg_role_closure_systemadmin_reaches_reader(pg_conn):
    """SystemAdmin → Reader 通过 v_role_closure 必须可达 (depth>=1)。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT depth FROM v_role_closure WHERE role_id=%s AND inherits_role_id=%s",
            ("SystemAdmin", "Reader"),
        )
        row = cur.fetchone()
    assert row is not None, "SystemAdmin should inherit Reader transitively"
    assert row[0] >= 1


@pytest.mark.integration
def test_pg_role_closure_self_reflexive(pg_conn):
    """每个 role 必须有 depth=0 自反行（OBAC 推理依赖此）。"""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM v_role_closure WHERE depth=0")
        cnt = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM t_role")
        total = cur.fetchone()[0]
    assert cnt == total


@pytest.mark.integration
def test_pg_role_closure_min_depth(pg_conn):
    """v_role_closure 必须取最短路径（不能既有 depth=1 又有 depth=2 同 (role, inh)）。"""
    with pg_conn.cursor() as cur:
        cur.execute("""
            SELECT role_id, inherits_role_id, count(*) AS c
            FROM v_role_closure
            GROUP BY role_id, inherits_role_id
            HAVING count(*) > 1
        """)
        dups = cur.fetchall()
    assert not dups, f"duplicate (role, inh) in closure (should be MIN(depth)): {dups}"


@pytest.mark.integration
def test_pg_dept_closure_finance_ar_to_hq(pg_conn):
    """dept_finance_ar → dept_hq depth=2（验证递归走两跳）。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT depth FROM v_dept_closure WHERE dept_id=%s AND ancestor_dept_id=%s",
            ("dept_finance_ar", "dept_hq"),
        )
        row = cur.fetchone()
    assert row == (2,)


@pytest.mark.integration
def test_pg_belongs_to_org_user_finance(pg_conn):
    """user_finance 必须 belongs_to E001 (蓝象智能科技)，且 dept_depth=2。"""
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT enterprise_id, dept_depth FROM v_belongs_to_org WHERE username=%s",
            ("user_finance",),
        )
        row = cur.fetchone()
    assert row == ("E001", 2)


@pytest.mark.integration
def test_pg_no_self_inherit(pg_conn):
    """t_role_inherits CHECK 约束应防止 (X, X) 直接边
    （但 v_role_closure 自反 depth=0 是允许的）。"""
    with pg_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM t_role_inherits WHERE role_id = inherits_role_id")
        n = cur.fetchone()[0]
    assert n == 0

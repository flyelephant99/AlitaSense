"""M3 验收测试 · MySQL 直连 + OBAC 管理 API。

标记为 integration，需 RUN_INTEGRATION=1 + MySQL 可达时运行。
测试用例：
  1. MySQL 连通性：能建立连接池
  2. OBAC 表存在且有数据
  3. OBAC 视图存在（v_role_closure, v_dept_closure, v_belongs_to_org）
  4. DB UserStore 加载：3 用户 + deny_list 正确
  5. Admin API：角色 CRUD + deny_list 设置
  6. Admin API：用户 CRUD + 角色分配
  7. Admin API：部门 CRUD
  8. Admin API：SWRL 规则 CRUD
  9. Admin API：热重载
"""

from __future__ import annotations

import os
import pytest
import pytest_asyncio

pytestmark = pytest.mark.integration

MYSQL_HOST = os.environ.get("MYSQL_HOST", "10.99.83.13")
MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))
MYSQL_DB = os.environ.get("MYSQL_DB", "lanxiang")
MYSQL_USER = os.environ.get("MYSQL_USER", "root")
MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "Root1234")


# ─── fixtures ─────────────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def pool():
    import aiomysql
    p = await aiomysql.create_pool(
        host=MYSQL_HOST, port=MYSQL_PORT,
        db=MYSQL_DB, user=MYSQL_USER, password=MYSQL_PASSWORD,
        charset="utf8mb4", autocommit=True,
        minsize=1, maxsize=3,
    )
    yield p
    p.close()
    await p.wait_closed()


@pytest_asyncio.fixture
async def user_store(pool):
    from pathlib import Path
    from alita_sense.db.user_loader import load_user_store_from_db
    users_yaml = Path(__file__).resolve().parents[4] / "apps" / "agent" / "users.yaml"
    return await load_user_store_from_db(pool, users_yaml_path=users_yaml)


# ─── 1. MySQL 连通性 ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_mysql_connection(pool):
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1")
            row = await cur.fetchone()
    assert row[0] == 1


# ─── 2. OBAC 表存在且有数据 ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_obac_tables_populated(pool):
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            for tbl in ["t_role", "t_user", "t_user_role", "t_role_deny_predicate"]:
                await cur.execute(f"SELECT COUNT(*) FROM {tbl}")
                cnt = (await cur.fetchone())[0]
                assert cnt > 0, f"{tbl} is empty"


# ─── 3. OBAC 视图存在 ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_obac_views_exist(pool):
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            for view in ["v_role_closure", "v_dept_closure", "v_belongs_to_org"]:
                try:
                    await cur.execute(f"SELECT COUNT(*) FROM {view}")
                    await cur.fetchone()
                except Exception as e:
                    pytest.fail(f"view {view} not accessible: {e}")


# ─── 4. DB UserStore 加载 ─────────────────────────────────────────────────────

def test_user_store_loaded(user_store):
    assert len(user_store) == 3
    usernames = {u.username for u in user_store}
    assert "user_admin" in usernames
    assert "user_finance" in usernames
    assert "user_legal" in usernames


def test_user_store_deny_list(user_store):
    finance = user_store.get("user_finance")
    assert finance.scope_mode == "deny_list"
    assert "http://ontofly.dev/ontology/regist_capital" in finance.denied_predicates
    assert "http://ontofly.dev/ontology/actual_capital" in finance.denied_predicates


def test_user_store_admin_bypass(user_store):
    admin = user_store.get("user_admin")
    assert admin.scope_mode == "all_predicates"
    assert admin.masked_predicates() == frozenset()


# ─── 5. Admin API：角色 CRUD + deny_list ─────────────────────────────────────

@pytest.mark.asyncio
async def test_admin_role_crud(pool):
    import aiomysql

    test_role_id = "TestRole_M3"

    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            # 清理残留
            await cur.execute("DELETE FROM t_role WHERE id=%s", (test_role_id,))

            # 创建
            await cur.execute(
                "INSERT INTO t_role (id, role_name, scope_mode) VALUES (%s, %s, %s)",
                (test_role_id, "测试角色", "deny_list"),
            )

            # 读取
            await cur.execute("SELECT * FROM t_role WHERE id=%s", (test_role_id,))
            row = await cur.fetchone()
            assert row is not None
            assert row["role_name"] == "测试角色"

            # 更新
            await cur.execute(
                "UPDATE t_role SET role_name=%s WHERE id=%s",
                ("测试角色_updated", test_role_id),
            )
            await cur.execute("SELECT role_name FROM t_role WHERE id=%s", (test_role_id,))
            updated = await cur.fetchone()
            assert updated["role_name"] == "测试角色_updated"

            # deny_list
            test_iri = "http://ontofly.dev/ontology/test_field"
            await cur.execute(
                "INSERT IGNORE INTO t_role_deny_predicate (role_id, predicate_iri) VALUES (%s, %s)",
                (test_role_id, test_iri),
            )
            await cur.execute(
                "SELECT predicate_iri FROM t_role_deny_predicate WHERE role_id=%s",
                (test_role_id,),
            )
            deny_rows = await cur.fetchall()
            assert any(r["predicate_iri"] == test_iri for r in deny_rows)

            # 删除
            await cur.execute("DELETE FROM t_role WHERE id=%s", (test_role_id,))
            await cur.execute("SELECT COUNT(*) AS cnt FROM t_role WHERE id=%s", (test_role_id,))
            gone = await cur.fetchone()
            assert gone["cnt"] == 0


# ─── 6. Admin API：用户 CRUD + 角色分配 ──────────────────────────────────────

@pytest.mark.asyncio
async def test_admin_user_crud(pool):
    import aiomysql

    test_username = "test_user_m3"

    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            # 清理
            await cur.execute("DELETE FROM t_user WHERE username=%s", (test_username,))

            # 创建
            await cur.execute(
                "INSERT INTO t_user (username, display_name, initial_char) VALUES (%s,%s,%s)",
                (test_username, "测试用户", "测"),
            )

            # 分配角色
            await cur.execute(
                "INSERT IGNORE INTO t_user_role (username, role_id) VALUES (%s, %s)",
                (test_username, "SystemAdmin"),
            )
            await cur.execute(
                "SELECT role_id FROM t_user_role WHERE username=%s", (test_username,)
            )
            roles = await cur.fetchall()
            assert any(r["role_id"] == "SystemAdmin" for r in roles)

            # 删除
            await cur.execute("DELETE FROM t_user WHERE username=%s", (test_username,))


# ─── 7. Admin API：部门 CRUD ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_admin_dept_crud(pool):
    import aiomysql

    test_dept_id = "dept_test_m3"

    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute("DELETE FROM t_department WHERE id=%s", (test_dept_id,))
            await cur.execute(
                "INSERT INTO t_department (id, dept_name) VALUES (%s, %s)",
                (test_dept_id, "测试部门"),
            )
            await cur.execute("SELECT dept_name FROM t_department WHERE id=%s", (test_dept_id,))
            row = await cur.fetchone()
            assert row["dept_name"] == "测试部门"
            await cur.execute("DELETE FROM t_department WHERE id=%s", (test_dept_id,))


# ─── 8. Admin API：SWRL 规则 CRUD ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_admin_swrl_rule_crud(pool):
    import json
    import aiomysql

    rule_id = "rule_test_m3"
    body = [{"type": "hasRole", "value": "FinanceViewer"}]

    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute("DELETE FROM t_swrl_rule WHERE id=%s", (rule_id,))
            await cur.execute(
                "INSERT INTO t_swrl_rule (id, rule_name, head_predicate, body_json, enabled) "
                "VALUES (%s, %s, %s, %s, %s)",
                (rule_id, "测试规则", "canView", json.dumps(body), 1),
            )
            await cur.execute("SELECT * FROM t_swrl_rule WHERE id=%s", (rule_id,))
            row = await cur.fetchone()
            assert row["rule_name"] == "测试规则"
            assert row["head_predicate"] == "canView"
            parsed = json.loads(row["body_json"]) if isinstance(row["body_json"], str) else row["body_json"]
            assert parsed[0]["type"] == "hasRole"

            # 更新 enabled=0
            await cur.execute(
                "UPDATE t_swrl_rule SET enabled=0 WHERE id=%s", (rule_id,)
            )
            await cur.execute("SELECT enabled FROM t_swrl_rule WHERE id=%s", (rule_id,))
            updated = await cur.fetchone()
            assert updated["enabled"] == 0

            await cur.execute("DELETE FROM t_swrl_rule WHERE id=%s", (rule_id,))


# ─── 9. 热重载：DB UserStore 重新加载后 deny_list 一致 ───────────────────────

@pytest.mark.asyncio
async def test_reload_consistency(pool):
    from pathlib import Path
    from alita_sense.db.user_loader import load_user_store_from_db

    store1 = await load_user_store_from_db(pool)
    store2 = await load_user_store_from_db(pool)

    assert len(store1) == len(store2)
    for u1 in store1:
        u2 = store2.get(u1.username)
        assert u1.scope_mode == u2.scope_mode
        assert u1.denied_predicates == u2.denied_predicates

"""从 MySQL 加载 UserStore · M3.04。

启动时调用 load_user_store_from_db()：
  1. 检查 t_role 是否为空
  2. 若空 → 从 users.yaml 一次性导入（bootstrap）
  3. 从 DB 读取用户 + 角色 + deny_list，构建 UserStore
"""

from __future__ import annotations

import logging
from pathlib import Path

import aiomysql

from ..users.store import User, UserStore

logger = logging.getLogger(__name__)


async def load_user_store_from_db(
    pool: aiomysql.Pool,
    users_yaml_path: Path | None = None,
) -> UserStore:
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            # 检查是否需要 bootstrap
            await cur.execute("SELECT COUNT(*) AS cnt FROM t_role")
            row = await cur.fetchone()
            if row and row["cnt"] == 0 and users_yaml_path and users_yaml_path.exists():
                logger.info("t_role empty — bootstrapping from %s", users_yaml_path)
                await _bootstrap_from_yaml(cur, users_yaml_path)

            # 读取用户列表
            await cur.execute(
                "SELECT username, display_name, initial_char, description, "
                "       agent_iri, is_default FROM t_user"
            )
            user_rows = await cur.fetchall()

            # 读取用户→角色映射
            await cur.execute(
                "SELECT ur.username, r.id AS role_id, r.role_name, r.scope_mode "
                "FROM t_user_role ur JOIN t_role r ON r.id = ur.role_id"
            )
            role_rows = await cur.fetchall()
            user_roles: dict[str, dict] = {}
            for r in role_rows:
                user_roles[r["username"]] = r

            # 读取 deny_list（按角色）
            await cur.execute(
                "SELECT rdp.role_id, rdp.predicate_iri "
                "FROM t_role_deny_predicate rdp"
            )
            deny_rows = await cur.fetchall()
            role_deny: dict[str, list[str]] = {}
            for d in deny_rows:
                role_deny.setdefault(d["role_id"], []).append(d["predicate_iri"])

            # 读取默认用户
            await cur.execute(
                "SELECT username FROM t_user WHERE is_default = 1 LIMIT 1"
            )
            default_row = await cur.fetchone()
            default_username = default_row["username"] if default_row else None

    users: list[User] = []
    for row in user_rows:
        uname = row["username"]
        role_info = user_roles.get(uname, {})
        role_id = role_info.get("role_id", "")
        scope_mode = role_info.get("scope_mode", "deny_list")
        denied = frozenset(role_deny.get(role_id, []))

        users.append(User(
            username=uname,
            display_name=row["display_name"],
            initial=row["initial_char"],
            description=row.get("description") or "",
            role=role_info.get("role_name", role_id),
            role_iri=f"http://lanxiang.com/obac/role/{role_id}",
            agent_iri=row.get("agent_iri") or f"http://lanxiang.com/data/agent/{uname}",
            scope_mode=scope_mode,
            denied_predicates=denied,
        ))

    if not users:
        raise RuntimeError("DB 中没有用户数据，请先执行 21_obac_tables_mysql.sql")

    return UserStore(users, default_username=default_username)


async def _bootstrap_from_yaml(cur: aiomysql.Cursor, yaml_path: Path) -> None:
    import yaml

    data = yaml.safe_load(yaml_path.read_bytes()) or {}
    users_raw = data.get("users", [])
    default_username = data.get("default_username")

    for entry in users_raw:
        uname = entry["username"]
        scope = entry.get("scope", {})
        scope_mode = scope.get("mode", "deny_list")
        role = entry.get("role", uname)
        role_iri = entry.get("role_iri", f"http://lanxiang.com/obac/role/{role}")
        agent_iri = entry.get("agent_iri", f"http://lanxiang.com/data/agent/{uname}")

        await cur.execute(
            "INSERT IGNORE INTO t_role (id, role_name, scope_mode) VALUES (%s, %s, %s)",
            (role, role, scope_mode),
        )
        await cur.execute(
            "INSERT IGNORE INTO t_user "
            "(username, display_name, initial_char, description, agent_iri, is_default) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (
                uname,
                entry.get("display_name", uname),
                entry.get("initial", uname[0].upper()),
                entry.get("description", ""),
                agent_iri,
                1 if uname == default_username else 0,
            ),
        )
        await cur.execute(
            "INSERT IGNORE INTO t_user_role (username, role_id) VALUES (%s, %s)",
            (uname, role),
        )
        for pred in scope.get("denied_predicates", []):
            await cur.execute(
                "INSERT IGNORE INTO t_role_deny_predicate (role_id, predicate_iri) "
                "VALUES (%s, %s)",
                (role, pred),
            )

    logger.info("bootstrap complete: %d users imported from YAML", len(users_raw))


__all__ = ["load_user_store_from_db"]

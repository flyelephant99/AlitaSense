"""Admin CRUD API · M3.05。

端点：
  GET/POST   /admin/users
  PUT/DELETE /admin/users/{username}
  GET/POST   /admin/roles
  PUT/DELETE /admin/roles/{role_id}
  GET/POST   /admin/roles/{role_id}/inherits
  DELETE     /admin/roles/{role_id}/inherits/{inherits_role_id}
  GET/PUT    /admin/roles/{role_id}/deny_list
  GET/POST   /admin/departments
  PUT/DELETE /admin/departments/{dept_id}
  POST       /admin/users/{username}/roles
  DELETE     /admin/users/{username}/roles/{role_id}
  POST       /admin/users/{username}/depts
  DELETE     /admin/users/{username}/depts/{dept_id}
  GET        /admin/predicates
  GET/POST   /admin/rules
  PUT/DELETE /admin/rules/{rule_id}
  POST       /admin/reload
"""

from __future__ import annotations

import uuid
from typing import Any

import aiomysql
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..db import get_pool

router = APIRouter(prefix="/admin", tags=["admin"])


# ─── helpers ──────────────────────────────────────────────────────────────────

def _pool(request: Request) -> aiomysql.Pool:
    state = getattr(request.app.state, "alita", None)
    if state is None or state.db_pool is None:
        raise HTTPException(503, "MySQL pool not available")
    return get_pool()


def _new_id() -> str:
    return str(uuid.uuid4())[:8]


# ─── schemas ──────────────────────────────────────────────────────────────────

class RoleIn(BaseModel):
    id: str
    role_name: str
    scope_mode: str = "deny_list"
    description: str = ""


class RoleOut(BaseModel):
    id: str
    role_name: str
    scope_mode: str
    description: str | None


class UserIn(BaseModel):
    username: str
    display_name: str
    initial_char: str = Field(..., max_length=4)
    description: str = ""
    agent_iri: str = ""
    is_default: bool = False


class UserOut(BaseModel):
    username: str
    display_name: str
    initial_char: str
    description: str | None
    agent_iri: str | None
    is_default: bool
    roles: list[str] = []
    depts: list[str] = []


class DeptIn(BaseModel):
    id: str
    dept_name: str
    parent_dept_id: str | None = None
    enterprise_id: str | None = None
    description: str = ""


class DeptOut(BaseModel):
    id: str
    dept_name: str
    parent_dept_id: str | None
    enterprise_id: str | None
    description: str | None


class DenyListIn(BaseModel):
    predicate_iris: list[str]


class RuleIn(BaseModel):
    rule_name: str
    head_predicate: str
    body_json: list[dict[str, Any]]
    enabled: bool = True
    description: str = ""


class RuleOut(BaseModel):
    id: str
    rule_name: str
    head_predicate: str
    body_json: list[dict[str, Any]]
    enabled: bool
    description: str | None


class ReloadResult(BaseModel):
    reloaded: bool
    users: int
    roles: int
    rules: int


# ─── roles ────────────────────────────────────────────────────────────────────

@router.get("/roles", response_model=list[RoleOut])
async def list_roles(pool: aiomysql.Pool = Depends(_pool)) -> list[RoleOut]:
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute("SELECT id, role_name, scope_mode, description FROM t_role")
            rows = await cur.fetchall()
    return [RoleOut(**r) for r in rows]


@router.post("/roles", response_model=RoleOut, status_code=201)
async def create_role(body: RoleIn, pool: aiomysql.Pool = Depends(_pool)) -> RoleOut:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO t_role (id, role_name, scope_mode, description) "
                "VALUES (%s, %s, %s, %s)",
                (body.id, body.role_name, body.scope_mode, body.description),
            )
    return RoleOut(id=body.id, role_name=body.role_name,
                   scope_mode=body.scope_mode, description=body.description)


@router.put("/roles/{role_id}", response_model=RoleOut)
async def update_role(role_id: str, body: RoleIn,
                      pool: aiomysql.Pool = Depends(_pool)) -> RoleOut:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "UPDATE t_role SET role_name=%s, scope_mode=%s, description=%s WHERE id=%s",
                (body.role_name, body.scope_mode, body.description, role_id),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, f"role {role_id!r} not found")
    return RoleOut(id=role_id, role_name=body.role_name,
                   scope_mode=body.scope_mode, description=body.description)


@router.delete("/roles/{role_id}", status_code=204)
async def delete_role(role_id: str, pool: aiomysql.Pool = Depends(_pool)) -> None:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("DELETE FROM t_role WHERE id=%s", (role_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, f"role {role_id!r} not found")


@router.get("/roles/{role_id}/inherits", response_model=list[str])
async def list_role_inherits(role_id: str,
                             pool: aiomysql.Pool = Depends(_pool)) -> list[str]:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT inherits_role_id FROM t_role_inherits WHERE role_id=%s", (role_id,)
            )
            rows = await cur.fetchall()
    return [r[0] for r in rows]


@router.post("/roles/{role_id}/inherits", status_code=201)
async def add_role_inherit(role_id: str, body: dict[str, str],
                           pool: aiomysql.Pool = Depends(_pool)) -> dict[str, str]:
    inherits = body.get("inherits_role_id", "")
    if not inherits:
        raise HTTPException(422, "inherits_role_id required")
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT IGNORE INTO t_role_inherits (role_id, inherits_role_id) VALUES (%s, %s)",
                (role_id, inherits),
            )
    return {"role_id": role_id, "inherits_role_id": inherits}


@router.delete("/roles/{role_id}/inherits/{inherits_role_id}", status_code=204)
async def remove_role_inherit(role_id: str, inherits_role_id: str,
                              pool: aiomysql.Pool = Depends(_pool)) -> None:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM t_role_inherits WHERE role_id=%s AND inherits_role_id=%s",
                (role_id, inherits_role_id),
            )


@router.get("/roles/{role_id}/deny_list", response_model=list[str])
async def get_deny_list(role_id: str, pool: aiomysql.Pool = Depends(_pool)) -> list[str]:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT predicate_iri FROM t_role_deny_predicate WHERE role_id=%s", (role_id,)
            )
            rows = await cur.fetchall()
    return [r[0] for r in rows]


@router.put("/roles/{role_id}/deny_list", response_model=list[str])
async def set_deny_list(role_id: str, body: DenyListIn,
                        pool: aiomysql.Pool = Depends(_pool)) -> list[str]:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM t_role_deny_predicate WHERE role_id=%s", (role_id,)
            )
            for iri in body.predicate_iris:
                await cur.execute(
                    "INSERT IGNORE INTO t_role_deny_predicate (role_id, predicate_iri) "
                    "VALUES (%s, %s)",
                    (role_id, iri),
                )
    return body.predicate_iris


# ─── users ────────────────────────────────────────────────────────────────────

@router.get("/users", response_model=list[UserOut])
async def list_users(pool: aiomysql.Pool = Depends(_pool)) -> list[UserOut]:
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT username, display_name, initial_char, description, "
                "agent_iri, is_default FROM t_user"
            )
            user_rows = await cur.fetchall()
            await cur.execute("SELECT username, role_id FROM t_user_role")
            role_rows = await cur.fetchall()
            await cur.execute("SELECT username, dept_id FROM t_user_dept")
            dept_rows = await cur.fetchall()

    user_roles: dict[str, list[str]] = {}
    for r in role_rows:
        user_roles.setdefault(r["username"], []).append(r["role_id"])
    user_depts: dict[str, list[str]] = {}
    for r in dept_rows:
        user_depts.setdefault(r["username"], []).append(r["dept_id"])

    return [
        UserOut(
            **{k: v for k, v in row.items() if k != "is_default"},
            is_default=bool(row["is_default"]),
            roles=user_roles.get(row["username"], []),
            depts=user_depts.get(row["username"], []),
        )
        for row in user_rows
    ]


@router.post("/users", response_model=UserOut, status_code=201)
async def create_user(body: UserIn, pool: aiomysql.Pool = Depends(_pool)) -> UserOut:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO t_user (username, display_name, initial_char, "
                "description, agent_iri, is_default) VALUES (%s,%s,%s,%s,%s,%s)",
                (body.username, body.display_name, body.initial_char,
                 body.description, body.agent_iri, int(body.is_default)),
            )
    return UserOut(username=body.username, display_name=body.display_name,
                   initial_char=body.initial_char, description=body.description,
                   agent_iri=body.agent_iri, is_default=body.is_default)


@router.put("/users/{username}", response_model=UserOut)
async def update_user(username: str, body: UserIn,
                      pool: aiomysql.Pool = Depends(_pool)) -> UserOut:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "UPDATE t_user SET display_name=%s, initial_char=%s, description=%s, "
                "agent_iri=%s, is_default=%s WHERE username=%s",
                (body.display_name, body.initial_char, body.description,
                 body.agent_iri, int(body.is_default), username),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, f"user {username!r} not found")
    return UserOut(username=username, display_name=body.display_name,
                   initial_char=body.initial_char, description=body.description,
                   agent_iri=body.agent_iri, is_default=body.is_default)


@router.delete("/users/{username}", status_code=204)
async def delete_user(username: str, pool: aiomysql.Pool = Depends(_pool)) -> None:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("DELETE FROM t_user WHERE username=%s", (username,))
            if cur.rowcount == 0:
                raise HTTPException(404, f"user {username!r} not found")


@router.post("/users/{username}/roles", status_code=201)
async def assign_role(username: str, body: dict[str, str],
                      pool: aiomysql.Pool = Depends(_pool)) -> dict[str, str]:
    role_id = body.get("role_id", "")
    if not role_id:
        raise HTTPException(422, "role_id required")
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT IGNORE INTO t_user_role (username, role_id) VALUES (%s, %s)",
                (username, role_id),
            )
    return {"username": username, "role_id": role_id}


@router.delete("/users/{username}/roles/{role_id}", status_code=204)
async def remove_role(username: str, role_id: str,
                      pool: aiomysql.Pool = Depends(_pool)) -> None:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM t_user_role WHERE username=%s AND role_id=%s",
                (username, role_id),
            )


@router.post("/users/{username}/depts", status_code=201)
async def assign_dept(username: str, body: dict[str, str],
                      pool: aiomysql.Pool = Depends(_pool)) -> dict[str, str]:
    dept_id = body.get("dept_id", "")
    if not dept_id:
        raise HTTPException(422, "dept_id required")
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT IGNORE INTO t_user_dept (username, dept_id) VALUES (%s, %s)",
                (username, dept_id),
            )
    return {"username": username, "dept_id": dept_id}


@router.delete("/users/{username}/depts/{dept_id}", status_code=204)
async def remove_dept(username: str, dept_id: str,
                      pool: aiomysql.Pool = Depends(_pool)) -> None:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM t_user_dept WHERE username=%s AND dept_id=%s",
                (username, dept_id),
            )


# ─── departments ──────────────────────────────────────────────────────────────

@router.get("/departments", response_model=list[DeptOut])
async def list_departments(pool: aiomysql.Pool = Depends(_pool)) -> list[DeptOut]:
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT id, dept_name, parent_dept_id, enterprise_id, description "
                "FROM t_department"
            )
            rows = await cur.fetchall()
    return [DeptOut(**r) for r in rows]


@router.post("/departments", response_model=DeptOut, status_code=201)
async def create_department(body: DeptIn,
                            pool: aiomysql.Pool = Depends(_pool)) -> DeptOut:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO t_department (id, dept_name, parent_dept_id, "
                "enterprise_id, description) VALUES (%s,%s,%s,%s,%s)",
                (body.id, body.dept_name, body.parent_dept_id,
                 body.enterprise_id, body.description),
            )
    return DeptOut(id=body.id, dept_name=body.dept_name,
                   parent_dept_id=body.parent_dept_id,
                   enterprise_id=body.enterprise_id,
                   description=body.description)


@router.put("/departments/{dept_id}", response_model=DeptOut)
async def update_department(dept_id: str, body: DeptIn,
                            pool: aiomysql.Pool = Depends(_pool)) -> DeptOut:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "UPDATE t_department SET dept_name=%s, parent_dept_id=%s, "
                "enterprise_id=%s, description=%s WHERE id=%s",
                (body.dept_name, body.parent_dept_id,
                 body.enterprise_id, body.description, dept_id),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, f"department {dept_id!r} not found")
    return DeptOut(id=dept_id, dept_name=body.dept_name,
                   parent_dept_id=body.parent_dept_id,
                   enterprise_id=body.enterprise_id,
                   description=body.description)


@router.delete("/departments/{dept_id}", status_code=204)
async def delete_department(dept_id: str,
                            pool: aiomysql.Pool = Depends(_pool)) -> None:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("DELETE FROM t_department WHERE id=%s", (dept_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, f"department {dept_id!r} not found")


# ─── predicates (TBox 属性列表，供 deny_list 下拉) ────────────────────────────

@router.get("/predicates", response_model=list[dict[str, str]])
async def list_predicates(request: Request) -> list[dict[str, str]]:
    state = getattr(request.app.state, "alita", None)
    if state is None or state.tbox is None:
        raise HTTPException(503, "TBox not loaded")
    tbox = state.tbox
    result = []
    for prop in getattr(tbox, "data_properties", []):
        iri = str(prop)
        local = iri.split("/")[-1].split("#")[-1]
        result.append({"iri": iri, "local_name": local})
    return result


# ─── SWRL rules ───────────────────────────────────────────────────────────────

@router.get("/rules", response_model=list[RuleOut])
async def list_rules(pool: aiomysql.Pool = Depends(_pool)) -> list[RuleOut]:
    import json
    async with pool.acquire() as conn:
        async with conn.cursor(aiomysql.DictCursor) as cur:
            await cur.execute(
                "SELECT id, rule_name, head_predicate, body_json, enabled, description "
                "FROM t_swrl_rule ORDER BY created_at"
            )
            rows = await cur.fetchall()
    return [
        RuleOut(
            id=r["id"],
            rule_name=r["rule_name"],
            head_predicate=r["head_predicate"],
            body_json=json.loads(r["body_json"]) if isinstance(r["body_json"], str) else r["body_json"],
            enabled=bool(r["enabled"]),
            description=r.get("description"),
        )
        for r in rows
    ]


@router.post("/rules", response_model=RuleOut, status_code=201)
async def create_rule(body: RuleIn, pool: aiomysql.Pool = Depends(_pool)) -> RuleOut:
    import json
    rule_id = _new_id()
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "INSERT INTO t_swrl_rule (id, rule_name, head_predicate, body_json, "
                "enabled, description) VALUES (%s,%s,%s,%s,%s,%s)",
                (rule_id, body.rule_name, body.head_predicate,
                 json.dumps(body.body_json, ensure_ascii=False),
                 int(body.enabled), body.description),
            )
    return RuleOut(id=rule_id, rule_name=body.rule_name,
                   head_predicate=body.head_predicate, body_json=body.body_json,
                   enabled=body.enabled, description=body.description)


@router.put("/rules/{rule_id}", response_model=RuleOut)
async def update_rule(rule_id: str, body: RuleIn,
                      pool: aiomysql.Pool = Depends(_pool)) -> RuleOut:
    import json
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "UPDATE t_swrl_rule SET rule_name=%s, head_predicate=%s, body_json=%s, "
                "enabled=%s, description=%s WHERE id=%s",
                (body.rule_name, body.head_predicate,
                 json.dumps(body.body_json, ensure_ascii=False),
                 int(body.enabled), body.description, rule_id),
            )
            if cur.rowcount == 0:
                raise HTTPException(404, f"rule {rule_id!r} not found")
    return RuleOut(id=rule_id, rule_name=body.rule_name,
                   head_predicate=body.head_predicate, body_json=body.body_json,
                   enabled=body.enabled, description=body.description)


@router.delete("/rules/{rule_id}", status_code=204)
async def delete_rule(rule_id: str, pool: aiomysql.Pool = Depends(_pool)) -> None:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("DELETE FROM t_swrl_rule WHERE id=%s", (rule_id,))
            if cur.rowcount == 0:
                raise HTTPException(404, f"rule {rule_id!r} not found")


# ─── reload ───────────────────────────────────────────────────────────────────

@router.post("/reload", response_model=ReloadResult)
async def reload_config(request: Request) -> ReloadResult:
    state = getattr(request.app.state, "alita", None)
    if state is None:
        raise HTTPException(503, "app not booted")

    pool = get_pool()
    from ..db.user_loader import load_user_store_from_db
    from ..users.store import UserStore

    # 重新加载 UserStore
    new_store: UserStore = await load_user_store_from_db(pool)
    state.user_store = new_store

    # 更新 pipeline 中的 user_store 引用
    if state.pipeline is not None:
        state.pipeline._user_store = new_store  # type: ignore[attr-defined]

    # 统计 rules
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT COUNT(*) FROM t_swrl_rule WHERE enabled=1")
            rules_count = (await cur.fetchone())[0]  # type: ignore[index]
            await cur.execute("SELECT COUNT(*) FROM t_role")
            roles_count = (await cur.fetchone())[0]  # type: ignore[index]

    return ReloadResult(
        reloaded=True,
        users=len(new_store),
        roles=roles_count,
        rules=rules_count,
    )

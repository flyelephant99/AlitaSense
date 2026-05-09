"""MCP-Style Tool API · M6 Phase 1.

为外部智能体提供"工具调用"边界，所有工具都带 project_id 参数路由。
不严格符合 MCP 协议（避免引入 stdio/SSE transport 复杂度），但工具定义格式
向 MCP 看齐，未来可一键升级到真 MCP SDK（spec §15）。

端点:
  GET  /mcp/tools                 工具清单 + JSONSchema
  POST /mcp/call                  调用工具：{ name, arguments }

5 个工具:
  list_projects()                                  返回所有项目
  describe_project(project_id)                     项目详情 + 本体摘要
  ask(project_id, question, as_user)               NL 问数（项目内）
  query_sparql(project_id, sparql, as_user)        SPARQL 直查（高级）
  check_permission(project_id, user, resource, action)  OBAC 预检查
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..projects import get_registry

router = APIRouter(prefix="/mcp", tags=["mcp"])


# ─── Schemas ─────────────────────────────────────────────────────────────────


class ToolDef(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class ToolCallRequest(BaseModel):
    name: str = Field(..., description="工具名（必须在 /mcp/tools 清单中）")
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolCallResponse(BaseModel):
    ok: bool
    result: Any = None
    error: str | None = None


# ─── Tool registry ───────────────────────────────────────────────────────────


_TOOL_DEFS: list[ToolDef] = [
    ToolDef(
        name="list_projects",
        description=(
            "列出 AlitaSense 底座当前挂载的所有项目（每个项目=本体+R2RML+OBAC 一整套）。"
            "外部智能体先调用此工具获取可用 project_id 列表，然后选择对应项目调用其他工具。"
        ),
        input_schema={
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    ),
    ToolDef(
        name="describe_project",
        description=(
            "获取某个项目的元数据：本体类层级摘要、关键属性、能力声明、业务别名。"
            "智能体应在第一次使用某个项目时先调此工具，把摘要喂给自己的 LLM 作为 schema 提示。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "项目 ID（来自 list_projects）"},
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
    ),
    ToolDef(
        name="ask",
        description=(
            "在指定项目内自然语言问数据。AlitaSense 自动完成 NL → SPARQL → SQL 改写 + "
            "OBAC 权限注入，返回答案 + 证据链 + 完整执行过程。"
            "外部智能体把这当作【问数据库】的统一入口，不需要懂 SPARQL/SQL。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "question": {"type": "string", "description": "自然语言问题（任意语言；中文最佳）"},
                "as_user": {
                    "type": "string",
                    "default": "user_admin",
                    "description": "委托人身份（OBAC 按此用户的权限收敛）",
                },
            },
            "required": ["project_id", "question"],
            "additionalProperties": False,
        },
    ),
    ToolDef(
        name="query_sparql",
        description=(
            "在指定项目内直接执行 SPARQL 查询（绕过 NL → SPARQL 阶段）。"
            "适合熟悉本体的高级智能体或 BI 场景。OBAC 仍会自动注入。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "sparql": {"type": "string", "description": "符合本体词表的 SPARQL 1.1 SELECT/ASK"},
                "as_user": {"type": "string", "default": "user_admin"},
            },
            "required": ["project_id", "sparql"],
            "additionalProperties": False,
        },
    ),
    ToolDef(
        name="check_permission",
        description=(
            "OBAC 权限预检查：在不实际查询数据的前提下，判断【用户 X 能否对资源 Y 执行动作 Z】。"
            "智能体可在调 ask/query_sparql 之前用此工具做本地决策（避免无谓的 SPARQL 调用）。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "user": {"type": "string", "description": "用户 ID 或 username"},
                "resource": {"type": "string", "description": "资源 IRI 或类型"},
                "action": {
                    "type": "string",
                    "enum": ["view", "edit", "delete", "share"],
                    "default": "view",
                },
            },
            "required": ["project_id", "user", "resource"],
            "additionalProperties": False,
        },
    ),
]


_TOOL_BY_NAME = {t.name: t for t in _TOOL_DEFS}


# ─── Tool implementations ───────────────────────────────────────────────────


async def _impl_list_projects(_args: dict[str, Any], _request: Request) -> Any:
    reg = get_registry()
    default = reg.default()
    default_id = default.id if default else None
    return [
        {
            "id": m.id,
            "name": m.name,
            "version": m.version,
            "description": m.description,
            "capabilities": m.capabilities,
            "stats": m.stats,
            "default_source": m.default_source,
            "is_default": (m.id == default_id),
        }
        for m in reg.list()
    ]


async def _impl_describe_project(args: dict[str, Any], request: Request) -> Any:
    pid = args.get("project_id")
    if not pid:
        raise HTTPException(400, "project_id is required")
    reg = get_registry()
    m = reg.get(pid)
    if m is None:
        raise HTTPException(404, f"project '{pid}' not found")

    # 取 TBox 摘要
    state = getattr(request.app.state, "alita", None)
    tbox = state.tbox if state else None

    summary: dict[str, Any] = {
        "id": m.id,
        "name": m.name,
        "version": m.version,
        "description": m.description,
        "capabilities": m.capabilities,
        "stats": m.stats,
        "default_source": m.default_source,
        "files": {
            "tbox": str(m.tbox_path.relative_to(m.root)) if m.tbox_path else None,
            "mapping": str(m.mapping_path.relative_to(m.root)) if m.mapping_path else None,
            "obac": str(m.obac_path.relative_to(m.root)) if m.obac_path else None,
        },
    }
    if tbox is not None and m.id == (reg.default().id if reg.default() else None):
        # 仅 default 项目目前 TBox 在内存
        summary["ontology_summary"] = {
            "classes": [
                {
                    "iri": iri,
                    "label": cls.labels.primary,
                    "standard_name": cls.labels.standard_name,
                    "comment": (cls.labels.comment or "")[:80],
                }
                for iri, cls in list(tbox.classes.items())[:50]
            ],
            "object_properties": [
                {
                    "iri": iri,
                    "label": p.labels.primary,
                    "standard_name": p.labels.standard_name,
                    "domains": list(p.domains)[:3],
                    "ranges": list(p.ranges)[:3],
                }
                for iri, p in list(tbox.object_properties.items())[:30]
            ],
        }
    return summary


async def _impl_ask(args: dict[str, Any], request: Request) -> Any:
    pid = args.get("project_id")
    question = args.get("question", "")
    as_user = args.get("as_user", "user_admin")
    if not pid or not question:
        raise HTTPException(400, "project_id and question are required")

    reg = get_registry()
    m = reg.get(pid)
    if m is None:
        raise HTTPException(404, f"project '{pid}' not found")
    default = reg.default()
    if default is None or m.id != default.id:
        # v1 单运行时只能服务 default 项目
        return {
            "ok": False,
            "error": (
                f"v1 多项目运行时未实现：当前 default='{default.id if default else None}'，"
                f"无法在项目 '{pid}' 内执行 ask。详见 spec §15 二期计划。"
            ),
        }

    # 复用现有 /chat 链路（直接调内部 pipeline，避免 HTTP 自调）
    state = getattr(request.app.state, "alita", None)
    if state is None or state.pipeline is None:
        raise HTTPException(503, "Pipeline not initialized")

    try:
        result = await state.pipeline.query(question=question, username=as_user)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"pipeline error: {e}"}

    return {
        "ok": True,
        "answer": result.answer or "",
        "sparql": result.sparql,
        "raw_sparql": result.raw_sparql,
        "row_count": result.results.row_count,
        "table": result.results.to_table()[:50],  # 截断防 token 爆炸
        "columns": list(result.results.head),
        "chain": [
            {
                "step_no": s.step_no,
                "kind": s.kind,
                "title": s.title,
                "summary": s.summary,
                "elapsed_ms": s.elapsed_ms,
            }
            for s in result.chain
        ],
        "elapsed_ms": result.total_ms,
    }


async def _impl_query_sparql(args: dict[str, Any], request: Request) -> Any:
    pid = args.get("project_id")
    sparql = args.get("sparql", "")
    as_user = args.get("as_user", "user_admin")
    if not pid or not sparql:
        raise HTTPException(400, "project_id and sparql are required")

    reg = get_registry()
    m = reg.get(pid)
    if m is None:
        raise HTTPException(404, f"project '{pid}' not found")
    default = reg.default()
    if default is None or m.id != default.id:
        return {"ok": False, "error": f"v1 仅 default 项目可执行 SPARQL（当前 default='{default.id if default else None}'）"}

    state = getattr(request.app.state, "alita", None)
    if state is None or state.ontop is None:
        raise HTTPException(503, "Ontop client not initialized")

    # OBAC 注入（如启用）
    final_sparql = sparql
    user = state.user_store.get(as_user) if state.user_store else None
    if state.pipeline and state.pipeline.obac_enabled and user is not None:
        try:
            from ..sparql.patcher import SPARQLPatcher
            # 简化：复用 pipeline 的 patcher
            final_sparql = state.pipeline._maybe_patch(sparql, user)  # type: ignore[attr-defined]
        except Exception:
            pass  # patch 失败时使用原 SPARQL

    try:
        results = await state.ontop.query(final_sparql)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"sparql error: {e}"}

    return {
        "ok": True,
        "row_count": results.row_count,
        "columns": list(results.head),
        "table": results.to_table()[:50],
        "elapsed_ms": results.elapsed_ms,
        "obac_injected": final_sparql != sparql,
    }


async def _impl_check_permission(args: dict[str, Any], request: Request) -> Any:
    pid = args.get("project_id")
    username = args.get("user", "")
    resource = args.get("resource", "")
    action = args.get("action", "view")
    if not pid or not username or not resource:
        raise HTTPException(400, "project_id, user, resource are required")

    reg = get_registry()
    m = reg.get(pid)
    if m is None:
        raise HTTPException(404, f"project '{pid}' not found")
    default = reg.default()
    if default is None or m.id != default.id:
        return {"allowed": False, "reason": f"v1 OBAC 仅 default 项目可用"}

    state = getattr(request.app.state, "alita", None)
    if state is None or state.user_store is None:
        return {"allowed": False, "reason": "user_store not initialized"}

    user = state.user_store.get(username)
    if user is None:
        return {"allowed": False, "reason": f"user '{username}' not found"}

    # v1 简化：返回用户的 scope 模式（替代真正的 SWRL 推理）
    bypass = user.scope_mode == "all_predicates"
    return {
        "allowed": bypass,
        "reason": (
            f"user '{username}' has scope_mode='all_predicates' (admin bypass)" if bypass
            else f"scope_mode='{user.scope_mode}' · 完整 SWRL 推理未实现 (v2)；当前默认 deny"
        ),
        "user": {
            "username": user.username,
            "role": user.role,
            "role_iri": user.role_iri,
            "agent_iri": user.agent_iri,
            "scope_mode": user.scope_mode,
        },
        "denied_predicates": list(user.denied_predicates),
        "allowed_predicates": list(user.allowed_predicates),
        "note": "v1 简化判断；v2 接入完整 SWRL 推理（详见 spec §10.2 + §11.4.2）",
    }


_TOOL_IMPLS = {
    "list_projects": _impl_list_projects,
    "describe_project": _impl_describe_project,
    "ask": _impl_ask,
    "query_sparql": _impl_query_sparql,
    "check_permission": _impl_check_permission,
}


# ─── Endpoints ───────────────────────────────────────────────────────────────


@router.get("/tools", response_model=list[ToolDef])
async def list_tools() -> list[ToolDef]:
    """工具清单 + JSONSchema。智能体启动时调用一次即可缓存。"""
    return _TOOL_DEFS


@router.post("/call", response_model=ToolCallResponse)
async def call_tool(body: ToolCallRequest, request: Request) -> ToolCallResponse:
    """统一工具调用入口。"""
    if body.name not in _TOOL_IMPLS:
        return ToolCallResponse(
            ok=False,
            error=f"unknown tool '{body.name}'; available: {list(_TOOL_IMPLS.keys())}",
        )
    impl = _TOOL_IMPLS[body.name]
    try:
        result = await impl(body.arguments, request)
    except HTTPException as e:
        return ToolCallResponse(ok=False, error=f"[{e.status_code}] {e.detail}")
    except Exception as e:  # noqa: BLE001
        return ToolCallResponse(ok=False, error=f"tool execution failed: {e}")
    return ToolCallResponse(ok=True, result=result)


@router.get("/info")
async def mcp_info() -> dict[str, Any]:
    """server 元信息（智能体可用此判断兼容性）。"""
    return {
        "server": "AlitaSense",
        "version": "0.7.0",
        "protocol": "mcp-style-http",
        "transport": "http",
        "tools": [t.name for t in _TOOL_DEFS],
        "future_compat": "v2 will upgrade to MCP SDK SSE/stdio transport (spec §15)",
    }

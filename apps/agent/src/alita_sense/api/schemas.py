"""FastAPI request/response schemas · M1.16。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


# ============================================================================
# /chat
# ============================================================================

class ChatRequest(BaseModel):
    """POST /chat 请求体。"""

    question: str = Field(..., min_length=1, description="自然语言问句")
    intent_hint: str | None = Field(
        None,
        description="意图分类提示（M1.15 暂未实装意图识别；调用方可显式给）",
    )
    few_shot_k: int = Field(3, ge=0, le=10, description="注入 few-shot 数量")


class ChainStepDTO(BaseModel):
    """思维链一步（与 mockup ## CHAIN OF THOUGHT 卡片一一对应）。"""

    step_no: int
    kind: str
    title: str
    summary: str
    elapsed_ms: int
    detail: dict[str, Any] = Field(default_factory=dict)


class LLMUsageDTO(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    model: str = ""
    elapsed_ms: int = 0


class ChatResponse(BaseModel):
    """POST /chat 成功响应。"""

    question: str
    sparql: str
    answer: str = Field(
        default="",
        description="非数据查询时的自然语言回答（CHAT 路径）；DATA 路径为空字符串",
    )
    table: list[dict[str, str | None]] = Field(
        default_factory=list,
        description="扁平化结果集；每行 dict[col_name, value]",
    )
    columns: list[str] = Field(default_factory=list)
    row_count: int
    chain: list[ChainStepDTO] = Field(default_factory=list)
    total_ms: int
    llm_usage: LLMUsageDTO


# ============================================================================
# /health
# ============================================================================

class HealthResponse(BaseModel):
    status: str = Field(..., description="ok | degraded")
    version: str
    ontop: str = Field(..., description="online | offline | unknown")
    llm: str = Field(..., description="configured | unconfigured")
    tbox: str = Field(..., description="loaded:<#classes> | not_loaded")
    fewshot_examples: int = 0


# ============================================================================
# 错误
# ============================================================================

class ErrorResponse(BaseModel):
    """统一错误响应。"""

    error: str
    kind: str = Field(..., description="PipelineGenerationError / Validation / Execution / ...")
    detail: dict[str, Any] | None = None


# ============================================================================
# /users · M2.12
# ============================================================================

class UserDTO(BaseModel):
    """单个用户对外暴露字段（不含 scope 配置细节）。"""

    username: str
    display_name: str
    initial: str
    description: str
    role: str
    is_default: bool


class UsersResponse(BaseModel):
    users: list[UserDTO]
    default_username: str
    current_user: str | None = Field(
        None, description="请求 X-AlitaSense-User 解析后的当前用户；无 header 则等于 default_username"
    )


__all__ = [
    "ChatRequest",
    "ChainStepDTO",
    "ChatResponse",
    "ErrorResponse",
    "HealthResponse",
    "LLMUsageDTO",
    "UserDTO",
    "UsersResponse",
]

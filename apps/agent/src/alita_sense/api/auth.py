"""HTTP 认证 / 用户身份解析 · M2.12。

  • Header 名: X-AlitaSense-User
  • 缺 header → 默认用户 (user_store.default)
  • 含 header 但未知 username → 401 (UserNotFoundError → AuthError → 401)
  • user_store 未配置（OBAC 禁用）→ Header 被忽略，返回 None
"""

from __future__ import annotations

from fastapi import Header, HTTPException, Request

from ..users.store import User, UserNotFoundError


HEADER_NAME = "X-AlitaSense-User"


class AuthError(HTTPException):
    """认证失败异常 → 401。"""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=401, detail=detail)


def get_current_user(
    request: Request,
    x_alitasense_user: str | None = Header(None, alias=HEADER_NAME),
) -> User | None:
    """FastAPI Depends：返回当前请求的 User，缺 header 用默认。

    返回 None 表示 user_store 未配置（OBAC 禁用模式）。
    Raises 401 表示 header 中的 username 不存在。
    """
    state = getattr(request.app.state, "alita", None)
    if state is None or state.user_store is None:
        return None  # OBAC 禁用 → 不强制身份

    user_store = state.user_store
    try:
        return user_store.get_or_default(x_alitasense_user)
    except UserNotFoundError as e:
        raise AuthError(f"unknown user: {x_alitasense_user!r}") from e


def get_username(
    request: Request,
    x_alitasense_user: str | None = Header(None, alias=HEADER_NAME),
) -> str | None:
    """轻量版 Depends：只返回 username 字符串（不解析 user_store）。

    用于 /chat 之类不直接需要 User 对象的 endpoint —— 把 username 传给
    pipeline.query()，pipeline 自己再调 user_store.get_or_default。
    """
    return x_alitasense_user


__all__ = [
    "HEADER_NAME",
    "AuthError",
    "get_current_user",
    "get_username",
]

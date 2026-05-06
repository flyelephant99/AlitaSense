"""User Context Store · M2.10。

  • User dataclass: username / Agent IRI / Role IRI / 描述 / scope
  • UserStore: 从 users.yaml 加载，by_username 查找
  • masked_predicates(): 给 M2.09 SPARQL Patcher 直接用的禁止 IRI 集合

scope.mode 三种：
  all_predicates — 所有 TBox 属性都允许（admin 类，无脱敏）
  deny_list      — 列出禁止 IRI 集（普通用户）
  allow_list     — 列出允许 IRI（v1 不实装，需配合 TBox 求补）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


VALID_SCOPE_MODES = ("all_predicates", "deny_list", "allow_list")


# ============================================================================
# 数据模型
# ============================================================================

@dataclass(frozen=True)
class User:
    """单个用户的完整身份 + 权限范围。"""

    username: str
    display_name: str
    initial: str               # 头像首字（"管" / "财" / "法"）
    description: str
    role: str                  # 角色名 (SystemAdmin / FinanceViewer / LegalAuditor)
    role_iri: str              # 角色 IRI（OBAC 推理用）
    agent_iri: str             # Agent 实例 IRI（patcher 注入用）
    scope_mode: str
    denied_predicates: frozenset[str] = frozenset()
    allowed_predicates: frozenset[str] = frozenset()

    def masked_predicates(self) -> frozenset[str]:
        """给 M2.09 patcher 用的"需脱敏"IRI 集合。

        all_predicates → 空集（不脱敏）
        deny_list      → denied_predicates 直返
        allow_list     → 暂不支持（需要 TBox 补集）
        """
        if self.scope_mode == "all_predicates":
            return frozenset()
        if self.scope_mode == "deny_list":
            return self.denied_predicates
        if self.scope_mode == "allow_list":
            raise NotImplementedError(
                "allow_list mode 需 TBox 取补集，v1 暂不实装；用 deny_list 替代"
            )
        raise ValueError(f"未知 scope_mode: {self.scope_mode}")


# ============================================================================
# UserStore
# ============================================================================

class UserNotFoundError(KeyError):
    """请求的 username 不在 store。"""


class UserStore:
    def __init__(self, users: list[User], default_username: str | None = None) -> None:
        if not users:
            raise ValueError("UserStore 至少需要 1 个用户")

        # 唯一 username 校验
        usernames = [u.username for u in users]
        dups = {u for u in usernames if usernames.count(u) > 1}
        if dups:
            raise ValueError(f"duplicate usernames: {sorted(dups)}")

        self._users: list[User] = list(users)
        self._by_username: dict[str, User] = {u.username: u for u in users}

        if default_username and default_username not in self._by_username:
            raise ValueError(f"default_username {default_username!r} not in users")
        self._default_username: str = default_username or users[0].username

    # ------------------------------------------------------------------
    # 加载
    # ------------------------------------------------------------------

    @classmethod
    def from_yaml(cls, path: str | Path) -> UserStore:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"users.yaml not found: {p}")

        data = yaml.safe_load(p.read_bytes()) or {}
        if not isinstance(data, dict):
            raise ValueError("users.yaml root must be mapping")

        users_raw = data.get("users", [])
        if not isinstance(users_raw, list):
            raise ValueError("'users' section must be a list")

        users: list[User] = []
        for idx, entry in enumerate(users_raw):
            try:
                users.append(_parse_user(entry))
            except (ValueError, KeyError) as e:
                raise ValueError(f"users[{idx}]: {e}") from e

        default_username = data.get("default_username")
        return cls(users, default_username=default_username)

    # ------------------------------------------------------------------
    # 访问
    # ------------------------------------------------------------------

    def __len__(self) -> int:
        return len(self._users)

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(self._users)

    def __contains__(self, username: str) -> bool:
        return username in self._by_username

    @property
    def users(self) -> list[User]:
        return list(self._users)

    @property
    def default_username(self) -> str:
        return self._default_username

    @property
    def default(self) -> User:
        return self._by_username[self._default_username]

    def get(self, username: str) -> User:
        """按 username 取用户；找不到抛 UserNotFoundError。"""
        if username not in self._by_username:
            raise UserNotFoundError(
                f"user {username!r} not found; valid: {sorted(self._by_username)}"
            )
        return self._by_username[username]

    def get_or_default(self, username: str | None) -> User:
        """空 → 默认；不存在 → 抛错。"""
        if not username:
            return self.default
        return self.get(username)


# ============================================================================
# 内部
# ============================================================================

REQUIRED_USER_FIELDS = ("username", "agent_iri", "role", "scope")


def _parse_user(entry: Any) -> User:
    if not isinstance(entry, dict):
        raise ValueError(f"user entry must be mapping, got {type(entry).__name__}")

    missing = [f for f in REQUIRED_USER_FIELDS if f not in entry]
    if missing:
        raise ValueError(f"missing required fields: {missing}")

    scope = entry["scope"]
    if not isinstance(scope, dict):
        raise ValueError("scope must be mapping")

    mode = scope.get("mode", "all_predicates")
    if mode not in VALID_SCOPE_MODES:
        raise ValueError(f"invalid scope.mode {mode!r}; valid: {VALID_SCOPE_MODES}")

    denied = frozenset(str(x) for x in scope.get("denied_predicates", []))
    allowed = frozenset(str(x) for x in scope.get("allowed_predicates", []))

    return User(
        username=str(entry["username"]),
        display_name=str(entry.get("display_name", entry["username"])),
        initial=str(entry.get("initial", str(entry["username"])[0].upper()))[:2],
        description=str(entry.get("description", "")),
        role=str(entry["role"]),
        role_iri=str(entry.get("role_iri", "")),
        agent_iri=str(entry["agent_iri"]),
        scope_mode=mode,
        denied_predicates=denied,
        allowed_predicates=allowed,
    )


__all__ = [
    "User",
    "UserStore",
    "UserNotFoundError",
    "VALID_SCOPE_MODES",
]

"""M2.10 User Context Store 测试。"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from alita_sense.users.store import (
    User,
    UserNotFoundError,
    UserStore,
    VALID_SCOPE_MODES,
)


# ============================================================================
# 工具
# ============================================================================

def _write_yaml(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "users.yaml"
    p.write_text(textwrap.dedent(content), encoding="utf-8")
    return p


# ============================================================================
# 真实 users.yaml (M2.10 acceptance baseline)
# ============================================================================

class TestRealUsersYAML:
    def test_load_three_users(self, real_user_store: UserStore) -> None:
        """spec acceptance: ≥ 3 users。"""
        assert len(real_user_store) == 3

    def test_three_named_users_present(self, real_user_store: UserStore) -> None:
        """user_admin / user_finance / user_legal 必在。"""
        assert "user_admin" in real_user_store
        assert "user_finance" in real_user_store
        assert "user_legal" in real_user_store

    def test_admin_has_all_predicates_scope(self, real_user_store: UserStore) -> None:
        u = real_user_store.get("user_admin")
        assert u.scope_mode == "all_predicates"
        assert u.masked_predicates() == frozenset()

    def test_finance_denies_capital_predicates(self, real_user_store: UserStore) -> None:
        """FinanceViewer 不能看 regist_capital / actual_capital。"""
        u = real_user_store.get("user_finance")
        assert u.role == "FinanceViewer"
        assert u.scope_mode == "deny_list"
        masked = u.masked_predicates()
        assert "http://ontofly.dev/ontology/regist_capital" in masked
        assert "http://ontofly.dev/ontology/actual_capital" in masked

    def test_legal_denies_bid_money(self, real_user_store: UserStore) -> None:
        """LegalAuditor 不能看招投标金额 / 估值。"""
        u = real_user_store.get("user_legal")
        assert u.role == "LegalAuditor"
        masked = u.masked_predicates()
        assert any("project_bid_money" in p for p in masked)

    def test_each_user_has_agent_iri(self, real_user_store: UserStore) -> None:
        """每个 user 都有可用作 patcher 注入的 agent_iri。"""
        for u in real_user_store:
            assert u.agent_iri.startswith("http://")
            assert u.username in u.agent_iri  # 含 username 命名

    def test_each_user_has_role_iri(self, real_user_store: UserStore) -> None:
        for u in real_user_store:
            assert u.role_iri.startswith("http://")
            assert u.role in u.role_iri

    def test_default_user_is_admin(self, real_user_store: UserStore) -> None:
        assert real_user_store.default_username == "user_admin"
        assert real_user_store.default.username == "user_admin"

    def test_initials_not_empty(self, real_user_store: UserStore) -> None:
        """前端头像首字应非空。"""
        for u in real_user_store:
            assert u.initial


# ============================================================================
# UserStore 行为
# ============================================================================

class TestUserStoreBehavior:
    def test_get_returns_user(self) -> None:
        u = User(
            username="alice", display_name="Alice", initial="A", description="",
            role="Reader", role_iri="http://x/role/Reader",
            agent_iri="http://x/agent/alice",
            scope_mode="all_predicates",
        )
        store = UserStore([u])
        assert store.get("alice") is u

    def test_get_unknown_raises(self) -> None:
        store = UserStore([User(
            username="alice", display_name="A", initial="A", description="",
            role="X", role_iri="", agent_iri="http://x/a", scope_mode="all_predicates",
        )])
        with pytest.raises(UserNotFoundError, match="not found"):
            store.get("bob")

    def test_get_or_default_with_empty_returns_default(self) -> None:
        u1 = User(
            username="alice", display_name="A", initial="A", description="",
            role="X", role_iri="", agent_iri="http://x/a", scope_mode="all_predicates",
        )
        u2 = User(
            username="bob", display_name="B", initial="B", description="",
            role="X", role_iri="", agent_iri="http://x/b", scope_mode="all_predicates",
        )
        store = UserStore([u1, u2], default_username="bob")
        assert store.get_or_default(None).username == "bob"
        assert store.get_or_default("").username == "bob"
        assert store.get_or_default("alice").username == "alice"

    def test_default_falls_back_to_first(self) -> None:
        u = User(
            username="alice", display_name="A", initial="A", description="",
            role="X", role_iri="", agent_iri="http://x/a", scope_mode="all_predicates",
        )
        store = UserStore([u])
        assert store.default.username == "alice"

    def test_invalid_default_username_rejected(self) -> None:
        u = User(
            username="alice", display_name="A", initial="A", description="",
            role="X", role_iri="", agent_iri="http://x/a", scope_mode="all_predicates",
        )
        with pytest.raises(ValueError, match="default_username"):
            UserStore([u], default_username="nonexistent")

    def test_duplicate_usernames_rejected(self) -> None:
        u1 = User(
            username="alice", display_name="A1", initial="A", description="",
            role="X", role_iri="", agent_iri="http://x/a1", scope_mode="all_predicates",
        )
        u2 = User(
            username="alice", display_name="A2", initial="B", description="",
            role="X", role_iri="", agent_iri="http://x/a2", scope_mode="all_predicates",
        )
        with pytest.raises(ValueError, match="duplicate"):
            UserStore([u1, u2])

    def test_empty_store_rejected(self) -> None:
        with pytest.raises(ValueError, match="至少需要 1"):
            UserStore([])

    def test_iteration(self) -> None:
        u1 = User(
            username="a", display_name="A", initial="A", description="",
            role="X", role_iri="", agent_iri="http://x/a", scope_mode="all_predicates",
        )
        u2 = User(
            username="b", display_name="B", initial="B", description="",
            role="X", role_iri="", agent_iri="http://x/b", scope_mode="all_predicates",
        )
        store = UserStore([u1, u2])
        usernames = [u.username for u in store]
        assert usernames == ["a", "b"]


# ============================================================================
# User.masked_predicates() 行为
# ============================================================================

class TestMaskedPredicates:
    def test_all_predicates_no_mask(self) -> None:
        u = User(
            username="x", display_name="x", initial="x", description="",
            role="X", role_iri="", agent_iri="http://x",
            scope_mode="all_predicates",
        )
        assert u.masked_predicates() == frozenset()

    def test_deny_list_returns_set(self) -> None:
        u = User(
            username="x", display_name="x", initial="x", description="",
            role="X", role_iri="", agent_iri="http://x",
            scope_mode="deny_list",
            denied_predicates=frozenset({"http://x/p1", "http://x/p2"}),
        )
        masked = u.masked_predicates()
        assert masked == frozenset({"http://x/p1", "http://x/p2"})

    def test_allow_list_not_implemented(self) -> None:
        u = User(
            username="x", display_name="x", initial="x", description="",
            role="X", role_iri="", agent_iri="http://x",
            scope_mode="allow_list",
            allowed_predicates=frozenset({"http://x/p1"}),
        )
        with pytest.raises(NotImplementedError, match="allow_list"):
            u.masked_predicates()


# ============================================================================
# YAML 加载 / schema 校验
# ============================================================================

class TestYAMLLoad:
    def test_load_minimal_valid(self, tmp_path: Path) -> None:
        p = _write_yaml(tmp_path, """
            users:
              - username: u1
                role: TestRole
                agent_iri: http://x/agent/u1
                scope:
                  mode: all_predicates
        """)
        store = UserStore.from_yaml(p)
        assert len(store) == 1
        u = store.get("u1")
        assert u.role == "TestRole"

    def test_load_with_defaults_filled(self, tmp_path: Path) -> None:
        p = _write_yaml(tmp_path, """
            users:
              - username: alice
                role: Admin
                agent_iri: http://x/agent/alice
                scope:
                  mode: all_predicates
        """)
        u = UserStore.from_yaml(p).get("alice")
        # display_name 默认 = username
        assert u.display_name == "alice"
        # initial 默认 = username[0].upper
        assert u.initial == "A"

    def test_default_username_from_yaml(self, tmp_path: Path) -> None:
        p = _write_yaml(tmp_path, """
            default_username: bob
            users:
              - {username: alice, role: X, agent_iri: http://x/a, scope: {mode: all_predicates}}
              - {username: bob, role: X, agent_iri: http://x/b, scope: {mode: all_predicates}}
        """)
        store = UserStore.from_yaml(p)
        assert store.default_username == "bob"

    def test_file_not_found(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            UserStore.from_yaml(tmp_path / "nonexistent.yaml")

    def test_root_not_mapping(self, tmp_path: Path) -> None:
        p = tmp_path / "bad.yaml"
        p.write_text("- foo\n- bar\n", encoding="utf-8")
        with pytest.raises(ValueError, match="root must be mapping"):
            UserStore.from_yaml(p)

    def test_users_not_list(self, tmp_path: Path) -> None:
        p = _write_yaml(tmp_path, "users: not_a_list\n")
        with pytest.raises(ValueError, match="must be a list"):
            UserStore.from_yaml(p)

    def test_missing_required_field(self, tmp_path: Path) -> None:
        p = _write_yaml(tmp_path, """
            users:
              - username: alice
                # missing role, agent_iri, scope
        """)
        with pytest.raises(ValueError, match="missing required"):
            UserStore.from_yaml(p)

    def test_invalid_scope_mode(self, tmp_path: Path) -> None:
        p = _write_yaml(tmp_path, """
            users:
              - username: alice
                role: X
                agent_iri: http://x
                scope:
                  mode: weird_mode
        """)
        with pytest.raises(ValueError, match="invalid scope.mode"):
            UserStore.from_yaml(p)


# ============================================================================
# 集成：与 M2.09 patcher 联动
# ============================================================================

class TestPatcherIntegration:
    def test_finance_user_masked_predicates_feed_patcher(  # type: ignore[no-untyped-def]
        self, real_user_store: UserStore, real_obac_library,
    ) -> None:
        """FinanceViewer 的 masked_predicates 可直接喂给 patcher。"""
        from alita_sense.sparql.patcher import patch_sparql

        finance = real_user_store.get("user_finance")
        original = (
            "PREFIX : <http://ontofly.dev/ontology/>\n"
            "SELECT ?e ?cap WHERE {\n"
            "  ?e a :Enterprise .\n"
            "  ?e <http://ontofly.dev/ontology/regist_capital> ?cap .\n"
            "}"
        )
        result = patch_sparql(
            original,
            library=real_obac_library,
            permission_verbs="canView",
            agent_iri=finance.agent_iri,
            resource_var="e",
            masked_predicates=finance.masked_predicates(),
        )
        # regist_capital triple 应被脱敏
        assert "BIND" in result.sparql
        assert finance.agent_iri in result.sparql

    def test_admin_user_no_masking(  # type: ignore[no-untyped-def]
        self, real_user_store: UserStore, real_obac_library,
    ) -> None:
        """SystemAdmin 的 masked_predicates 应为空。"""
        from alita_sense.sparql.patcher import patch_sparql

        admin = real_user_store.get("user_admin")
        original = (
            "SELECT ?e ?cap WHERE {\n"
            "  ?e a <http://x/E> .\n"
            "  ?e <http://x/regist_capital> ?cap .\n"
            "}"
        )
        result = patch_sparql(
            original,
            library=real_obac_library,
            permission_verbs="canView",
            agent_iri=admin.agent_iri,
            resource_var="e",
            masked_predicates=admin.masked_predicates(),
        )
        # admin 的 masked 是 frozenset() → 不该有 BIND
        assert "BIND" not in result.sparql


# ============================================================================
# 常量
# ============================================================================

def test_valid_scope_modes_constant() -> None:
    assert "all_predicates" in VALID_SCOPE_MODES
    assert "deny_list" in VALID_SCOPE_MODES
    assert "allow_list" in VALID_SCOPE_MODES

-- =============================================================================
-- AlitaSense · M2.01 · OBAC 辅助表 (role / department / 关联表)
-- =============================================================================
-- 这些表服务 OBAC 推理（M2.06-M2.11）+ M2.01 闭包视图。
-- 与 M1.04 9 主表协同：t_user_dept.dept_id → t_department.enterprise_id →
-- t_enterprise_basic.id
--
-- 设计要点：
--   • t_role_inherits(role_id, inherits_role_id):
--     语义对齐 OBAC v3 SWRL :inheritsRole — A inherits B 表示 A IS-A B
--     v_role_closure 在此基础上做 transitive 展开（替代 OWL transitive prop）
--   • t_department 自参照 (parent_dept_id) 形成树形层级
--   • t_user_role / t_user_dept 都是 多对多 (n:m) 关联
-- =============================================================================

BEGIN;

-- 清理（开发期反复 init）
DROP TABLE IF EXISTS t_user_dept, t_user_role, t_role_inherits,
                     t_department, t_role CASCADE;

-- =============================================================================
-- 1. 角色
-- =============================================================================
CREATE TABLE t_role (
    id              VARCHAR(64)  PRIMARY KEY,           -- "Admin", "FinanceViewer", ...
    name            VARCHAR(128) NOT NULL,
    description     TEXT,
    is_builtin      BOOLEAN      DEFAULT FALSE,
    iri             VARCHAR(255)                         -- OBAC 用的 role IRI（可空）
);
COMMENT ON TABLE t_role IS '角色定义 · 对应 :Role · OBAC v3 L2-30 inheritsRole 域';

-- =============================================================================
-- 2. 角色继承关系 (替代 OWL :inheritsRole transitive property)
-- =============================================================================
CREATE TABLE t_role_inherits (
    role_id            VARCHAR(64) NOT NULL,
    inherits_role_id   VARCHAR(64) NOT NULL,
    PRIMARY KEY (role_id, inherits_role_id),
    FOREIGN KEY (role_id)          REFERENCES t_role(id) ON DELETE CASCADE,
    FOREIGN KEY (inherits_role_id) REFERENCES t_role(id) ON DELETE CASCADE,
    CHECK (role_id <> inherits_role_id)
);
COMMENT ON TABLE t_role_inherits IS
    '角色继承（直接边）· role_id IS-A inherits_role_id · 闭包见 v_role_closure';

CREATE INDEX idx_role_inherits_role        ON t_role_inherits(role_id);
CREATE INDEX idx_role_inherits_inh         ON t_role_inherits(inherits_role_id);

-- =============================================================================
-- 3. 部门
-- =============================================================================
CREATE TABLE t_department (
    id              VARCHAR(64)  PRIMARY KEY,
    name            VARCHAR(128) NOT NULL,
    enterprise_id   VARCHAR(32)  REFERENCES t_enterprise_basic(id),
    parent_dept_id  VARCHAR(64)  REFERENCES t_department(id),
    description     TEXT,
    iri             VARCHAR(255)
);
COMMENT ON TABLE t_department IS '部门 · 对应 :Department · 闭包见 v_dept_closure';

CREATE INDEX idx_department_parent       ON t_department(parent_dept_id);
CREATE INDEX idx_department_enterprise   ON t_department(enterprise_id);

-- =============================================================================
-- 4. 用户 ↔ 角色 / 部门
-- =============================================================================
CREATE TABLE t_user_role (
    username   VARCHAR(64) NOT NULL,
    role_id    VARCHAR(64) NOT NULL,
    PRIMARY KEY (username, role_id),
    FOREIGN KEY (role_id) REFERENCES t_role(id) ON DELETE CASCADE
);
COMMENT ON TABLE t_user_role IS '用户角色绑定 · username 对应 users.yaml';

CREATE INDEX idx_user_role_username    ON t_user_role(username);
CREATE INDEX idx_user_role_role        ON t_user_role(role_id);

CREATE TABLE t_user_dept (
    username   VARCHAR(64) NOT NULL,
    dept_id    VARCHAR(64) NOT NULL,
    PRIMARY KEY (username, dept_id),
    FOREIGN KEY (dept_id) REFERENCES t_department(id) ON DELETE CASCADE
);
COMMENT ON TABLE t_user_dept IS '用户所属部门 · 用于 v_belongs_to_org';

CREATE INDEX idx_user_dept_username    ON t_user_dept(username);
CREATE INDEX idx_user_dept_dept        ON t_user_dept(dept_id);

COMMIT;

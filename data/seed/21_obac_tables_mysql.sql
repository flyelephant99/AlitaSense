-- =============================================================================
-- AlitaSense · M3.04 · OBAC 配置表 DDL + 初始数据（MySQL）
-- =============================================================================
-- 执行方式：在 lanxiang 数据库中手动执行一次
--   mysql -h 10.99.83.13 -P 3306 -u root -pRoot1234 lanxiang < 21_obac_tables_mysql.sql
-- =============================================================================

-- ─── 角色表 ───────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS t_role (
    id          VARCHAR(64)  NOT NULL PRIMARY KEY,
    role_name   VARCHAR(128) NOT NULL,
    scope_mode  VARCHAR(32)  NOT NULL DEFAULT 'deny_list',
    description VARCHAR(512),
    created_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─── 角色继承关系 ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS t_role_inherits (
    role_id         VARCHAR(64) NOT NULL,
    inherits_role_id VARCHAR(64) NOT NULL,
    PRIMARY KEY (role_id, inherits_role_id),
    FOREIGN KEY (role_id)          REFERENCES t_role(id) ON DELETE CASCADE,
    FOREIGN KEY (inherits_role_id) REFERENCES t_role(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─── 部门表 ───────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS t_department (
    id              VARCHAR(64)  NOT NULL PRIMARY KEY,
    dept_name       VARCHAR(128) NOT NULL,
    parent_dept_id  VARCHAR(64),
    enterprise_id   VARCHAR(128),
    description     VARCHAR(512),
    created_at      TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (parent_dept_id) REFERENCES t_department(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─── 用户表 ───────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS t_user (
    username        VARCHAR(64)  NOT NULL PRIMARY KEY,
    display_name    VARCHAR(128) NOT NULL,
    initial_char    VARCHAR(4)   NOT NULL,
    description     VARCHAR(512),
    agent_iri       VARCHAR(512),
    is_default      TINYINT(1)   NOT NULL DEFAULT 0,
    created_at      TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─── 用户-角色关联 ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS t_user_role (
    username    VARCHAR(64) NOT NULL,
    role_id     VARCHAR(64) NOT NULL,
    PRIMARY KEY (username, role_id),
    FOREIGN KEY (username) REFERENCES t_user(username) ON DELETE CASCADE,
    FOREIGN KEY (role_id)  REFERENCES t_role(id)       ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─── 用户-部门关联 ────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS t_user_dept (
    username    VARCHAR(64) NOT NULL,
    dept_id     VARCHAR(64) NOT NULL,
    PRIMARY KEY (username, dept_id),
    FOREIGN KEY (username) REFERENCES t_user(username)     ON DELETE CASCADE,
    FOREIGN KEY (dept_id)  REFERENCES t_department(id)     ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─── 字段黑名单（角色级别） ───────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS t_role_deny_predicate (
    role_id         VARCHAR(64)  NOT NULL,
    predicate_iri   VARCHAR(512) NOT NULL,
    PRIMARY KEY (role_id, predicate_iri(255)),
    FOREIGN KEY (role_id) REFERENCES t_role(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ─── SWRL 规则表 ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS t_swrl_rule (
    id              VARCHAR(64)   NOT NULL PRIMARY KEY,
    rule_name       VARCHAR(128)  NOT NULL,
    head_predicate  VARCHAR(64)   NOT NULL,
    body_json       JSON          NOT NULL,
    enabled         TINYINT(1)    NOT NULL DEFAULT 1,
    description     VARCHAR(512),
    created_at      TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- =============================================================================
-- 初始数据（从 users.yaml 导入）
-- =============================================================================

INSERT IGNORE INTO t_role (id, role_name, scope_mode, description) VALUES
    ('SystemAdmin',   '系统管理员', 'all_predicates', '拥有所有数据完整访问权'),
    ('FinanceViewer', '财务查看',   'deny_list',       '财务查看权限，注册资本等敏感字段脱敏'),
    ('LegalAuditor',  '法务审计',   'deny_list',       '法务/合规审计权限，招投标金额等字段脱敏');

INSERT IGNORE INTO t_user (username, display_name, initial_char, description, agent_iri, is_default) VALUES
    ('user_admin',   '系统管理员', '管', '系统管理员，拥有所有数据完整访问权',
     'http://lanxiang.com/data/agent/user_admin',   1),
    ('user_finance', '财务查看',   '财', '财务查看权限。注册资本与实收资金等敏感数值字段脱敏',
     'http://lanxiang.com/data/agent/user_finance',  0),
    ('user_legal',   '法务审计',   '法', '法务/合规审计权限。招投标金额等敏感金额字段脱敏',
     'http://lanxiang.com/data/agent/user_legal',    0);

INSERT IGNORE INTO t_user_role (username, role_id) VALUES
    ('user_admin',   'SystemAdmin'),
    ('user_finance', 'FinanceViewer'),
    ('user_legal',   'LegalAuditor');

-- FinanceViewer deny_list
INSERT IGNORE INTO t_role_deny_predicate (role_id, predicate_iri) VALUES
    ('FinanceViewer', 'http://ontofly.dev/ontology/regist_capital'),
    ('FinanceViewer', 'http://ontofly.dev/ontology/actual_capital');

-- LegalAuditor deny_list
INSERT IGNORE INTO t_role_deny_predicate (role_id, predicate_iri) VALUES
    ('LegalAuditor', 'http://ontofly.dev/ontology/project_bid_money'),
    ('LegalAuditor', 'http://ontofly.dev/ontology/after_invest_valuation');

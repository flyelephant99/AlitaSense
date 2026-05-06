-- =============================================================================
-- AlitaSense · M2.01 · OBAC 辅助表 seed 数据
-- =============================================================================
-- 提供 3 个角色 + 2 层部门，让 v_role_closure / v_dept_closure / v_belongs_to_org
-- 在 init_db 后立即可查（避免空视图导致 R2RML mapping 不可用）。
--
-- 与 apps/agent/users.yaml 对齐：
--   user_admin    → SystemAdmin   → 蓝象总部
--   user_finance  → FinanceViewer → 蓝象财务部
--   user_legal    → LegalAuditor  → 蓝象法务部
--
-- 角色继承设计：
--   FinanceViewer / LegalAuditor 都 inherits Reader (基础读权限)
--   SystemAdmin   inherits FinanceViewer + LegalAuditor + Reader (顶级)
-- =============================================================================

BEGIN;

-- =============================================================================
-- 角色基础数据
-- =============================================================================
INSERT INTO t_role (id, name, description, is_builtin, iri) VALUES
    ('Reader',         '只读用户',     '系统级最低权限，可见基础公开字段',
        TRUE, 'http://alitasense.com/ontology#Reader'),
    ('FinanceViewer',  '财务可查',     '可见财务相关字段（部分敏感字段需脱敏）',
        TRUE, 'http://alitasense.com/ontology#FinanceViewer'),
    ('LegalAuditor',   '法务审计',     '可见处罚/招投标等合规字段',
        TRUE, 'http://alitasense.com/ontology#LegalAuditor'),
    ('SystemAdmin',    '系统管理员',   '所有字段可见可编辑',
        TRUE, 'http://alitasense.com/ontology#SystemAdmin');

-- =============================================================================
-- 角色继承（直接边）
-- =============================================================================
-- FinanceViewer / LegalAuditor 都基于 Reader
-- SystemAdmin 同时继承所有专业角色 + Reader
INSERT INTO t_role_inherits (role_id, inherits_role_id) VALUES
    ('FinanceViewer', 'Reader'),
    ('LegalAuditor',  'Reader'),
    ('SystemAdmin',   'FinanceViewer'),
    ('SystemAdmin',   'LegalAuditor'),
    ('SystemAdmin',   'Reader');

-- =============================================================================
-- 部门数据
-- =============================================================================
-- enterprise_id 'E001' = 蓝象智能科技有限公司（参考 10_companies.sql）
-- 部门树:
--   蓝象总部 (Lanxiang HQ)
--     ├── 财务部
--     │     └── 应收应付组
--     └── 法务部
INSERT INTO t_department (id, name, enterprise_id, parent_dept_id, description, iri) VALUES
    ('dept_hq',       '蓝象总部',       'E001',     NULL,         '总部',          'http://alitasense.com/ontology/dept#hq'),
    ('dept_finance',  '财务部',         NULL,        'dept_hq',    '财务管理',      'http://alitasense.com/ontology/dept#finance'),
    ('dept_finance_ar', '应收应付组',   NULL,        'dept_finance','财务-应收应付', 'http://alitasense.com/ontology/dept#finance_ar'),
    ('dept_legal',    '法务部',         NULL,        'dept_hq',    '法务合规',      'http://alitasense.com/ontology/dept#legal');

-- =============================================================================
-- 用户 ↔ 角色（与 users.yaml 一致）
-- =============================================================================
INSERT INTO t_user_role (username, role_id) VALUES
    ('user_admin',   'SystemAdmin'),
    ('user_finance', 'FinanceViewer'),
    ('user_legal',   'LegalAuditor');

-- =============================================================================
-- 用户 ↔ 部门
-- =============================================================================
-- user_finance 在 应收应付组（depth=2 才能回到 enterprise_id）
-- user_legal   在 法务部
-- user_admin   在 总部
INSERT INTO t_user_dept (username, dept_id) VALUES
    ('user_admin',   'dept_hq'),
    ('user_finance', 'dept_finance_ar'),
    ('user_legal',   'dept_legal');

COMMIT;

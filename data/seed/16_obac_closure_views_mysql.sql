-- =============================================================================
-- AlitaSense · M3.03 · OBAC 闭包视图（MySQL 5.7 兼容版本）
-- =============================================================================
-- MySQL 5.7 不支持 WITH RECURSIVE，改用固定深度展开的 UNION 方式。
-- 角色/部门层级通常 < 5 层，展开 5 跳已足够。
-- MySQL 5.7 也不支持 ROW_NUMBER()，v_belongs_to_org 改用 GROUP BY MIN(depth)。
-- =============================================================================

-- v_role_closure: 角色继承 transitive 闭包 (role_id, inherits_role_id, depth)
CREATE OR REPLACE VIEW v_role_closure AS
SELECT r.id AS role_id, r.id AS inherits_role_id, 0 AS depth FROM t_role r
UNION ALL
SELECT ri1.role_id, ri1.inherits_role_id, 1
FROM t_role_inherits ri1
UNION ALL
SELECT ri1.role_id, ri2.inherits_role_id, 2
FROM t_role_inherits ri1 JOIN t_role_inherits ri2 ON ri2.role_id = ri1.inherits_role_id
UNION ALL
SELECT ri1.role_id, ri3.inherits_role_id, 3
FROM t_role_inherits ri1
JOIN t_role_inherits ri2 ON ri2.role_id = ri1.inherits_role_id
JOIN t_role_inherits ri3 ON ri3.role_id = ri2.inherits_role_id
UNION ALL
SELECT ri1.role_id, ri4.inherits_role_id, 4
FROM t_role_inherits ri1
JOIN t_role_inherits ri2 ON ri2.role_id = ri1.inherits_role_id
JOIN t_role_inherits ri3 ON ri3.role_id = ri2.inherits_role_id
JOIN t_role_inherits ri4 ON ri4.role_id = ri3.inherits_role_id;

-- v_dept_closure: 部门层级 transitive 闭包 (dept_id, ancestor_dept_id, depth)
CREATE OR REPLACE VIEW v_dept_closure AS
SELECT d.id AS dept_id, d.id AS ancestor_dept_id, 0 AS depth FROM t_department d
UNION ALL
SELECT d1.id, d1.parent_dept_id, 1
FROM t_department d1 WHERE d1.parent_dept_id IS NOT NULL
UNION ALL
SELECT d1.id, d2.parent_dept_id, 2
FROM t_department d1 JOIN t_department d2 ON d2.id = d1.parent_dept_id
WHERE d2.parent_dept_id IS NOT NULL
UNION ALL
SELECT d1.id, d3.parent_dept_id, 3
FROM t_department d1
JOIN t_department d2 ON d2.id = d1.parent_dept_id
JOIN t_department d3 ON d3.id = d2.parent_dept_id
WHERE d3.parent_dept_id IS NOT NULL
UNION ALL
SELECT d1.id, d4.parent_dept_id, 4
FROM t_department d1
JOIN t_department d2 ON d2.id = d1.parent_dept_id
JOIN t_department d3 ON d3.id = d2.parent_dept_id
JOIN t_department d4 ON d4.id = d3.parent_dept_id
WHERE d4.parent_dept_id IS NOT NULL
UNION ALL
SELECT d1.id, d5.parent_dept_id, 5
FROM t_department d1
JOIN t_department d2 ON d2.id = d1.parent_dept_id
JOIN t_department d3 ON d3.id = d2.parent_dept_id
JOIN t_department d4 ON d4.id = d3.parent_dept_id
JOIN t_department d5 ON d5.id = d4.parent_dept_id
WHERE d5.parent_dept_id IS NOT NULL;

-- v_belongs_to_org: 用户所属企业 (username, enterprise_id, dept_depth)
-- MySQL 5.7 无 ROW_NUMBER()，用 GROUP BY + MIN(depth) 取最浅路径
CREATE OR REPLACE VIEW v_belongs_to_org AS
SELECT ud.username, d_anc.enterprise_id, MIN(dc.depth) AS dept_depth
FROM t_user_dept ud
JOIN v_dept_closure dc ON dc.dept_id = ud.dept_id
JOIN t_department d_anc ON d_anc.id = dc.ancestor_dept_id
WHERE d_anc.enterprise_id IS NOT NULL
GROUP BY ud.username, d_anc.enterprise_id;

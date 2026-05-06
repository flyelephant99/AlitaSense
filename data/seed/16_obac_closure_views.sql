-- =============================================================================
-- AlitaSense · M2.01 · OBAC 闭包视图（M2.01 主交付物）
-- =============================================================================
-- 这些视图把 OBAC 推理中的 transitive 关系（OWL 2 QL 不支持）压平成 SQL CTE。
-- R2RML 映射会把它们当成本体派生属性 (DerivedDatatypeProperty / DerivedObjectProperty)
-- 暴露给 Ontop。
--
-- 视图清单：
--   v_role_closure       (role_id, inherits_role_id, depth)
--     OBAC v3 L2-30 :inheritsRole 的 transitive 闭包
--     depth=0 表示自反 (任何角色继承自身)
--
--   v_dept_closure       (dept_id, ancestor_dept_id, depth)
--     部门层级闭包 - 沿 parent_dept_id 上溯
--     depth=0 表示自反
--
--   v_belongs_to_org     (username, enterprise_id, dept_depth)
--     用户 → 所属企业（通过 dept 树根回到 enterprise_id）
--     dept_depth = 用户所在部门到「拥有 enterprise_id 的祖先部门」的距离
-- =============================================================================

BEGIN;

DROP VIEW IF EXISTS v_belongs_to_org    CASCADE;
DROP VIEW IF EXISTS v_dept_closure      CASCADE;
DROP VIEW IF EXISTS v_role_closure      CASCADE;

-- =============================================================================
-- v_role_closure  · 角色继承闭包
-- =============================================================================
-- 假设直接边：(role_id, inherits_role_id) 表示 role_id IS-A inherits_role_id
-- 闭包后：(A, C, 2) 当 A→B→C 链
-- 深度上限 32 防失控（典型企业角色树 < 6 层）
CREATE OR REPLACE VIEW v_role_closure AS
WITH RECURSIVE rc(role_id, inherits_role_id, depth) AS (
    -- 自反基线
    SELECT id, id, 0 FROM t_role
    UNION ALL
    -- 步进：从已知 (role_id, mid) 出发，沿 t_role_inherits 走一步
    SELECT rc.role_id, ri.inherits_role_id, rc.depth + 1
      FROM rc
      JOIN t_role_inherits ri ON ri.role_id = rc.inherits_role_id
     WHERE rc.depth < 32
)
-- 多条路径同终点 → 取最短（祖先距离语义）
SELECT role_id, inherits_role_id, MIN(depth) AS depth
  FROM rc
 GROUP BY role_id, inherits_role_id;

COMMENT ON VIEW v_role_closure IS
    'M2.01 · 角色继承 transitive 闭包 · (role_id, inherits_role_id, depth)';

-- =============================================================================
-- v_dept_closure · 部门层级闭包
-- =============================================================================
-- 直接边：t_department.parent_dept_id 指向上级
-- 闭包：(D, A, depth) 表示 D 在 A 的子树中（A 是 D 的 depth-代祖先）
CREATE OR REPLACE VIEW v_dept_closure AS
WITH RECURSIVE dc(dept_id, ancestor_dept_id, depth) AS (
    SELECT id, id, 0 FROM t_department
    UNION ALL
    SELECT dc.dept_id, d.parent_dept_id, dc.depth + 1
      FROM dc
      JOIN t_department d ON d.id = dc.ancestor_dept_id
     WHERE d.parent_dept_id IS NOT NULL
       AND dc.depth < 32
)
-- 树形结构唯一路径，但 GROUP BY 提供保险（同 role_closure 一致语义）
SELECT dept_id, ancestor_dept_id, MIN(depth) AS depth
  FROM dc
 GROUP BY dept_id, ancestor_dept_id;

COMMENT ON VIEW v_dept_closure IS
    'M2.01 · 部门层级 transitive 闭包 · (dept_id, ancestor_dept_id, depth)';

-- =============================================================================
-- v_belongs_to_org · 用户 → 所属企业
-- =============================================================================
-- 推导逻辑：
--   user → t_user_dept.dept_id → 沿 v_dept_closure 找到祖先部门
--   → 取祖先部门上的 enterprise_id（多个则取 dept_depth 最小的）
--
-- 使用 DISTINCT ON 保留每 (user, enterprise) 最浅链路
CREATE OR REPLACE VIEW v_belongs_to_org AS
SELECT DISTINCT ON (ud.username, d_anc.enterprise_id)
       ud.username,
       d_anc.enterprise_id,
       dc.depth AS dept_depth
  FROM t_user_dept ud
  JOIN v_dept_closure dc ON dc.dept_id = ud.dept_id
  JOIN t_department d_anc ON d_anc.id = dc.ancestor_dept_id
 WHERE d_anc.enterprise_id IS NOT NULL
 ORDER BY ud.username, d_anc.enterprise_id, dc.depth;

COMMENT ON VIEW v_belongs_to_org IS
    'M2.01 · 用户所属企业 · (username, enterprise_id, dept_depth)';

COMMIT;

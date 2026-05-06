-- =============================================================================
-- AlitaSense · M2.02 · 股权穿透路径派生视图
-- =============================================================================
-- 服务问题：
--   Q025 蓝象的实际控制人是谁？        → v_ultimate_controller
--   Q026 蓝象通过多跳间接持有的公司？  → v_share_path 反向查
--   Q027 A 通过哪些公司间接持有 B？    → v_share_path WHERE descendant=B
--                                        AND ancestor=A，path_ids 即穿透路径
--
-- 主视图 v_share_path：列出每个 (后代, 祖先) 的所有可达路径
--   • effective_ratio = 链上各跳 share_ratio 的累乘
--   • path_ids = 完整节点 ID 序列（descendant 在 [0]，ancestor 在 [-1]）
--   • depth = 跳数（1 = 直接股东）
--   • has_history = 链上是否经过历史股东边
--   • 环路检测: NOT (祖先 ANY path_ids) 防失控
-- =============================================================================

BEGIN;

DROP VIEW IF EXISTS v_ultimate_controller CASCADE;
DROP VIEW IF EXISTS v_share_path           CASCADE;

-- =============================================================================
-- v_share_path  · 全展开穿透路径
-- =============================================================================
-- 边方向：child_enterprise_id  ← 持股者 →  parent_enterprise_id（祖先）
-- 视图行：(descendant, ancestor) + 该路径的 ratio / 节点链 / depth
--
-- 设计选择：
--   • 一对 (descendant, ancestor) 可能有多条路径 → 保留全部行（让 R2RML
--     映射到 :indirectlyControlsVia 这种多值属性）
--   • effective_ratio 用 NUMERIC 累乘；任一跳 NULL 则结果 NULL（不可靠）
--   • depth=1 直接边来自基线；depth>=2 来自递归步进
CREATE OR REPLACE VIEW v_share_path AS
WITH RECURSIVE sp(
    descendant_id,
    ancestor_id,
    effective_ratio,
    path_ids,
    depth,
    has_history
) AS (
    -- 基线：每条直接企业-企业股东边
    SELECT
        s.child_enterprise_id                                       AS descendant_id,
        s.parent_enterprise_id                                      AS ancestor_id,
        s.share_ratio::numeric                                      AS effective_ratio,
        ARRAY[s.child_enterprise_id, s.parent_enterprise_id]::text[] AS path_ids,
        1                                                           AS depth,
        s.is_history                                                AS has_history
      FROM t_shareholder s
     WHERE s.parent_enterprise_id IS NOT NULL

    UNION ALL

    -- 步进：把当前祖先当 child，再走一条直接边
    SELECT
        sp.descendant_id,
        s.parent_enterprise_id,
        -- NULL 跳让累乘为 NULL（保留信息：链上有未知比例）
        sp.effective_ratio * s.share_ratio,
        sp.path_ids || s.parent_enterprise_id,
        sp.depth + 1,
        sp.has_history OR s.is_history
      FROM sp
      JOIN t_shareholder s
        ON s.child_enterprise_id = sp.ancestor_id
       AND s.parent_enterprise_id IS NOT NULL
     WHERE sp.depth < 16                                  -- 防失控
       AND NOT (s.parent_enterprise_id = ANY (sp.path_ids))  -- 环路检测
)
SELECT
    descendant_id,
    ancestor_id,
    effective_ratio,
    path_ids,
    depth,
    has_history
  FROM sp;

COMMENT ON VIEW v_share_path IS
    'M2.02 · 穿透路径全枚举 · descendant→ancestor 含 path_ids[] + effective_ratio · 服务 Q026/Q027';

-- =============================================================================
-- v_ultimate_controller  · 实际控制人（Q025）
-- =============================================================================
-- 算法：
--   对每个 descendant_id，找出"链尽头"祖先 = 该祖先在 t_shareholder 中
--   不再有 parent_enterprise_id NOT NULL 的边（即上面再无企业股东可穿透）。
--   多个候选时取 effective_ratio 最大的链。
--
-- 注意：
--   • 自然人股东不是 enterprise，本视图里的 ancestor 都是企业 ID
--   • 若某企业的所有股东都是自然人 → v_share_path 不会有它的行
--     → v_ultimate_controller 也无该企业行，前端按"自身即终端"处理
CREATE OR REPLACE VIEW v_ultimate_controller AS
WITH terminal AS (
    -- 终端祖先：作为 ancestor 出现在 v_share_path，但本身在 t_shareholder
    -- 中无 parent_enterprise_id NOT NULL 的边
    SELECT sp.*
      FROM v_share_path sp
     WHERE NOT EXISTS (
              SELECT 1 FROM t_shareholder s
               WHERE s.child_enterprise_id  = sp.ancestor_id
                 AND s.parent_enterprise_id IS NOT NULL
           )
)
-- 同 descendant 多终端时，按 effective_ratio 降序 + depth 降序取最优
SELECT DISTINCT ON (descendant_id)
       descendant_id,
       ancestor_id   AS controller_id,
       effective_ratio,
       path_ids,
       depth,
       has_history
  FROM terminal
 ORDER BY descendant_id,
          effective_ratio DESC NULLS LAST,
          depth DESC;

COMMENT ON VIEW v_ultimate_controller IS
    'M2.02 · 实控人 (Q025) · 链尽头祖先 + 最大 effective_ratio · 一企业一行';

COMMIT;

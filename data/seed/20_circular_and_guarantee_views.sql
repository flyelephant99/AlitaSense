-- =============================================================================
-- AlitaSense · M2.04 · 循环持股 + 担保网络派生视图
-- =============================================================================
-- 服务问题：
--   Q029 蓝象/X 公司是否存在循环持股？  → v_circular_holding
--   Q030 谁担保了 X？担保链路是什么？   → v_guarantee_chain
--
-- v_circular_holding 设计：
--   利用 v_share_path（已含简单路径全枚举）做对称自连：
--   若 (A, B) ∈ v_share_path 且 (B, A) ∈ v_share_path，则 A↔B 形成闭环。
--   合并两段路径成完整 cycle_path（去掉拼接点重复）。
--   CHECK A < B 保证一对环路只一行。
--
-- v_guarantee_chain 设计：
--   t_guarantee 是 (guarantor, guaranteed) 有向图，递归 CTE 展开。
--   • depth=1 直接担保
--   • min_amount = 链上各跳 guarantee_amount 的 MIN（瓶颈语义：
--                   最弱一环决定整链可担保规模）
--   • amounts[] 保留全链金额数组以备前端展示
--   • path_ids[] 节点链
--   • 环路检测 + depth<16 双保险
-- =============================================================================

BEGIN;

DROP VIEW IF EXISTS v_guarantee_chain   CASCADE;
DROP VIEW IF EXISTS v_circular_holding  CASCADE;

-- =============================================================================
-- v_circular_holding  · 循环持股（Q029）
-- =============================================================================
-- 语义：A 在 B 的 share_path 中（A 间接持股 B），且 B 在 A 的 share_path 中
--       （B 也间接持股 A） → 二者形成闭环。
-- 用 enterprise_a < enterprise_b 单向避免双行。
CREATE OR REPLACE VIEW v_circular_holding AS
SELECT
    p1.descendant_id  AS enterprise_a,
    p1.ancestor_id    AS enterprise_b,
    p1.depth          AS depth_a_to_b,
    p2.depth          AS depth_b_to_a,
    p1.depth + p2.depth                AS cycle_length,
    -- 累乘环回比例（NULL 跳沿用 NULL 语义）
    p1.effective_ratio * p2.effective_ratio AS cycle_ratio,
    -- 完整环路：A→...→B→...→A，拼接时去掉 p2 首节点（即 B，已在 p1 末尾）
    p1.path_ids || p2.path_ids[2:array_length(p2.path_ids, 1)] AS cycle_path,
    p1.has_history OR p2.has_history    AS has_history
  FROM v_share_path p1
  JOIN v_share_path p2
    ON p1.descendant_id = p2.ancestor_id
   AND p1.ancestor_id   = p2.descendant_id
 WHERE p1.descendant_id < p1.ancestor_id;        -- 单向

COMMENT ON VIEW v_circular_holding IS
    'M2.04 · 循环持股 (Q029) · A↔B 互为间接股东 · enterprise_a < enterprise_b 单向';

-- =============================================================================
-- v_guarantee_chain  · 担保链路（Q030）
-- =============================================================================
-- 边方向：guarantor → guaranteed
-- 视图行：(originator, ultimate_debtor) + 链上节点 + 各跳金额 + 瓶颈金额
CREATE OR REPLACE VIEW v_guarantee_chain AS
WITH RECURSIVE gc(
    originator_id,
    debtor_id,
    min_amount,
    amounts,
    path_ids,
    depth
) AS (
    -- 基线：直接担保
    SELECT
        g.guarantor_enterprise_id,
        g.guaranteed_enterprise_id,
        g.guarantee_amount,
        ARRAY[g.guarantee_amount]::numeric[],
        ARRAY[g.guarantor_enterprise_id, g.guaranteed_enterprise_id]::text[],
        1
      FROM t_guarantee g

    UNION ALL

    -- 步进：从当前 debtor 再走一条担保边
    SELECT
        gc.originator_id,
        g.guaranteed_enterprise_id,
        -- 瓶颈金额：MIN(链上各跳)
        LEAST(gc.min_amount, g.guarantee_amount),
        gc.amounts || g.guarantee_amount,
        gc.path_ids || g.guaranteed_enterprise_id,
        gc.depth + 1
      FROM gc
      JOIN t_guarantee g
        ON g.guarantor_enterprise_id = gc.debtor_id
     WHERE gc.depth < 16
       AND NOT (g.guaranteed_enterprise_id = ANY (gc.path_ids))
)
SELECT
    originator_id,
    debtor_id,
    min_amount,
    amounts,
    path_ids,
    depth
  FROM gc;

COMMENT ON VIEW v_guarantee_chain IS
    'M2.04 · 担保链路 (Q030) · originator→...→debtor · min_amount 瓶颈 · amounts[] 各跳';

COMMIT;

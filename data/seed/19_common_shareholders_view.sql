-- =============================================================================
-- AlitaSense · M2.03 · 共同股东派生视图
-- =============================================================================
-- 服务问题：
--   Q028 蓝象和 X 公司有哪些共同股东？
--
-- v_common_shareholders 设计：
--   • self-join t_shareholder 在 shareholder_name + shareholder_kind 上
--   • 排序约束 enterprise_a < enterprise_b 避免 (A,B) 和 (B,A) 双行
--   • 自动排除 child = child（同企业自联）
--   • 默认过滤 is_history（让前端选择是否包含历史股东）
--   • 同名歧义说明：
--     - shareholder_name 是字符串，不同企业里"张三"可能是不同人
--     - shareholder_kind 一致是必要条件，但不充分
--     - 真实部署应在 ETL 阶段做实体消歧（人 ID / 企业 ID 对齐）
--     - 当前视图按"同名 + 同 kind"近似，与 spec §11.4.2 的 v0 假设一致
-- =============================================================================

BEGIN;

DROP VIEW IF EXISTS v_common_shareholders CASCADE;

CREATE OR REPLACE VIEW v_common_shareholders AS
SELECT
    a.child_enterprise_id   AS enterprise_a,
    b.child_enterprise_id   AS enterprise_b,
    a.shareholder_name,
    a.shareholder_kind,
    a.parent_enterprise_id  AS shareholder_enterprise_id,  -- 若股东是企业法人则非 NULL
    a.share_ratio           AS ratio_a,
    b.share_ratio           AS ratio_b,
    -- 联合占比（两家持股之和）— 便于"双控"分析
    COALESCE(a.share_ratio, 0) + COALESCE(b.share_ratio, 0) AS combined_ratio
  FROM t_shareholder a
  JOIN t_shareholder b
    ON a.shareholder_name  = b.shareholder_name
   AND a.shareholder_kind  = b.shareholder_kind
   -- enterprise 自身不能是 shareholder（防止 A 持股 A 自联）
   AND a.child_enterprise_id <> b.child_enterprise_id
   -- 用 < 避免 (A,B) 和 (B,A) 双行
   AND a.child_enterprise_id < b.child_enterprise_id
   -- 若股东双方都标了 parent_enterprise_id，必须一致（同企业法人）
   AND (
        (a.parent_enterprise_id IS NULL AND b.parent_enterprise_id IS NULL)
     OR  a.parent_enterprise_id = b.parent_enterprise_id
   )
 WHERE NOT a.is_history
   AND NOT b.is_history;

COMMENT ON VIEW v_common_shareholders IS
    'M2.03 · 共同股东 (Q028) · enterprise_a < enterprise_b 单向 · 排除历史';

COMMIT;

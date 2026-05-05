-- =============================================================================
-- AlitaSense · M1.04 关键索引
-- =============================================================================
-- 索引选择基于 30 题黄金集的查询模式：
--   • 实体定位：name / credit_code 高频
--   • 股权穿透：shareholder.child / parent 双向遍历（递归 CTE M2 用）
--   • 地理统计：area_code / province / city（Q008/Q023/Q024）
--   • 关系表：每张通过 enterprise_id 反查
-- =============================================================================

BEGIN;

-- 企业主表
CREATE INDEX idx_enterprise_name           ON t_enterprise_basic (name);
CREATE INDEX idx_enterprise_credit_code    ON t_enterprise_basic (credit_code) WHERE credit_code IS NOT NULL;
CREATE INDEX idx_enterprise_area_code      ON t_enterprise_basic (area_code);
CREATE INDEX idx_enterprise_province       ON t_enterprise_basic (province);
CREATE INDEX idx_enterprise_industry       ON t_enterprise_basic (industry);
CREATE INDEX idx_enterprise_status         ON t_enterprise_basic (enterprise_status);
CREATE INDEX idx_enterprise_reg_capital    ON t_enterprise_basic (registered_capital DESC NULLS LAST);
CREATE INDEX idx_enterprise_estab_date     ON t_enterprise_basic (establishment_date);

-- 股东（M2 递归 CTE 性能命门）
CREATE INDEX idx_shareholder_child         ON t_shareholder (child_enterprise_id);
CREATE INDEX idx_shareholder_parent        ON t_shareholder (parent_enterprise_id) WHERE parent_enterprise_id IS NOT NULL;
CREATE INDEX idx_shareholder_active        ON t_shareholder (child_enterprise_id) WHERE is_history = FALSE;
CREATE INDEX idx_shareholder_kind          ON t_shareholder (shareholder_kind);

-- 法定代表人
CREATE INDEX idx_legal_rep_enterprise      ON t_legal_rep (enterprise_id);
CREATE INDEX idx_legal_rep_active          ON t_legal_rep (enterprise_id) WHERE is_history = FALSE;
CREATE INDEX idx_legal_rep_person          ON t_legal_rep (person_name);

-- 行政处罚（Q012 计数 + Q020 排序最高额）
CREATE INDEX idx_punishment_enterprise     ON t_punishment (enterprise_id);
CREATE INDEX idx_punishment_amount         ON t_punishment (enterprise_id, punish_amount DESC NULLS LAST);
CREATE INDEX idx_punishment_date           ON t_punishment (enterprise_id, punish_date DESC);

-- 招投标
CREATE INDEX idx_bid_enterprise            ON t_bid (enterprise_id);
CREATE INDEX idx_bid_won                   ON t_bid (enterprise_id, won);
CREATE INDEX idx_bid_amount                ON t_bid (enterprise_id, bid_amount DESC NULLS LAST);

-- 融资
CREATE INDEX idx_financing_enterprise      ON t_financing (enterprise_id);
CREATE INDEX idx_financing_date            ON t_financing (enterprise_id, financing_date DESC);

-- 董监高
CREATE INDEX idx_board_member_enterprise   ON t_board_member (enterprise_id);
CREATE INDEX idx_board_member_active       ON t_board_member (enterprise_id) WHERE is_history = FALSE;

-- 对外投资（Q018 双向 + Q026 路径查询）
CREATE INDEX idx_investment_investor       ON t_investment (investor_enterprise_id);
CREATE INDEX idx_investment_target         ON t_investment (target_enterprise_id);
CREATE INDEX idx_investment_target_ipo     ON t_investment (investor_enterprise_id) WHERE target_is_ipo = TRUE;

-- 担保（Q030 双向）
CREATE INDEX idx_guarantee_guarantor       ON t_guarantee (guarantor_enterprise_id);
CREATE INDEX idx_guarantee_guaranteed      ON t_guarantee (guaranteed_enterprise_id);

COMMIT;

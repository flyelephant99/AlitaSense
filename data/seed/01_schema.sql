-- =============================================================================
-- AlitaSense · M1.04 工商域 PG Schema
-- =============================================================================
-- 9 张核心表，覆盖 30 题黄金集所需数据维度。
-- 表名对应本体类（IRI 见 R2RML 映射 M1.08）：
--   t_enterprise_basic   ←  :Enterprise / :企业
--   t_shareholder        ←  :ShareRatioInfo（企业股东关系）
--   t_legal_rep          ←  :EnterpriseLegalPersonHistory
--   t_punishment         ←  :AdministrativePenalty
--   t_bid                ←  :BiddingInfo
--   t_financing          ←  :EnterpriseFundingInfo
--   t_board_member       ←  :CompanyDirectorAndSupervisor / :CorporateExecutive
--   t_investment         ←  :EnterpriseOutboundInvestment
--   t_guarantee          ←  :GuaranteeInfo
--
-- 设计原则：
--   • 业务键（credit_code 等）保留为 NOT NULL UNIQUE，作为 R2RML 主体模板基础
--   • 数值用 NUMERIC 防精度丢失；日期用 DATE
--   • is_history 软删字段：服务 Q016（过滤 is_history=1 的历史股东）
--   • Functional 约束（spec §11.4.1）通过 UNIQUE / NOT NULL 表达，不进 OWL TBox
-- =============================================================================

BEGIN;

-- 清理（开发阶段反复 init 时使用）
DROP TABLE IF EXISTS t_guarantee, t_investment, t_board_member, t_financing,
                     t_bid, t_punishment, t_legal_rep, t_shareholder,
                     t_enterprise_basic CASCADE;
DROP TYPE IF EXISTS enterprise_status, shareholder_type, legal_rep_type, position_type;

-- =============================================================================
-- 枚举类型
-- =============================================================================
CREATE TYPE enterprise_status AS ENUM ('在营', '吊销', '注销', '迁出', '存续');
CREATE TYPE shareholder_type  AS ENUM ('企业法人', '自然人', '机关法人', '其他');
CREATE TYPE legal_rep_type    AS ENUM ('自然人', '法人');
CREATE TYPE position_type     AS ENUM ('董事', '监事', '高管', '法定代表人');

-- =============================================================================
-- 1. 企业基础信息表
-- =============================================================================
CREATE TABLE t_enterprise_basic (
    id                          VARCHAR(32)     PRIMARY KEY,
    name                        VARCHAR(256)    NOT NULL,
    credit_code                 VARCHAR(32)     UNIQUE,
    registration_number         VARCHAR(32),
    organization_code           VARCHAR(32),
    registered_capital          NUMERIC(18, 2),
    paid_in_capital             NUMERIC(18, 2),
    currency_code               VARCHAR(8)      DEFAULT 'CNY',
    legal_representative        VARCHAR(128),
    legal_representative_kind   legal_rep_type,
    establishment_date          DATE,
    enterprise_status           enterprise_status,
    business_scope              TEXT,
    employee_cnt                INTEGER,
    registration_authority      VARCHAR(128),
    area_code                   VARCHAR(16),
    province                    VARCHAR(64),
    city                        VARCHAR(64),
    district                    VARCHAR(64),
    industry                    VARCHAR(128),
    is_listed                   BOOLEAN         DEFAULT FALSE,
    created_at                  TIMESTAMP       DEFAULT CURRENT_TIMESTAMP,
    updated_at                  TIMESTAMP       DEFAULT CURRENT_TIMESTAMP
);
COMMENT ON TABLE  t_enterprise_basic IS '企业主表 · 对应 :Enterprise';
COMMENT ON COLUMN t_enterprise_basic.id IS '内部 ID（如 E001）；R2RML 主体 IRI 模板';
COMMENT ON COLUMN t_enterprise_basic.credit_code IS '统一社会信用代码（18 位）';
COMMENT ON COLUMN t_enterprise_basic.is_listed IS '是否已上市（服务 Q018 ipo_investments 统计）';

-- =============================================================================
-- 2. 股东表（企业股东关系；股东可能是企业或自然人）
-- =============================================================================
CREATE TABLE t_shareholder (
    id                          BIGSERIAL       PRIMARY KEY,
    child_enterprise_id         VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    parent_enterprise_id        VARCHAR(32)     REFERENCES t_enterprise_basic(id),
    shareholder_name            VARCHAR(256)    NOT NULL,
    shareholder_kind            shareholder_type NOT NULL,
    share_ratio                 NUMERIC(8, 4),
    subscribed_capital          NUMERIC(18, 2),
    paid_capital                NUMERIC(18, 2),
    is_history                  BOOLEAN         NOT NULL DEFAULT FALSE,
    last_update_date            DATE,
    created_at                  TIMESTAMP       DEFAULT CURRENT_TIMESTAMP,
    CHECK (share_ratio IS NULL OR (share_ratio >= 0 AND share_ratio <= 1))
);
COMMENT ON TABLE  t_shareholder IS '股东关系 · 对应 :ShareRatioInfo · 服务 Q016/Q017/Q019/Q022/Q025-Q029';
COMMENT ON COLUMN t_shareholder.parent_enterprise_id IS '股东若为企业则填 FK，若为自然人则 NULL（用 shareholder_name 表示）';
COMMENT ON COLUMN t_shareholder.is_history IS '历史股东标记 · Q016 显式过滤';
COMMENT ON COLUMN t_shareholder.share_ratio IS '持股比例 0–1（即 67% 存为 0.6700）';

-- =============================================================================
-- 3. 法定代表人（含历史变更）
-- =============================================================================
CREATE TABLE t_legal_rep (
    id                          BIGSERIAL       PRIMARY KEY,
    enterprise_id               VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    person_name                 VARCHAR(128)    NOT NULL,
    legal_rep_kind              legal_rep_type  NOT NULL,
    represents_enterprise_id    VARCHAR(32)     REFERENCES t_enterprise_basic(id),
    start_date                  DATE,
    end_date                    DATE,
    is_history                  BOOLEAN         NOT NULL DEFAULT FALSE
);
COMMENT ON TABLE t_legal_rep IS '法定代表人 · 对应 :EnterpriseLegalPersonHistory · 服务 Q003/Q010';

-- =============================================================================
-- 4. 行政处罚
-- =============================================================================
CREATE TABLE t_punishment (
    id                          BIGSERIAL       PRIMARY KEY,
    enterprise_id               VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    punish_date                 DATE            NOT NULL,
    punish_amount               NUMERIC(18, 2),
    illegal_fact                TEXT,
    decision_authority          VARCHAR(128),
    punishment_type             VARCHAR(64),
    decision_no                 VARCHAR(128)
);
COMMENT ON TABLE t_punishment IS '行政处罚 · 对应 :AdministrativePenalty · 服务 Q012/Q020';

-- =============================================================================
-- 5. 招投标
-- =============================================================================
CREATE TABLE t_bid (
    id                          BIGSERIAL       PRIMARY KEY,
    enterprise_id               VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    project_name                VARCHAR(256)    NOT NULL,
    project_code                VARCHAR(64),
    bid_amount                  NUMERIC(18, 2),
    won                         BOOLEAN         NOT NULL DEFAULT FALSE,
    bid_date                    DATE,
    tender_party                VARCHAR(256)
);
COMMENT ON TABLE t_bid IS '招投标 · 对应 :BiddingInfo · 服务 Q013/Q021';

-- =============================================================================
-- 6. 融资
-- =============================================================================
CREATE TABLE t_financing (
    id                          BIGSERIAL       PRIMARY KEY,
    enterprise_id               VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    round                       VARCHAR(32),
    financing_date              DATE            NOT NULL,
    amount                      NUMERIC(18, 2),
    currency_code               VARCHAR(8)      DEFAULT 'CNY',
    investors                   TEXT,           -- 投资方列表，逗号分隔（M2 可改成关联表）
    valuation                   NUMERIC(18, 2)
);
COMMENT ON TABLE t_financing IS '融资历史 · 对应 :EnterpriseFundingInfo · 服务 Q014';

-- =============================================================================
-- 7. 董监高
-- =============================================================================
CREATE TABLE t_board_member (
    id                          BIGSERIAL       PRIMARY KEY,
    enterprise_id               VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    person_name                 VARCHAR(128)    NOT NULL,
    position                    VARCHAR(64),
    position_kind               position_type   NOT NULL,
    start_date                  DATE,
    end_date                    DATE,
    is_history                  BOOLEAN         NOT NULL DEFAULT FALSE
);
COMMENT ON TABLE t_board_member IS '董监高 · 对应 :CompanyDirectorAndSupervisor · 服务 Q015';

-- =============================================================================
-- 8. 对外投资
-- =============================================================================
CREATE TABLE t_investment (
    id                          BIGSERIAL       PRIMARY KEY,
    investor_enterprise_id      VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    target_enterprise_id        VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    invest_amount               NUMERIC(18, 2),
    invest_date                 DATE,
    share_ratio                 NUMERIC(8, 4),
    target_is_ipo               BOOLEAN         DEFAULT FALSE,
    CHECK (investor_enterprise_id <> target_enterprise_id)
);
COMMENT ON TABLE t_investment IS '对外投资 · 对应 :EnterpriseOutboundInvestment · 服务 Q018';

-- =============================================================================
-- 9. 担保关系
-- =============================================================================
CREATE TABLE t_guarantee (
    id                          BIGSERIAL       PRIMARY KEY,
    guarantor_enterprise_id     VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    guaranteed_enterprise_id    VARCHAR(32)     NOT NULL REFERENCES t_enterprise_basic(id),
    guarantee_amount            NUMERIC(18, 2),
    guarantee_date              DATE,
    guarantee_type              VARCHAR(64),
    contract_no                 VARCHAR(128),
    CHECK (guarantor_enterprise_id <> guaranteed_enterprise_id)
);
COMMENT ON TABLE t_guarantee IS '担保关系 · 对应 :GuaranteeInfo · 服务 Q030（担保交叉网络查询）';

COMMIT;

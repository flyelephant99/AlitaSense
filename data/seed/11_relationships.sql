-- =============================================================================
-- AlitaSense · M1.05 Seed · 关系数据（股东 + 投资 + 担保）
-- =============================================================================
-- 关键 fixture：
--   Q025 / Q027 — 蓝象 → 蓝象控股 (67%) → 蓝象集团 (51%) → 蓝海控股 (80%) [3 跳最大持股链]
--   Q028 / Q026 — "韩信资本" 同时持有蓝象 + 阿里巴巴(中国) → 共同股东 + 2-跳路径
--   Q029 — t_investment 中环路：E001 → E070 → E071 → E072 → E001
--   Q030 — t_guarantee 中蓝象 vs 阿里子公司双向担保
-- =============================================================================

BEGIN;

-- =============================================================================
-- 1. 股东（t_shareholder）——命名实体的精确数据
-- =============================================================================

-- ─── 蓝象 (E001) 股东：4 当前 + 1 历史 ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E001', 'E002', '蓝象控股有限公司', '企业法人', 0.6700, 33500000.00, 33500000.00, FALSE, '2024-01-15'),
('E001', NULL,  '赵明',              '自然人',   0.1800,  9000000.00,  9000000.00, FALSE, '2024-01-15'),
('E001', NULL,  '李华',              '自然人',   0.1500,  7500000.00,  7500000.00, FALSE, '2024-01-15'),
-- Q028/Q026 共同股东 fixture
('E001', NULL,  '韩信资本',          '企业法人', 0.0000,        0.00,        0.00, FALSE, '2024-01-15'),
-- 历史股东（is_history=TRUE，服务 Q016 过滤）
('E001', NULL,  '孙强',              '自然人',   0.2000, 10000000.00, 10000000.00, TRUE,  '2018-06-01');

-- ─── 蓝象控股 (E002) 股东 ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E002', 'E003', '蓝象集团有限公司', '企业法人', 0.5100, 102000000.00, 102000000.00, FALSE, '2023-09-01'),
('E002', NULL,  '钱总',              '自然人',   0.4900,  98000000.00,  98000000.00, FALSE, '2023-09-01');

-- ─── 蓝象集团 (E003) 股东 ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E003', 'E004', '蓝海控股集团有限公司', '企业法人', 0.8000, 800000000.00, 800000000.00, FALSE, '2020-05-01'),
('E003', NULL,  '浙江省国有资产监督管理委员会', '机关法人', 0.2000, 200000000.00, 200000000.00, FALSE, '2020-05-01');

-- ─── 蓝海控股 (E004) — 顶级，创始人持股 ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E004', NULL, '蓝总', '自然人', 0.6000, 3000000000.00, 3000000000.00, FALSE, '1998-08-20'),
('E004', NULL, '蓝小',  '自然人', 0.4000, 2000000000.00, 2000000000.00, FALSE, '1998-08-20');

-- ─── 蓝象子公司股东（E010, E011, E012, E005, E006）─── 都由蓝象 E001 持有
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E005', 'E001', '蓝象智能科技有限公司', '企业法人', 1.0000, 30000000.00, 30000000.00, FALSE, '2019-11-05'),
('E006', 'E001', '蓝象智能科技有限公司', '企业法人', 1.0000, 80000000.00, 80000000.00, FALSE, '2020-04-22'),
('E010', 'E001', '蓝象智能科技有限公司', '企业法人', 1.0000, 20000000.00, 20000000.00, FALSE, '2018-09-10'),
('E011', 'E001', '蓝象智能科技有限公司', '企业法人', 0.8000, 80000000.00, 80000000.00, FALSE, '2019-02-18'),
('E011', NULL,   '深圳投资人 X',         '自然人',   0.2000, 20000000.00, 20000000.00, FALSE, '2019-02-18'),
('E012', 'E001', '蓝象智能科技有限公司', '企业法人', 0.6000, 360000000.00, 360000000.00, FALSE, '2017-05-08'),
('E012', NULL,   '公众股东',             '其他',     0.4000, 240000000.00, 240000000.00, FALSE, '2021-12-01');

-- ─── 阿里巴巴(中国) (E020) 股东（含韩信资本作 Q028 锚点） ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E020', 'E021', '阿里巴巴集团控股有限公司', '企业法人', 0.9990, 3996000000.00, 3996000000.00, FALSE, '2023-12-01'),
('E020', NULL,   '韩信资本',                '企业法人', 0.0010,    4000000.00,    4000000.00, FALSE, '2023-12-01');

-- ─── 阿里巴巴集团控股 (E021) 股东 ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E021', NULL, '软银集团 (SoftBank Group Corp.)', '企业法人', 0.2400, 1920000000.00, 1920000000.00, FALSE, '2023-09-01'),
('E021', NULL, '马云',   '自然人', 0.0480, 384000000.00, 384000000.00, FALSE, '2023-09-01'),
('E021', NULL, '蔡崇信', '自然人', 0.0140, 112000000.00, 112000000.00, FALSE, '2023-09-01'),
('E021', NULL, '公众股东', '其他', 0.6980, 5584000000.00, 5584000000.00, FALSE, '2023-09-01');

-- ─── 阿里云 (E022) ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E022', 'E021', '阿里巴巴集团控股有限公司', '企业法人', 1.0000, 1000000000.00, 1000000000.00, FALSE, '2023-09-01');

-- ─── 蚂蚁集团 (E030) ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E030', 'E021', '阿里巴巴集团控股有限公司', '企业法人', 0.3300, 11550363000.00, 11550363000.00, FALSE, '2023-12-01'),
('E030', NULL,   '杭州君瀚股权投资合伙企业', '企业法人', 0.3000, 10500330000.00, 10500330000.00, FALSE, '2023-12-01'),
('E030', NULL,   '杭州君澳股权投资合伙企业', '企业法人', 0.2100,  7350231000.00,  7350231000.00, FALSE, '2023-12-01'),
('E030', NULL,   '公众股东',                '其他',     0.1600,  5600176000.00,  5600176000.00, FALSE, '2023-12-01');

-- ─── 浙江天猫技术 (E031) ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E031', 'E020', '阿里巴巴(中国)有限公司', '企业法人', 1.0000, 250000000.00, 250000000.00, FALSE, '2023-12-01');

-- ─── 字节跳动 (E040) ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E040', 'E041', '字节跳动有限公司', '企业法人', 1.0000, 5390000.00, 5390000.00, FALSE, '2023-08-01');

INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E041', NULL, '张一鸣',   '自然人',   0.5000, 50000000.00, 50000000.00, FALSE, '2023-08-01'),
('E041', NULL, '韩尚佑',   '自然人',   0.0050,   500000.00,   500000.00, FALSE, '2024-04-01'),
('E041', NULL, '员工持股',  '其他',    0.4950, 49500000.00, 49500000.00, FALSE, '2023-08-01'),
('E042', 'E041', '字节跳动有限公司', '企业法人', 1.0000, 200000000.00, 200000000.00, FALSE, '2023-08-01'),
('E043', 'E040', '北京字节跳动科技有限公司', '企业法人', 1.0000, 80000000.00, 80000000.00, FALSE, '2023-08-01');

-- ─── 华为生态 (E050, E051) ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E050', NULL, '华为投资控股工会委员会', '机关法人', 0.9899, 39893900000.00, 39893900000.00, FALSE, '2023-12-01'),
('E050', NULL, '任正非',                 '自然人',   0.0101,   406100000.00,   406100000.00, FALSE, '2023-12-01'),
('E051', 'E050', '华为投资控股有限公司',  '企业法人', 1.0000,  7700000000.00,  7700000000.00, FALSE, '2023-12-01');

-- ─── 比亚迪生态 (E060-E063) ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
-- 比亚迪股份 (E060): top 3 + 散户（Q022 服务点）
('E060', 'E061', '比亚迪集团有限公司', '企业法人', 0.1832, 533295200.00, 533295200.00, FALSE, '2024-03-31'),
('E060', NULL,   '王传福',             '自然人',   0.1764, 513380400.00, 513380400.00, FALSE, '2024-03-31'),
('E060', NULL,   '吕向阳',             '自然人',   0.0877, 255294700.00, 255294700.00, FALSE, '2024-03-31'),
('E060', 'E063', '吕向阳投资管理有限公司', '企业法人', 0.0400, 116440000.00, 116440000.00, FALSE, '2024-03-31'),
('E060', NULL,   '香港中央结算有限公司',  '企业法人', 0.1100, 320210000.00, 320210000.00, FALSE, '2024-03-31'),
('E060', NULL,   '公众股东',             '其他',     0.4027, 1172339700.00, 1172339700.00, FALSE, '2024-03-31'),
-- 比亚迪集团 (E061)
('E061', NULL, '王传福', '自然人', 1.0000, 500000000.00, 500000000.00, FALSE, '2008-05-12'),
('E062', 'E060', '比亚迪股份有限公司', '企业法人', 1.0000, 1200000000.00, 1200000000.00, FALSE, '2003-01-20'),
('E063', NULL, '吕向阳', '自然人', 1.0000, 300000000.00, 300000000.00, FALSE, '2002-11-30');

-- ─── Q029 循环 fixture 三家本身的股东（让它们看起来正常） ───
INSERT INTO t_shareholder
  (child_enterprise_id, parent_enterprise_id, shareholder_name, shareholder_kind,
   share_ratio, subscribed_capital, paid_capital, is_history, last_update_date)
VALUES
('E070', NULL, '陈一', '自然人', 0.6000, 30000000.00, 30000000.00, FALSE, '2017-08-08'),
('E070', NULL, '陈二', '自然人', 0.4000, 20000000.00, 20000000.00, FALSE, '2017-08-08'),
('E071', NULL, '陈二', '自然人', 0.7000, 28000000.00, 28000000.00, FALSE, '2018-03-15'),
('E071', NULL, '陈三', '自然人', 0.3000, 12000000.00, 12000000.00, FALSE, '2018-03-15'),
('E072', NULL, '陈三', '自然人', 0.5500, 16500000.00, 16500000.00, FALSE, '2019-06-25'),
('E072', NULL, '陈一', '自然人', 0.4500, 13500000.00, 13500000.00, FALSE, '2019-06-25');

-- =============================================================================
-- 2. 生成 tail 企业的股东（保证 ≥ 500 总数 + 真实分布）
-- =============================================================================
-- 每家企业 2-3 个股东；总数 = 200 × 2~3 ≈ 500，加上面的 ~70 命名行 → ≥ 570 行
DO $$
DECLARE
    i INTEGER;
    n_holders INTEGER;
    j INTEGER;
    ratio NUMERIC;
    remaining NUMERIC;
BEGIN
    FOR i IN 100..299 LOOP
        n_holders := 2 + (i % 2);   -- 2 或 3
        remaining := 1.0;
        FOR j IN 1..n_holders LOOP
            IF j = n_holders THEN
                ratio := remaining;
            ELSE
                ratio := ROUND((0.3 + (((i * j) % 50) * 0.01))::numeric, 4);
                IF ratio > remaining - 0.01 THEN ratio := remaining * 0.7; END IF;
                remaining := remaining - ratio;
            END IF;
            INSERT INTO t_shareholder
              (child_enterprise_id, shareholder_name, shareholder_kind, share_ratio,
               subscribed_capital, paid_capital, is_history, last_update_date)
            VALUES
              ('E' || LPAD(i::text, 3, '0'),
               '股东' || j || '_' || (i % 50),
               (ARRAY['企业法人','自然人','机关法人','其他']::shareholder_type[])[1 + (j % 4)],
               ratio,
               ratio * 10000000,
               ratio * 9000000,
               i % 20 = 0 AND j = n_holders,   -- 5% history 比例
               '2022-01-01'::date + ((i + j) * 5)::int);
        END LOOP;
    END LOOP;
END $$;

-- =============================================================================
-- 3. 对外投资（t_investment）
-- =============================================================================

-- ─── 蓝象 (E001) 对外投资：6 家投资 + 1 家 IPO（Q018 服务） ───
INSERT INTO t_investment
  (investor_enterprise_id, target_enterprise_id, invest_amount, invest_date, share_ratio, target_is_ipo)
VALUES
('E001', 'E005',  30000000.00, '2019-11-05', 1.0000, FALSE),
('E001', 'E006',  80000000.00, '2020-04-22', 1.0000, FALSE),
('E001', 'E010',  20000000.00, '2018-09-10', 1.0000, FALSE),
('E001', 'E011',  80000000.00, '2019-02-18', 0.8000, FALSE),
('E001', 'E012', 360000000.00, '2017-05-08', 0.6000, TRUE),    -- IPO 子公司
('E001', 'E070',   5000000.00, '2022-03-10', 0.1000, FALSE),    -- Q029 cycle entry
('E001', 'E090',   2000000.00, '2021-06-15', 0.1000, FALSE);    -- 联盟参股

-- ─── Q029 循环 fixture ─── E001 → E070 → E071 → E072 → E001
INSERT INTO t_investment
  (investor_enterprise_id, target_enterprise_id, invest_amount, invest_date, share_ratio, target_is_ipo)
VALUES
('E070', 'E071', 6000000.00, '2022-08-20', 0.1500, FALSE),
('E071', 'E072', 3600000.00, '2023-01-12', 0.1200, FALSE),
('E072', 'E001', 2500000.00, '2023-09-30', 0.0500, FALSE);   -- ⭐ closes the cycle

-- ─── 阿里巴巴(中国) (E020) 对外投资 ───
INSERT INTO t_investment
  (investor_enterprise_id, target_enterprise_id, invest_amount, invest_date, share_ratio, target_is_ipo)
VALUES
('E020', 'E031', 250000000.00, '2010-12-08', 1.0000, FALSE),
('E020', 'E022',  500000000.00, '2009-09-10', 0.5000, FALSE);

-- ─── 比亚迪股份 (E060) 对外投资 ───
INSERT INTO t_investment
  (investor_enterprise_id, target_enterprise_id, invest_amount, invest_date, share_ratio, target_is_ipo)
VALUES
('E060', 'E062', 1200000000.00, '2003-01-20', 1.0000, FALSE);

-- ─── 字节 (E040) 对外投资 ───
INSERT INTO t_investment
  (investor_enterprise_id, target_enterprise_id, invest_amount, invest_date, share_ratio, target_is_ipo)
VALUES
('E040', 'E043', 80000000.00, '2019-04-22', 1.0000, FALSE);

-- =============================================================================
-- 4. 担保关系（t_guarantee）—— Q030 担保交叉 fixture
-- =============================================================================
INSERT INTO t_guarantee
  (guarantor_enterprise_id, guaranteed_enterprise_id, guarantee_amount, guarantee_date, guarantee_type, contract_no)
VALUES
-- ⭐ Q030 cross：蓝象 ↔ 阿里子公司双向担保
('E001', 'E031', 50000000.00, '2023-04-15', '一般保证', 'GTE-2023-001'),    -- 蓝象 → 阿里子
('E020', 'E010', 30000000.00, '2023-07-20', '连带责任保证', 'GTE-2023-002'),-- 阿里 → 蓝象子
-- 蓝象其他担保
('E001', 'E090', 5000000.00, '2022-12-01', '一般保证', 'GTE-2022-010'),
-- 比亚迪担保子公司
('E060', 'E062', 200000000.00, '2024-01-10', '连带责任保证', 'GTE-2024-001'),
-- 阿里集团担保
('E021', 'E020', 1000000000.00, '2023-06-30', '连带责任保证', 'GTE-2023-100');

COMMIT;

-- 输出统计
SELECT '✓ relationships seeded' AS status,
       (SELECT count(*) FROM t_shareholder)  AS shareholders,
       (SELECT count(*) FROM t_investment)   AS investments,
       (SELECT count(*) FROM t_guarantee)    AS guarantees;

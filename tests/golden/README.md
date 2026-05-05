# Golden Test Set - 工商域智能问数 30 题

本目录存放 v1 验收所需的 **30 条端到端正确率基线题**，由用户提供并完成正确答案标注。

## 验收硬指标

> 30 题端到端正确率 **≥ 80%**（即至少 24 题通过）

## 分档分布

| 档位 | 题数 | 分布 |
|---|---|---|
| 入门档 (basic) | 15 | 单实体单条件查询 |
| 进阶档 (intermediate) | 9 | 含本体类层级、条件过滤 |
| 高阶档 (advanced) | 6 | 含多跳穿透、图推理 |

---

## 30 道测试题 (JSONL 格式)

{"id": "Q001", "tier": "basic", "question": "蓝象的统一社会信用代码、注册号、组织机构代码分别是什么?", "expected_columns": ["credit_code", "registration_number", "organization_code"], "notes": "单实体基础属性查询"}
{"id": "Q002", "tier": "basic", "question": "蓝象的注册资本、实收资金分别是多少?货币代码是什么?", "expected_columns": ["registered_capital", "paid_in_capital", "currency_code"], "notes": "单实体数值属性查询"}
{"id": "Q003", "tier": "basic", "question": "蓝象的法定代表人是谁?其法定代表人类型是自然人还是法人?", "expected_columns": ["legal_representative", "legal_representative_type"], "notes": "单实体属性查询"}
{"id": "Q004", "tier": "basic", "question": "蓝象的成立日期是哪天?距今(2026年5月)成立了多少年?", "expected_columns": ["establishment_date", "years_since_establishment"], "notes": "日期计算"}
{"id": "Q005", "tier": "basic", "question": "蓝象当前的企业状态是什么?(在营/吊销/注销/迁出)", "expected_columns": ["enterprise_status"], "notes": "单实体状态查询"}
{"id": "Q006", "tier": "basic", "question": "蓝象的经营范围具体包含哪些业务?是否包含\"投资管理\"\"咨询服务\"两类?", "expected_columns": ["business_scope"], "notes": "文本匹配查询"}
{"id": "Q007", "tier": "basic", "question": "蓝象的从业人数(employee_cnt)是多少?", "expected_columns": ["employee_cnt"], "notes": "单实体数值查询"}
{"id": "Q008", "tier": "basic", "question": "蓝象登记机关是哪个?所在区域代码对应哪个区/县?", "expected_columns": ["registration_authority", "area_code"], "notes": "单实体地理信息查询"}
{"id": "Q009", "tier": "basic", "question": "阿里巴巴(中国)有限公司的注册资本、实收资金、注册地址区域代码分别是?", "expected_columns": ["registered_capital", "paid_in_capital", "area_code"], "notes": "其他企业基础属性"}
{"id": "Q010", "tier": "basic", "question": "字节跳动(北京字节跳动科技有限公司)成立于哪一年?当前法定代表人是谁?", "expected_columns": ["establishment_year", "legal_representative"], "notes": "其他企业基础属性"}
{"id": "Q011", "tier": "basic", "question": "华为投资控股有限公司当前的从业人数是多少?", "expected_columns": ["employee_cnt"], "notes": "其他企业基础属性"}
{"id": "Q012", "tier": "basic", "question": "蓝象历史上是否被行政处罚过?共有几次?最近一次是什么时候?", "expected_columns": ["punishment_count", "latest_punishment_date"], "notes": "历史统计查询"}
{"id": "Q013", "tier": "basic", "question": "蓝象作为投标方参与了多少个项目?其中中标了多少个?", "expected_columns": ["total_bids", "won_bids", "win_rate"], "notes": "招投标统计"}
{"id": "Q014", "tier": "basic", "question": "蓝象历史上发生过多少轮融资?最近一轮的轮次、日期、投资金额分别是?", "expected_columns": ["financing_round_count", "latest_round", "latest_date", "latest_amount"], "notes": "融资历史查询"}
{"id": "Q015", "tier": "basic", "question": "蓝象的现任董事会、监事会成员各有几位?分别是谁、什么职务?", "expected_columns": ["board_members", "supervisor_members", "positions"], "notes": "高管信息查询"}
{"id": "Q016", "tier": "intermediate", "question": "蓝象当前有多少个有效股东?(过滤is_history=1的历史股东)", "expected_columns": ["current_shareholders", "shareholder_count"], "notes": "条件过滤查询"}
{"id": "Q017", "tier": "intermediate", "question": "蓝象的最大股东是谁?持股比例多少?", "expected_columns": ["max_shareholder", "share_ratio"], "notes": "聚合排序查询"}
{"id": "Q018", "tier": "intermediate", "question": "蓝象对外投资了多少家企业?其中已上市的有几家?", "expected_columns": ["total_investments", "ipo_investments"], "notes": "跨表关联+条件统计"}
{"id": "Q019", "tier": "intermediate", "question": "蓝象的股东类型构成如何?(企业法人/自然人/机关法人/其他)各占多少?", "expected_columns": ["shareholder_type", "type_count", "type_ratio"], "notes": "分组聚合统计"}
{"id": "Q020", "tier": "intermediate", "question": "蓝象被行政处罚中,处罚金额(punish_amount)最高的是哪一起?违法事实是什么?", "expected_columns": ["max_punishment", "illegal_fact"], "notes": "排序+文本查询"}
{"id": "Q021", "tier": "intermediate", "question": "蓝象历年中标金额最大的项目是什么?项目编号、概要?", "expected_columns": ["project_name", "project_code", "bid_amount"], "notes": "排序查询"}
{"id": "Q022", "tier": "intermediate", "question": "比亚迪股份有限公司当前(非历史)股东中,持股比例最高的前3名是谁?", "expected_columns": ["top3_shareholders", "share_ratios"], "notes": "其他企业股东排序"}
{"id": "Q023", "tier": "intermediate", "question": "杭州市在营企业总数是多少?", "expected_columns": ["hangzhou_active_company_count"], "notes": "地理统计查询"}
{"id": "Q024", "tier": "intermediate", "question": "全国注册资本超过10亿元的企业,前5大省份分布如何?", "expected_columns": ["top5_provinces", "company_counts"], "notes": "跨省统计"}
{"id": "Q025", "tier": "advanced", "question": "蓝象向上穿透到顶层的最终控股母公司是谁?(沿最大持股链向上)", "expected_columns": ["ultimate_parent", "share_chain"], "notes": "股东穿透-多跳查询"}
{"id": "Q026", "tier": "advanced", "question": "蓝象到阿里巴巴(中国)有限公司之间最短的股权路径是几跳?路径上的中间企业是哪些?", "expected_columns": ["path_length", "intermediate_companies"], "notes": "图路径查询-多跳"}
{"id": "Q027", "tier": "advanced", "question": "蓝象的二级股东(股东的股东)有哪些?", "expected_columns": ["second_tier_shareholders"], "notes": "二级穿透"}
{"id": "Q028", "tier": "advanced", "question": "蓝象与阿里巴巴之间是否存在共同股东?如有,该共同股东在两家分别持股多少?", "expected_columns": ["common_shareholder", "share_at_blueelephant", "share_at_alibaba"], "notes": "跨企业关联查询"}
{"id": "Q029", "tier": "advanced", "question": "蓝象对外投资网络中是否存在循环持股?如有,环路上是哪些企业?", "expected_columns": ["circular_shareholding", "cycle_companies"], "notes": "循环检测-图模式"}
{"id": "Q030", "tier": "advanced", "question": "蓝象和阿里之间在担保关系上是否有交叉?(任一方为对方或对方子公司担保过)", "expected_columns": ["guarantee_cross", "guarantee_records"], "notes": "担保网络跨关系查询"}

---

## 评分标准

对每题答复打档:

- **A 正确并附证据** —— 答案对 + 引用具体节点/边/字段(企业ID、关系记录、表名)。
- **B 答案对但无证据** —— 数字/结论对,但没有引用图谱路径,无法溯源。
- **C 错误或幻觉** —— 答案错,或编造了不存在的实体/关系。

> **核心评估目标**:验证Agent在面对不同难度题目时，能否正确理解查询语义、生成正确的SPARKQL查询、返回准确结果。

---

## 运行测试

```bash
cd apps/agent
uv run pytest tests/golden/ -v --report=html
```

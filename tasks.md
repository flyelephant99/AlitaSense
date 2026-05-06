# Tasks: AlitaSense v1 — Phase 3

> **状态：** Draft v1.0 — 等待 Review
> **输入：** `plan.md` v1.1（M1 + M2 + M3）
> **粒度：** 每任务 ≤ 5 文件改动 · 单次 focused session 可完成 · 显式 Acceptance + Verify
> **总数：** 40 个 (M1: 18 · M2: 14 · M3: 8)
> **排序：** 严格按依赖 DAG；同层任务可并行

---

## 任务格式

```
### TASK <id> — <一句话描述>
- Component  : 来自 plan.md 的组件代码
- Milestone  : M1 / M2 / M3
- Depends on : 前置任务 ID 列表
- Files (≤5) : 将改动的文件
- Acceptance : 完成判据（≤ 3 条）
- Verify     : 自动/手动验证命令或步骤
- Effort     : XS (≤2h) / S (≤4h) / M (≤1d) / L (≤2d)
```

---

# 🟢 M1 — 端到端骨架（无 OBAC）

> 目标：用户在 UI 提一个最简单的问题，能拿到正确结果。

### TASK M1.01 — Repo Scaffold + 工具链
- **Component  :** F1
- **Milestone  :** M1
- **Depends on :** —
- **Files :** `pyproject.toml` (root) · `apps/agent/pyproject.toml` · `apps/web/package.json` · `Makefile` · `.gitignore`
- **Acceptance :**
  - `uv sync` 在 `apps/agent` 无错误
  - `pnpm install` 在 `apps/web` 无错误
  - Ruff + mypy strict + Black 配置就位
- **Verify :** `make lint` 全绿
- **Effort :** S

### TASK M1.02 — Docker Compose 骨架
- **Component  :** F2
- **Milestone  :** M1
- **Depends on :** M1.01
- **Files :** `docker-compose.yml` · `apps/ontop/Dockerfile` (薄封装) · `apps/ontop/jdbc/postgresql-42.7.x.jar` · `.env.example`
- **Acceptance :**
  - 4 服务（pg, ontop, agent, web）启动健康
  - PG `pg_isready` 通过；Ontop `:8080/health` 200；Agent `:8800/health` 200
  - **Ontop 用官方镜像 `ontop/ontop:5.1.3`，禁止源码 build**（spec §12.1）
- **Verify :** `docker compose up -d --wait && curl localhost:8080/health localhost:8800/health`
- **Effort :** S

### TASK M1.03 — Input File Verify
- **Component  :** F3
- **Milestone  :** M1
- **Depends on :** M1.01
- **Files :** `apps/agent/src/alita_sense/ontology/loader.py` · `apps/agent/src/alita_sense/obac/yaml_loader.py` · `apps/agent/scripts/verify_inputs.py`
- **Acceptance :**
  - 读 `tests/蓝象工商数据0503.ttl` 经 rdflib 解析无错
  - 读 `tests/obac_predicate_functions_builtin_v3.yaml` 经 PyYAML 解析无错
  - 输出文件清单 + 顶层节点统计报告
- **Verify :** `uv run python scripts/verify_inputs.py` 输出非零三元组与谓词数
- **Effort :** XS

### TASK M1.04 — PG Schema (工商域基础表)
- **Component  :** L1.1.a
- **Milestone  :** M1
- **Depends on :** M1.02
- **Files :** `data/seed/01_schema.sql` · `data/seed/02_indexes.sql` · `apps/agent/scripts/init_db.sh`
- **Acceptance :**
  - `t_enterprise_basic` `t_shareholder` `t_legal_rep` `t_punishment` `t_bid` `t_financing` `t_board_member` `t_investment` `t_guarantee` 9 张核心表
  - 关键外键 + 索引建好（`idx_enterprise_name`、`idx_shareholder_child`）
- **Verify :** `psql -c "\dt"` 9 张表 + `\di` 索引列表
- **Effort :** M

### TASK M1.05 — PG Seed Data (覆盖 30 题域)
- **Component  :** L1.1.b
- **Milestone  :** M1
- **Depends on :** M1.04
- **Files :** `data/seed/10_companies.sql` · `data/seed/11_shareholders.sql` · `data/seed/12_executives_punishments_bids.sql` · `data/seed/13_fixtures_q029_q030.sql`
- **Acceptance :**
  - 蓝象 / 阿里巴巴 / 字节跳动 / 比亚迪 / 华为 5 家具体公司 + 各自 3-5 层股东链
  - **Q029 循环持股 fixture**：构造一个 A→B→C→A 的 3 节点环
  - **Q030 担保交叉 fixture**：构造蓝象与阿里子公司间的双向担保
  - ≥ 200 条企业，≥ 500 条股东关系
- **Verify :** `psql -f scripts/golden_fixtures_check.sql`（每题对应 1 个最小判定 SQL）
- **Effort :** L

### TASK M1.06 — OWL TBox Parser
- **Component  :** L1.2.a
- **Milestone  :** M1
- **Depends on :** M1.03
- **Files :** `apps/agent/src/alita_sense/ontology/loader.py` · `apps/agent/src/alita_sense/ontology/model.py`
- **Acceptance :**
  - 解析 TTL → 内部数据模型：Class / ObjectProperty / DataProperty + 类层级、域、值域
  - 类层级闭包计算（用于 schema summarizer）
- **Verify :** `pytest tests/unit/test_ontology_loader.py` 覆盖蓝象 TBox 解析
- **Effort :** M

### TASK M1.07 — OWL 2 QL Profile Validator + Stripper
- **Component  :** L1.2.b
- **Milestone  :** M1
- **Depends on :** M1.06
- **Files :** `apps/agent/src/alita_sense/ontology/profile_qa.py` · `apps/agent/tests/unit/test_profile_qa.py`
- **Acceptance :**
  - 检测并 WARN log：`owl:FunctionalProperty`、`owl:TransitiveProperty`、`owl:cardinality`、`owl:hasValue`、`owl:unionOf`
  - 强制剥离非 QL axiom；产出剥离清单（structured log）
- **Verify :** `pytest tests/unit/test_profile_qa.py` 含蓝象 TBox 实测；预期 inheritsRole 等被剥离
- **Effort :** M

### TASK M1.08 — R2RML 用户映射接管
- **Component  :** L1.3.a
- **Milestone  :** M1
- **Depends on :** M1.06, M1.04
- **Files :** `ontology/mappings/lanxiang_business.ttl` · `apps/ontop/mapping.obda` · `apps/ontop/Makefile-syncmappings`
- **Acceptance :**
  - 接管用户 TTL 中的 R2RML（若有）；缺失则手写 9 张表的核心 mapping
  - `make sync-ontology` 完成 `tests/` → `ontology/mappings/` 的复制
- **Verify :** Ontop 启动时无 mapping 错误；`/ontology/info` 能列出加载的 mapping rules
- **Effort :** M

### TASK M1.09 — Ontop Config + Boot
- **Component  :** L1.5
- **Milestone  :** M1
- **Depends on :** M1.07, M1.08
- **Files :** `apps/ontop/ontop.properties` · `apps/ontop/jdbc.properties` · `docker-compose.yml` (volume 挂载补全)
- **Acceptance :**
  - Ontop 启动时同时加载 TBox + mapping + JDBC 配置
  - SPARQL endpoint `:8080/sparql` 接受简单 `SELECT * WHERE { ?s a lx:Enterprise } LIMIT 1` 返回 1 行
- **Verify :** `curl -X POST localhost:8080/sparql --data-urlencode "query=SELECT ?s WHERE { ?s a <http://lanxiang.com/ore/ontology#Enterprise> } LIMIT 1"`
- **Effort :** M

### TASK M1.10 — LLMProvider 抽象 + OpenAIProvider
- **Component  :** L2.1
- **Milestone  :** M1
- **Depends on :** M1.01
- **Files :** `apps/agent/src/alita_sense/llm/provider.py` (Protocol) · `apps/agent/src/alita_sense/llm/openai_provider.py` · `apps/agent/src/alita_sense/llm/__init__.py`
- **Acceptance :**
  - `LLMProvider` Protocol 含 `generate_sparql` + `generate_clarification` 方法
  - `OpenAIProvider` 实现两方法，调 GPT 5.4
  - env 切换 `LLM_PROVIDER=openai`；其他 provider (`anthropic`/`tongyi`/`deepseek`) 留 stub + NotImplementedError
- **Verify :** `pytest tests/unit/test_llm_provider.py` 用 mock OpenAI 客户端
- **Effort :** S

### TASK M1.11 — Schema Summarizer
- **Component  :** L2.2
- **Milestone  :** M1
- **Depends on :** M1.06
- **Files :** `apps/agent/src/alita_sense/ontology/summarizer.py` · `apps/agent/tests/unit/test_summarizer.py`
- **Acceptance :**
  - TBox → 紧凑 prompt 摘要 (≤ 2000 tokens)，含类层级 + 关键属性 + 派生属性
  - 派生属性带"虚拟"标记 (LLM 知道这是 derived，不是 1-跳关系)
- **Verify :** `pytest`；snapshot 比对蓝象 TBox 的输出
- **Effort :** S

### TASK M1.12 — Few-shot Library v1
- **Component  :** L2.3
- **Milestone  :** M1
- **Depends on :** M1.11
- **Files :** `ontology/examples/business/basic_attr.jsonl` · `ontology/examples/business/multihop.jsonl` · `apps/agent/src/alita_sense/llm/fewshot.py`
- **Acceptance :**
  - 3-5 条 NL→SPARQL 示例（覆盖 basic 属性查询 + 多跳 + 聚合各 1）
  - Loader 能按意图类型筛选示例
- **Verify :** `pytest tests/unit/test_fewshot.py`
- **Effort :** S

### TASK M1.13 — SPARQL Generator
- **Component  :** L2.4
- **Milestone  :** M1
- **Depends on :** M1.10, M1.11, M1.12
- **Files :** `apps/agent/src/alita_sense/sparql/generator.py` · `apps/agent/src/alita_sense/sparql/prompt_template.py`
- **Acceptance :**
  - 输入 NL 问题 → 输出 SPARQL 字符串
  - prompt 包含 schema summary + few-shot examples
  - 输出经基础正则校验为 PREFIX/SELECT/WHERE 结构
- **Verify :** 端到端调用真实 GPT 5.4，5 个手测题中至少 4 个生成可解析 SPARQL
- **Effort :** M

### TASK M1.14 — SPARQL Validator
- **Component  :** L2.5
- **Milestone  :** M1
- **Depends on :** M1.06
- **Files :** `apps/agent/src/alita_sense/sparql/validator.py` · `apps/agent/tests/unit/test_validator.py`
- **Acceptance :**
  - 调用 rdflib SPARQL parser 做语法校验
  - 校验所有 IRI 在 TBox 词表内
  - 校验通过/不通过两类返回，带具体错误位置
- **Verify :** `pytest`；至少 3 个正例 + 3 个反例
- **Effort :** S

### TASK M1.15 — Query Pipeline (无 OBAC) Skeleton
- **Component  :** L4.1.a
- **Milestone  :** M1
- **Depends on :** M1.13, M1.14, M1.09
- **Files :** `apps/agent/src/alita_sense/pipeline/query.py` · `apps/agent/src/alita_sense/ontop_client/client.py`
- **Acceptance :**
  - 流程：NL → generate → validate → Ontop POST → result
  - 每步有结构化日志（为 M3 思维链打基础）
  - 异常时给 502/422 类型化错误
- **Verify :** Python 内函数调用：1 题端到端跑通返回结果集
- **Effort :** M

### TASK M1.16 — FastAPI /chat /health
- **Component  :** L4.3.a
- **Milestone  :** M1
- **Depends on :** M1.15
- **Files :** `apps/agent/src/alita_sense/api/main.py` · `apps/agent/src/alita_sense/api/schemas.py`
- **Acceptance :**
  - `POST /chat { question }` → `{ answer, table, sparql, sql, chain[] }`
  - `GET /health` → `{ status, ontop, llm, db }`
  - OpenAPI 文档自动生成
- **Verify :** `curl -X POST localhost:8800/chat -d '{"question":"..."}'`
- **Effort :** S

### TASK M1.17 — Next.js Scaffold + Mockup CSS 移植
- **Component  :** U1
- **Milestone  :** M1
- **Depends on :** M1.01
- **Files :** `apps/web/app/layout.tsx` · `apps/web/app/page.tsx` · `apps/web/app/globals.css` · `apps/web/tailwind.config.ts` · `apps/web/lib/theme.ts`
- **Acceptance :**
  - 移植 `mockups/ui_v1.html` 的 design tokens 到 Tailwind config + CSS variables
  - 暗/亮主题切换工作
  - 左侧栏 + 顶栏 + 中心 chat 容器骨架
- **Verify :** `pnpm dev` 打开 :3030 看到与 mockup 视觉一致
- **Effort :** M

### TASK M1.18 — Chat Component + Result Table
- **Component  :** U2 + U4.a
- **Milestone  :** M1
- **Depends on :** M1.17, M1.16
- **Files :** `apps/web/components/Chat.tsx` · `apps/web/components/MessageBubble.tsx` · `apps/web/components/ResultTable.tsx` · `apps/web/lib/api.ts`
- **Acceptance :**
  - 输入框 → POST `/chat` → 渲染消息流
  - Agent 回答带"答案"Tab + 结果表
  - 思维链 Tab 占位（M3 才填实数据）
- **Verify :** 浏览器端到端：输入"蓝象注册资本是多少"，看到表格
- **Effort :** M

### 🎯 M1 验收 (M1.19)
- 上述 18 个任务全部完成
- 任意 1 个手挑 basic 题端到端 < 3s 拿到结果
- TBox profile 校验报告输出（即使 0 个非 QL axiom）
- `make demo` 一键跑通

---

# 🟡 M2 — OBAC 注入 + 派生属性

> 目标：同一题在不同用户下结果不同；多跳穿透能查到最终受益人。

### TASK M2.01 — OBAC 派生视图（角色/部门闭包）
- **Component  :** L1.4.b
- **Milestone  :** M2
- **Depends on :** M1.05
- **Files :** `data/seed/20_views_obac_closure.sql`
- **Acceptance :** `v_role_closure` (Transitive `inheritsRole` 替代) · `v_dept_closure` · `v_belongs_to_org`，每个含 depth 列
- **Verify :** `psql -c "SELECT * FROM v_role_closure WHERE role_id = 'r_finance_viewer'"` 返回闭包链
- **Effort :** M

### TASK M2.02 — 穿透路径视图（Q025/Q026/Q027）
- **Component  :** L1.4.c + L1.4.d
- **Milestone  :** M2
- **Depends on :** M1.05
- **Files :** `data/seed/21_views_shareholder_paths.sql`
- **Acceptance :**
  - `v_shareholder_path_up` (子→父，含 max-ratio 标记) → 服务 Q025/Q027
  - `v_shareholder_path_between` (双源 BFS，含 cycle guard) → 服务 Q026
- **Verify :** 蓝象 fixture 上 Q025 SQL 返回 4 节点路径
- **Effort :** L

### TASK M2.03 — 共同股东视图（Q028）
- **Component  :** L1.4.e
- **Milestone  :** M2
- **Depends on :** M1.05
- **Files :** `data/seed/22_views_common_shareholders.sql`
- **Acceptance :** `v_common_shareholders(co1, co2, shareholder, ratio1, ratio2)`
- **Verify :** 蓝象+阿里 fixture 上至少返回 1 行
- **Effort :** S

### TASK M2.04 — 循环持股 + 担保网络视图（Q029/Q030）
- **Component  :** L1.4.f + L1.4.g
- **Milestone  :** M2
- **Depends on :** M1.05
- **Files :** `data/seed/23_views_graph_patterns.sql`
- **Acceptance :**
  - `v_circular_shareholding` 用 PG `WITH RECURSIVE ... CYCLE` 检测股权环
  - `v_guarantee_network` 联合担保关系 + 子公司关系做 2-hop 交叉
- **Verify :** Q029 fixture 上返回 1 个环；Q030 fixture 上返回 ≥1 条交叉
- **Effort :** L

### TASK M2.05 — R2RML 派生属性 mapping
- **Component  :** L1.3.b
- **Milestone  :** M2
- **Depends on :** M2.01, M2.02, M2.03, M2.04
- **Files :** `ontology/mappings/lanxiang_derived.ttl`
- **Acceptance :**
  - `lx:hasUltimateBeneficiary` ← `v_shareholder_path_up`
  - `lx:inheritsRoleClosure` ← `v_role_closure`
  - `lx:belongsToOrg` ← `v_belongs_to_org`
  - 共 6+ 条派生属性 mapping
- **Verify :** Ontop reload；SPARQL `?e lx:hasUltimateBeneficiary ?u` 返回结果
- **Effort :** M

### TASK M2.06 — OBAC YAML Loader
- **Component  :** L3.1
- **Milestone  :** M2
- **Depends on :** M1.03
- **Files :** `apps/agent/src/alita_sense/obac/yaml_loader.py` · `apps/agent/src/alita_sense/obac/model.py`
- **Acceptance :**
  - 解析 v3 YAML → `PredicateDef[]` + `SWRLRule[]` 内部模型
  - **不支持的规则形态早暴露**：扫描时输出 unsupported list（不静默丢）
- **Verify :** `pytest`；蓝象 YAML 解析后 ≥ 30 谓词 + ≥ 5 L4 规则
- **Effort :** M

### TASK M2.07 — SWRL Parser (Horn 子集)
- **Component  :** L3.2.a
- **Milestone  :** M2
- **Depends on :** M2.06
- **Files :** `apps/agent/src/alita_sense/obac/swrl_parser.py` · `apps/agent/tests/unit/test_swrl_parser.py`
- **Acceptance :**
  - 解析 Horn 规则（n 个体原子 + 1 头原子）为 AST
  - 拒绝 List built-in / 自由变量推导 / 链式触发
- **Verify :** `pytest`；正例 5 + 反例 5
- **Effort :** M

### TASK M2.08 — SWRL → SPARQL FILTER Compiler
- **Component  :** L3.2.b
- **Milestone  :** M2
- **Depends on :** M2.07
- **Files :** `apps/agent/src/alita_sense/obac/swrl_compiler.py` · `apps/agent/tests/unit/test_swrl_compiler.py`
- **Acceptance :**
  - SWRL Horn 规则 → SPARQL triple patterns + FILTER 子句字符串
  - canView / canEdit 两条 L4 规则编译输出符合预期
- **Verify :** `pytest`；snapshot 比对编译输出
- **Effort :** L

### TASK M2.09 — SPARQL Patcher (Agent IRI 注入)
- **Component  :** L3.3
- **Milestone  :** M2
- **Depends on :** M2.08, M1.14
- **Files :** `apps/agent/src/alita_sense/sparql/patcher.py` · `apps/agent/tests/unit/test_patcher.py`
- **Acceptance :**
  - 接受 SPARQL + Agent IRI + 适用规则集 → 输出注入后的 SPARQL
  - 字段级脱敏：scope 外属性替换为 mask 表达式
- **Verify :** `pytest`；同一 SPARQL 在 admin / finance 两上下文下输出不同
- **Effort :** L

### TASK M2.10 — User Context Store (硬编码用户)
- **Component  :** L3.4
- **Milestone  :** M2
- **Depends on :** M1.01
- **Files :** `apps/agent/src/alita_sense/users/store.py` · `apps/agent/users.yaml`
- **Acceptance :**
  - 至少 3 用户：`user_admin` (SystemAdmin), `user_finance` (FinanceViewer), `user_legal` (LegalAuditor)
  - 每用户绑定 Agent IRI + 角色 IRI + scope_attrs 列表
- **Verify :** `pytest`；GET /users 返回 3 用户
- **Effort :** S

### TASK M2.11 — Pipeline 加 OBAC 步骤
- **Component  :** L4.1.b
- **Milestone  :** M2
- **Depends on :** M2.09, M2.10
- **Files :** `apps/agent/src/alita_sense/pipeline/query.py` (扩展) · `apps/agent/src/alita_sense/pipeline/chain_log.py`
- **Acceptance :**
  - 流程升级：NL → generate → validate → **OBAC patch** → Ontop → result
  - 每步产出 `ChainStep` 结构（耗时、输入摘要、输出摘要、元数据），返回给前端
- **Verify :** 端到端：admin / finance 跑同一题，返回 chain[] 长度 = 8，OBAC step 元数据不同
- **Effort :** M

### TASK M2.12 — /users endpoint + X-AlitaSense-User header
- **Component  :** L4.3.b
- **Milestone  :** M2
- **Depends on :** M2.11
- **Files :** `apps/agent/src/alita_sense/api/main.py` (扩展) · `apps/agent/src/alita_sense/api/auth.py`
- **Acceptance :**
  - `GET /users` 列表
  - 所有受保护 endpoint 通过 `X-AlitaSense-User` header 识别用户
  - 缺 header / 用户不存在 → 401
- **Verify :** `curl -H "X-AlitaSense-User: user_finance" .../chat` 与无 header 行为不同
- **Effort :** S

### TASK M2.13 — User Switcher + Path Viz + Mask Render (前端)
- **Component  :** U3 + U4.b + U4.c
- **Milestone  :** M2
- **Depends on :** M2.12, M1.18
- **Files :** `apps/web/components/UserSwitcher.tsx` · `apps/web/components/PathViz.tsx` · `apps/web/components/MaskCell.tsx` · `apps/web/lib/api.ts` (扩展)
- **Acceptance :**
  - 顶栏用户切换控件，切换后所有请求带新 header
  - Q025 类多跳响应渲染路径节点链
  - OBAC 拒绝字段渲染 ●●● + 红色 deny pill
- **Verify :** 浏览器：admin → 切到 finance，蓝象问题表格 registered_capital 列脱敏
- **Effort :** M

### 🎯 M2 验收 (M2.14)
- 上述 13 个任务全部完成
- 双用户对照：同一题在 admin / finance 下 SQL 不同 + 结果差异肉眼可见
- Q025 (最终母公司) 端到端跑通，路径 ≥ 2 跳
- canView + canEdit 各有 1 个 demo 场景

---

# 🔵 M3 — Golden 集 + 多轮澄清

> 目标：拿到用户提供的 30 题，跑出 ≥ 80% 正确率。

### TASK M3.01 — Clarify State Machine
- **Component  :** L4.2
- **Milestone  :** M3
- **Depends on :** M2.11
- **Files :** `apps/agent/src/alita_sense/clarify/state.py` · `apps/agent/src/alita_sense/clarify/triggers.py`
- **Acceptance :**
  - 触发器：置信度 < 0.6 OR 关键词命中（"头部"、"最大的"、"前几"）
  - 多轮承接：第二次提问携带选项编号或描述，状态机跳到生成阶段
- **Verify :** `pytest`；端到端"头部公司"反问 → 选项 ① → 生成 SPARQL
- **Effort :** M

### TASK M3.02 — Pipeline 加 Clarify 入口
- **Component  :** L4.1.c
- **Milestone  :** M3
- **Depends on :** M3.01
- **Files :** `apps/agent/src/alita_sense/pipeline/query.py` (扩展)
- **Acceptance :** Pipeline 第一步先经 Clarify；触发反问时短路返回，不进 SPARQL 阶段
- **Verify :** `curl` 提"头部公司有哪些" → 返回 `{ type: "clarify", options: [...] }`
- **Effort :** S

### TASK M3.03 — Golden JSONL 转换器
- **Component  :** Golden ingestion
- **Milestone  :** M3
- **Depends on :** —
- **Files :** `tests/golden/golden.jsonl` · `apps/agent/scripts/extract_golden.py`
- **Acceptance :** 从 `tests/golden/README.md` 中提取 30 题 inline JSONL → 独立 `golden.jsonl` 文件
- **Verify :** `wc -l golden.jsonl` = 30；jq 解析每行 OK
- **Effort :** XS

### TASK M3.04 — Golden Test Runner + Diff
- **Component  :** T3.a + T3.b
- **Milestone  :** M3
- **Depends on :** M3.03, M2.11
- **Files :** `apps/agent/tests/golden/runner.py` · `apps/agent/tests/golden/diff.py` · `apps/agent/tests/golden/conftest.py`
- **Acceptance :**
  - 读 30 题，每题打 `/chat`，按 `expected_columns` 弱比对（v1 不强求结果集精确比对）
  - 生成 HTML 报告：通过率 + 每题 pass/fail + 实际 vs 期望
  - 分档统计：basic / intermediate / advanced
- **Verify :** `pytest tests/golden/ --report=html` 产出 `reports/golden_<date>.html`
- **Effort :** M

### TASK M3.05 — Unit Tests · Validator + Profile QA
- **Component  :** T2.a + T2.d
- **Milestone  :** M3
- **Depends on :** M1.07, M1.14
- **Files :** `apps/agent/tests/unit/test_validator_full.py` · `apps/agent/tests/unit/test_profile_qa_full.py`
- **Acceptance :** 这两模块覆盖率 ≥ 90%（含正例 / 反例 / edge case）
- **Verify :** `pytest --cov=alita_sense.sparql.validator --cov=alita_sense.ontology.profile_qa --cov-fail-under=90`
- **Effort :** M

### TASK M3.06 — Unit Tests · SWRL Compiler + Patcher
- **Component  :** T2.b + T2.c
- **Milestone  :** M3
- **Depends on :** M2.08, M2.09
- **Files :** `apps/agent/tests/unit/test_swrl_compiler_full.py` · `apps/agent/tests/unit/test_patcher_full.py`
- **Acceptance :** 这两模块覆盖率 ≥ 90%
- **Verify :** `pytest --cov=alita_sense.obac.swrl_compiler --cov=alita_sense.sparql.patcher --cov-fail-under=90`
- **Effort :** M

### TASK M3.07 — 思维链前端 Tab 实数据接通
- **Component  :** U4 (扩展)
- **Milestone  :** M3
- **Depends on :** M2.11, M2.13
- **Files :** `apps/web/components/ChainOfThought.tsx` · `apps/web/components/ChainStep.tsx`
- **Acceptance :**
  - "思维链" Tab 渲染 `chain[]` 真实数据（替代 M1 占位）
  - 步骤色编码、SPARQL/SQL 内联代码块、K-V 详情面板按 mockup 实现
- **Verify :** 浏览器：任意题切换到思维链 Tab，看到 8-9 个真实步骤
- **Effort :** M

### 🎯 M3 验收 (M3.08)
- 30 题端到端正确率 ≥ 80%（≥ 24 题）
- 分档：basic ≥ 13/15 · intermediate ≥ 7/9 · advanced ≥ 4/6
- 至少 1 题命中澄清反问路径
- HTML 报告生成 + 开发机 `docker compose up` 5 分钟内可 demo
- 所有 v1 验收硬指标（spec.md §8）全部 ✅

---

# 验证矩阵（任务 → 里程碑 → 关键模块）

| 关键模块 | 涉及任务 | 由哪个里程碑产出 |
|---|---|---|
| **OWL 2 QL profile 校验** | M1.07 + M3.05 | M1 + M3 |
| **OBAC SWRL 编译** | M2.07 + M2.08 + M3.06 | M2 + M3 |
| **派生视图（穿透 + OBAC 闭包）** | M2.01–M2.05 | M2 |
| **Q029 / Q030 高难图查询** | M1.05 + M2.04 | M1 + M2 |
| **思维链 chain[] 落地** | M2.11 + M3.07 | M2 + M3 |
| **30 题 Golden 验收** | M3.04 + M3.08 | M3 |

# 并行执行建议

| 同期可并行 | 互斥（必须串行） |
|---|---|
| M1.04/M1.05（PG）↔ M1.10–M1.14（LLM/SPARQL）↔ M1.17/M1.18（前端） | M1.06 → M1.07 → M1.11 |
| M2.01–M2.04（PG 视图）四条独立 | M2.05 必须等 M2.01–M2.04 全到位 |
| M2.06/M2.07/M2.08（OBAC 编译链）↔ M2.10（用户表）↔ M2.13（前端） | M2.07 → M2.08 → M2.09 → M2.11 |
| M3.05/M3.06（单测）↔ M3.04（runner）↔ M3.07（前端思维链） | M3.04 → M3.08 |

# Reviewer 检查清单

- [ ] **40 任务粒度**：是否过粗/过细？
- [ ] **M1.05 30 题域 seed 数据范围**：5 公司 + ≥200 企业 + ≥500 股东关系 是否够？
- [ ] **M2.04 Q029/Q030 fixture**：是否值得 L 工作量预算（合成数据构造一个三角环）？
- [ ] **M3.04 弱比对策略**：v1 用 `expected_columns` 弱比对而非结果集精确比对 — 认可？
- [ ] **派生属性命名定稿**：`hasUltimateBeneficiary` / `inheritsRoleClosure` / `belongsToOrg` 是否与你 OBAC v3 完全一致？
- [ ] **任务名 / ID 编号 (M1.01–M3.08)**：是否便于后续在 PR / commit 中引用？

通过后即进 **Phase 4 (Implement)**：从 M1.01 开始按 DAG 顺序执行，每完成一任务 → commit + 标记 ✅。

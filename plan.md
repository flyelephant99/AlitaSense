# Plan: AlitaSense v1

> **状态：** Draft v1.1 — 等待 UI Mockup Review (Phase 2.5)
> **输入：** `spec.md` v0.3（已通过 review）
> **输出：** 3 个里程碑（M1 / M2 / M3），按 DAG 排程
> **总工期估算：** 单线作业 1.5–2 周；前后端并行可压到 7–10 工作日
> **验收硬指标（继承 spec §8）：** 30 题 Golden 集端到端正确率 ≥ 80% + canView/canEdit 两条 L4 规则跑通 + 至少 1 条多跳穿透 + 1 个澄清场景

---

## 1. 组件清单（25 个）

| Code | 名称 | 说明 | 关键依赖 |
|---|---|---|---|
| **F1** | Repo Scaffold | `apps/agent` + `apps/web` + `ontology/` + `tests/` + Docker 骨架；Ruff/mypy/pyproject 配齐 | — |
| **F2** | Docker Compose | PG 15 + Ontop 5.1 + Agent stub + Web stub；锁版本，含健康检查 | F1 |
| **F3** | Input File Verify | 加载 `tests/` 下 TTL 与 YAML，确认可解析 + 出文件清单报告 | F1 |
| **L1.1** | PG 工商 Seed | 合成数据覆盖 30 题域；含股权关系、组织结构、人员/角色 | F2 |
| **L1.2** | Ontology Loader | TBox 解析 + OWL 2 QL profile 校验 + 非 QL axiom 强制剥离（含 WARN log） | F3 |
| **L1.3** | R2RML Mappings | 接管用户提供 mapping（若有） + 项目侧补充派生属性 mapping | L1.2 + L1.4 |
| **L1.4** | PG Closure Views | WITH RECURSIVE：`v_shareholder_path`、`v_role_closure`、`v_dept_closure`、`v_belongs_to_org`；带 depth 上限 | L1.1 |
| **L1.5** | Ontop Config + Boot | `.properties` + JDBC + mapping 装载；HTTP SPARQL endpoint :8080/sparql | L1.2 + L1.3 |
| **L2.1** | LLMProvider 抽象 | `Protocol` + `ClaudeProvider`（v1 唯一实现） | F1 |
| **L2.2** | Schema Summarizer | TBox → 紧凑 schema 摘要供 prompt 使用（含类层级 + 派生属性） | L1.2 |
| **L2.3** | Few-shot Library | 5–10 条手写 NL→SPARQL 示例（覆盖三档代表题型） | L2.2 |
| **L2.4** | SPARQL Generator | 调用 LLM + Schema + Few-shot 生成 SPARQL | L2.1, L2.2, L2.3 |
| **L2.5** | SPARQL Validator | 语法校验 + 词表校验（每个 IRI 必须命中本体） | L1.2 |
| **L3.1** | OBAC YAML Loader | 解析 `obac_predicate_functions_builtin_v3.yaml` → 内部 SWRL 模型；不支持规则形态早暴露 | F3 |
| **L3.2** | SWRL Compiler | Horn 规则 → SPARQL FILTER + 附加 triple patterns | L3.1 |
| **L3.3** | SPARQL Patcher | 注入当前 Agent IRI；应用 L4 `canView` / `canEdit` 规则 | L3.2, L2.5 |
| **L3.4** | User Context Store | 硬编码用户表 + IRI 映射 + 角色/委托人静态绑定 | F1 |
| **L4.1** | Query Pipeline | NL →（clarify）→ SPARQL → validate → patch → Ontop → 结果 | L1.5, L2.4, L3.3 |
| **L4.2** | Clarify State Machine | 关键词/置信度触发反问，承接上下文（v1 走简朴启发式，不做 LLM 自主对话） | L2.4 |
| **L4.3** | FastAPI Routes | `/chat` `/query` `/users` `/health` `/ontology/info` | L4.1, L3.4 |
| **U1** | Next.js Scaffold | shadcn/ui + Tailwind；ESLint + TS strict | — |
| **U2** | Chat Component | 消息列表 + 输入框 + 流式显示 | U1 |
| **U3** | User Switcher | 顶栏切换硬编码用户（驱动 `X-AlitaSense-User` header） | U1, L4.3 |
| **U4** | Result Renderer | 表格 + 原始 SPARQL/SQL 折叠展示（用于 demo 透明性） | U2 |
| **T1** | pytest 基础设施 | conftest + 异步 fixtures + Ontop testcontainer 复用 | F1 |
| **T2** | Unit Tests | 关键模块（L1.2 / L2.5 / L3.2 / L3.3）覆盖率 ≥ 90% | T1 + 对应模块 |
| **T3** | Golden Runner | 读 `golden.jsonl`，跑 `/chat` API，按 `expected_result_set` 弱比对 + 报告 | T1, L4.3 |

---

## 2. 依赖 DAG

```
F1 ─┬─→ F2 ──→ L1.1 ──→ L1.4 ─┐
    ├─→ F3 ──→ L1.2 ──┬───────┤
    │                 │       ↓
    │                 └─→ L1.3 ──→ L1.5 ──┐
    │                                     │
    ├─→ L2.1 ──┐                          │
    │          ├─→ L2.4 ─┐                │
    ├─→ L2.2 ──┤         │                │
    │          │         ↓                │
    └─→ L2.3 ──┘    L2.5 ←─ L1.2          │
                         ↓                │
              L3.1 → L3.2 → L3.3 ←── L3.4 │
                                ↓         │
                              L4.1 ←──────┘
                                ↓
                            L4.2 + L4.3
                                ↓
        U1 → U2 → U3 → U4 ←┐    ↓
                           └──→ T1 → T2 + T3
```

**关键路径（最长串行链）：**
`F1 → F3 → L1.2 → L1.4 → L1.3 → L1.5 → L4.1 → T3`（≈ 8 个节点）

**主要并行机会：**
1. **后端三轨并行**：Layer 1（数据/本体）、Layer 2（LLM/SPARQL）、Layer 3（OBAC）启动后可并行直到 L4.1 合流
2. **前端独立轨**：U1–U4 与后端整条不耦合，只在 L4.3 完成时握手
3. **测试基础设施**：T1 任何时候可以做

---

## 3. 里程碑

### M1 — 端到端骨架（无 OBAC）

> "用户在 UI 提一个最简单的问题，能拿到正确结果。"

**包含组件：** F1 / F2 / F3 / L1.1 (basic) / L1.2 / L1.3 (passthrough) / L1.5 / L2.1 / L2.2 / L2.3 (3 examples) / L2.4 / L2.5 / L4.1 (no OBAC) / L4.3 / U1 / U2 / U4 / T1

**Acceptance：**
- [ ] `docker compose up` 全部容器健康，Ontop SPARQL endpoint 200 OK
- [ ] `tests/蓝象工商数据0503.ttl` 通过 OWL 2 QL profile 校验（或非法 axiom 已强制剥离 + WARN log）
- [ ] 用户在 Web UI 输入 "**注册资本超 1 亿的公司有哪些**"，3 秒内拿到至少一行正确结果
- [ ] 结果页可折叠展示 LLM 生成的 SPARQL 与 Ontop 改写的 SQL（透明性）

**Verify：**
```bash
docker compose up -d --wait
curl -s http://localhost:8800/health | jq '.status' # "ok"
# 然后在浏览器手测 1 题
```

**工期：** 3–5 工作日

---

### M2 — OBAC 注入 + 派生属性（含股东穿透）

> "同一问题在不同用户下返回不同结果；多跳穿透能查到最终受益人。"

**包含组件：** L1.4 / L1.3 (extended for views) / L3.1 / L3.2 / L3.3 / L3.4 / L4.1 (加 OBAC patch) / U3

**Acceptance：**
- [ ] PG 中 `v_shareholder_path`、`v_role_closure`、`v_dept_closure` 三视图建好；R2RML 暴露派生属性 `lx:hasUltimateBeneficiary`、`lx:inheritsRoleClosure`、`lx:belongsToOrg`
- [ ] OBAC YAML 加载成功；不支持规则有清单告警（不静默丢）
- [ ] **canView 场景**：同一问题在 user_admin 与 user_finance 下返回不同结果集（差异由 SPARQL FILTER 注入造成，可在折叠 SQL 中肉眼验证）
- [ ] **canEdit 场景**：1 个写操作 endpoint 在无权用户下被 403
- [ ] **股东穿透场景**：问 "**XX 公司的最终受益人是谁**"，能穿透至少 3 层股权返回结果

**Verify：**
```bash
# 切换用户跑同一题
curl -H "X-AlitaSense-User: admin"   -X POST .../chat -d '{"q": "..."}'
curl -H "X-AlitaSense-User: finance" -X POST .../chat -d '{"q": "..."}'
# 比较结果集应不同
diff <(...) <(...)
```

**工期：** 3–5 工作日

---

### M3 — Golden 集验收 + 多轮澄清

> "拿到用户提供的 30 题，跑出 ≥ 80% 正确率。"

**包含组件：** L4.2 / T2 / T3 + 30 题 Golden 集（用户提供）

**Acceptance：**
- [ ] T2 单测：L1.2 / L2.5 / L3.2 / L3.3 模块覆盖率 ≥ 90%
- [ ] T3 跑 30 题：通过率 ≥ **24/30**（80%）；分档通过率：basic ≥ 13/15、intermediate ≥ 7/9、advanced ≥ 4/6
- [ ] 至少 1 题命中澄清反问路径（如 "**头部公司有哪些**" → 反问 "您指的是按注册资本还是按行业排名？"）
- [ ] HTML 报告生成于 `apps/agent/reports/golden_<date>.html`，含每题 pass/fail + 实际 vs 期望 diff

**Verify：**
```bash
cd apps/agent
uv run pytest tests/golden/ -v --report=html
open reports/golden_*.html  # 通过率与失败诊断
```

**工期：** 2–3 工作日

---

## 4. 风险图谱

| ID | 风险 | 概率 | 影响 | 缓解 | 触发时机 |
|---|---|---|---|---|---|
| **R1** | ONTOWING 导出 TTL 含非 QL axiom，Ontop 拒绝加载 | 中 | 高 | L1.2 强制剥离 + WARN，不静默吞 | M1 早期 |
| **R2** | YAML 规则超出 v1 SWRL Horn 子集 | 中 | 中 | L3.1 解析早暴露 unsupported 清单；与用户协商简化或延后到 v2 | M2 启动 |
| **R3** | LLM 30 题正确率 < 80% | **中-高** | **高** | (a) 扩充 few-shot；(b) clarify 介入；(c) 错题驱动 prompt 调优；(d) Schema Summarizer 加业务别名表 | M3 持续 |
| **R4** | PG 递归 CTE 性能不达 P95 < 5s | 低 (合成数据) | 中 | depth 上限 + 关键索引 + EXPLAIN ANALYZE 在 M2 内排查 | M2 末 |
| **R5** | 用户 30 题含 v1 不支持的语义（窗口聚合、嵌套子查询） | 中 | 中 | 入题阶段按 spec §6 三档校验；与用户协商替换或推迟 | M3 启动 |
| **R6** | Ontop 5.1 与 PG 15 + JDBC 兼容性 | 低 | 中 | Docker 化锁定 Ontop 5.1.3 + postgres-jdbc 42.7 | M1 早期 |
| **R7** | 中文 IRI / 中文文件名 在 Ontop 改写时编码异常 | 中 | 低 | M1 内跑 1 个中文实体 case；必要时建 ASCII 别名映射层 | M1 早期 |
| **R8** | 派生属性 R2RML 写不出来（用户 mapping 与视图列名不对齐） | 中 | 中 | M2 启动时先做 1 个最小派生属性端到端通路（hasUltimateBeneficiary） | M2 启动 |

> **R3 是最大风险。** 若 M3 跑下来 < 80%，我会在收到 Golden 集后第一时间跑一遍 dry-run 评估并预警，给你两个选项：(a) 投资 prompt/few-shot 调优；(b) 商议题目分布。

---

## 5. Phase 2.5 用户决议（v1.1 更新）

| # | 议题 | 决议 |
|---|---|---|
| Q-P3-1 | 30 题 Golden 集 | ✅ 已交付，inline 在 `tests/golden/README.md`（30 题已就位） |
| Q-P3-2 | 工商真实数据 | v1 **先合成数据**做测试，真实库晚点可用（不阻塞 M1/M2） |
| Q-P3-3 | YAML unsupported 规则比例 | 等 L3.1 实现首日实测 |
| Q-P3-4 | LLM 适配预埋 | ✅ **预埋多 provider**；v1 默认 **GPT 5.4** 跑测试，Claude/通义/DeepSeek 通过配置切换 |
| Q-P3-5 | UI 语言 | ✅ **中文** |
| Q-P3-6 | R3 四件套缓解 | **暂不预置**，M3 跑出真实正确率后视情况启用 |

## 6. v1.1 关键变更（基于 30 题就位 + 用户反馈）

### 6.1 LLMProvider 默认变更
- 默认 = **GPT 5.4 (OpenAI)**，不再是 Claude
- L2.1 抽象层支持配置切换：env `LLM_PROVIDER=openai|anthropic|tongyi|deepseek`
- v1 实现 OpenAI；其他 provider 留接口空实现 + TODO

### 6.2 Provenance 升级为 v1 硬要求
源自用户评分标准：A 级 = 正确 + 证据（节点/边/字段引用）。

- 每条回答必须返回 `evidence[]`：本次查询命中的实体 IRI + 关系 IRI + 字段名/表名
- 由 SPARQL 结果的绑定变量自动派生，不依赖 LLM 二次生成
- UI 的 Provenance 面板从 "可选展示" 升级为 "默认展示"（折叠态，但默认可见）

### 6.3 30 题驱动的 L1.4 视图清单（已对齐题目）
基于 Q025-Q030 实际语义，PG 递归 CTE 视图清单收紧为：

| 视图 | 服务题目 | 难点 |
|---|---|---|
| `v_shareholder_path_up` | Q025（最终控股母公司，沿最大持股链向上）、Q027（二级股东） | 沿"最大持股"路径向上聚合 |
| `v_shareholder_path_between` | Q026（A 到 B 最短路径） | 双源 BFS，需要 cycle 防护 |
| `v_common_shareholders` | Q028（共同股东 + 各自持股比例） | 集合交 + 双方比例 join |
| `v_circular_shareholding` | Q029（循环持股环路检测） | `WITH RECURSIVE ... CYCLE` |
| `v_guarantee_network` | Q030（担保关系交叉，含子公司） | 多关系联合传递 |
| `v_role_closure` / `v_dept_closure` / `v_belongs_to_org` | OBAC 派生属性（与题目无直接关联，但 §11.4.1 必要） | 单链传递闭包 |

**风险升级（替换原 R8）：** Q029 / Q030 是 v1 难度上限。若合成数据未覆盖循环/担保场景，这两题必败 → 合成数据脚本必须显式构造这两类 fixture。

### 6.4 R3 缓解四件套延后
按用户指示，M3 跑完真实正确率后再决定是否启用。当前 plan 不预投入。

### 6.5 新增 Phase 2.5（本次）
**UI HTML Mockup Review** — 在 Phase 3 任务拆分之前，先就 UI 设计与用户对齐，避免 U1-U4 实现阶段返工。
产物：`mockups/ui_v1.html`（自包含 HTML，Tailwind CDN）。

---

## 7. 给 Reviewer 的检查清单

请按以下点 review，逐项 ✅ / ❌ + 备注：

- [ ] **三里程碑切分**：M1 端到端骨架 → M2 OBAC → M3 Golden 集，是否合理？
- [ ] **关键路径 8 节点**：是否有哪一步可以前置或并行化？
- [x] ~~R3 缓解~~ — v1.1 已延后
- [ ] **M2 验收的"双用户对照"**：作为 OBAC 工作的证明是否够强？
- [ ] **派生属性命名**（`lx:hasUltimateBeneficiary`、`lx:inheritsRoleClosure`、`lx:belongsToOrg`）：是否与你 OBAC 设计中术语一致？要否更名？
- [ ] **工期 1.5–2 周**：是否符合"越快越好"的口径？
- [ ] **§6.3 视图清单**：5 个题目驱动的 PG 视图设计是否合理？
- [ ] **Provenance 升级为硬要求**：UI 默认展示证据面板，认可？

通过后进入 **Phase 3 (Tasks)**：把 25 个组件拆为可单独完成的任务（每任务 ≤ 5 文件改动 + 显式 Acceptance + 显式 Verify 命令），按 DAG 顺序排队。

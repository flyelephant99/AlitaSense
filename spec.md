# Spec: AlitaSense — 基于本体的智能问数 Agent

> **状态：** Draft v0.8
> **范围：** v1 产品原型（Prototype Validation），目标是跑通完整闭环并验证 LLM + OWL 2 QL + Ontop + OBAC 路径可行
> **隶属：** 蓝象 AI 可信数据空间子模块

---

## 1. Objective

构建 **AlitaSense** —— 一个面向**全国工商企业数据**的对话式智能问数 Agent，定位为**"Agent 版的企查查"**。

用户用自然语言提问，系统通过 **OWL 2 QL 本体作为语义中间层**，由 LLM 生成 SPARQL，由 **Ontop** 改写为 SQL 查询底层关系库返回结果，并在改写阶段**自动注入 OBAC 权限约束**。

### 用户故事

- **业务用户：** 在聊天 UI 提问"上海注册资本超 1 亿的科技公司有哪些"，秒级拿到结构化结果，无需理解任何表结构
- **数据治理：** 通过本体定义业务概念（"科技公司"="行业 ∈ {互联网, AI, 软件}"），LLM 不直接面对物理 schema
- **安全管理：** 通过 OBAC 规则限制特定用户/角色可见的数据范围，权限在 SPARQL 改写阶段强制注入，前端无法绕过

### 核心论点（验证目标）

> "LLM + OWL 2 QL + Ontop + OBAC" 四件套相比纯 Text2SQL 路径，在**语义清晰度、查询正确率、权限可控性**三个维度上有显著优势，且本体的存在让 LLM 写 SPARQL 比写 SQL 更稳。

---

## 2. Tech Stack

| 层 | 选型 | 版本 | 备注 |
|---|---|---|---|
| Agent 编排 | Python + FastAPI | Python 3.11+, FastAPI 0.110+ | async-first |
| LLM | Anthropic Claude (Sonnet 4.6) | `anthropic` SDK 最新 | 通过 `LLMProvider` 抽象，可替换为通义/DeepSeek |
| OBDA 引擎 | Ontop | 5.1.x | 独立 JVM 服务，HTTP SPARQL endpoint |
| 关系数据库 | PostgreSQL | 15+ | 工商数据存储 |
| 本体输入 | OWL 2 QL TBox + R2RML | - | **由 ONTOWING 工具导出**，AlitaSense 只读导入 |
| 前端 | Next.js + React + Tailwind + shadcn/ui | Next.js 15+ | 对话式 UI |
| 部署 | Docker Compose | - | v1 本机为主，K8s 后续 |
| 包管理 | uv (Python), pnpm (Node) | - | - |

---

## 3. Commands

```bash
# 一键启动（Postgres + Ontop + Agent + Web）
docker compose up -d

# Agent 后端开发
cd apps/agent
uv sync
uv run uvicorn alita_sense.main:app --reload --port 8800

# 前端开发
cd apps/web
pnpm install
pnpm dev                              # http://localhost:3030

# 测试与质检
cd apps/agent
uv run pytest                         # 单测
uv run pytest tests/golden/ -v        # Golden 集端到端正确率
uv run ruff check . && uv run mypy .  # Lint + 类型检查

cd apps/web
pnpm test
pnpm lint
```

---

## 4. Project Structure

```
alita-sense/
├── apps/
│   ├── agent/                        Python FastAPI Agent
│   │   ├── src/alita_sense/
│   │   │   ├── llm/                  LLMProvider 抽象 + Claude/通义/DeepSeek 实现
│   │   │   ├── sparql/               SPARQL 生成、语法校验
│   │   │   ├── obac/                 权限规则模型 + SPARQL 注入器
│   │   │   ├── ontology/             TBox 加载、prompt-friendly schema 摘要
│   │   │   ├── clarify/              多轮澄清对话状态机
│   │   │   ├── ontop_client/         Ontop SPARQL endpoint HTTP 客户端
│   │   │   └── api/                  FastAPI routes (/chat, /query, /health)
│   │   ├── tests/
│   │   │   ├── unit/
│   │   │   └── golden/               Golden 测试集 runner
│   │   └── pyproject.toml
│   ├── web/                          Next.js 对话 UI
│   └── ontop/                        Ontop config + Dockerfile
├── ontology/                         由 ONTOWING 导出的本体（只读输入，用户提供）
│   ├── tbox/                         OWL 2 QL TBox (.ttl) —— 蓝象工商数据0503.ttl
│   ├── mappings/                     R2RML 映射 (.ttl 或 .obda)
│   ├── obac/                         OBAC 谓词函数库 —— obac_predicate_functions_builtin_v3.yaml
│   └── examples/                     Few-shot NL→SPARQL 示例库 (.jsonl)
├── data/
│   ├── seed/                         示例工商数据 SQL/CSV 种子
│   └── importers/                    CSV/Excel/MySQL 导入器
├── tests/golden/                     30 题 NL→预期结果黄金集（用户提供，见目录内 README.md）
├── docker-compose.yml
├── docs/
└── spec.md
```

---

## 5. Code Style

Python 3.11+，强类型，async-first，依赖注入：

```python
from typing import Protocol, Sequence
from pydantic import BaseModel

class Example(BaseModel):
    """Few-shot 示例：自然语言问句 → SPARQL 查询。"""
    question: str
    sparql: str

class LLMProvider(Protocol):
    async def generate_sparql(
        self,
        question: str,
        schema: str,
        examples: Sequence[Example],
    ) -> str: ...

class ClaudeProvider:
    def __init__(self, client: AsyncAnthropic, model: str) -> None:
        self._client = client
        self._model = model

    async def generate_sparql(
        self,
        question: str,
        schema: str,
        examples: Sequence[Example],
    ) -> str:
        prompt = build_prompt(question, schema, examples)
        msg = await self._client.messages.create(
            model=self._model,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        return extract_sparql(msg.content[0].text)
```

**约定**：
- 标识符英文，docstring/注释/异常消息中文
- `mypy --strict` 通过；外部边界用 `pydantic` 校验
- async 默认，CPU-bound 才用 sync
- 错误处理只在边界（API、外部调用），内部信任契约
- Ruff + Black 统一格式；不讨论格式

---

## 6. Testing Strategy

- **框架：** `pytest` + `pytest-asyncio` (Python)；`vitest` + Playwright (Web，仅关键路径)
- **单测就近：** `apps/agent/tests/unit/`
- **Golden Test Set（端到端正确率基线）：** `tests/golden/`，**30 条**工商域 NL 问题 + 期望 SQL 或期望结果集，**由用户出题并完成正确答案标注**
  - **入门档（~15 题）：** 单实体单条件，如"注册资本超 1 亿的公司"
  - **进阶档（~9 题）：** 含本体类层级，如"科技公司"自动展开为行业子类
  - **高阶档（~6 题）：** 含 OBAC 注入、含多轮澄清、含聚合、**含股东穿透**
- **覆盖目标：**
  - 单测 ≥ 80%；`alita_sense.sparql` / `alita_sense.obac` 关键模块 ≥ 90%
  - **Golden 集端到端正确率 ≥ 80%**（v1 验收硬指标）
- **CI：** push 跑单测；Golden 集每天定时跑（控成本）

---

## 7. Boundaries

### Always
- 提交前跑 `ruff check + mypy + pytest`
- 新增 LLM 调用必须走 `LLMProvider` 抽象，禁止直接 import Anthropic SDK
- SPARQL 必须先经语法校验再发给 Ontop
- OBAC 注入必须在 server-side 完成，前端无法关闭
- **OBAC 规则源单一**：仅来自用户提供的 YAML 动词库（SWRL 风格），禁止在代码中硬编码任何权限判断逻辑
- **TBox 导入前跑 OWL 2 QL profile 校验**，不合规 axiom（Functional/Transitive/Cardinality 等）必须显式剥离或转 PG 视图（详见 §11.4.1）

### Ask first
- 修改 `ontology/` 下任何文件（来自 ONTOWING，原则只读）
- 修改 R2RML 映射结构
- 引入新依赖（特别是 LLM/向量/图谱框架）
- 改 OBAC 规则模型的接口
- 改 Golden 集（影响正确率 baseline）

### Never
- 提交真实工商生产数据（仅用脱敏 seed）
- 提交 API key（用 `.env` + `.env.example`）
- 跳过 OBAC 注入做"管理员后门"
- 手改 ONTOWING 生成的本体文件
- 让 LLM 直接生成 SQL（必须经 SPARQL → Ontop 路径）
- 在 OWL 2 QL TBox 中引入 Functional / Transitive / 基数 axiom（违反 profile）

---

## 8. Success Criteria（v1 验收）

全部满足才算原型跑通：

- [ ] **闭环：** Web UI 提问 → Agent 生成 SPARQL → Ontop 改写 SQL → PG 执行 → 结果在 UI 渲染
- [ ] **正确率：** 30 题工商 Golden 集端到端正确率 **≥ 80%**
- [ ] **OBAC：** 至少 2 条 L4 SWRL 规则（**`canView` + `canEdit`**，详见 §11.4.2）在 SPARQL 阶段自动注入并生效；规则源为用户提供的 YAML 动词库
- [ ] **澄清：** 至少 1 个歧义场景触发反问对话
- [ ] **本体导入：** 能加载 ONTOWING 导出的 TBox + R2RML 不修改即跑通（v1 视为标准 OWL Turtle + R2RML）
- [ ] **股东穿透：** 至少 1 条多跳穿透查询（最终受益人 / 实控人）端到端跑通
- [ ] **性能：** P95 端到端延迟 < 5s（原型目标，非生产 SLA）
- [ ] **本机部署：** 全新机器 `git clone && docker compose up` 5 分钟内可演示

---

## 9. Open Questions

### 已敲定历史（v0.1 → v0.3）

| # | 问题 | 决定 | 解决于 |
|---|---|---|---|
| 1 | OBAC 规则语言与存储 | **SWRL 规则**，来源 = 用户提供的 **YAML 动词库** | v0.2 |
| 2 | 工商数据来源 | **真实库**，**MySQL + CSV/Excel** | v0.3 |
| 3 | Golden 集出题 | **用户出题 + 标注**；建 `tests/golden/` 占位 | v0.2 |
| 4 | 股东穿透多跳 | **PG 递归 CTE 视图 + R2RML 派生属性**为默认（§10.1） | v0.2 |
| 5 | 认证 | v1 **硬编码用户切换** | v0.2 |
| 6 | ONTOWING 导出格式 | v1 **视为标准** OWL Turtle + 标准 R2RML | v0.2 |
| 7 | "CSV vs ISV" | **CSV 笔误**，v1 支持 CSV / Excel / MySQL | v0.3 |
| 8 | 权限模型 | 用户提供 OBAC v3 完整方案，落入 §11 | v0.3 |
| 9 | YAML 动词库 | 用户提供 `obac_predicate_functions_builtin_v3.yaml` | v0.3 |
| 10 | OBAC 与 OWL 2 QL profile 冲突 | **不降级 profile**；Functional/Transitive 走 PG 视图 + DB 约束（§11.4.1） | v0.3 |
| — | Golden 集规模 | 50 → **30 题** | v0.2 |

### v0.3 新增待办

| # | 问题 | 阻塞？ |
|---|---|---|
| 11 | Excel 支持范围（XLSX？多 sheet 约定？必须有 header？） | 不阻塞 spec，影响 Phase 3 导入器实现 |
| 12 | YAML 动词库内 L3/L4 规则的具体形态（验证是否落在 §10.2 的 SWRL 子集内） | 不阻塞 spec；拿到 YAML 文件后即可锁定 |
| 13 | `蓝象工商数据0503.ttl` 是否含 R2RML mapping，还是 mapping 单独文件 | 不阻塞 spec；拿到文件后确认 |
| 14 | ONTOWING 是否已自动剥离 Functional/Transitive 等非 QL axiom，还是 AlitaSense 导入侧自己剥 | 不阻塞 spec；拿到 TTL 后跑一次 profile 校验即知 |

---

## 10. Design Decisions（v0.2 新增）

### 10.1 股东穿透多跳查询（绕过 OWL 2 QL 不支持传递性）

**问题：** OWL 2 QL 禁止 `owl:TransitiveProperty`（保 AC⁰ 复杂度），但工商域的 "最终受益人 / 股权穿透链 / 实际控制方" 是核心查询能力，必须支持。

**决策（默认路径）：在 PostgreSQL 中预建递归 CTE 视图，由 R2RML 映射为本体中的派生属性。**

```
PG 视图层 (WITH RECURSIVE)            ← 递归在这里求解
   ↓ 暴露为普通表
R2RML 映射 (view → 派生属性)          ← 如 lx:hasUltimateBeneficiary
   ↓
OWL 2 QL TBox (普通属性，无传递性)    ← LLM 只看到普通属性
   ↓ SPARQL 普通查询
Ontop SPARQL → SQL                   ← 退化为视图 JOIN
```

**理由：**
- LLM 不感知递归，本体保持纯 QL profile，复杂度仍是 AC⁰
- Ontop 不需要扩展，标准 R2RML 即可
- PG 的 `WITH RECURSIVE` 经过充分优化，可加深度参数防失控
- 与 ONTOWING 工具链解耦：本体里仍只是普通属性

**兜底路径：** 当用户问 "A→B→C→D 这条链路上每一跳的注资金额" 这种**需要逐跳逐边详细信息**的场景，Agent 层主动拆为 N 次 1-跳查询并组装结果。意图识别由 LLM 在 SPARQL 生成阶段完成。

**v1 落地的派生属性候选：**
- `lx:hasUltimateBeneficiary` — 最终受益人（穿透到自然人）
- `lx:hasControllingEntity` — 实际控制方
- `lx:hasShareholderPath` — 股东路径（可附深度参数）

### 10.2 SWRL 规则在 Ontop 链路中的执行机制

**问题：** Ontop 原生**不执行 SWRL**——它只做 OWL 2 QL TBox 推理 + R2RML 改写。直接喂 SWRL 给 Ontop 不会生效。

**决策：在 Agent 层用 Python 实现一个轻量 SWRL → SPARQL FILTER 编译器**，将 OBAC 规则在 SPARQL 提交给 Ontop 之前注入为附加 triple patterns + FILTER 子句。

```
YAML 动词库 (用户提供)
   ↓ 解析
SWRL 规则集 (内存中)
   ↓ 注入上下文：当前用户、角色
SPARQL Patcher (Python)
   ↓ 在 LLM 生成的 SPARQL 上注入 FILTER / 附加 triple
带权限约束的 SPARQL
   ↓ 提交
Ontop → SQL → PG
```

**v1 支持的 SWRL 子集：**
- Horn 规则（一个头原子 + 多个体原子的合取）
- 原子限于 OWL 类成员、对象/数据属性 assertion、SWRL 内置比较算子
- 头原子是 OBAC 谓词（如 `lx:canView(?user, ?resource)`）

**v1 不支持：** SWRL List built-ins、自由变量推导、规则间链式触发（要靠迭代展开的语义）。这些等 v2。

**风险：** 用户的 YAML 动词库中如出现 v1 子集未覆盖的规则形态，编译器需扩展。在拿到用户的 YAML 样例之前，无法 100% 锁定子集边界（Open Question #8）。

---

## 11. OBAC 模型集成（v0.3 新增）

> 输入：用户提供的 OntoWing 元模型 v1.0 + OBAC 谓词 v3 完整设计方案。本章只做"集成与对齐"，原始设计文档以用户的 YAML/TTL 文件为准。

### 11.1 核心权限模型

> **Agent 有效权限 = 委托人权限 ∩ Agent 策略范围**

Agent 是本体一等公民，与自然人 / 企业 / 部门平等参与权限推理。Agent 实际可做的事 = 委托人 (`delegator`) 既有权限 ∩ Agent 策略 (`scope_*`) 限定——任何一边收紧立即生效，且不可被 Agent 自己绕过。

### 11.2 新增实体一览（不新增顶层类）

| 父类 | 子类 | 数量 |
|---|---|---|
| Participant | Person, Enterprise, Department, Team, Role, **Agent** | 6 |
| ResourceItem | AgentCredential | 1 |

详细属性、枚举（`AgentType` / `TrustLevel` / `CredentialType` / `ScopeMaxAction`）以用户提供的 `蓝象工商数据0503.ttl` 为准，本 spec 不复述。

### 11.3 谓词层级（L1–L4）

| 层 | 性质 | 例 | 落地方式 |
|---|---|---|---|
| L1 | 顶层抽象签名 | `hasParticipant`, `hasResource` | TBox |
| L2 | 声明性事实（v3 新增 10 个） | `actsOnBehalfOf`, `supervisedBy`, `belongsToDepartment`, `inheritsRole`, ... | TBox + 数据 |
| L3 | 派生事实（推理产出） | `belongsToOrg`, `hasAuthorityOver` | **PG 视图 + R2RML 派生属性**（§11.4.1） |
| L4 | 权限谓词 | `canView`, `canEdit` | **SWRL → SPARQL FILTER 注入**（§11.4.2） |

### 11.4 与 §10 设计决策的衔接

#### 11.4.1 OWL 2 QL Profile 兼容性处理

OBAC v3 使用了 `Functional` 与 `Transitive` 标记，**两者均不被 OWL 2 QL 允许**（QL 保 AC⁰ 的硬约束）。v1 处理：

| v3 标记 | OWL 2 QL 允许？ | v1 落地 |
|---|---|---|
| Functional（如 `actsOnBehalfOf`、`belongsToDepartment`、`departmentPartOf` 等 6 个） | ❌ 禁止 | **不进 TBox** → 转为 DB UNIQUE 约束 + R2RML 单值映射；YAML 元数据备案 |
| Transitive（`inheritsRole`） | ❌ 禁止 | **应用 §10.1 模式** → PG 递归 CTE 视图，R2RML 暴露派生属性 `lx:inheritsRoleClosure` |
| L3 派生规则（如 `belongsToOrg = belongsToDepartment ∘ departmentPartOf`） | ⚠ 多跳合成 | 同 §10.1 模式：每条 L3 规则对应一个 PG 视图；R2RML 暴露派生属性给 LLM 与 SPARQL Patcher |

ONTOWING 导出的 TBox **应当已经过滤掉**这些非 QL axiom（v1 视为标准前提）。导入器仍需跑一次 profile 校验作为保险——发现非法 axiom 时强制剥离并 log 警告（不静默丢弃）。

#### 11.4.2 L4 权限规则的执行（关键路径）

L4 规则形态（来自用户方案五）：

```
actsOnBehalfOf(?a, ?p) ∧ canView(?p, ?r)
  ∧ delegatedPermissionScope(?a, ?role) ∧ roleAppliesTo(?role, ?r)
  → canView(?a, ?r)
```

由 **§10.2 的 Python SWRL → SPARQL FILTER 编译器**处理：当用户（Agent ?a）提交查询时，编译器以当前 Agent 身份为绑定，将 L4 规则的体原子作为附加 triple patterns 注入到 LLM 生成的 SPARQL 中——Ontop 改写 SQL 时这些约束自然下推到 PG。

**v1 必跑通的 2 条 L4 规则**（对应 §8 验收硬指标）：

1. **`canView(?a, ?r)`** — Agent 查看权限
2. **`canEdit(?a, ?r)`** — Agent 编辑权限（额外校验 `grants_actions` 包含 "edit"）

### 11.5 用户输入文件清单

**用户交付路径（drop zone，已就位）：**

| 路径 | 内容 | 状态 |
|---|---|---|
| `tests/蓝象工商数据0503.ttl` | OWL 2 QL TBox（OntoWing 元模型 v1 + 工商域 + OBAC 实体），可能含 R2RML | ✅ 已交付 |
| `tests/obac_predicate_functions_builtin_v3.yaml` | OBAC 谓词函数库（L1–L4 + SWRL 规则源） | ✅ 已交付 |
| `tests/golden/golden.jsonl` | 30 题工商 Golden 集 | 待交付 |
| `data/seed/<工商数据>.{csv,xlsx,sql}` 或 MySQL 连接 | 真实工商数据 | 待交付（Phase 3 启动前） |

**build-step 桥接（v1 production 约定）：**

启动时由 `Makefile` 步骤 `make sync-ontology` 把 drop zone 文件复制（或 symlink）到 production 路径：

```
tests/蓝象工商数据0503.ttl                       →  ontology/tbox/lanxiang_business_0503.ttl
tests/obac_predicate_functions_builtin_v3.yaml   →  ontology/obac/obac_predicate_functions_builtin_v3.yaml
```

复制时同时跑 OWL 2 QL profile 校验（§7 Always）；非法 axiom 输出 WARN 并强制剥离。production 模块只从 `ontology/` 读，不直接读 `tests/`，使得测试与生产路径解耦。

---

## 12. 集成架构（v0.4 新增）

### 12.1 Ontop 部署 — 官方 Docker 镜像

**决策：使用 `ontop/ontop:5.1.3` 官方镜像，不从源码构建。**

- `docker-compose.yml` 挂载 `ontology/mappings/`、`*.properties`、PG JDBC driver 三类 volume
- 版本升级 = 改 image tag，不动代码
- 拒绝从 Git main 分支 build：原型阶段不承担 upstream 不稳定的风险

### 12.2 Agent ↔ Ontop — HTTP SPARQL endpoint

**决策：通过 SPARQL 1.1 Protocol 调用，不走 MCP / Skill 包装。**

```
Agent (Python · httpx) ──POST /sparql──→ Ontop (JVM :8080) ──JDBC──→ PostgreSQL
```

理由：Ontop 本身是 SPARQL endpoint server，HTTP 是它的原生协议；MCP / Skill 是 LLM ↔ 工具的协议，套在已经是服务的组件外面只增加间接层与决策开销。

### 12.3 Skill / MCP 范式 — v1 不引入，v2 留 seam

**v1：智能体是固定流水线**（NL → 意图 → 对齐 → OBAC → SPARQL → 校验 → Ontop → 结果）。LLM 仅负责"生成 SPARQL"与"生成澄清反问"两件确定性任务，不做工具调度，因此 MCP/Skill 层不必要。

**v2 价值方向（值得现在为之留 seam）：**

| 方向 | 形态 | 蓝象价值 |
|---|---|---|
| 多域 Skill 包 | 每域 = (TBox + R2RML + OBAC YAML + few-shot + 业务别名) 一束 | 加新域 = drop-in，零代码 |
| AlitaSense 作 MCP server | 暴露 `ask_business_data` 工具给外部 LLM | **数据 + 权限封装在 MCP 背后**，外部不直面 SQL/SPARQL |

**v1 内置的 v2 seam（不增加 v1 工作量）：**
- `OntologyLoader` 接受 TBox 列表（v1 长度=1，v2 长度=N）
- `OBACYamlLoader` 支持多文件合并（v1 1 个文件）
- Few-shot 按域分目录（v1 `ontology/examples/business/`）
- `LLMProvider` 抽象已就位

### 12.4 存储架构 · 纯虚拟化无物化（v0.5 新增）

**核心决策：AlitaSense 是 OBDA 范式，工商数据零物理冗余。**

#### 三类工件，三处存储

| 工件 | 形态 | 存储位置 | 大小量级 | 生命周期 |
|---|---|---|---|---|
| **TBox**（本体类层级 + 属性 schema） | Turtle 文本文件 | repo `tests/蓝象工商数据0503.ttl` → docker `/opt/ontop/input/ontology.ttl` | ~109 KB | Ontop 启动时读入 JVM 内存，不持久化为三元组 |
| **R2RML/OBDA 映射** | OBDA 文本文件（Ontop 原生格式） | repo `apps/ontop/mapping.obda` → docker `/opt/ontop/input/mapping.obda` | ~12 KB / 28 TriplesMap | 同 TBox，启动时加载到内存 |
| **ABox（实例三元组）** | **不存在** | — | 0 KB | 不会持久化；每次 SPARQL 查询时由 Ontop 按 mapping 即时改写 SQL，从结果集临时构造 binding，查完即丢 |
| **底层工商数据** | MySQL 表 | `10.99.83.13:3306/lanxiang`（38M+ 行） | GB 量级 | 蓝象既有数据资产，AlitaSense 只读 |

#### 数据流

```
NL 问题 → LLM → SPARQL
                  ↓
               Ontop (JVM 内存中持有 TBox + mapping)
                  ↓ 按 R2RML 改写 + OWL 2 QL 类层级推理
               SQL
                  ↓ JDBC
               MySQL（蓝象工商表）
                  ↓ 行集
               Ontop 包装为 RDF binding
                  ↓
               Agent → 前端
```

**关键不变量**：
- 那 38M 行工商数据**只存在 MySQL**
- 三元组（如 `:enterprise/X a :Enterprise`）**从未被实体化**——它们是"虚拟"的，每次查询时按需构造
- 改一行 MySQL 数据，下次查询立刻反映出来（无 ETL 同步窗口）
- 容器层除 MySQL 外**没有任何持久化卷** —— Ontop / Agent / Web 均无状态

**为什么选纯虚拟化**：
- 蓝象数据资产已经在生产数据库里，再做物化（dump 进 Fuseki/Virtuoso）= 多一份冗余 + 永远滞后的副本 + 一条新的 ETL 流水线
- AlitaSense 定位是"Agent 层"，不应当成为蓝象的数据二级仓库
- OWL 2 QL profile 限制下，OBDA 改写的复杂度仍是 AC⁰，性能可控
- 真出现性能瓶颈，渐进式物化路径已就位（§10.1 PG/MySQL 视图 + R2RML 派生属性，无需引第二个数据库）

#### 显式拒绝的方案

> **不引入** Apache Jena / Apache Fuseki / Virtuoso / GraphDB / Stardog / Blazegraph 等任何 triple store。

理由：物化会带来 (a) 容量翻倍 (b) 实时性丢失 (c) 多一套需要维护的存储 (d) 与"轻量 Agent"的产品定位冲突。

### 12.5 Ontop 工具链复用边界（v0.5 新增）

Ontop 5.5.0 容器内自带完整的 R2RML/OBDA 处理工具链：

| 能力 | Ontop CLI 子命令 | AlitaSense 复用策略 |
|---|---|---|
| **运行时改写**（SPARQL → SQL） | `ontop endpoint`（已用） | ✅ 完全依赖 |
| 映射格式转换 | `ontop mapping to-r2rml` / `to-obda` | v2 export 功能（用户要 W3C R2RML 时调用一次） |
| 映射美化 | `ontop mapping pretty-r2rml` | v2 编辑器保存时美化 |
| **从 DB schema 反推映射** | `ontop bootstrap` | **v2 智能特性**：覆盖率 Gap 区点击未映射类 → CLI 生成骨架 mapping → LLM 精修 → 落盘 |
| 映射 + 本体语法校验 | `ontop validate` | v2 编辑器保存前调用 |
| DB schema 提取 | `ontop extract-db-metadata` | v2 改善列类型推断 |
| 物化（一次性导出三元组） | `ontop materialize` | 不使用（违反 §12.4 决策） |

**v1 选择**：智能数据管道页（M5）的元数据解析仍用 Python 自研轻量 OBDA 解析器（在 `apps/agent/src/alita_sense/api/pipeline.py`）。

**理由**：
- 我们的解析器只覆盖**可视化所需子集**（subject template / class / PO pairs / source SQL）
- 零依赖、零 JVM 子进程开销、毫秒响应
- 文件本身就是单一事实源（Ontop 和我们读同一个 `mapping.obda`）
- Ontop 不暴露 mapping 元数据 HTTP API（已实测：`/api/mappings` 等候选路径全 404；只有 `/sparql` 是 JVM 提供的）

**v2 升级路径**：当用户需要"AI 推断映射 / 一键校验 / 导出 W3C R2RML"等能力时，调用 Ontop CLI 子进程（一次性 JVM 启动可接受），不重写已有的解析器。

## 13. 数据源管理（v0.6 新增）

### 13.1 与「设置」的职责分离

数据源是**资产级对象**——多个并存、被多处引用、有独立生命周期、需要独立权限审计——因此独立成为 Sidebar 一级菜单 `数据源 → /sources`，**不放进 `/settings`**。

| 配置类型 | 性质 | 位置 |
|---|---|---|
| 资产（asset） | 多个并存、被多处引用 | 一级菜单（数据源、本体、外部数据空间节点） |
| 偏好（preference） | 单用户/单会话 | `/settings`（主题、字号、默认 LLM、超时） |
| 凭证（credential） | 加密、脱敏、轮换审计 | `/settings → 凭证`（OpenAI key、Anthropic key） |

### 13.2 存储

文件：`apps/agent/sources.yaml`（gitignored；committed `sources.example.yaml` 作模板）

```yaml
sources:
  - id: lanxiang_default
    name: 蓝象工商数据库
    kind: mysql                 # v1 仅支持 mysql；v2 加 postgresql
    host: 10.99.83.13
    port: 3306
    database: lanxiang
    user: root
    password: <plaintext>       # 仅本机 / 容器卷可见，不进 Git
    ssl: false
    charset: utf8mb4
    timezone: Asia/Shanghai
    is_default: true
    description: v1 默认数据源
```

容器内 RW 挂载到 `/app/sources.yaml`；首次启动若文件不存在，自动从 `MYSQL_*` env 变量 seed 一条 default。

### 13.3 端点

```
GET    /sources             列表（密码脱敏）
GET    /sources/{id}        详情（密码脱敏）
POST   /sources             新建
PUT    /sources/{id}        编辑（password 留空保留原值）
DELETE /sources/{id}        删除（最后一条/默认源拒删）
POST   /sources/test        测试 ad-hoc 配置（用于新建表单）
POST   /sources/{id}/test   测试已存数据源
```

**测试**：发起 `aiomysql.connect(connect_timeout=8)` + 1 次 `SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES`，返回 latency_ms + table_count；超时/拒绝则 ok=False + 错误摘要。

### 13.4 安全约束

- **密码永不通过 API 响应回传** —— `_mask()` 在序列化时剥离
- 编辑表单：密码字段留空 = 保留原值；非空 = 替换
- v2 要做的：明文密码加密存储（Fernet）、轮换审计、reveal 端点（带 OBAC + 审计 log）

### 13.5 与 v1 现有连接池的关系（兼容性说明）

v1 阶段 Agent 仍使用全局 `aiomysql.Pool`，由 `MYSQL_*` env 变量在启动时初始化（`db/__init__.py`）。`sources.yaml` 中的 default 数据源**必须与 env 变量保持一致**（首次 seed 即同源），否则两者会发生漂移：API 端点显示新值，但 Pool 仍用旧值执行实际查询。

v2 重构方向：废弃 env 变量分支，所有连接池由 `sources.yaml` 派生（每个 source 一个独立 pool），允许真正的多源并行。

### 13.6 与映射创作的衔接（详见 §14）

智能数据管道的 R2RML 创作工作流（spec §14，待引入）的 Phase 1 改为从 `/sources` 列表选择数据源，不再要求用户在工作流中输入连接信息。单源场景下默认选中 default。多源场景下顶部下拉切换。

## 14. 映射创作工作流（v0.7 新增）

### 14.1 与 §12 智能数据管道（view）的关系

| 路径 | 角色 | 状态 |
|---|---|---|
| `/pipeline` | **board** —— 看健康度（拓扑）+ 浏览所有 mapping（工作台） | M5 已上线 |
| `/pipeline/new` | **wizard** —— 创建/编辑单条 mapping | M5b Phase B 上线 |

两者通过 URL 参数协议互联：

```
/pipeline                                  → board, default tab=topology
/pipeline?tab=workbench&select=<id>        → board, 自动选中某条 mapping
/pipeline?saved=1&select=<id>              → board, 顶部弹"已保存"toast

/pipeline/new                              → wizard, Phase 1 干净起步
/pipeline/new?target_class=<iri>           → wizard, Phase 1 预选目标类（Gap 入口）
/pipeline/new?source=<id>&table=<name>     → wizard, 跳到 Phase 2
/pipeline/new?edit=<mapping_id>            → wizard, Phase 3 编辑现有（v2 实现）
```

### 14.2 三阶段工作流

```
[1 SOURCE] ──────► [2 ALIGN] ──────► [3 AUTHOR]
   选数据源/表          AI 推断候选          手动精修 + 落盘
```

**Phase 1 SOURCE**：左 440px 数据源/表列表（按映射状态分组：未映射/已映射），右主区表的列详情（PK/FK 启发推断）。点 [🤖 AI 推断映射] 进入 Phase 2。

**Phase 2 ALIGN**：AI 推断 banner（启发式 v1，LLM 留 v2）+ Top-3 候选类卡（confidence bar + 推断理由）+ 主语 IRI 模板（可编辑）+ PO 推断表（每行 ✓/○ 接受切换 + 置信度色标）+ 反向连接候选 + Rejected 列。

**Phase 3 AUTHOR**：双视图 Tab 切换：
- **Visual** —— 可编辑 PO 表（input 直接改谓词名）+ 主语模板编辑 + [↻ 重生成 OBDA] 触发后端 serialize
- **Source** —— 直接编辑 OBDA 文本（v1 用 textarea；v2 升级为 Monaco）

### 14.3 后端端点

```
GET  /pipeline/sources/{id}/schema        全表列表 + 列元数据 + 启发 PK
POST /pipeline/align                      启发式推断（→ AlignResponse）
POST /pipeline/mappings/serialize         内部模型 → OBDA 文本
POST /pipeline/mappings/validate          parse + 类/谓词词表 + 列引用一致性
POST /pipeline/mappings/save              校验 → 备份 → 写盘（mtime 失效）
```

### 14.4 启发式 AI 推断（v1）

**Layer A · 启发式预筛**（v1 已实现，零成本）：
- 字符相似度（`difflib.SequenceMatcher` + token Jaccard + 子串包含）
- 类型兼容矩阵（VARCHAR↔xsd:string，DECIMAL↔xsd:decimal 等）
- FK 启发：列名 `*_id` → 推断对象属性 + 目标类
- PK 兜底：保证主键列至少产生一条 PO

**Layer B · LLM 精化**（v2 计划，未实现）：
- 把 top-5 候选类 + 列详情 + 样例值喂给 LLM，输出结构化 JSON
- 回归到 Layer A 输出格式，前端兼容

### 14.5 落盘 + 备份

- 校验**失败**（error 级）→ 拒绝写入，返回 400
- 校验**通过** → 备份 `apps/ontop/mapping.obda` 到 `apps/ontop/backups/mapping.obda.bak.<ts>`
- 备份保留最新 10 份，FIFO 清理
- 写盘后清空 `_cache["obda"]` + `_cache["mtime"]`，下次访问自动重读

**重启策略**：v1 不自动 `docker compose restart ontop`（避免容器需要 docker socket 权限）。保存成功后前端弹 toast 提示用户手动重启。

### 14.6 安全约束

- `apps/ontop/mapping.obda` 是唯一可写目标（路径 traversal 防御）
- 备份目录 `apps/ontop/backups/` 已 gitignored
- v2: 操作审计日志（who saved what when）

## 15. 能力底座（Capability Platform · v0.8 新增）

### 15.1 定位调整

> **AlitaSense 的角色从「样板智能体」演进为「能力底座」**：底层能力（OBDA / OBAC / 本体管理 / 映射创作）封装为标准 API，供蓝象其他垂直智能体调用。原工商问数功能降级为内置的 **第一个 reference project**，不在对外能力面暴露。

### 15.2 Project Package（项目包）

每个域 = 一个项目（Project）= 本体 + R2RML + OBAC + few-shot + 业务别名 一整套配置：

```
projects/
└── business/                          ← 工商域（v1 reference）
    ├── project.yaml                   ← manifest（id/name/version/capabilities/stats/default_source）
    ├── tbox.ttl                       ← OWL 2 QL 本体
    ├── mapping.obda                   ← R2RML 映射
    ├── obac.yaml                      ← OBAC 谓词 + SWRL 规则
    ├── aliases.yaml                   ← 业务别名（"科技公司"展开等）
    ├── few_shot/                      ← NL→SPARQL 示例
    └── README.md
```

`ProjectRegistry`（apps/agent/src/alita_sense/projects/）扫描该目录，每个含 `project.yaml` 的子目录自动注册为可用项目。

**打包发布**：`make project-pack PROJECT=business` → `dist/projects/business-1.0.0.alita`（zip 格式，可分发给其他 Agent 团队）。

### 15.3 三种暴露形态

```
              ┌──────────────────────────────────────┐
              │  AlitaSense Core (FastAPI)           │
              │  ├ /projects /sources /admin /pipeline │
              │  ├ /mcp/* (能力底座对外面)             │
              │  └ ProjectRegistry                    │
              └──────────────┬───────────────────────┘
                             │
       ┌─────────────────────┼─────────────────────┐
       ▼                     ▼                     ▼
 [MCP-style HTTP]      [REST primitive]      [Python SDK]
 GET  /mcp/tools       /projects /sources    pip install alita-sense-sdk
 POST /mcp/call        /pipeline /admin      Client(...).ask(project, q)
```

### 15.4 对外的 5 个 MCP 工具

| 工具 | 入参 | 用途 |
|---|---|---|
| `list_projects` | — | 列出底座挂载的所有项目 |
| `describe_project` | project_id | 项目详情 + 本体类层级摘要（前 50 类 + 30 OP） |
| `ask` | project_id, question, as_user | NL → SPARQL → SQL → 结果（含 chain + 证据） |
| `query_sparql` | project_id, sparql, as_user | SPARQL 直查（OBAC 自动注入） |
| `check_permission` | project_id, user, resource, action | OBAC 预检查（v1 简化按 scope_mode；v2 接 SWRL） |

所有工具都带 **project_id** 参数，确保未来多项目运行时（spec §15.6）能按项目路由。

工具协议向 MCP 看齐但走 HTTP（避免 stdio/SSE transport 复杂度）。**v2 升级到真 MCP SDK 时，SDK 用户代码无需改动**（Client API 不变，底层 transport 替换）。

### 15.5 Python SDK

```python
from alita_sense_sdk import Client

with Client(base_url="http://localhost:8800") as c:
    for p in c.list_projects():
        print(p.id, p.name)
    
    result = c.ask(project_id="business", question="蓝象的注册资本？", as_user="user_admin")
    print(result.answer, result.sparql)
    
    perm = c.check_permission("business", "user_finance", "lx:Enterprise")
    if not perm.allowed:
        print(perm.reason)
```

异步版本 `AsyncClient` 同接口（适合 LangGraph / FastAPI 等异步运行时）。

### 15.6 一期 vs 二期

**一期（已落地）**：静态层 —— 项目元数据 API + MCP + SDK
- 一个 AlitaSense 实例**只**真正运行 default 项目（即 business）
- `list_projects` / `describe_project` 返回的项目清单是**真实的元数据**（manifest + 文件清单）
- `ask` / `query_sparql` 仅对 default 项目生效；非 default 项目调用返回 `ok=false` 提示 v2 计划

**二期（待启动）**：运行时多项目支持
- 多 Ontop 容器编排（每项目 sidecar）
- SPARQL 路由层（按 project_id 选 endpoint）
- 项目热加载/卸载（上传 `.alita` 包 → 解压 → 启动 sidecar）
- 触发条件：第二个 reference project（如司法/财税）真的要上线时

### 15.7 决议

| 决策点 | 一期选择 |
|---|---|
| 首要消费方 | 蓝象内部其他垂直 Agent（同语言） |
| 优先暴露形态 | MCP-style HTTP + Python SDK + REST 同时具备 |
| Skill 包封装 | 目录 + zip（`make project-pack` 输出 `.alita`） |
| 认证 / 配额 | 暂不做（内部信任） |
| 多租户 | 单实例多域（一期：单 default 运行；二期：多项目并行） |

### 15.8 reference UI 处理

v1 的工商问数 Web UI（`/`、`/pipeline`、`/ontology`）**保留作演示用**，Sidebar 分组重整为「参考实现 · 工商域」（标 ⓘ 提示）和「平台」两组。底座对外能力面只走 `/mcp` + `/projects` + `/sources` + `/admin` + `/pipeline` 数据。

---

## Changelog

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-05-05 | v0.1 | 初稿 |
| 2026-05-05 | v0.2 | 关闭 6 个 Open Questions；Golden 集 50→30 题；新增 §10 股东穿透 + SWRL 执行的设计决策；Boundaries 加 OBAC 规则源单一约束 |
| 2026-05-05 | v0.3 | 关闭 Q7-9（CSV/MySQL、OBAC 完整方案、YAML 动词库）；标记 OBAC v3 与 OWL 2 QL profile 冲突并给出落地方案；新增 §11 OBAC 模型集成；Boundaries 加 profile 校验与禁止非 QL axiom |
| 2026-05-05 | v0.4 | 新增 §12 集成架构：Ontop 用官方 Docker 镜像；Agent ↔ Ontop 走 HTTP SPARQL（非 MCP/Skill）；v1 不引入 Skill 但留 v2 seam |
| 2026-05-08 | v0.5 | §12 增 12.4 存储架构（纯虚拟化无物化，显式拒绝 triple store）+ 12.5 Ontop 工具链复用边界（v1 自研轻量解析器，v2 调 CLI 用 bootstrap/validate/to-r2rml） |
| 2026-05-08 | v0.6 | 新增 §13 数据源管理：独立 `/sources` 一级菜单（与 settings 职责分离）；YAML 存储 + 密码脱敏 + 测试连接；M5b Phase A 已落地 |
| 2026-05-08 | v0.7 | 新增 §14 映射创作工作流：`/pipeline/new` 三阶段 wizard；启发式 AI 推断 + serialize/validate/save 端点；备份回滚机制；M5b Phase B 已落地 |
| 2026-05-09 | v0.8 | 新增 §15 能力底座：定位从样板 Agent 演进为水平能力层；Project Package 形式化（projects/business/）；`/mcp/tools` + `/mcp/call` 5 个工具；Python SDK；`make project-pack` 打包；M6 Phase 1 已落地，二期运行时多项目待启 |

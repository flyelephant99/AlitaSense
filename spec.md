# Spec: AlitaSense — 基于本体的智能问数 Agent

> **状态：** Draft v0.4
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
uv run uvicorn alita_sense.main:app --reload --port 8000

# 前端开发
cd apps/web
pnpm install
pnpm dev                              # http://localhost:3000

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

---

## Changelog

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-05-05 | v0.1 | 初稿 |
| 2026-05-05 | v0.2 | 关闭 6 个 Open Questions；Golden 集 50→30 题；新增 §10 股东穿透 + SWRL 执行的设计决策；Boundaries 加 OBAC 规则源单一约束 |
| 2026-05-05 | v0.3 | 关闭 Q7-9（CSV/MySQL、OBAC 完整方案、YAML 动词库）；标记 OBAC v3 与 OWL 2 QL profile 冲突并给出落地方案；新增 §11 OBAC 模型集成；Boundaries 加 profile 校验与禁止非 QL axiom |
| 2026-05-05 | v0.4 | 新增 §12 集成架构：Ontop 用官方 Docker 镜像；Agent ↔ Ontop 走 HTTP SPARQL（非 MCP/Skill）；v1 不引入 Skill 但留 v2 seam |

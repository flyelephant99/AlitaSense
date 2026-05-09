# AlitaSense 接入指南

> **写给：** 蓝象其他垂直智能体的开发者
> **目的：** 用 30 行代码把 AlitaSense 的本体问数能力嵌入你的 Agent
> **版本：** 0.8 / 2026-05-09

---

## 1. AlitaSense 是什么

AlitaSense 是蓝象 AI 数据空间的**本体能力底座**，提供：

- **本体驱动的自然语言问数**（NL → SPARQL → SQL → 结果，全链路自动）
- **OBAC 权限自动注入**（Agent 实际权限 = 委托人权限 ∩ Agent 策略，server-side 强制，不可绕过）
- **R2RML/OBDA 映射管理**（已声明的本体类 ↔ 关系数据库表）
- **多项目隔离**（每个项目 = 一个本体 + 一份映射 + 一套 OBAC）

**你不需要自己实现这些**，只要调用 5 个 MCP 工具或 Python SDK 就行。

---

## 2. 核心概念

### 2.1 项目（Project）

一个项目对应**一个完整的领域**：本体 + R2RML 映射 + OBAC 规则 + few-shot 示例 + 业务别名。

| 项目 ID | 内容 | 状态 |
|---|---|---|
| `business` | 蓝象工商企业数据（41 类 / 46 OP / 28 TriplesMap） | v1 上线 |
| `judicial` | 司法数据（规划中） | v2 |
| `fiscal` | 财税数据（规划中） | v2 |

你的 Agent 启动时先调 `list_projects()` 看哪些可用。

### 2.2 委托人 / 用户身份（as_user）

每次调用都需要传 `as_user` —— 真实的人类委托人 username。AlitaSense 用这个身份做 OBAC 权限收敛：

```
你的 Agent 实际能查到的数据 = as_user 的权限 ∩ 你的 Agent 策略 ∩ 项目内本体规则
```

**任何一边收紧，立即生效，无法绕过**。这是蓝象数据空间的安全保证。

v1 内置三个测试用户（在 OBAC v2 上线前用作演示）：

| username | 角色 | 范围 |
|---|---|---|
| `user_admin` | SystemAdmin | 全开（all_predicates） |
| `user_finance` | FinanceViewer | 拒绝 `regist_capital`、`actual_capital` 两个谓词 |
| `user_legal` | LegalAuditor | 仅特定法律相关谓词 |

生产接入时 `as_user` 由你的 Agent 上下游传递（一般是 SSO / IAM 集成的真实账号）。

### 2.3 服务地址

```
https://alita.lanxiang.com:8800       # 生产（暂未部署，沿用本机 8800）
http://localhost:8800                  # 本机开发
```

API 入口：`/mcp/tools` `/mcp/call` `/projects` `/sources` `/admin`

---

## 3. 三种接入方式（任选其一）

### 3.1 Python SDK（推荐内部 Python Agent）

**安装：**

```bash
pip install -e <path-to-AlitaSense>/apps/sdk-python
# v2 起将发到内部 PyPI： pip install alita-sense-sdk
```

**Hello World：**

```python
from alita_sense_sdk import Client

with Client(base_url="http://localhost:8800") as client:
    # 1. 看可用项目
    for p in client.list_projects():
        print(f"{p.id}: {p.name} v{p.version}")

    # 2. 在工商域问数据
    result = client.ask(
        project_id="business",
        question="蓝象的注册资本是多少？",
        as_user="user_admin",
    )
    print(result.answer)              # 自然语言答案
    print(result.sparql)              # 实际生成的 SPARQL
    print(f"耗时 {result.elapsed_ms}ms，{result.row_count} 行")
    for step in result.chain:         # 完整执行思维链
        print(f"  [{step.kind}] {step.title} ({step.elapsed_ms}ms)")

    # 3. 高级：直接 SPARQL
    rows = client.query_sparql(
        project_id="business",
        sparql="SELECT ?e ?n WHERE { ?e a :Enterprise; :entity_name ?n } LIMIT 5",
    )
    for row in rows.table:
        print(row)

    # 4. 权限预检查（可选，避免无谓的 SPARQL）
    perm = client.check_permission("business", "user_finance", "lx:Enterprise")
    if not perm.allowed:
        print(f"deny: {perm.reason}")
```

**异步版本** — 适合 LangGraph / FastAPI 等异步运行时：

```python
from alita_sense_sdk import AsyncClient

async def main():
    async with AsyncClient(base_url="http://localhost:8800") as client:
        result = await client.ask("business", "上海注册资本超 1 亿的科技公司")
        print(result.answer)
```

### 3.2 MCP-style HTTP（任意语言 / 任意 LLM Agent）

适合 Claude / GPT / 通义 等支持 MCP 协议的 LLM Agent，或非 Python 智能体（Go / Rust / TypeScript）。

**步骤：**

```bash
# 1. 列出可用工具
curl http://localhost:8800/mcp/tools

# 2. 调用工具
curl -X POST http://localhost:8800/mcp/call \
  -H "Content-Type: application/json" \
  -d '{
    "name": "ask",
    "arguments": {
      "project_id": "business",
      "question": "蓝象的注册资本是多少？",
      "as_user": "user_admin"
    }
  }'
```

**返回格式（统一）：**

```json
{
  "ok": true,
  "result": {
    "answer": "蓝象注册资本 1.5 亿元",
    "sparql": "SELECT ?cap WHERE { ... }",
    "row_count": 1,
    "table": [{"cap": "150000000"}],
    "chain": [
      {"step_no": 1, "kind": "INTENT", "title": "意图分类", "summary": "DATA"},
      {"step_no": 2, "kind": "GENERATE", "title": "SPARQL 生成", "elapsed_ms": 880},
      ...
    ],
    "elapsed_ms": 1250
  },
  "error": null
}
```

失败时 `ok=false` + `error` 含错误描述。

### 3.3 REST API（直接调底层端点）

如果你需要更细粒度的控制（例如只想拿本体类列表、看 R2RML 映射元数据等），直接调 REST 端点：

```
GET  /projects                          # 项目清单
GET  /projects/{id}                     # 项目详情
GET  /projects/{id}/aliases             # 业务别名
GET  /pipeline/topology                 # 数据管道拓扑
GET  /pipeline/triples-maps             # 全部 R2RML mapping
GET  /sources                           # 数据源列表（密码脱敏）
GET  /admin/users                       # OBAC 用户清单
POST /chat                              # 旧 chat 端点（reference UI 内部用）
```

完整 OpenAPI 文档：`http://localhost:8800/docs`（FastAPI Swagger）。

---

## 4. 5 个 MCP 工具详解

### 4.1 `list_projects`

返回当前底座挂载的所有项目。

| 入参 | 无 |
|---|---|
| 出参 | `Project[]` |

**Project schema：**
```typescript
{
  id: string,                    // 项目 ID（你后续工具调用用它）
  name: string,                  // 人类可读名称
  version: string,               // 项目语义化版本
  description: string,
  capabilities: string[],        // ["obda", "obac", "multihop", "chinese_ontology"]
  stats: {                       // 本体统计
    classes: number,
    object_properties: number,
    data_properties: number,
    triples_maps: number,
    derived_views: number
  },
  default_source: string,        // 默认数据源 ID
  is_default: boolean            // 该项目是否为底座的 default
}
```

**用途**：你的 Agent 启动时调一次，缓存项目清单 + 元数据。

### 4.2 `describe_project`

获取项目详情，含本体类层级摘要（前 50 类 + 前 30 个对象属性）。

| 入参 | `project_id: string` |
|---|---|
| 出参 | `ProjectDetail`（继承 Project + ontology_summary） |

**ontology_summary 结构：**
```typescript
{
  classes: [
    { iri, label, standard_name, comment },
    ...
  ],
  object_properties: [
    { iri, label, standard_name, domains[3], ranges[3] },
    ...
  ]
}
```

**用途**：第一次接入某项目前，把 ontology_summary 喂给你的 LLM 作为 schema 提示。如此 LLM 可以"理解这个项目有哪些类/属性"，写出更对路的问题。

### 4.3 `ask`

自然语言问数据。AlitaSense 自动完成 NL → SPARQL → SQL 改写 + OBAC 权限注入。

| 入参 | `project_id` `question` `as_user` |
|---|---|
| 出参 | `AskResult` |

**AskResult schema：**
```typescript
{
  ok: boolean,
  answer: string,                // 自然语言答案（CHAT 路径）；DATA 路径为空
  sparql: string,                // 注入 OBAC 后的 SPARQL
  raw_sparql: string,            // LLM 原始输出（OBAC 注入前）
  row_count: number,
  columns: string[],
  table: Record<string, any>[],  // 结果集（最多 50 行；多余截断）
  chain: ChainStep[],            // 全链路执行步骤
  elapsed_ms: number,
  error: string | null
}
```

**ChainStep schema：**
```typescript
{
  step_no, kind, title, summary, elapsed_ms
}
```

`kind` ∈ `INTENT` `GENERATE` `VALIDATE` `OBAC` `ONTOP` `CHAT`

**用途**：这是最常用的一个。直接把用户问题透传过来即可。

### 4.4 `query_sparql`

对熟悉本体的智能体（或 BI 场景），直接执行 SPARQL，OBAC 仍自动注入。

| 入参 | `project_id` `sparql` `as_user` |
|---|---|
| 出参 | `SparqlResult` |

```typescript
{
  ok: boolean,
  row_count: number,
  columns: string[],
  table: Record<string, any>[],
  elapsed_ms: number,
  obac_injected: boolean,        // OBAC 是否实际注入了 FILTER
  error: string | null
}
```

**例子：**
```python
result = client.query_sparql(
    project_id="business",
    sparql="""
    PREFIX : <http://ontofly.dev/ontology/>
    SELECT ?ent ?name WHERE {
      ?ent a :Enterprise ; :entity_name ?name .
    } LIMIT 5
    """,
    as_user="user_finance",
)
print(result.obac_injected)  # True，因为 user_finance 的 deny_list 触发了注入
```

### 4.5 `check_permission`

不实际查数据，只问"用户 X 是否能对资源 Y 执行动作 Z"。

| 入参 | `project_id` `user` `resource` `action` |
|---|---|
| 出参 | `PermissionResult` |

`action` ∈ `view` `edit` `delete` `share`（默认 `view`）

```typescript
{
  allowed: boolean,
  reason: string,
  user: { username, role, role_iri, agent_iri, scope_mode },
  denied_predicates: string[],
  allowed_predicates: string[],
  note: string
}
```

**用途**：Agent 在调 `ask` / `query_sparql` 前做本地决策，避免无效调用。

---

## 5. 高频场景代码

### 5.1 LangGraph 中嵌入

```python
from langgraph.graph import StateGraph
from alita_sense_sdk import AsyncClient

async def query_business_data(state):
    async with AsyncClient(base_url="http://alita:8800") as alita:
        result = await alita.ask(
            project_id="business",
            question=state["user_question"],
            as_user=state["current_user"],
        )
        return {"alita_answer": result.answer, "alita_evidence": result.table}

graph = StateGraph(YourState)
graph.add_node("query_alita", query_business_data)
# ...
```

### 5.2 Claude / GPT 通过 MCP Tool Use

伪代码（Anthropic / OpenAI tool use 风格）：

```python
import anthropic, httpx

# 1. 注册 AlitaSense 工具到你的 Claude session
ALITA_BASE = "http://localhost:8800"
tools_resp = httpx.get(f"{ALITA_BASE}/mcp/tools").json()
claude_tools = [
    {
        "name": t["name"],
        "description": t["description"],
        "input_schema": t["input_schema"],
    }
    for t in tools_resp
]

# 2. 在 Claude 对话里挂上这些工具
client = anthropic.Anthropic()
response = client.messages.create(
    model="claude-opus-4-7",
    tools=claude_tools,
    messages=[
        {"role": "user", "content": "帮我查蓝象的最终控股母公司"},
    ],
)

# 3. Claude 决定调 ask 工具时，转发到 AlitaSense
for block in response.content:
    if block.type == "tool_use":
        result = httpx.post(f"{ALITA_BASE}/mcp/call", json={
            "name": block.name,
            "arguments": {**block.input, "as_user": "current_user_session"},
        }).json()
        # 把 result 喂回 Claude，进入下一轮
```

### 5.3 多项目联合查询（v2 才支持运行时多项目）

v1 仅支持工商域查询。v2 上线后可以：

```python
projects = client.list_projects()
business = next(p for p in projects if p.id == "business")
judicial = next(p for p in projects if p.id == "judicial")

biz_result = client.ask(business.id, "蓝象有哪些行政处罚？")
jud_result = client.ask(judicial.id, "蓝象近三年的诉讼？")

# Agent 自己合并两份结果给用户
```

---

## 6. 自带项目接入（高级）

如果你要给底座**新增一个领域**（例如司法域），只需提交一个项目包：

### 6.1 项目包目录结构

```
my_project/
├── project.yaml          # manifest（必需）
├── tbox.ttl              # OWL 2 QL 本体（必需）
├── mapping.obda          # R2RML 映射（必需）
├── obac.yaml             # OBAC 谓词 + 规则（可选）
├── aliases.yaml          # 业务别名（可选）
├── few_shot/             # NL→SPARQL 示例（可选）
│   ├── basic.jsonl
│   └── multihop.jsonl
└── README.md
```

### 6.2 project.yaml 示例

```yaml
id: judicial                  # 全局唯一，snake_case
name: 司法数据
version: 1.0.0
description: 全国法院诉讼/裁判文书/失信被执行人数据

maintainer: lanxiang-judicial-team
license: proprietary

tbox: tbox.ttl
mapping: mapping.obda
obac: obac.yaml
fewshot_dir: few_shot
aliases: aliases.yaml

default_source: judicial_pg   # 必须存在于 /sources

capabilities:
  - obda
  - obac
  - multihop

stats:
  classes: 28
  object_properties: 35
  data_properties: 180
  triples_maps: 22
```

### 6.3 打包 + 提交

```bash
make project-pack PROJECT=judicial
# 输出: dist/projects/judicial-1.0.0.alita
```

**v1 阶段**：把 `.alita` 包发给蓝象 AI 团队，我们手动放到底座 `projects/` 目录后重启。

**v2 阶段**：开放 `POST /projects/install`（带认证）支持上传热加载。

### 6.4 提交前自检清单

- [ ] `project.yaml` 字段完整，`id` 全局唯一
- [ ] `tbox.ttl` 通过 OWL 2 QL profile 校验（不含 Functional / Transitive / Cardinality）
- [ ] `mapping.obda` 通过 `make lint-obac`
- [ ] `default_source` 已注册到 `/sources`
- [ ] few-shot 至少 3 条覆盖 basic / multihop / aggregate

详见 spec.md §11.4.1（OWL 2 QL profile 处理）+ §14.2（OBAC YAML 格式）。

---

## 7. 边界与限制

### 7.1 v1 一期边界

| 项 | 状态 |
|---|---|
| 项目元数据 API | ✓ 完整支持 |
| MCP 工具 | ✓ 5 个全部可用 |
| Python SDK | ✓ 同步 + 异步 |
| **运行时多项目** | ✗ v1 只能 default 项目执行 ask/query_sparql；其他项目仅能 list/describe |
| TypeScript SDK | ✗ v2 计划 |
| 真 MCP SDK 协议（SSE/stdio） | ✗ v2 计划，当前是 HTTP 适配 |
| 项目包热加载 | ✗ v2 计划，当前需重启底座 |
| 鉴权 / 配额 | ✗ v1 内部信任，v2 接入 IAM |

### 7.2 性能预期

| 场景 | 典型耗时 |
|---|---|
| `list_projects` / `describe_project` | <50ms |
| `ask`（DATA 路径） | 1.5–4s（含 LLM 生成） |
| `ask`（CHAT 路径，不查 DB） | 0.5–1.5s（含 LLM 回答） |
| `query_sparql` | 视底层 SQL 复杂度，500ms–5s |
| `check_permission` | <100ms |

### 7.3 错误码

| HTTP | 含义 | 处置 |
|---|---|---|
| 200 | 成功（含 `ok=false` 的业务错误） | 检查 `result.error` 或 `error` |
| 400 | 入参错误 | 检查工具 `input_schema` |
| 404 | 项目/资源不存在 | 先调 list 看可用 |
| 503 | 数据库不可达 / 底层组件失活 | 重试 / 联系运维 |
| 500 | 内部错误 | 把 trace 发给 AI 团队 |

---

## 8. 故障排查

**Q：调 `ask` 返回 `ok=false`：`v1 多项目运行时未实现`**

A：v1 阶段只能对 default 项目（business）执行 `ask`/`query_sparql`。先确认 `list_projects` 返回的 `is_default=true` 那条，用它的 id。

**Q：调 `ask` 返回 `pipeline error: request failed: Name or service not known`**

A：底层 Ontop 容器没起来（一般是 MySQL 不可达连锁）。检查 `docker ps` 看 `alita-ontop` 状态，或访问 `/health` 看子组件状态。

**Q：`check_permission` 总是 `allowed=false`**

A：v1 简化版只对 `scope_mode="all_predicates"` 用户返回 true（即 user_admin）。完整 SWRL 推理 v2 接入。如果你需要复杂权限判断，可以直接调 `ask` 让 server 端的 OBAC 注入处理。

**Q：返回的 SPARQL 看着没问题但结果集为空**

A：八成是 OBAC 把整张表过滤掉了。换个 `as_user="user_admin"` 试试看是不是结果集本身就是空。

---

## 9. 版本与兼容性

```
当前底座版本：     v0.8（M6 一期）
SDK 版本：         alita-sense-sdk 0.1.0
协议：             mcp-style-http（自定义，向 MCP 看齐）
预计 v1.0：        2026 Q3（含运行时多项目 + TypeScript SDK + IAM）
```

**SemVer 承诺**：
- minor 版本（0.8 → 0.9）：新增工具 / 字段，向后兼容
- major 版本（0.x → 1.0）：可能有 break，会提前 30 天通知
- 工具签名变更：旧名 + 新名共存至少一个 minor

---

## 10. 联系方式

- **问题反馈**：蓝象 AI 团队 / GitHub Issues
- **方案讨论**：spec.md §15 能力底座章节
- **示例代码仓**：`apps/sdk-python/examples/`

完整规范见 `spec.md`、设计决策见 commit log。

---

> **TL;DR**：装 `alita-sense-sdk` → `Client(...).ask("business", "你的问题", as_user="账号")` 就能用。其余按需查文档。

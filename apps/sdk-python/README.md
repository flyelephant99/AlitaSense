# alita-sense-sdk

> AlitaSense 能力底座 Python SDK · 让其他智能体一行 import 即用

## 安装

```bash
# v1 阶段：从 monorepo 直接安装
pip install -e apps/sdk-python

# v2 阶段（计划）：发到 PyPI
pip install alita-sense-sdk
```

## 快速使用

```python
from alita_sense_sdk import Client

with Client(base_url="http://localhost:8800") as client:
    # 1. 看有哪些项目
    for p in client.list_projects():
        print(p.id, p.name, p.capabilities)

    # 2. 在指定项目内问数据
    result = client.ask(
        project_id="business",
        question="蓝象的注册资本是多少？",
        as_user="user_admin",
    )
    print(result.answer)
    for step in result.chain:
        print(f"  [{step.kind}] {step.title} ({step.elapsed_ms}ms)")

    # 3. SPARQL 直查
    rows = client.query_sparql(
        project_id="business",
        sparql="SELECT ?e ?n WHERE { ?e a :Enterprise; :entity_name ?n } LIMIT 5",
    )
    for row in rows.table:
        print(row)

    # 4. 权限预检查
    perm = client.check_permission("business", "user_finance", "lx:Enterprise")
    if not perm.allowed:
        print(f"deny: {perm.reason}")
```

异步版本：

```python
from alita_sense_sdk import AsyncClient

async def main():
    async with AsyncClient(base_url="http://localhost:8800") as client:
        result = await client.ask("business", "上海注册资本超 1 亿的科技公司")
        print(result.answer)
```

## 工具清单

| 方法 | 对应 MCP 工具 | 说明 |
|---|---|---|
| `list_projects()` | list_projects | 列出底座挂载的所有项目 |
| `describe_project(id)` | describe_project | 项目详情 + 本体类层级摘要 |
| `ask(id, question, as_user)` | ask | 自然语言问数据 → answer + SPARQL + 证据链 |
| `query_sparql(id, sparql, as_user)` | query_sparql | SPARQL 直查（OBAC 自动注入） |
| `check_permission(id, user, resource, action)` | check_permission | OBAC 权限预检查 |

## 架构

SDK 是 `/mcp/call` 端点的薄封装。所有工具调用最终走：

```
SDK → POST /mcp/call → AlitaSense Core → ProjectRegistry → 项目实现 → DB
```

未来 v2 升级到真 MCP SDK（SSE / stdio transport）时，用户代码无需改动。

## 示例

见 `examples/hello.py`。一份完整的 hello-world 演示了 5 个工具全部调用。

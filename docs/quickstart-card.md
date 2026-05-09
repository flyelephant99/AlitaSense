# AlitaSense · 5 分钟接入速查卡

> **完整文档：** [integration-guide.md](./integration-guide.md)

## 1. 装 SDK

```bash
pip install -e <path-to-AlitaSense>/apps/sdk-python
```

## 2. 写 8 行代码

```python
from alita_sense_sdk import Client

with Client(base_url="http://localhost:8800") as c:
    for p in c.list_projects():
        print(p.id, p.name)
    
    answer = c.ask("business", "蓝象的注册资本？", as_user="user_admin")
    print(answer.answer)
    print(answer.sparql)
```

## 3. 5 个工具速查

| 工具 | 入参 | 用途 |
|---|---|---|
| `list_projects()` | — | 看有哪些项目 |
| `describe_project(id)` | project_id | 项目本体摘要（喂你的 LLM 当 schema） |
| `ask(id, q, user)` | 三必填 | NL 问数 → answer + SPARQL + chain |
| `query_sparql(id, sparql, user)` | 三必填 | SPARQL 直查（OBAC 自动注入） |
| `check_permission(id, user, res)` | 三必填 | 权限预检查 |

## 4. 当前可用项目

| ID | 名称 | 类数 | 注 |
|---|---|---|---|
| `business` | 蓝象工商数据 | 41 | v1 默认项目 |

## 5. 当前可用用户（v1 测试）

| username | 范围 |
|---|---|
| `user_admin` | 全开 |
| `user_finance` | 拒注册资本相关 |
| `user_legal` | 仅法律相关 |

## 6. 三条命令

```bash
# 看服务版本
curl http://localhost:8800/mcp/info

# 看工具签名
curl http://localhost:8800/mcp/tools

# 调一次工具
curl -X POST http://localhost:8800/mcp/call \
  -H "Content-Type: application/json" \
  -d '{"name":"list_projects","arguments":{}}'
```

## 7. 卡住了？

- 调 `/mcp/info` 看服务在不在
- 调 `list_projects()` 看有没有项目（应至少 1 个）
- 调 `ask` 报 `Name or service not known` → Ontop 没起，看 `docker ps`
- 调 `ask` 报 `503` → DB 不可达，换 user_admin 重试
- 详见 [integration-guide.md §8 故障排查](./integration-guide.md#8-故障排查)

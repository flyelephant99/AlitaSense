# AlitaSense 文档索引

> **写给两类读者：**
> - **接入方智能体开发者**（蓝象内部其他 Agent 团队） → 看下面 1
> - **AlitaSense 平台开发者**（参与底座代码维护） → 看下面 2

---

## 1. 接入指南（Agent 开发者必读）

### 推荐阅读顺序

1. **[quickstart-card.md](./quickstart-card.md)** —— 5 分钟速查（8 行代码跑通）
2. **[integration-guide.md](./integration-guide.md)** —— 完整集成手册
   - 概念（项目 / 委托人 / OBAC）
   - 三种接入方式（SDK / MCP HTTP / REST）
   - 5 个工具详细 schema
   - LangGraph / Claude / GPT 的代码示例
   - 自带项目接入（项目包格式 + 提交流程）
   - 故障排查

### 立刻能跑

```bash
pip install -e <path>/apps/sdk-python
python -c "
from alita_sense_sdk import Client
with Client('http://localhost:8800') as c:
    print([p.id for p in c.list_projects()])
"
```

### 实例代码

`apps/sdk-python/examples/hello.py` — 完整 5 工具调用 demo

---

## 2. 平台开发者参考

- **[../spec.md](../spec.md)** —— 产品规范 v0.8（含 §15 能力底座设计）
- **[../plan.md](../plan.md)** —— 实施计划
- **[../tasks.md](../tasks.md)** —— 任务拆解
- **[../mockups/](../mockups/)** —— UI 设计草稿
- **[../projects/business/](../projects/business/)** —— 工商域 reference 项目

---

## 3. 关键链接（live）

| 入口 | 说明 |
|---|---|
| `http://localhost:8800/docs` | FastAPI Swagger（完整 OpenAPI） |
| `http://localhost:8800/mcp/info` | MCP server 元信息 |
| `http://localhost:8800/mcp/tools` | 工具清单 + JSONSchema |
| `http://localhost:3030` | Web UI（reference + 平台管理） |
| `http://localhost:8080/sparql` | Ontop SPARQL endpoint（直接） |

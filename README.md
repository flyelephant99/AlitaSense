# AlitaSense

> 基于 OWL 2 QL 本体的对话式智能问数 Agent · 蓝象 AI 可信数据空间子模块
> 定位："Agent 版的企查查" — 自然语言问数全国工商企业数据

## 文档

- [`spec.md`](./spec.md) — 产品规范 (v0.4)
- [`plan.md`](./plan.md) — 实施计划 (v1.1)
- [`tasks.md`](./tasks.md) — Phase 3 任务清单 (40 任务)
- [`mockups/ui_v1.html`](./mockups/ui_v1.html) — 前端 UI 设计原型 (v3 · 暗/亮双主题)

## 架构

```
NL 问题
   │
   ▼  ┌─────────────────────────────┐
      │ Agent (Python · FastAPI)    │
      │  ├ Intent / Align / Clarify │
      │  ├ OBAC SWRL Patcher        │
      │  └ SPARQL Generator (LLM)   │
      └─────────────┬───────────────┘
                    │ HTTP SPARQL 1.1
                    ▼
      ┌─────────────────────────────┐
      │ Ontop 5.1.3 (官方镜像)      │
      │  TBox + R2RML mapping       │
      └─────────────┬───────────────┘
                    │ JDBC
                    ▼
      ┌─────────────────────────────┐
      │ PostgreSQL 15               │
      │  工商域表 + 派生 CTE 视图   │
      └─────────────────────────────┘
```

## 快速开始（v1 prototype）

```bash
# 一键启动
make demo

# 后端开发
make dev-agent     # uvicorn --reload :8000

# 前端开发
make dev-web       # next dev :3030

# 测试
make test          # pytest + vitest
make lint          # ruff + mypy + eslint
```

## 项目结构

```
alita-sense/
├── apps/
│   ├── agent/           Python FastAPI Agent
│   ├── web/             Next.js 对话 UI
│   └── ontop/           Ontop config + Dockerfile
├── ontology/            ONTOWING 导出的 TBox + R2RML + OBAC YAML (只读)
├── data/                PG schema 与 seed
├── tests/               输入文件 drop zone + Golden 集
├── mockups/             UI 设计原型
├── docker-compose.yml
└── Makefile
```

## 状态

🟡 Phase 4 (Implement) · M1 进行中

# Golden Test Set —— 工商域智能问数 30 题

本目录存放 v1 验收所需的 **30 条端到端正确率基线题**，由用户提供并完成正确答案标注。

## 验收硬指标

> 30 题端到端正确率 **≥ 80%**（即至少 24 题通过）

## 分档建议

| 档位 | 题数 | 内容 |
|---|---|---|
| 入门档 | ~15 | 单实体单条件，例："注册资本超 1 亿的公司有哪些" |
| 进阶档 | ~9 | 含本体类层级，例："上海的科技公司"（"科技公司"由本体展开为多个行业子类） |
| 高阶档 | ~6 | 含 OBAC 注入 / 多轮澄清 / 聚合 / 股东穿透 |

## 推荐文件格式

请按 **JSONL** 格式提供（每行一个 JSON 对象），文件命名为 `golden.jsonl`：

```jsonl
{"id": "Q001", "tier": "basic", "question": "注册资本超 1 亿的公司有哪些", "expected_sparql": "PREFIX lx: ... SELECT ?c WHERE { ... }", "expected_columns": ["company_name", "registered_capital"], "expected_row_count_hint": null, "notes": "可选：题目背景或评分备注"}
{"id": "Q002", "tier": "intermediate", "question": "上海的科技公司有哪些", "expected_sparql": "...", "expected_columns": ["...", "..."], "notes": "需要把 '科技公司' 展开为本体子类"}
{"id": "Q003", "tier": "advanced", "question": "找出 XX 公司的最终受益人", "expected_sparql": "...", "expected_columns": ["..."], "notes": "测试 §10.1 股东穿透；走 PG 递归 CTE 视图"}
```

### 字段说明

| 字段 | 必需 | 说明 |
|---|---|---|
| `id` | ✅ | 题号，建议 Q001 起 |
| `tier` | ✅ | `basic` / `intermediate` / `advanced` |
| `question` | ✅ | 自然语言问句（中文） |
| `expected_sparql` | ⭕ 二选一 | 期望的 SPARQL 查询（用于精确比对） |
| `expected_result_set` | ⭕ 二选一 | 期望的结果集 JSON（用于跑通后比对结果） |
| `expected_columns` | 可选 | 期望返回的列名（弱比对时用） |
| `notes` | 可选 | 评分边界、特殊说明 |

`expected_sparql` 和 `expected_result_set` 至少给一个：
- 给 SPARQL → 用 SPARQL 等价性比对（更严，但需要测试 runner 实现等价规整）
- 给结果集 → 用结果集比对（更宽，跑过即通过）

v1 起步建议**给结果集**，因为简单、可执行、不依赖等价性算法。

## 跑题命令

```bash
cd apps/agent
uv run pytest tests/golden/ -v --report=html
```

## 题目命中本体的提示

题目应能命中本体的关键能力：
- 类层级展开（"科技公司" → 多个行业子类）
- 派生属性（"最终受益人"，对应 §10.1 的 `lx:hasUltimateBeneficiary`）
- OBAC 阻断（同一题不同用户得到不同结果集，验证 §10.2 的 SWRL 注入）
- 多轮澄清（"头部公司" 触发反问）

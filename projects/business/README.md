# 蓝象工商数据项目（business）

AlitaSense 的第一个 reference project，验证「OWL 2 QL + Ontop + OBAC」全栈链路。

## 文件清单

| 文件 | 内容 |
|---|---|
| `project.yaml` | 项目 manifest |
| `tbox.ttl` | OWL 2 QL 本体（41 类 / 46 对象属性 / 246 数据属性） |
| `mapping.obda` | R2RML/OBDA 映射（28 TriplesMap，源表 12 个） |
| `obac.yaml` | OBAC 谓词函数 + SWRL 规则（v3 完整方案） |
| `aliases.yaml` | 业务别名（"科技公司" → 行业枚举展开等） |
| `few_shot/` | NL→SPARQL 示例（basic / multihop / aggregate） |

## 加载方式

AlitaSense Core 启动时由 `ProjectRegistry` 扫描 `projects/` 目录加载本项目。
其他智能体通过 MCP / SDK 调用 `ask(project_id="business", ...)` 使用此域。

## 数据源

- 默认源 `lanxiang_default`（10.99.83.13:3306/lanxiang，配置在 `apps/agent/sources.yaml`）
- 12 张源表：`t_base_entity_info` / `t_base_ent_shareholder` / ... 详见 mapping.obda

## 演示 UI

v1 提供完整的 web UI 作演示用：
- `/` 问数对话
- `/pipeline` 数据管道（拓扑 + R2RML 工作台）
- `/ontology` 本体可视化（继承图 + 关系图）
- `/admin` OBAC 管理

⚠ 这些 UI 仅作 reference。底座对外能力请走 `/mcp` 或 SDK，按 `project_id` 调用。

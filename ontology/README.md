# Ontology Inputs (用户提供，AlitaSense 只读)

本目录由 **ONTOWING 工具** 与 **OBAC 设计** 输出，AlitaSense 视为只读输入。**禁止手改**任何文件——需要修改请回到 ONTOWING / OBAC 设计源头修改后重新导出。

## Drop Zones

| 子目录 | 期望文件 | 来源 |
|---|---|---|
| `tbox/` | `蓝象工商数据0503.ttl` | ONTOWING 导出的 OWL 2 QL TBox（工商域 + OBAC 实体） |
| `mappings/` | `*.ttl` 或 `*.obda` | R2RML 或 Ontop OBDA 格式映射（如未与 TBox 同文件提供） |
| `obac/` | `obac_predicate_functions_builtin_v3.yaml` | OBAC 谓词函数库（L1-L4，含 SWRL 规则源） |
| `examples/` | `nl2sparql_examples.jsonl` | Few-shot NL→SPARQL 示例库（可选，AlitaSense 侧补充） |

## Profile 约束

`tbox/` 下的 TTL 必须满足 **OWL 2 QL profile**：

- ✅ 允许：subClassOf、subPropertyOf、domain/range、disjoint、inverse、symmetric、reflexive、asymmetric、irreflexive
- ❌ 禁止：`owl:FunctionalProperty`、`owl:TransitiveProperty`、基数约束、`owl:hasValue`、`owl:unionOf`、`owl:complementOf`、`owl:hasKey`

OBAC v3 中 `Functional`、`Transitive` 等标记 **不进 TBox**，由 `obac/` YAML 元数据记录，由 §11.4.1 的策略落地（DB 约束 / PG 视图）。

加载时 AlitaSense 会跑一次 profile 校验，发现非法 axiom 会强制剥离并打 WARN 日志。

## 文件命名

- 中文文件名（如 `蓝象工商数据0503.ttl`）允许，但 AlitaSense 内部代码引用时使用 ASCII 别名以避免编码问题。
- 版本化建议：文件名末尾带日期（YYYYMMDD）或版本号（v3）。

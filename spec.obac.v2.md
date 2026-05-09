# spec.obac.v2 · OBAC 权限模型 v2 设计

> **版本：** v2.0-draft · 2026-05-09
> **状态：** 设计稿（待评审 → 合入 spec.md §10/§11 或独立保留）
> **范围：** OBAC 谓词体系扩展 + 推理机 OOB 集成 + 编译器/Patcher 改造 + 权限管理 UI 重设
> **不在范围：** 推理机进入查询热路径（明确否决）、Skill/MCP 包装、跨域 OBAC 库合并（v3）
> **上游依赖：** spec.md v0.5 §10（OWL 2 QL 与执行机制）、§11（OBAC 模型集成）

---

## 0. 设计摘要（TL;DR）

OBAC v1 的真问题不是"代码简单"，而是**三件事同时不到位**：
1. **覆盖不到位**——12 个 L4 权限动词只激活 3 个，且全是 CRUD 类，缺审批/委托/审计/订阅闭环；62 条谓词中 23 条 disabled 形成"链式失活"，Agent 委托模型（spec §11.1）落不到执行层。
2. **正确性不到位**——L4 子属性闭包（`canEdit ⊆ canView` 等）写在 YAML 但编译器丢弃；多动词组合 patch 不支持；deny 语义缺位；`agent_iri` 不校验、`inject_ownership=False` 是后门。
3. **可验证性不到位**——没有策略 lint、没有 reasoner-as-oracle 测试，YAML 改动后无人能自动证明权限语义未漂移。

v2 的对策（一句话）：
> **推理机 Openllet 放进构建期 lint + 测试期 oracle**（不进热路径），**编译器补齐子属性闭包 + 多动词 + deny + 缓存**，**L4 动词激活到 8 个**（含新增 `canSubscribe`），**部门继承进 SWRL body**，**UI 仿飞书 Bitable 三层模型**（实体类/记录/字段），底层用 OBAC 谓词驱动。

---

## 1. 现状盘点（v1 实测）

### 1.1 谓词激活分布（基于 `tests/obac_predicate_functions_builtin_v3.yaml`）

| 层 | 总数 | active | disabled | disabled 项 |
|---|---|---|---|---|
| L1 顶层抽象 | 10 | 7 | 3 | hasAttribute / hasIdentifier / classifiedAs |
| L2 声明事实 | 30 | 22 | 8 | collaboratesWith / servesCustomer / locatedInRegion / delegatedFrom / assignedScope / backupBinding / createsType / taskInTeam |
| L3 派生事实 | 10 | 7 | 3 | isDelegateOf / isAuditorOf / isBackupOf |
| L4 权限动词 | 12 | 3 | 9 | canCreate / canApprove / canReject / canExport / canShare / canDelegate / canAudit / canAssign / canArchive |
| **小计** | 62 | **39** | **23** | |

### 1.2 链式失活示例

L4 disabled 动词的 SWRL body 引用了 L2/L3 disabled 谓词，呈级联：

```
canDelegate (disabled)
   └─ canApprove (disabled)        # canDelegate body: hasRole ∧ canApprove
        └─ approvalLimit (TBox 缺)
        └─ amount (TBox 缺)

canAudit (disabled)
   └─ isAuditorOf (disabled, L3)
        └─ assignedScope (disabled, L2)

canExport (disabled)
   └─ classificationLevel (TBox 缺)
   └─ clearanceLevel (TBox 缺)

canSubscribe (不存在)              # 新增动词
   └─ subscribesTo (不存在, L2)
   └─ hasSubscriptionScope (不存在, L2)
```

**结论：要激活一个 L4 动词，必须连同其依赖谓词 + TBox 数据属性一起开通。**v2 必须把"激活成本"明示，不能再"打开 status 字段就万事大吉"。

### 1.3 v1 实现层 8 个软肋

| # | 软肋 | 位置 | 影响 |
|---|---|---|---|
| 1 | L4 子属性公理被丢 | `swrl_compiler.py` 只处理 `owl_swrl`，OWL 公理 (`SubObjectPropertyOf(:canEdit :canView)`) 不进编译 | `canEdit` 不自动蕴含 `canView`，必须手动两次 patch |
| 2 | 每次请求重新编译 | `compile_predicate` 无缓存 | 高 QPS 下编译耗时叠加 |
| 3 | 字段脱敏靠 regex | `patcher._mask_predicates` 不处理 `;` 简写、不真删原 triple、依赖 BIND 双绑定 | 复杂 SPARQL 下脱敏可能失效或报错 |
| 4 | 单动词 patch | `patch_sparql(permission_verb=...)` 一次只能注一个动词 | "读+改"组合查询不支持 |
| 5 | 无 deny 语义 | 模型纯派生 allow-list | "禁止 X 角色看 Y 类资源" 不能优雅表达 |
| 6 | 无策略 lint | YAML 改动无自动校验 | 不可达规则、零绑定谓词、profile 违规可静默上线 |
| 7 | `inject_ownership=False` 后门 | `patcher.patch_sparql` 参数 | spec §7 "Always" 禁后门，但代码留口子 |
| 8 | `agent_iri` 不校验 | patcher 直接接受字符串 | 伪造 IRI 可能绕过 ownership 检查 |

---

## 2. v2 范围与非范围

| 维度 | v2 in | v2 out（留 v3 或永不做） |
|---|---|---|
| 动词数量 | L4 active 3 → 8（含 1 新增） | 全部 12 个激活留 v2.5 |
| 推理机 | Openllet @ 构建期 lint + 测试期 oracle | 推理机进运行时 SPARQL pipeline（永不） |
| 编译器 | 子属性闭包、多动词、缓存、deny | 完整 SWRL List built-ins（v3） |
| Patcher | AST 化字段脱敏、IRI 校验、关后门、policy fingerprint | 跨语句 SPARQL 改写（v3） |
| TBox 扩展 | `classificationLevel` / `clearanceLevel` / 订阅相关数据属性 | OWL 2 QL profile 降级（永不） |
| 部门继承 | `departmentInScope` 谓词 + PG CTE 视图 | 跨组织联邦推导（v3） |
| UI | 角色管理 / 实体权限 / 记录权限 / 字段权限 / 注入审计 / 策略 lint 仪表板（6 视图）| AI 配置面板（v3，留 seam） |

---

## 3. 推理机集成（OOB · 不进热路径）

### 3.1 决策与理由

**Ontop 是 OWL 2 QL（AC⁰）。** 在 SPARQL pipeline 中插入 Pellet/HermiT/Openllet 会：
- 破坏 AC⁰ 复杂度等级（spec §10.1 硬约束）
- 增加每查询 50–500ms 延迟
- 多一个 JVM 服务的运维负担
- 推理结果与 R2RML 改写 + PG 执行的语义难以对账

→ **不接入任何 reasoner 到 Agent ↔ Ontop 的 HTTP 路径上。**

但推理机在 OOB 场景有不可替代的价值：
- 一致性证明（OWL 2 QL profile + SWRL Horn 规则集是否自洽）
- 派生展开（子属性闭包、属性合成的预计算结果）
- 黄金允许集（给定 ABox，每个 Agent 对每个资源的可执行动词集）

### 3.2 推理机选型对比

| 候选 | 协议 | SWRL 支持 | OWL 2 QL Profile 校验 | Python 集成 | 维护活跃度 | 备注 |
|---|---|---|---|---|---|---|
| **Openllet (Galigeo fork)** | **BSD-3** | ✓ DL-safe | 通过 OWL API | subprocess (JAR) | ⚠ 2018+，仍可跑 | YAML `openllet_profile` 字段早已认它；血缘 = Pellet 2.x |
| Pellet (Stardog OSS) | AGPL-3 / 商业 | ✓ | 通过 OWL API | subprocess | ⚠ 商业为主 | **AGPL 与 Proprietary 项目冲突，否决** |
| OWLready2 + 内置 Pellet | LGPL-2.1（包装层）| ✓ Pellet 后端 | 间接 | **pip 原生** | ✓ 活跃 | 内置 Pellet 4.x JAR 的授权链不清晰，proprietary 项目存在合规审查风险 → 不作主选 |
| HermiT | LGPL-2.1 | ⚠ DL-safe 受限 | 通过 OWL API | subprocess | 🔴 ~2016 后基本停 | SWRL 弱，否决 |
| ELK | Apache-2.0 | ✗（仅 OWL 2 EL）| ✓ EL profile | subprocess | ✓ 活跃 | 无 SWRL，否决 |
| Apache Jena (built-in rule engine) | Apache-2.0 | ⚠ 需翻译为 Jena 规则 | ✓ via Profile API | subprocess | ✓ 活跃 | 可作 profile checker 备选 |
| RDFox | 商业（学术免费）| ✓ Datalog | ⚠ 部分 | HTTP/REST | ✓ 活跃 | 闭源，spec §7 排除商业不透明依赖 |

**结论：**
- **主推理机：Openllet 2.6.5（BSD-3）**——许可证最干净、SWRL 原生、与 YAML metadata 字段对齐、JVM subprocess 模式
- **Profile 校验器：Apache Jena `ProfileReportPrinter` CLI（Apache-2.0）**——专做 OWL 2 QL profile validation，输出结构化报告
- **不引入：** OWLready2、Pellet OSS、RDFox、Stardog

### 3.3 集成路径决策

**模式：subprocess + JSON 协议**——不引入 Python ↔ Java 运行时桥（JPype/Py4J），避免增加构建复杂度与版本耦合。

```
┌───────────────────────────────────────────────────────────────────────┐
│ apps/agent/src/alita_sense/reasoner/   ← 新增 Python 模块             │
│   ├─ openllet_runner.py     subprocess wrapper, JSON in/out           │
│   ├─ jena_profile.py        OWL 2 QL profile checker wrapper          │
│   └─ oracle.py              PolicyOracle (test/lint 共用)             │
├───────────────────────────────────────────────────────────────────────┤
│ apps/agent/vendor/reasoner/   ← 新增 vendored JARs (~50MB)            │
│   ├─ openllet-cli-2.6.5.jar                                           │
│   ├─ jena-cmds-5.x.jar                                                │
│   └─ README.md   (provenance + license + checksum)                    │
├───────────────────────────────────────────────────────────────────────┤
│ Dockerfile (build stage)                                              │
│   FROM eclipse-temurin:17-jre-alpine AS reasoner                      │
│   COPY apps/agent/vendor/reasoner /opt/reasoner                       │
│   # Python image FROM 阶段 COPY --from=reasoner /opt/reasoner /opt/   │
└───────────────────────────────────────────────────────────────────────┘
```

**Python wrapper 骨架（`openllet_runner.py`）：**
```python
# apps/agent/src/alita_sense/reasoner/openllet_runner.py
from __future__ import annotations
import json, subprocess, shutil
from dataclasses import dataclass
from pathlib import Path

OPENLLET_JAR = Path(__file__).parents[4] / "vendor/reasoner/openllet-cli-2.6.5.jar"

@dataclass(frozen=True)
class ReasonerResult:
    consistent: bool
    unsatisfiable_classes: tuple[str, ...]
    inferred_triples_path: Path        # N-Triples file produced by Openllet
    log: str

def run_openllet(
    *,
    tbox: Path,
    abox: Path | None = None,
    swrl_rules: Path | None = None,
    out_dir: Path,
    java: str = "java",
    heap: str = "1g",
    timeout: int = 60,
) -> ReasonerResult:
    """Run Openllet over TBox (+ optional ABox + SWRL) and capture inferred triples."""
    if not OPENLLET_JAR.exists():
        raise FileNotFoundError(f"Openllet JAR missing: {OPENLLET_JAR}")
    if shutil.which(java) is None:
        raise RuntimeError(f"java executable not on PATH: {java}")

    out_dir.mkdir(parents=True, exist_ok=True)
    inferred_path = out_dir / "inferred.nt"

    # Openllet CLI: `openllet realize -if N-TRIPLE -of N-TRIPLE <ontology>`
    cmd = [java, f"-Xmx{heap}", "-jar", str(OPENLLET_JAR), "realize",
           "-if", "TURTLE", "-of", "N-TRIPLE",
           "--input", str(tbox)]
    if abox: cmd += ["--input", str(abox)]
    if swrl_rules: cmd += ["--rules", str(swrl_rules)]
    cmd += ["--output", str(inferred_path)]

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    log = (proc.stdout or "") + (proc.stderr or "")
    consistent = proc.returncode == 0
    unsat = _parse_unsatisfiable(log)
    return ReasonerResult(consistent, unsat, inferred_path, log)

def _parse_unsatisfiable(log: str) -> tuple[str, ...]:
    # Openllet 输出 'Unsatisfiable classes: <iri1>, <iri2>'
    import re
    m = re.search(r"Unsatisfiable classes:\s*(.+)", log)
    if not m: return ()
    return tuple(x.strip() for x in m.group(1).split(",") if x.strip())
```

**Oracle wrapper 骨架（`oracle.py`）：**
```python
# apps/agent/src/alita_sense/reasoner/oracle.py
from rdflib import Graph, URIRef
from .openllet_runner import run_openllet

class PolicyOracle:
    """Materializes L4 verb extensions over a fixture ABox using Openllet."""

    def __init__(self, *, tbox: Path, abox: Path, swrl_rules_ttl: Path, work_dir: Path):
        result = run_openllet(tbox=tbox, abox=abox, swrl_rules=swrl_rules_ttl, out_dir=work_dir)
        if not result.consistent:
            raise RuntimeError(f"Ontology inconsistent: {result.unsatisfiable_classes}")
        self._g = Graph().parse(result.inferred_triples_path, format="nt")

    def allowed_verbs(self, agent: URIRef, resource: URIRef) -> set[str]:
        verbs = set()
        for verb in ("canView", "canEdit", "canCreate", "canDelete",
                     "canExport", "canDelegate", "canAudit", "canSubscribe"):
            pred = URIRef(f"http://lanxiang.com/obac/ontology/v1#{verb}")
            if (agent, pred, resource) in self._g:
                verbs.add(verb)
        return verbs

    def iter_allowed(self, verb: str):
        pred = URIRef(f"http://lanxiang.com/obac/ontology/v1#{verb}")
        return ((s, o) for s, p, o in self._g if p == pred)
```

**SWRL 输入格式：** YAML `source_code` 在 lint 阶段被翻译为 OWL/XML 序列化的 SWRL Rules 文档（Openllet 默认格式），写入 `ontology/derived/swrl_rules.owx`。翻译器复用 v1 已有的 `obac/swrl_parser.py`，反向序列化新增 `obac/swrl_serializer.py`（v2 工作量）。

**Profile checker（`jena_profile.py`）：**
```python
JENA_PROFILE_CMD = [
    "java", "-cp", str(JENA_LIB / "*"),
    "org.apache.jena.shacl.cmds.shacl_validate",  # 实际应是 owl-profile checker，
                                                    # 此处用 Jena 的 ProfileReport
    "--profile", "OWL2_QL", "--input", "<tbox.ttl>"
]
```
（具体 main class 要看 Jena 5.x 当前的 CLI 入口；本设计稿先占位，M-OBAC2.3 落地时按 release notes 锁定。）

### 3.4 接入点 1：构建期 lint（@ `make sync-ontology`）

**输入：** `ontology/tbox/lanxiang_business_0503.ttl` + `ontology/obac/obac_predicate_functions_builtin_v3.yaml`

**流程：**
```
make sync-ontology
   ├─ jena_profile_check(TBox)                  # Jena: OWL 2 QL profile 校验
   ├─ predicate_lint(YAML)                      # 纯 Python (rdflib)
   │    ├─ 必填字段完整性
   │    ├─ syntax/layer 枚举校验
   │    ├─ 重复 ID 检测
   │    ├─ active 谓词的 body 引用必须全部 active（链式失活检测）
   │    ├─ 不可达规则检测（head 不被任何 L4 间接引用）
   │    └─ 零绑定谓词警告（TBox 中无对应 property declaration）
   ├─ swrl_serialize(YAML → swrl_rules.owx)     # 新增 obac/swrl_serializer.py
   ├─ openllet_consistency(TBox + swrl_rules)   # subprocess: Openllet realize
   │    └─ 报告：consistent? / unsatisfiable classes / inferred 三元组数
   └─ subprop_closure_precompute(swrl_rules)    # 从 inferred 中抽 rdfs:subPropertyOf
        └─ 输出 ontology/derived/l4_subprop_closure.json
        例：{"canEdit": ["canView"], "canArchive": ["canEdit", "canView"]}
```

**输出物：**
- `ontology/derived/policy_lint_report.md`（人读，编译警告/错误汇总）
- `ontology/derived/l4_subprop_closure.json`（编译器消费）
- `ontology/derived/inferred.nt`（Openllet 物化结果，调试用）
- `ontology/derived/policy_fingerprint.txt`（SHA256 of YAML + closure + JAR 版本号）

**失败策略：** profile 违规 / 谓词重复 / Openllet 一致性失败 → 强制 fail；零绑定 / 链式失活 → WARN（可临时放过，但写入 chain log）。

### 3.5 接入点 2：测试期 oracle（@ pytest）

**Fixture 设计（session 级缓存，避免重复跑 Openllet）：**
```python
# apps/agent/tests/conftest.py
import pytest
from pathlib import Path
from alita_sense.reasoner.oracle import PolicyOracle

@pytest.fixture(scope="session")
def obac_oracle(tmp_path_factory) -> PolicyOracle:
    work = tmp_path_factory.mktemp("oracle")
    return PolicyOracle(
        tbox=Path("ontology/tbox/lanxiang_business_0503.ttl"),
        abox=Path("apps/agent/tests/fixtures/obac_oracle_abox.ttl"),
        swrl_rules_ttl=Path("ontology/derived/swrl_rules.owx"),
        work_dir=work,
    )
```

**测试模式：**
```python
def test_canview_patcher_matches_oracle(obac_oracle):
    """对 fixture ABox 中每个 (Agent, Resource) 对，
       Patcher 注入后的 SPARQL 在 Ontop+PG 上的结果集
       必须等于 Openllet oracle 计算的 canView 关系。"""
    for agent, resource in obac_oracle.iter_allowed("canView"):
        # ... assertions ...
```

**ABox 大小：** 50–100 资源 × 10–20 Agent，足够覆盖所有 L4 active 动词的 SWRL 规则分支。Openllet 在该规模下 realize 耗时 ~3–8s，session 级缓存后整轮 pytest 增加 ≤10s。

**CI 集成：**
- GitHub Actions / 内部 CI matrix 加 `setup-java@v4` step 准备 JRE 17
- `make test-obac` 单独 target 跑 oracle 测试，失败不 block 主单测但 block merge

### 3.6 不进热路径的硬约束

任何代码、任何配置都不允许：
- 在 `apps/agent/src/alita_sense/` **除 `reasoner/` 子模块外**任何文件 import Openllet / Jena / 任何 reasoner runner
- 在 docker-compose.yml 中加入 reasoner service（reasoner 仅在 build/test 阶段以 subprocess 形式运行）
- 在 SPARQL Patcher 之后追加任何"推理增强"步骤
- 在 production Docker image 的 final stage 包含 `vendor/reasoner/*.jar`（仅 builder/test stage 携带）

违反 → CI block（用 ruff custom rule + Dockerfile multi-stage 强制隔离）。

### 3.7 许可证与依赖管理

| 组件 | 许可 | 与本项目 (Proprietary) 兼容性 | 处置 |
|---|---|---|---|
| Openllet 2.6.5 JAR | BSD-3-Clause | ✓ 完全兼容 | vendored，标注 NOTICE |
| Apache Jena 5.x JAR | Apache-2.0 | ✓ 完全兼容 | vendored，标注 NOTICE |
| Eclipse Temurin JRE 17 | GPL-2.0 with Classpath Exception | ✓ Classpath Exception 允许商用打包 | docker base image |
| rdflib 7.x | BSD-3-Clause | ✓ 已使用 | pyproject.toml 已声明 |

`vendor/reasoner/README.md` 必须记录每个 JAR 的：origin URL、SHA256、license 文件副本、引入日期、引入人。CI 在每次 build 校验 SHA256 与白名单一致。

---

## 4. L4 动词体系扩展

### 4.1 v2 全量动词清单

| ID | 动词 | 别名 | v1 状态 | v2 状态 | 决策依据 |
|---|---|---|---|---|---|
| L4-01 | canView | 可查看 | active | **active** | spec §8 硬指标 + 飞书"可阅读" |
| L4-02 | canEdit | 可编辑 | active | **active** | spec §8 硬指标 + 飞书"可编辑" |
| L4-03 | canCreate | 可新增 | disabled | **active** | 飞书"可新增"，CRUD 闭环 |
| L4-04 | canDelete | 可删除 | active | **active** | 飞书"可删除"，CRUD 闭环 |
| L4-05 | canApprove | 可审批 | disabled | disabled（v2.5）| 工作流场景，依赖 amount/approvalLimit |
| L4-06 | canReject | 可驳回 | disabled | disabled（v2.5）| 同上 |
| L4-07 | canExport | 可导出 | disabled | **active** | 工商数据导出独立管控 |
| L4-08 | canShare | 可分享 | disabled | disabled（v2.5）| 跨部门分享后置 |
| L4-09 | canDelegate | 可转授权 | disabled | **active**（重定义） | spec §11.1 Agent 委托模型核心 |
| L4-10 | canAudit | 可审计 | disabled | **active** | 合规闭环必备 |
| L4-11 | canAssign | 可指派 | disabled | disabled（v2.5）| 团队任务后置 |
| L4-12 | canArchive | 可归档 | disabled | disabled（v2.5）| 资料生命周期后置 |
| **L4-13** | **canSubscribe** | **可订阅** | — | **active**（新增）| 企查查核心：订阅企业变更 |

**v2 active L4 = 8 个**：canView / canEdit / canCreate / canDelete / canExport / canDelegate / canAudit / canSubscribe。

### 4.2 激活成本（依赖图）

| L4 动词 | 直接依赖（need active） | TBox 数据属性需新增 | 备注 |
|---|---|---|---|
| canView | （无新增）| — | 仅扩 body 加部门继承分支 |
| canEdit | （无新增）| — | |
| canCreate | L2 createsType（disabled→active）| — | YAML status 改 active 即可 |
| canDelete | （无新增）| — | |
| canExport | canView（active）| **classificationLevel**（资源）+ **clearanceLevel**（人/Agent）| 扩 TBox |
| canDelegate | （body 重定义后清零依赖）| — | 见 §4.3 |
| canAudit | L3 isAuditorOf（disabled→active）→ L2 assignedScope（disabled→active） | — | 双层解锁 |
| canSubscribe | L2 subscribesTo（新增）+ L2 hasSubscriptionScope（新增）| **subscriptionType / startDate / endDate**（订阅记录）| 见 §4.4 |

### 4.3 canDelegate 重定义（关键改动）

**v3 原 body：**
```
hasRole(?p, :ManagerRole) ^ canApprove(?p, ?perm) -> canDelegate(?p, ?perm)
```
> 语义："Manager 可以委托自己有的审批权"。
> 问题：与 spec §11.1 "委托人 → Agent" 模型不一致；canDelegate 仅限审批权过窄。

**v2 新 body（拟）：**
```
holdsPermission(?owner, ?verb, ?r) ^
  isPotentialAgent(?agent, ?owner) ^
  swrlb:notEqual(?verb, "canDelegate")             # 防递归委托
  -> canDelegate(?owner, ?agent, ?verb, ?r)
```
> 语义："Owner 可以把任意非委托权委托给一个潜在 Agent"。
> 注意 arity 从 2 升到 4，需要编译器支持高 arity 头原子。
> `holdsPermission` 是新增的 meta-谓词，等价于"对 ?r 持有 ?verb"——通过 OWL 2 QL 表达不便，留 v2.5 作 reified relation 处理。
> v2 第一版可降级为 arity=2：`canDelegate(?owner, ?agent)` 表示"owner 可任命 agent"，具体动词授权走 AgentCredential 实例的 grants_actions。

**取舍：v2 落地用 arity-2 降级版**：
```
canDelegate(?owner, ?agent) ←
    actsOnBehalfOf(?agent, ?owner) ∧
    hasRole(?owner, ?role) ∧
    inheritsRole(?role, :DelegatorRole)
```
高 arity 的精细动词级委托留 v2.5。

### 4.4 canSubscribe 完整定义（新增）

**TBox 扩展：**
```turtle
:subscribesTo a owl:ObjectProperty ;
    rdfs:domain :Participant ;
    rdfs:range :SubscriptionRecord .

:hasSubscriptionScope a owl:ObjectProperty ;
    rdfs:domain :SubscriptionRecord ;
    rdfs:range :Resource .

:SubscriptionRecord a owl:Class ;
    rdfs:subClassOf :ResourceItem .

:subscriptionType a owl:DatatypeProperty ;
    rdfs:domain :SubscriptionRecord ;
    rdfs:range xsd:string .       # "工商变更" | "股东变更" | "法律风险" | "经营异常"

:startDate, :endDate a owl:DatatypeProperty ;
    rdfs:domain :SubscriptionRecord ;
    rdfs:range xsd:date .
```

**SWRL 规则（YAML 新增 L4-13）：**
```yaml
- id: L4-13
  name: canSubscribe
  alias: 可订阅
  layer: L4
  syntax: owl_swrl
  language: SWRL
  status: active
  entrypoint: lx:canSubscribe
  summary: Agent 可订阅资源变更，需持有 canView 且订阅记录在有效期
  source_code: |
    canView(?p, ?r) ^
      subscribesTo(?p, ?sub) ^
      hasSubscriptionScope(?sub, ?r) ^
      swrlb:greaterThanOrEqual(?today, ?sub.startDate) ^
      swrlb:lessThanOrEqual(?today, ?sub.endDate)
      -> canSubscribe(?p, ?r)
    SubObjectPropertyOf( :canSubscribe :canView )
  scopes: ["business_data", "enterprise_change"]
```

`?today` 由 patcher 在注入时绑定为 `xsd:date(NOW())` 字面量。

### 4.5 部门继承——`canView` body 扩展

**新增 L2 派生谓词 `departmentInScope`（PG CTE）：**
```sql
CREATE OR REPLACE VIEW v_department_in_scope AS
WITH RECURSIVE scope(parent, child) AS (
    SELECT id, id FROM department                       -- 自反
    UNION
    SELECT d.parent_id, d.id FROM department d          -- 父→子
    UNION
    SELECT s.parent, d.id                               -- 传递闭包
        FROM scope s JOIN department d ON d.parent_id = s.child
)
SELECT parent, child FROM scope;
```
通过 R2RML 暴露为 `lx:departmentInScope(?parent_dept, ?child_dept)`。

**`canView` body 增加析取分支（YAML L4-01 改写）：**
```yaml
source_code: |
  # 原 v3 分支（保留）
  isOwnerOf(?p, ?r) -> canView(?p, ?r)
  hasAuthorityOver(?p, ?r) -> canView(?p, ?r)
  isStakeholderOf(?p, ?r) -> canView(?p, ?r)

  # v2 新增：部门继承分支
  belongsToDepartment(?p, ?d_p) ^
    belongsToDepartment(?r, ?d_r) ^
    departmentInScope(?d_p, ?d_r)
    -> canView(?p, ?r)

  # v2 新增：Agent 委托分支（spec §11.4.2 已有，重申）
  actsOnBehalfOf(?a, ?owner) ^
    canView(?owner, ?r) ^
    delegatedPermissionScope(?a, ?role) ^
    roleAppliesTo(?role, ?r)
    -> canView(?a, ?r)
```

**业务示例：**
- 政务一部销售 → 政务一部合同 ✓ （直接同部门）
- 政务总监 → 政务一部 + 政务二部合同 ✓ （`departmentInScope` 闭包）
- 财务 → 政务一部合同 ✗ （`departmentInScope` 无路径）

---

## 5. 编译器与 Patcher 改造

### 5.1 L4 子属性闭包（解决软肋 1）

**改 `swrl_compiler.py`：**

新增 `OWLAxiomParser`，处理 `source_code` 里出现的 `SubObjectPropertyOf(:sub :super)` 行：
- 构建 `subprop_graph: dict[verb → list[verb]]`
- 编译期把 `compile_predicate("canView")` 改写为 `UNION` 包含 `canView` 自身规则 + `canEdit` 规则 + `canCreate` 规则（一切 ⊆ canView 的子属性）

**消费 `ontology/derived/l4_subprop_closure.json`**（构建期 lint 输出）→ 不再每次启动时重算。

### 5.2 多动词 patch（解决软肋 4）

**改 `patcher.patch_sparql`：**
```python
def patch_sparql(
    sparql: str,
    *,
    library: OBACLibrary,
    permission_verbs: list[str],          # ← 改：单数 → 列表
    combinator: Literal["AND", "OR"] = "AND",  # ← 新增
    agent_iri: str,
    ...
) -> PatchResult:
```
- `combinator="AND"`：所有动词的 pattern 必须同时满足（资源同时可读+可写场景）
- `combinator="OR"`：任一动词满足即可（"凡是该 agent 触及的资源" 报表场景）

向后兼容：`permission_verb=str` 仍接受，等价 `permission_verbs=[str]`。

### 5.3 Deny 语义（解决软肋 5）

**YAML 新增 `deny_rules` 顶层 section：**
```yaml
deny_rules:
  - id: DENY-01
    summary: 临时工不得查看薪资字段
    rule: |
      hasRole(?p, :TempStaffRole) ^
        ?r rdf:type :SalaryRecord
        -> denyView(?p, ?r)
  - id: DENY-02
    summary: 跨域 Agent 不得审计
    rule: |
      isCrossDomainAgent(?a) -> denyAudit(?a, ?r)
```

**编译规则：**
- 任何 `canX(?p, ?r)` 注入时，自动追加 `FILTER NOT EXISTS { <denyX pattern> }`
- deny 优先级最高，与 allow 规则冲突时 deny 胜出

### 5.4 字段级动词（属性 × 动词三元组）

**当前模型：** L4 动词 = `canX(agent, resource)`，二元，资源粒度。

**v2 增强：** 引入"属性级动词"，形态：
```
canViewAttribute(?p, ?r, ?attr_iri)
canEditAttribute(?p, ?r, ?attr_iri)
```
其中 `?attr_iri` 是字段的 IRI（例：`lx:contractAmount`）。

**实现：**
- YAML 增加 `attribute_verbs` section，定义哪些 L4 动词有"字段级版本"
- Patcher 在 SPARQL 处理时遍历 SELECT 投影列，对每个变量 ?v 找其源 triple `?r <attr_iri> ?v`，按 `canViewAttribute(?p, ?r, attr_iri)` 决定保留 or BIND mask

**字段脱敏改造（解决软肋 3）：** 用 `rdflib` 的 SPARQL algebra 解析 SPARQL，构造 AST 后做属性级权限决策，发射回字符串。**杜绝 regex pattern 替换。**

### 5.5 编译缓存（解决软肋 2）

```python
@lru_cache(maxsize=128)
def _compile_cached(library_fingerprint: str, target: str, max_depth: int) -> CompiledPattern:
    ...
```
- key = (policy_fingerprint, target_verb, max_depth)
- 缓存 `?_obac_agent` 占位符版本，patcher 调用时再做 IRI 替换

### 5.6 IRI 校验 + 关后门（解决软肋 7、8）

**IRI 校验：**
```python
def patch_sparql(..., agent_iri: str, agent_class: str = "lx:Agent"):
    if not _validate_agent_iri(agent_iri, agent_class, library):
        raise PatchError(f"agent_iri {agent_iri!r} is not an instance of {agent_class}")
```
校验方式：构建期把所有 Agent IRI 从 ABox 抽出来生成白名单（或运行时一次 SPARQL ASK）。

**关后门：**
- 删除 `inject_ownership` 参数
- 真有"管理员可读全量"需求 → 走 OBAC YAML 加 `:AdminRole hasAuthorityOver ?r`，让推理产生允许，而不是绕过 patcher

### 5.7 策略指纹（policy fingerprint）

每次 patch 在 `chain_detail()` 输出加：
```python
"policy_fingerprint": "sha256:abc123...",  # = SHA256(YAML_bytes + closure_json_bytes)
"library_version": "v3.0",
"active_l4_count": 8,
"deny_rules_applied": ["DENY-01"],
```
让审计能区分"同一查询在 OBAC 不同版本下行为"。

---

## 6. UI 视图草案（仿飞书 Bitable，6 视图）

### 6.1 主视图 · 角色管理（V1 - Roles）

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ 高级权限 [●开启]    [仅自定义角色可访问 ▾]                              👤 管理员 ⚙️ × │
├──────────────────┬──────────────────────────────────────────────────────────────────────┤
│ 系统角色         │  PM组                                              👥 14 人 [✏ 编辑] │
│  • 管理员 (单一) │ ┌──────────────────────────────────────────────────────────────────┐ │
│ ─────────────    │ │ [实体权限] [仪表盘权限] [自动化权限] [策略审计] [其他]           │ │
│ 自定义角色       │ ├────────────────┬─────────────────────────────────────────────────┤ │
│                  │ │ 🔍 搜索实体... │ 实体类权限                          [可编辑 ▾] │ │
│                  │ │ ▣ Enterprise   │ ◯ 可管理  ● 可编辑  ◯ 仅可阅读  ◯ 无权限       │ │
│                  │ │ ▣ Contract     │                                                 │ │
│  • PM组       ◀  │ │ □ Invoice      │ 详细权限                                        │ │
│  • 销售运营      │ │ □ Payment      │ ┌─ 记录权限 ────────────────── [部分可编辑 ▾] │ │
│  • 销售          │ │ □ Subscription │ │ 可对记录的操作:                            │ │
│  • 财务          │ │ □ AuditLog     │ │   ☑可新增  ☑可删除  ☑可导出  ☐可订阅      │ │
│  • PR/GR相关     │ │ □ ...          │ │ 可编辑/删除范围:                           │ │
│  • HR            │ │                │ │   ◯ 所有记录                               │ │
│  • PM组负责人    │ │                │ │   ● 与本人相关的记录                       │ │
│  • 产研          │ │                │ │   ◯ 与本人所在部门相关 (含子部门 ☑)        │ │
│ [+ 添加角色]     │ │                │ │ Owner触发字段: ☑相关人员 ☑销售 ☑Owner      │ │
│ ─────────────    │ │                │ ├─ 字段权限 ────────────────── [自定义 ▾]   │ │
│ 通过 AI 配置(v3) │ │                │ │   字段名         │可阅读│可新增│可编辑    │ │
│ 帮助中心         │ │                │ │   契约金额       │  ☑   │  ☑   │  ☑       │ │
│                  │ │                │ │   客户身份证     │ MASK │  ☐   │  ☐       │ │
│                  │ │                │ │   ...                                      │ │
│                  │ │                │ └─                                          │ │
│                  │ │                │ [💾 保存]  [📋 保存并预览]                     │ │
│                  │ └────────────────┴─────────────────────────────────────────────────┘ │
└──────────────────┴──────────────────────────────────────────────────────────────────────┘
```

**与飞书的差异（保持的 + 新增的 + 砍掉的）：**
- ✅ 三栏布局（角色 / 实体 / 详细权限）：保持
- ✅ 数据表权限的 4 档预设 → 改为"实体类 4 档预设"
- ✅ 记录权限 + 字段权限二级展开：保持
- 🆕 实体类 list 区分内置（▣ 灰底）vs 自定义（□）
- 🆕 "可对记录的操作" 多了 `可导出` `可订阅`（OBAC L4 动词）
- 🆕 "可编辑/删除范围" 多了 `与本人所在部门相关`（部门继承），子部门勾选包含传递闭包
- 🆕 字段权限里的"可阅读" 列除 ☑/☐ 外多 `MASK` 选项（字段脱敏 token）
- ❌ **系统角色仅保留"管理员"一项**（飞书的 所有者/编辑者/阅读者 三档粒度太粗，对 OBAC 的细粒度权限模型反而是噪声；OBAC 中所有非"系统级 root 操作"的角色统一走自定义角色，能完整使用 L4 动词 + 部门继承 + 字段脱敏全套表达力）

### 6.2 视图 · 角色 ↔ 动词 capability 矩阵（新增 V2 - Capability Heatmap）

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ 能力矩阵                                                       [按动词 ▾] [按角色 ▾]   │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│                  │ View │ Edit │Create│Delete│Export│Deleg.│Audit │Subscr│              │
│ ─────────────    │      │      │      │      │      │      │      │      │              │
│ 管理员 (sys)      │  ●   │  ●   │  ●   │  ●   │  ●   │  ●   │  ●   │  ●   │              │
│ PM组             │  ◐   │  ◐   │  ◐   │  ○   │  ◐   │  ○   │  ○   │  ◐   │              │
│ 销售运营          │  ◐   │  ○   │  ○   │  ○   │  ○   │  ○   │  ○   │  ◐   │              │
│ 销售              │  ◐   │  ○   │  ○   │  ○   │  ○   │  ○   │  ○   │  ○   │              │
│ 财务              │  ◐   │  ◐   │  ○   │  ○   │  ●   │  ○   │  ◐   │  ○   │              │
│ HR                │  ◐   │  ○   │  ○   │  ○   │  ○   │  ○   │  ○   │  ○   │              │
│ ...               │      │      │      │      │      │      │      │      │              │
│                                                                                         │
│ 图例:  ● 全量    ◐ 部分（含 scope 限制）   ○ 无    ⛔ 显式 deny                          │
│                                                                                         │
│ [⬇ 导出 CSV]   [🔍 单元格点开看具体规则触发链]                                          │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

热力图支持点开任意单元格，跳转到 §6.5 注入审计视图查看该 (角色, 动词) 的实际 SWRL 触发链。

### 6.3 视图 · 部门继承配置（新增 V3 - Department Scope）

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ 部门继承配置 · PM组                                                       [💾 保存]      │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│ 角色所属部门（Role × Department 绑定）                                                  │
│   PM组 关联部门:                                                                        │
│     ☑ 政务一部                                                                          │
│     ☑ 政务二部                                                                          │
│     ☐ 商业一部                                                                          │
│     ☐ ... [+ 关联更多]                                                                  │
│                                                                                         │
│ 部门可见范围（departmentInScope 闭包预览）                                              │
│   政务一部 → 可见数据:                                                                  │
│     ▾ 政务一部 (本部门)                  · 1,243 records                                │
│     ▾ 子部门:                                                                           │
│       · 政务一部-电子政务组              · 312 records                                  │
│       · 政务一部-数据治理组              · 487 records                                  │
│   政务二部 → 可见数据:                                                                  │
│     ▾ 政务二部 (本部门)                  · 892 records                                  │
│       · ... [展开]                                                                      │
│                                                                                         │
│ 应用预览（生成的 canView body 分支）                                                    │
│ ┌───────────────────────────────────────────────────────────────────────────────────┐ │
│ │ # 部门继承分支                                                                    │ │
│ │ ?p lx:belongsToDepartment ?d_p .                                                  │ │
│ │ ?r lx:belongsToDepartment ?d_r .                                                  │ │
│ │ ?d_p lx:departmentInScope ?d_r .                                                  │ │
│ └───────────────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

### 6.4 视图 · 字段权限矩阵（融合飞书字段权限 + OBAC 属性级）

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ 字段权限 · PM组 / Enterprise 实体                                          [💾 保存]    │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│   字段权限模式: ◯ 所有字段一致  ● 自定义                                                │
│                                                                                         │
│   字段名             │ 类型     │ 可阅读 │ 可新增 │ 可编辑 │ 脱敏Token │ 来源规则      │
│ ─────────────────── │ ──────── │ ────── │ ────── │ ────── │ ────────  │ ──────────── │
│   企业名称           │ string   │   ☑    │   ☑    │   ☑    │     —     │ 默认开放      │
│   统一社会信用代码    │ string   │   ☑    │   ☑    │   ☑    │     —     │ 默认开放      │
│   注册资本           │ decimal  │   ☑    │   ☑    │   ◑    │     —     │ Owner-only    │
│   法定代表人身份证   │ string   │  MASK  │   ☐    │   ☐    │   ●●●●    │ DENY-01 触发  │
│   股东列表           │ ref      │   ☑    │   ☐    │   ☐    │     —     │ 派生只读      │
│   关联诉讼           │ ref      │   ◑    │   ☐    │   ☐    │     —     │ canSubscribe  │
│   ...                                                                                   │
│                                                                                         │
│   图例: ☑ 允许   ☐ 不允许   ◑ 条件允许（点开看规则）   MASK 脱敏（值替为 token）       │
│                                                                                         │
│   📌 提示: 5 个字段被 deny rule 触发脱敏，2 个字段无角色可写入。                         │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

### 6.5 视图 · OBAC 注入审计（运行时 chain log 可视化）

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ 查询审计 · Q-2026-05-09-00347                                            [⬅ 返回列表]   │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│ 用户问题: "查 政务一部 5 月签的合同"                                                    │
│ 用户身份: Agent agent-007  · 委托人: zhangsan@gov.lanxiang  · 角色: PM组               │
│ 策略指纹: sha256:7a3b...e201  · L4 active: 8  · Deny rules: 1 applied                  │
│                                                                                         │
│ ╔═ Chain ═══════════════════════════════════════════════════════════════════════════╗ │
│ ║ 1. NL → Intent           查询 (Contract) WHERE department=政务一部 AND month=5    ║ │
│ ║ 2. Align                 lx:Contract / lx:signedDate / lx:belongsToDepartment    ║ │
│ ║ 3. SPARQL Gen (LLM)      [展开原始 SPARQL]                                        ║ │
│ ║ 4. OBAC Patcher                                                                   ║ │
│ ║    动词: canView (combinator=AND)                                                 ║ │
│ ║    Agent 校验: ✓ agent-007 ∈ lx:Agent                                            ║ │
│ ║    触发分支:                                                                      ║ │
│ ║      ✓ 部门继承   政务一部 → 政务一部 (departmentInScope 自反)                    ║ │
│ ║      ✓ 委托链     agent-007 ──actsOnBehalfOf──> zhangsan ──hasAuthorityOver──> r ║ │
│ ║      ✗ Owner      不命中                                                          ║ │
│ ║    Deny 检查: ✓ DENY-01 通过 (Contract 不含薪资字段)                              ║ │
│ ║    字段脱敏: 法定代表人身份证 → ●●●●                                              ║ │
│ ║ 5. SPARQL Final          [展开注入后 SPARQL]   [DIFF vs LLM 原文]                ║ │
│ ║ 6. Ontop → SQL           [展开 SQL]                                               ║ │
│ ║ 7. PG 结果                123 行 (其中 12 行的 法定代表人身份证 被脱敏)            ║ │
│ ╚═══════════════════════════════════════════════════════════════════════════════════╝ │
│                                                                                         │
│ Oracle 对照: ✓ Openllet 在测试 ABox 上对该 (agent-007, *) 的允许集与本次 SPARQL 输出一致│
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

### 6.6 视图 · 策略 Lint 仪表板（构建期产物可视化）

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ 策略 Lint · 最近构建 2026-05-09 14:32:11                  指纹: sha256:7a3b...e201      │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│ ┌─ 总览 ───────────────────────────────────────────────────────────────────────────┐   │
│ │  Active 谓词: 39 / 62              Active L4: 8 / 13                              │   │
│ │  规则总数:  47                      不可达规则: 0  ✓                              │   │
│ │  零绑定谓词: 2  ⚠                   OWL 2 QL 违规: 0  ✓                           │   │
│ │  子属性闭包: canEdit ⊆ canView      Deny rules: 2                                 │   │
│ │  Openllet 一致性: ✓ 通过                                                          │   │
│ └────────────────────────────────────────────────────────────────────────────────────┘   │
│                                                                                         │
│ ┌─ 警告详情 ───────────────────────────────────────────────────────────────────────┐   │
│ │  ⚠ 零绑定谓词 (2)                                                                  │   │
│ │     L2-13 servesCustomer       — TBox 已声明但 ABox 0 实例                        │   │
│ │     L2-14 locatedInRegion      — TBox 已声明但 ABox 0 实例                        │   │
│ │                                                                                   │   │
│ │  💡 链式失活提示 (5)                                                              │   │
│ │     canApprove → 缺 amount/approvalLimit 数据属性                                 │   │
│ │     canShare   → 缺 shareScopeAllowed 谓词                                        │   │
│ │     ...                                                                           │   │
│ └────────────────────────────────────────────────────────────────────────────────────┘   │
│                                                                                         │
│ ┌─ Oracle 测试 ────────────────────────────────────────────────────────────────────┐   │
│ │  最近一次 oracle 跑分: 2026-05-09 14:35:02                                        │   │
│ │  覆盖: 85 (Agent, Resource) 对  ·  动词覆盖: 8/8                                  │   │
│ │  Patcher 与 Openllet 一致性: 100%  ✓                                              │   │
│ │  [查看完整对照表]                                                                 │   │
│ └────────────────────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 7. 与 spec.md 的关系

| 章节 | 处理方式 |
|---|---|
| spec.md §10.2 SWRL 编译器机制 | 保留，本文件 §5.1–5.2 是其细化 |
| spec.md §11.3 谓词层级 L1-L4 | 保留，本文件 §4 是动词扩展 |
| spec.md §11.4.1 Profile 处理 | 保留，本文件 §4.5 `departmentInScope` 沿用其模式 |
| spec.md §11.4.2 L4 执行机制 | 扩展，本文件 §5 是其完整化 |
| spec.md §11.5 用户输入文件 | 扩展，新增 `ontology/derived/*` 由 lint 产出 |

**合入策略：** v2 设计稿先独立评审 → 评审通过后，把 §3、§4、§5 合入 spec.md（升 v0.6），UI 部分（§6）拆到 mockups/ 下生成 HTML。

---

## 8. 工作量分解（v2 后续 milestone 草案）

| MS | 内容 | 依赖 | 估时 |
|---|---|---|---|
| **M-OBAC2.1** | YAML 扩展（4 谓词激活 + 1 新增 + body 改写） + 构建期 lint 脚本 | 本设计稿评审通过 | 3d |
| **M-OBAC2.2** | TBox 扩展（classification/clearance/subscription 数据属性）+ R2RML 视图 | M-OBAC2.1 | 2d |
| **M-OBAC2.3** | 推理机 OOB 集成：Openllet + Jena vendored JAR、`reasoner/` Python wrapper、SWRL 序列化器、`make sync-ontology` lint 链路、pytest oracle fixture、Dockerfile multi-stage 隔离 | M-OBAC2.2 | 6d |
| **M-OBAC2.4** | swrl_compiler 改造（子属性闭包、缓存、deny） | M-OBAC2.1 | 3d |
| **M-OBAC2.5** | patcher 改造（多动词、AST 脱敏、IRI 校验、关后门、policy fingerprint） | M-OBAC2.4 | 4d |
| **M-OBAC2.6** | UI 6 视图（HTML 高保真，仿 mockups/ui_v1.html 风格） | M-OBAC2.5 chain log 字段定 | 5d |
| **M-OBAC2.7** | Golden 集补 OBAC 题（≥10 题覆盖 8 个 active L4） | M-OBAC2.5 | 2d |
| **M-OBAC2.8** | 文档合入 spec.md v0.6 | 全部完成 | 1d |
| | **合计** | | **~26d** |

---

## 9. 评审待决议问题（含设计预答）

> 每条都附"推荐答案 + 理由 + 备选 + 状态"。状态默认 `待确认`，评审会逐条标 `✓采纳` / `修正为...` / `延后到 v2.5`。
>
> **2026-05-09 评审结论：9 条全部 ✓ 采纳，spec 主体定稿。**

### Q1. canDelegate v2 落地形态：arity-2 简化版 vs reified 高 arity？

- **推荐答案：v2.0 用 arity-2 简化版**：`canDelegate(?owner, ?agent)` 表示"owner 任命 agent 为代理"，**具体动词级授权**走已有的 `AgentCredential.grants_actions` enum 字段（v3 已建模）。
- **理由：**
  - 不动 `swrl_compiler._make_substitution` 现有签名，编译器改造量小
  - 资源类粒度的授权 + AgentCredential 列表已经足够覆盖 v1 必跑通的 12 类 L4 动词
  - 与 spec §11.1 "Agent 有效权限 = 委托人权限 ∩ Agent 策略范围" 表达兼容（在 SPARQL 层做交集）
- **v2.5 延伸：** 引入 `:DelegationGrant` 类做 4 元 reification（owner/agent/verb/resource），届时 canDelegate 升 arity-4，编译器同步扩高 arity 头原子支持。
- **状态：** ✓ 采纳（2026-05-09）

### Q2. canExport 的 classification / clearance 等级模型采用哪套标准？

- **推荐答案：5 级整数（1=公开 / 2=内部 / 3=秘密 / 4=机密 / 5=绝密），TBox 字面量 xsd:integer，i18n 显示在 UI 层。**
- **理由：**
  - 与国内"等保 / 数据分级"主流实践（GB/T 22240、GB/T 38667、DSMM）粒度对齐，便于未来对接监管报送
  - 整数比较是 SWRL builtin 原生支持（`swrlb:greaterThanOrEqual`），无需自定义 datatype
  - 5 级足够区分企业敏感度，比 NIST FIPS 199 三级粒度细一档
- **备选：** 三级 (Low/Moderate/High) 简化方案——若客户对接美式合规框架，到时按需加 enum 映射层
- **业务方需明确：** 工商数据各字段（注册信息 / 股东 / 法定代表人身份证 / 关联诉讼 / ...）的分级映射表，由产品+法务出
- **状态：** ✓ 采纳（2026-05-09）

### Q3. canSubscribe 订阅到期后已获取数据如何处理？

- **推荐答案：到期只停"推送 + 新查询命中"，已查询历史数据不主动删。**
- **理由：**
  - 到期 ≠ 当时获取非法；保留历史符合常规数据保留期约定（业务上常见 7 年）
  - 主动删历史会与审计日志冲突（spec §11.4.2 canAudit 的可追溯性要求）
- **实现：** SWRL 规则中的日期比较保证到期后 `canSubscribe(?p, ?r) = false`；已下发到前端的数据由 UI 层按"订阅有效期"水印标记，导出时强制带导出时刻 + 当时订阅状态
- **数据删除场景**走另一条 GDPR/PIPL 主动删除流程（v3 范畴），不与 canSubscribe 耦合
- **状态：** ✓ 采纳（2026-05-09）

### Q4. 字段脱敏 MASK token 是否按数据类型差异化？

- **推荐答案：v2.0 内置 4 类 mask pattern + 默认兜底。**
  - `phone`     → `138****8888`（保留首 3 末 4）
  - `idcard`    → `110105********1234`（保留首 6 末 4）
  - `email`     → `j***@x***.com`（保留首字符 + 域名首字符）
  - `name`      → `张*`（保留姓氏）
  - `default`   → `●●●●`
- **配置位置：** YAML `attribute_verbs` section 加 `mask_pattern: phone | idcard | email | name | default`
- **patcher 改造：** §5.4 的字段级动词决策时，对每个被 mask 的属性按 pattern 选 token；BIND 改用 SPARQL 字符串函数（CONCAT + SUBSTR）拼接而非简单字面量替换
- **v2.5 延伸：** 用户自定义正则 mask（如银行卡 `622202********4567`）
- **状态：** ✓ 采纳（2026-05-09）

### Q5. 部门继承是否需要最大深度限制？

- **推荐答案：默认无深度上限**（PG 递归 CTE 用 `UNION` 自带去重，组织树为 DAG 时收敛安全），**但 UI 留 `max_depth` 配置项**（默认 `∞`，可设整数）。
- **理由：**
  - 实际组织树深度 ≤ 6 层，CTE 不会成为性能瓶颈
  - 留 escape hatch 防止极深组织或脏数据导致的爆炸（如有循环边）
- **加固：** `v_department_in_scope` 视图 SQL 加 `WHERE level < COALESCE(:max_depth, 100)` 哨兵，防御循环边输入
- **状态：** ✓ 采纳（2026-05-09）

### Q6. Oracle ABox fixture 维护节奏与责任？

- **推荐答案：fixture 与 YAML 同源，PR 责任制 + CI 强校验。**
- **维护规则：**
  - fixture 路径：`apps/agent/tests/fixtures/obac_oracle_abox.ttl`
  - 规模：~50 资源 × 15 Agent，必须覆盖 8 个 v2 active L4 动词的所有 SWRL 规则分支
  - **任何修改 OBAC YAML / TBox 的 PR**，**作者**负责同步更新 fixture，并在 PR 描述中列出"覆盖到的规则分支 ID"
  - CI 在 oracle 测试中检测 "active 规则未被任何 fixture 命中" → fail（防只加规则不加 fixture）
- **重大变更：** 新增 L4 动词时，fixture 至少加 3 条命中 + 2 条不命中样本
- **状态：** ✓ 采纳（2026-05-09）

### Q7. 推理机 JAR 的分发方式？

- **推荐答案：内部 Docker base image 预装**（首选），git LFS 兜底。
- **方案对比：**

  | 方案 | 仓库膨胀 | CI 缓存 | 构建可重复 | 上手成本 |
  |---|---|---|---|---|
  | git LFS | ⚠ 50MB+ 历史 | LFS bandwidth | ✓ | 低 |
  | 内部 Maven Nexus | 0 | 网络拉取 | ⚠ 依赖 Nexus 可用 | 中 |
  | **Docker base image 预装** | 0 | docker layer 缓存（最快）| ✓ | 中 |

- **决策：** 建一张 `alitasense/reasoner-base:openllet-2.6.5-jena-5.0.0` 内部镜像，多阶段 build 时 `FROM ... AS reasoner` 引入；本地开发用 `make pull-reasoner` 拉取
- **fallback：** 若团队暂无 docker registry，先 git LFS 顶上，base image 留 v2.5 落地
- **状态：** ✓ 采纳（2026-05-09）

### Q8. Openllet 2018 冻结版本是否建内部 fork 打安全补丁？

- **推荐答案：不 fork，接受冻结 + 沙箱隔离。**
- **理由：**
  - 仅 build/test 阶段以 subprocess 形式执行，**不接触生产数据/网络**（输入是项目自有的 TTL + SWRL，无外部输入）
  - JVM 17 (Eclipse Temurin) 自带的安全更新已覆盖 JCE / TLS / 反序列化等攻击面
  - 维护 fork 的真实成本（追踪 CVE + 回归测试）远高于"必要时切其他 reasoner"的迁移成本
- **运行时缓解：**
  - subprocess 加 `--no-network` (firejail) / docker `--network=none`
  - JVM 启动加 `-Djava.security.manager=disallow` 显式拒绝过时 SecurityManager 配置
- **替换备选：** 如未来 Openllet 出现高危 CVE 且不可缓解，迁移到 ELK + Apache Jena 自定义规则（妥协 SWRL → datalog 翻译）
- **每年 1 次 CVE 复盘**，由 OBAC 模块 owner 主理
- **状态：** ✓ 采纳（2026-05-09）

### Q9. oracle vs 端到端校验，CI 中谁是强制门槛？

- **推荐答案：oracle 强制 (block merge)，端到端告警 (advisory)。**
- **理由：**

  | 维度 | oracle | 端到端 |
  |---|---|---|
  | 确定性 | ✓ 纯逻辑 | ⚠ 依赖 PG/Ontop 真服务 |
  | 速度 | ~10s（session 级缓存）| ~60–120s |
  | 噪声 | 低 | flaky 概率高（网络/JDBC/资源争抢） |
  | 失败可定位 | ✓ 直接定位规则 | ⚠ 需排查链路 |

- **CI 配置：**
  - `make test-obac-unit`（oracle）→ 必跑，失败直接 block PR
  - `make test-obac-e2e`（端到端）→ PR 跑，flaky retry 2 次后仍 fail 时仅在 PR 评论 advisory，不 block；nightly job 单独跑 + 飞书报警
- **绿测义务：** oracle 通过保证"语义正确"，端到端是"集成正确"——两者覆盖不同失败模式，都不可省，但门槛分级
- **状态：** ✓ 采纳（2026-05-09）

---

## 10. Spec 状态与下一步

| 阶段 | 状态 |
|---|---|
| § 1–8 主体设计 | ✓ 完成 |
| § 9 待决议问题（含预答）| ✓ 预填，等评审 |
| 评审会议（建议 1.5h，OBAC 模块 owner + 安全 owner + 产品 owner） | 待安排 |
| 评审通过后产出 | (a) `spec.md` v0.6 patch（合入 §3、§4、§5）<br>(b) `mockups/obac_v2.html` 高保真原型（替 §6 ASCII）<br>(c) M-OBAC2.1 启动 |

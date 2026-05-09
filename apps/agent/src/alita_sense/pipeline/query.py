"""Query Pipeline · M2.11 (含 OBAC)。

NL → SPARQL 生成 → 校验 → OBAC 注入 → Ontop 执行 → 结果绑定。

每步产出 ChainStep 结构化日志，对应 mockup §10.2 思维链 UI。
v1 不实现 INTENT/ALIGN/REWRITE 独立步骤（M3 territory）。

OBAC 步骤可选：传入 user_store + obac_library 才启用；保持 M1.15 backward
compat（仅生成→校验→执行→绑定 4 步）。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..llm.provider import LLMUsage
from ..obac.model import OBACLibrary
from ..obac.swrl_compiler import SWRLCompileError
from ..ontology.model import TBox
from ..ontop_client.client import (
    OntopClient,
    OntopError,
    SPARQLResults,
)
from ..sparql.generator import SPARQLGenerationError, SPARQLGenerator
from ..sparql.patcher import PatchError, PatchResult, patch_sparql
from ..sparql.validator import ValidationReport, validate
from ..users.store import User, UserNotFoundError, UserStore

logger = logging.getLogger(__name__)


# ============================================================================
# 数据模型
# ============================================================================

@dataclass(frozen=True)
class ChainStep:
    """思维链单步（对应 mockup ## CHAIN OF THOUGHT 一个 STEP 卡片）。"""

    step_no: int
    kind: str           # GENERATE / VALIDATE / EXEC / BIND（v1）；M2 加 OBAC / DERIVED
    title: str
    summary: str
    elapsed_ms: int
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PipelineResult:
    """流水线最终输出，喂给 FastAPI route + Web UI。"""

    question: str
    sparql: str                     # 最终发给 Ontop 的 SPARQL（含 OBAC 注入）
    results: SPARQLResults
    chain: tuple[ChainStep, ...]
    llm_usage: LLMUsage
    raw_sparql: str = ""            # LLM 原生输出（OBAC 注入前），便于审计
    user: User | None = None        # 当前用户（OBAC 启用时）
    answer: str = ""                # 非数据查询时的自然语言回答（CHAT 路径）

    @property
    def total_ms(self) -> int:
        return sum(s.elapsed_ms for s in self.chain)


# ============================================================================
# 异常 — 类型化让 FastAPI route 能映射 HTTP 状态
# ============================================================================

class PipelineError(Exception):
    """根异常。"""

    http_status: int = 500


class PipelineGenerationError(PipelineError):
    """LLM 输出无法识别为 SPARQL（包装 SPARQLGenerationError）。"""

    http_status = 422


class PipelineValidationError(PipelineError):
    """SPARQL 校验失败（语法 OR 词表）。"""

    http_status = 422

    def __init__(self, report: ValidationReport) -> None:
        self.report = report
        super().__init__(report.summary())


class PipelineExecutionError(PipelineError):
    """Ontop 执行失败（4xx/5xx/网络/响应格式）。"""

    http_status = 502

    def __init__(self, message: str, *, ontop_status: int | None = None) -> None:
        self.ontop_status = ontop_status
        super().__init__(message)


class PipelineOBACError(PipelineError):
    """OBAC 注入失败（compile / patch 阶段）。"""

    http_status = 422


class PipelineUserError(PipelineError):
    """username 不存在 / 用户上下文构造失败。"""

    http_status = 401


# ============================================================================
# QueryPipeline
# ============================================================================

class QueryPipeline:
    """流水线编排器（v1 4 步 + 可选 OBAC = 5 步）。"""

    def __init__(
        self,
        generator: SPARQLGenerator,
        tbox: TBox,
        ontop: OntopClient,
        *,
        user_store: UserStore | None = None,
        obac_library: OBACLibrary | None = None,
        permission_verb: str = "canView",
        resource_var: str = "e",
        llm_provider: Any | None = None,
        # v2 (M-OBAC2.5)：从 ontology/derived/* 加载的 lint 产物
        obac_closure: dict[str, list[str]] | None = None,
        obac_deny_rules: list[dict] | None = None,  # type: ignore[type-arg]
        obac_policy_fingerprint: str | None = None,
    ) -> None:
        """
        Args:
            generator: SPARQL Generator (M1.13)
            tbox: TBox (M1.06)
            ontop: OntopClient (M1.15)
            user_store: 用户表（M2.10）；None 时禁用 OBAC
            obac_library: OBAC 谓词库（M2.06）；None 时禁用 OBAC
            permission_verb: 注入的权限动词（默认 canView）
            resource_var: 原 SPARQL 中代表资源的变量名（默认 "e"）
            llm_provider: 原始 LLM provider（用于意图分类 + 对话回答）
            obac_closure: 子属性闭包（lint_obac.py 产出 l4_subprop_closure.json）
            obac_deny_rules: deny 规则列表（YAML 顶层 deny_rules section）
            obac_policy_fingerprint: 策略 SHA256（policy_fingerprint.txt）
        """
        self._generator = generator
        self._tbox = tbox
        self._ontop = ontop
        self._user_store = user_store
        self._obac_library = obac_library
        self._permission_verb = permission_verb
        self._resource_var = resource_var
        self._llm_provider = llm_provider
        # v2
        self._obac_closure = obac_closure or {}
        self._obac_deny_rules = obac_deny_rules or []
        self._obac_policy_fingerprint = obac_policy_fingerprint
        # 构建 agent IRI 白名单：所有注册用户的 agent_iri（spec §5.6）
        self._agent_iri_whitelist: frozenset[str] | None = (
            frozenset(u.agent_iri for u in user_store) if user_store else None
        )

    @property
    def obac_enabled(self) -> bool:
        return self._user_store is not None and self._obac_library is not None

    async def query(
        self,
        question: str,
        *,
        intent_hint: str | None = None,
        few_shot_k: int = 3,
        username: str | None = None,
    ) -> PipelineResult:
        """端到端 NL→SPARQL→Ontop→结果。

        Raises:
            PipelineGenerationError: LLM 生成的不是 SPARQL
            PipelineValidationError: SPARQL 语法或词表错
            PipelineExecutionError:  Ontop 执行失败
            ValueError: 入参非法（空 question 等）
        """
        if not question or not question.strip():
            raise ValueError("question 不能为空")

        chain: list[ChainStep] = []

        # ---------------- STEP 0 · INTENT ----------------
        if self._llm_provider is not None and hasattr(self._llm_provider, "classify_intent"):
            t_intent = time.perf_counter()
            intent = await self._llm_provider.classify_intent(question)
            intent_ms = int((time.perf_counter() - t_intent) * 1000)
            chain.append(ChainStep(
                step_no=1,
                kind="INTENT",
                title="意图分类",
                summary=f"intent={intent}",
                elapsed_ms=intent_ms,
                detail={"intent": intent, "question": question},
            ))

            if intent == "CHAT":
                t_chat = time.perf_counter()
                chat_gen = await self._llm_provider.generate_chat(question)
                chat_ms = int((time.perf_counter() - t_chat) * 1000)
                chain.append(ChainStep(
                    step_no=2,
                    kind="CHAT",
                    title="对话回答",
                    summary=f"LLM 输出 {chat_gen.usage.completion_tokens} tokens",
                    elapsed_ms=chat_ms,
                    detail={
                        "model": chat_gen.usage.model,
                        "tokens_in": chat_gen.usage.prompt_tokens,
                        "tokens_out": chat_gen.usage.completion_tokens,
                    },
                ))
                empty_results = SPARQLResults(head=(), bindings=(), elapsed_ms=0)
                return PipelineResult(
                    question=question,
                    sparql="",
                    results=empty_results,
                    chain=tuple(chain),
                    llm_usage=chat_gen.usage,
                    answer=chat_gen.text,
                )

        # ---------------- STEP 1 · GENERATE ----------------
        t0 = time.perf_counter()
        try:
            gen = await self._generator.generate(
                question,
                intent_hint=intent_hint,
                k=few_shot_k,
            )
        except SPARQLGenerationError as e:
            logger.warning("pipeline.generate failed: %s", e)
            raise PipelineGenerationError(str(e)) from e

        chain.append(ChainStep(
            step_no=len(chain) + 1,
            kind="GENERATE",
            title="SPARQL 生成",
            summary=(
                f"LLM 输出 {gen.usage.completion_tokens} tokens "
                f"(model={gen.usage.model})"
            ),
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            detail={
                "model": gen.usage.model,
                "tokens_in": gen.usage.prompt_tokens,
                "tokens_out": gen.usage.completion_tokens,
                "intent_hint": intent_hint,
                "few_shot_k": few_shot_k,
                "sparql": gen.text,
            },
        ))

        # ---------------- STEP 2 · VALIDATE ----------------
        t1 = time.perf_counter()
        report = validate(gen.text, self._tbox)
        chain.append(ChainStep(
            step_no=2,
            kind="VALIDATE",
            title="SPARQL 校验（语法 + 词表）",
            summary=report.summary(),
            elapsed_ms=int((time.perf_counter() - t1) * 1000),
            detail={
                "ok": report.ok,
                "iris_used": sorted(report.iris_used),
                "iris_unknown": sorted(report.iris_unknown),
                "errors": [str(e) for e in report.errors],
            },
        ))
        if not report.ok:
            logger.warning("pipeline.validate failed: %s", report.summary())
            raise PipelineValidationError(report)

        # ---------------- STEP 3 · OBAC（可选） ----------------
        sparql_to_execute = gen.text
        user: User | None = None

        if self.obac_enabled:
            t_obac = time.perf_counter()
            try:
                user = self._user_store.get_or_default(username)  # type: ignore[union-attr]
            except UserNotFoundError as e:
                raise PipelineUserError(str(e)) from e

            # scope_mode=all_predicates 是 SystemAdmin 类特权 bypass：
            # 不注入 canView union，不脱敏字段；仅记 OBAC step 标注 bypass。
            if user.scope_mode == "all_predicates":
                chain.append(ChainStep(
                    step_no=len(chain) + 1,
                    kind="OBAC",
                    title=f"OBAC 权限注入 · {self._permission_verb}",
                    summary=f"user={user.username}/{user.role} · admin bypass (no injection)",
                    elapsed_ms=int((time.perf_counter() - t_obac) * 1000),
                    detail={
                        "user": user.username,
                        "user_role": user.role,
                        "user_display_name": user.display_name,
                        "scope_mode": user.scope_mode,
                        "agent_iri": user.agent_iri,
                        "bypass": True,
                        "masked_predicates": [],
                        "patched_sparql": gen.text,
                    },
                ))
            else:
                # v2 (M-OBAC2.5)：删除 inject_ownership=False 后门（spec §5.6）
                # 所有非 admin 用户都走完整 OBAC 注入；deny_list 用户的字段脱敏
                # 在 OBAC pattern 之上叠加。
                try:
                    patch_result = patch_sparql(
                        gen.text,
                        library=self._obac_library,  # type: ignore[arg-type]
                        permission_verbs=self._permission_verb,
                        agent_iri=user.agent_iri,
                        resource_var=self._resource_var,
                        closure=self._obac_closure or None,
                        deny_rules=self._obac_deny_rules or None,
                        masked_predicates=user.masked_predicates(),
                        agent_iri_whitelist=self._agent_iri_whitelist,
                        policy_fingerprint=self._obac_policy_fingerprint,
                    )
                except (PatchError, SWRLCompileError) as e:
                    logger.warning("pipeline.obac failed: %s", e)
                    raise PipelineOBACError(str(e)) from e

                sparql_to_execute = patch_result.sparql

                chain.append(ChainStep(
                    step_no=len(chain) + 1,
                    kind="OBAC",
                    title=f"OBAC 权限注入 · {self._permission_verb}",
                    summary=(
                        f"user={user.username}/{user.role} · "
                        f"masked={len(patch_result.masked_predicates)} fields"
                    ),
                    elapsed_ms=int((time.perf_counter() - t_obac) * 1000),
                    detail={
                        **patch_result.chain_detail(),
                        "user": user.username,
                        "user_role": user.role,
                        "user_display_name": user.display_name,
                        "scope_mode": user.scope_mode,
                        "bypass": False,
                        "patched_sparql": patch_result.sparql,
                    },
                ))

        # ---------------- STEP N-1 · EXEC ----------------
        t_exec = time.perf_counter()
        try:
            results = await self._ontop.query(sparql_to_execute)
        except OntopError as e:
            logger.warning("pipeline.exec failed: %s", e)
            ontop_status = getattr(e, "status_code", None)
            raise PipelineExecutionError(str(e), ontop_status=ontop_status) from e

        chain.append(ChainStep(
            step_no=len(chain) + 1,
            kind="EXEC",
            title="Ontop 改写 + PG 执行",
            summary=f"{results.row_count} 行 / {len(results.head)} 列",
            elapsed_ms=int((time.perf_counter() - t_exec) * 1000),
            detail={
                "row_count": results.row_count,
                "columns": list(results.head),
                "ontop_elapsed_ms": results.elapsed_ms,
            },
        ))

        # ---------------- STEP N · BIND ----------------
        t_bind = time.perf_counter()
        chain.append(ChainStep(
            step_no=len(chain) + 1,
            kind="BIND",
            title="结果绑定",
            summary=f"return {results.row_count} rows × {len(results.head)} cols",
            elapsed_ms=int((time.perf_counter() - t_bind) * 1000),
            detail={"columns": list(results.head)},
        ))

        return PipelineResult(
            question=question,
            sparql=sparql_to_execute,
            # raw_sparql 仅在 OBAC 改写过时记录；否则为空（与 sparql 等价）
            raw_sparql=gen.text if sparql_to_execute != gen.text else "",
            results=results,
            chain=tuple(chain),
            llm_usage=gen.usage,
            user=user,
        )


__all__ = [
    "ChainStep",
    "PipelineResult",
    "PipelineError",
    "PipelineGenerationError",
    "PipelineValidationError",
    "PipelineExecutionError",
    "PipelineOBACError",
    "PipelineUserError",
    "QueryPipeline",
]

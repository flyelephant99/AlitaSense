"""Query Pipeline · M1.15 (no-OBAC skeleton)。

NL 问题 → SPARQL 生成 → 校验 → Ontop 执行 → 结果绑定。

每步产出 ChainStep 结构化日志，对应 mockup §10.2 思维链 UI。M2.11 会
插入 OBAC patcher 步骤（在 VALIDATE 与 EXEC 之间），同时把 INTENT/ALIGN
两个轻量步骤补全。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..llm.provider import LLMUsage
from ..ontology.model import TBox
from ..ontop_client.client import (
    OntopClient,
    OntopError,
    SPARQLResults,
)
from ..sparql.generator import SPARQLGenerationError, SPARQLGenerator
from ..sparql.validator import ValidationReport, validate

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
    sparql: str
    results: SPARQLResults
    chain: tuple[ChainStep, ...]
    llm_usage: LLMUsage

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


# ============================================================================
# QueryPipeline
# ============================================================================

class QueryPipeline:
    """v1 (无 OBAC) 流水线编排器。"""

    def __init__(
        self,
        generator: SPARQLGenerator,
        tbox: TBox,
        ontop: OntopClient,
    ) -> None:
        self._generator = generator
        self._tbox = tbox
        self._ontop = ontop

    async def query(
        self,
        question: str,
        *,
        intent_hint: str | None = None,
        few_shot_k: int = 3,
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
            step_no=1,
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

        # ---------------- STEP 3 · EXEC ----------------
        t2 = time.perf_counter()
        try:
            results = await self._ontop.query(gen.text)
        except OntopError as e:
            logger.warning("pipeline.exec failed: %s", e)
            ontop_status = getattr(e, "status_code", None)
            raise PipelineExecutionError(str(e), ontop_status=ontop_status) from e

        chain.append(ChainStep(
            step_no=3,
            kind="EXEC",
            title="Ontop 改写 + PG 执行",
            summary=f"{results.row_count} 行 / {len(results.head)} 列",
            elapsed_ms=int((time.perf_counter() - t2) * 1000),
            detail={
                "row_count": results.row_count,
                "columns": list(results.head),
                "ontop_elapsed_ms": results.elapsed_ms,
            },
        ))

        # ---------------- STEP 4 · BIND ----------------
        t3 = time.perf_counter()
        # 当前无额外绑定逻辑；将来 OBAC 字段脱敏时在此层做
        chain.append(ChainStep(
            step_no=4,
            kind="BIND",
            title="结果绑定",
            summary=f"return {results.row_count} rows × {len(results.head)} cols",
            elapsed_ms=int((time.perf_counter() - t3) * 1000),
            detail={"columns": list(results.head)},
        ))

        return PipelineResult(
            question=question,
            sparql=gen.text,
            results=results,
            chain=tuple(chain),
            llm_usage=gen.usage,
        )


__all__ = [
    "ChainStep",
    "PipelineResult",
    "PipelineError",
    "PipelineGenerationError",
    "PipelineValidationError",
    "PipelineExecutionError",
    "QueryPipeline",
]

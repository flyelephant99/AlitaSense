#!/usr/bin/env python3
"""M1.15 Pipeline 端到端 sanity (LLM + Validator + Ontop)。

acceptance：Python 内函数调用，1 题跑通返回结果集。

需要：
  • OPENAI_API_KEY=...
  • OPENAI_BASE_URL=https://www.cfjwlpro.com/v1   (聚合 API)
  • LLM_PROVIDER=httpx                              (绕代理 + 不传 temperature)
  • LLM_MODEL=gpt-5.4
  • Ontop 在 http://localhost:8080/sparql 跑（docker compose up）

用法：
  PYTHONPATH=src python3 scripts/sanity_pipeline.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from alita_sense.llm import make_provider_from_env  # noqa: E402
from alita_sense.llm.fewshot import FewShotLibrary  # noqa: E402
from alita_sense.ontology.loader import load_tbox  # noqa: E402
from alita_sense.ontology.summarizer import summarize_tbox  # noqa: E402
from alita_sense.ontop_client.client import OntopClient  # noqa: E402
from alita_sense.pipeline.query import (  # noqa: E402
    PipelineError,
    QueryPipeline,
)
from alita_sense.sparql.generator import SPARQLGenerator  # noqa: E402

PROJECT = ROOT.parent.parent
TBOX_PATH = PROJECT / "tests" / "蓝象工商数据0503.ttl"
EXAMPLES_DIR = PROJECT / "ontology" / "examples" / "business"
ONTOP_URL = os.environ.get("ONTOP_URL", "http://localhost:8080/sparql")

QUESTION = os.environ.get("PIPELINE_QUESTION", "蓝象的注册资本是多少？")
INTENT_HINT = os.environ.get("PIPELINE_INTENT_HINT", "attribute_query")

GREEN, RED, DIM, BOLD, RESET = "\033[32m", "\033[31m", "\033[2m", "\033[1m", "\033[0m"


async def main() -> int:
    print(f"{BOLD}AlitaSense · M1.15 Pipeline 端到端 sanity{RESET}\n")

    if not os.environ.get("OPENAI_API_KEY"):
        print(f"{RED}✗ OPENAI_API_KEY not set{RESET}")
        return 1

    print(f"  {DIM}LLM: {os.environ.get('LLM_PROVIDER', 'openai')} · "
          f"{os.environ.get('LLM_MODEL', 'gpt-5.4')} · "
          f"{os.environ.get('OPENAI_BASE_URL', '(default)')}{RESET}")
    print(f"  {DIM}Ontop: {ONTOP_URL}{RESET}\n")

    # Boot
    print(f"{DIM}→ loading TBox + few-shot + provider...{RESET}")
    tbox = load_tbox(TBOX_PATH)
    schema = summarize_tbox(tbox)
    library = FewShotLibrary.from_dir(EXAMPLES_DIR)
    provider = make_provider_from_env()
    generator = SPARQLGenerator(provider=provider, schema_summary=schema, library=library)
    ontop = OntopClient(ONTOP_URL)
    pipeline = QueryPipeline(generator=generator, tbox=tbox, ontop=ontop)
    print(f"  ✓ booted ({len(tbox.classes)}C / {len(library)} examples)\n")

    # Run
    print(f"{BOLD}Q:{RESET} {QUESTION}")
    print(f"{DIM}intent_hint={INTENT_HINT}{RESET}\n")
    try:
        result = await pipeline.query(QUESTION, intent_hint=INTENT_HINT)
    except PipelineError as e:
        print(f"{RED}✗ Pipeline failed at step:{RESET} {type(e).__name__}: {e}")
        return 1
    finally:
        await ontop.close()

    # Render chain
    print(f"{BOLD}Chain of Thought ({len(result.chain)} steps · total {result.total_ms}ms){RESET}")
    for s in result.chain:
        print(f"  {GREEN}●{RESET} STEP {s.step_no:02d} · {s.kind:8} · "
              f"{s.title:<24} ({s.elapsed_ms:>4}ms) — {s.summary}")

    # Render result
    print(f"\n{BOLD}Generated SPARQL:{RESET}")
    for line in result.sparql.splitlines()[:8]:
        print(f"  {DIM}{line}{RESET}")
    if len(result.sparql.splitlines()) > 8:
        print(f"  {DIM}... ({len(result.sparql.splitlines()) - 8} more lines){RESET}")

    print(f"\n{BOLD}Result Set ({result.results.row_count} rows){RESET}")
    for i, row in enumerate(result.results.to_table()[:5], 1):
        print(f"  {i}. {row}")
    if result.results.row_count > 5:
        print(f"  ... ({result.results.row_count - 5} more)")

    print(f"\n{GREEN}✓ {BOLD}M1.15 acceptance: 1 题端到端跑通 ✓{RESET}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

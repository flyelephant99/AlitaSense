#!/usr/bin/env python3
"""M1.13 SPARQL Generator 实跑 sanity (真 GPT 5.4)。

acceptance：5 个手测题中 ≥ 4 个生成可解析 SPARQL。

用法：
    OPENAI_API_KEY=sk-... uv run python scripts/sanity_sparql.py
    OPENAI_API_KEY=sk-... LLM_MODEL=gpt-5.4 uv run python scripts/sanity_sparql.py

可选环境变量：
    LLM_MODEL=gpt-5.4    # 默认
    SANITY_QUESTIONS=...  # 用 ; 分隔的自定义问题列表，覆盖默认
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
from alita_sense.sparql.generator import (  # noqa: E402
    SPARQLGenerationError,
    SPARQLGenerator,
)

PROJECT = ROOT.parent.parent
TBOX_PATH = PROJECT / "tests" / "蓝象工商数据0503.ttl"
EXAMPLES_DIR = PROJECT / "ontology" / "examples" / "business"

# 5 个手测题，覆盖 30 题黄金集代表性场景
DEFAULT_QUESTIONS = [
    ("attribute_query", "蓝象的注册资本、实收资金分别是多少？货币代码是什么？"),
    ("attribute_query", "蓝象的法定代表人是谁？"),
    ("count_filter",    "蓝象当前有多少个有效股东？"),
    ("top_n",           "比亚迪股份当前持股最高的前 3 名股东是谁？"),
    ("text_filter",     "蓝象的经营范围是否包含投资管理？"),
]

GREEN, RED, YELLOW, DIM, BOLD, RESET = (
    "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[1m", "\033[0m"
)


async def main() -> int:
    print(f"{BOLD}AlitaSense · M1.13 SPARQL Generator sanity (real GPT 5.4){RESET}\n")

    if not os.environ.get("OPENAI_API_KEY"):
        print(f"{RED}✗{RESET} OPENAI_API_KEY not set; aborting.")
        return 1

    base_url = os.environ.get("OPENAI_BASE_URL") or "(OpenAI 官方默认)"
    print(f"  {DIM}provider: {os.environ.get('LLM_PROVIDER', 'openai')} · "
          f"model: {os.environ.get('LLM_MODEL', 'gpt-5.4')} · "
          f"base_url: {base_url}{RESET}\n")

    print(f"{DIM}→ loading TBox + few-shot library...{RESET}")
    tbox = load_tbox(TBOX_PATH)
    schema = summarize_tbox(tbox)
    library = FewShotLibrary.from_dir(EXAMPLES_DIR)
    print(f"  ✓ TBox {len(tbox.classes)}C / {len(library)} few-shot examples\n")

    provider = make_provider_from_env()
    gen = SPARQLGenerator(provider=provider, schema_summary=schema, library=library)

    custom = os.environ.get("SANITY_QUESTIONS")
    questions = (
        [(None, q.strip()) for q in custom.split(";") if q.strip()]
        if custom else DEFAULT_QUESTIONS
    )

    pass_count = 0
    fail_count = 0
    for i, (intent_hint, q) in enumerate(questions, 1):
        print(f"{BOLD}{i}.{RESET} {q}")
        try:
            result = await gen.generate(q, intent_hint=intent_hint, k=3)
        except SPARQLGenerationError as e:
            print(f"  {RED}✗ shape FAIL{RESET}: {e}")
            fail_count += 1
            continue
        except Exception as e:  # noqa: BLE001
            print(f"  {RED}✗ ERROR{RESET}: {type(e).__name__}: {e}")
            fail_count += 1
            continue

        # 可解析（形态校验已通过 generator 内部）
        snippet = result.text[:120].replace("\n", " ")
        print(f"  {GREEN}✓ ok{RESET}  ({result.usage.elapsed_ms}ms · {result.usage.total_tokens} tok)")
        print(f"  {DIM}{snippet}...{RESET}\n")
        pass_count += 1

    print()
    total = pass_count + fail_count
    threshold = 4   # acceptance: ≥ 4/5
    if pass_count >= threshold:
        print(f"{GREEN}✓ {BOLD}{pass_count}/{total} 通过形态校验 (≥ {threshold} acceptance){RESET}")
        return 0
    print(f"{RED}✗ {pass_count}/{total} 通过形态校验 (< {threshold} acceptance){RESET}")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

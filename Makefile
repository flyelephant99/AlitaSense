.PHONY: help install lint test demo dev-agent dev-web sync-ontology clean

# Ontop mapping 片段（M1.08）
include apps/ontop/Makefile-syncmappings

# 默认目标
help:
	@echo "AlitaSense — 命令速览"
	@echo ""
	@echo "  make install          - 安装 Python + Node 依赖"
	@echo "  make sync-ontology    - 把 tests/ 下用户输入 → ontology/ production 路径"
	@echo "  make lint             - Ruff + mypy + ESLint"
	@echo "  make test             - pytest + vitest"
	@echo "  make demo             - docker compose up -d --wait"
	@echo "  make dev-agent        - 后端开发 (uvicorn :8000)"
	@echo "  make dev-web          - 前端开发 (next :3030)"
	@echo "  make verify-inputs    - 验证 TBox + OBAC YAML 可解析"
	@echo "  make clean            - 清理 __pycache__ / .next 等"

install:
	cd apps/agent && uv sync --extra dev
	cd apps/web && pnpm install

sync-ontology:
	@mkdir -p ontology/tbox ontology/obac
	@cp -v tests/蓝象工商数据0503.ttl ontology/tbox/lanxiang_business_0503.ttl 2>/dev/null || true
	@cp -v tests/obac_predicate_functions_builtin_v3.yaml ontology/obac/ 2>/dev/null || true

lint:
	cd apps/agent && uv run ruff check . && uv run mypy --strict src
	cd apps/web && pnpm lint && pnpm type-check

test:
	cd apps/agent && uv run pytest -m "not golden and not integration"
	cd apps/web && pnpm test

test-golden:
	cd apps/agent && uv run pytest -m golden -v

demo:
	docker compose up -d --wait
	@echo ""
	@echo "  ✓ Agent  → http://localhost:8000/docs"
	@echo "  ✓ Web UI → http://localhost:3030"
	@echo "  ✓ Ontop  → http://localhost:8080/sparql"

dev-agent:
	cd apps/agent && uv run uvicorn alita_sense.api.main:app --reload --port 8000

dev-web:
	cd apps/web && pnpm dev

verify-inputs:
	cd apps/agent && uv run python scripts/verify_inputs.py

clean:
	find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name .mypy_cache -o -name .ruff_cache \) -prune -exec rm -rf {} +
	find . -type d \( -name .next -o -name node_modules -o -name dist -o -name build \) -prune -exec rm -rf {} +
	@echo "✓ 清理完成"

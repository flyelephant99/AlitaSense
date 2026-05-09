.PHONY: help install lint test demo dev-agent dev-web sync-ontology lint-obac clean project-pack project-list

# Ontop mapping 片段（M1.08）
include apps/ontop/Makefile-syncmappings

# 默认目标
help:
	@echo "AlitaSense — 命令速览"
	@echo ""
	@echo "  make install          - 安装 Python + Node 依赖"
	@echo "  make sync-ontology    - 把 tests/ 下用户输入 → ontology/ + 跑 OBAC lint（M-OBAC2.1）"
	@echo "  make lint-obac        - 仅跑 OBAC policy lint（不复制文件）"
	@echo "  make lint             - Ruff + mypy + ESLint"
	@echo "  make test             - pytest + vitest"
	@echo "  make demo             - docker compose up -d --wait"
	@echo "  make dev-agent        - 后端开发 (uvicorn :8800)"
	@echo "  make dev-web          - 前端开发 (next :3030)"
	@echo "  make verify-inputs    - 验证 TBox + OBAC YAML 可解析"
	@echo "  make project-list     - 列出 projects/ 下所有已注册项目"
	@echo "  make project-pack PROJECT=<id> - 把指定项目打成 .alita 压缩包"
	@echo "  make clean            - 清理 __pycache__ / .next 等"

install:
	cd apps/agent && uv sync --extra dev
	cd apps/web && pnpm install

sync-ontology: lint-obac
	@mkdir -p ontology/tbox ontology/obac
	@cp -v tests/蓝象工商数据0503.ttl ontology/tbox/lanxiang_business_0503.ttl 2>/dev/null || true
	@cp -v tests/obac_predicate_functions_builtin_v3.yaml ontology/obac/ 2>/dev/null || true

# ─── OBAC Policy Lint · M-OBAC2.1 (spec.obac.v2.md §3.4) ──────────────────
# 解析 OBAC YAML，做 schema/链式失活/不可达/零绑定 检查 +
# 子属性闭包预计算 + 策略指纹生成。
# 输出到 ontology/derived/{policy_lint_report.md, l4_subprop_closure.json, policy_fingerprint.txt}
# 任何 ERROR 直接 fail；WARN/INFO 不阻断但显式打印。
lint-obac:
	@mkdir -p ontology/derived
	@cd apps/agent && uv run python scripts/lint_obac.py \
		--yaml ../../tests/obac_predicate_functions_builtin_v3.yaml \
		--tbox ../../tests/蓝象工商数据0503.ttl \
		--out-dir ../../ontology/derived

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
	@echo "  ✓ Agent  → http://localhost:8800/docs"
	@echo "  ✓ Web UI → http://localhost:3030"
	@echo "  ✓ Ontop  → http://localhost:8080/sparql"

dev-agent:
	cd apps/agent && uv run uvicorn alita_sense.api.main:app --reload --port 8800

dev-web:
	cd apps/web && pnpm dev

verify-inputs:
	cd apps/agent && uv run python scripts/verify_inputs.py

clean:
	find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name .mypy_cache -o -name .ruff_cache \) -prune -exec rm -rf {} +
	find . -type d \( -name .next -o -name node_modules -o -name dist -o -name build \) -prune -exec rm -rf {} +
	@echo "✓ 清理完成"

# ─── Project Package · M6 Phase 1 ───────────────────────────────────────────
# 把 projects/<id>/ 整个目录打成 .alita zip 包，供其他智能体拿走解压使用
# 用法：make project-pack PROJECT=business
# 输出：dist/projects/<id>-<version>.alita
project-pack:
	@if [ -z "$(PROJECT)" ]; then \
		echo "用法: make project-pack PROJECT=<id>"; \
		echo ""; \
		echo "可用项目:"; \
		ls projects/ 2>/dev/null | grep -v "^\." | sed 's/^/  · /'; \
		exit 1; \
	fi
	@if [ ! -d "projects/$(PROJECT)" ]; then \
		echo "❌ 项目不存在: projects/$(PROJECT)"; \
		exit 1; \
	fi
	@if [ ! -f "projects/$(PROJECT)/project.yaml" ]; then \
		echo "❌ 缺 manifest: projects/$(PROJECT)/project.yaml"; \
		exit 1; \
	fi
	@VERSION=$$(awk '/^version:/ {print $$2; exit}' projects/$(PROJECT)/project.yaml | tr -d '"' ); \
	mkdir -p dist/projects; \
	OUT="dist/projects/$(PROJECT)-$${VERSION}.alita"; \
	rm -f $$OUT; \
	cd projects/$(PROJECT) && zip -qr ../../$$OUT . -x "backups/*" "*.bak.*" ".DS_Store"; \
	cd ../.. ; \
	echo "✓ 已打包: $$OUT"; \
	ls -lh $$OUT; \
	echo ""; \
	echo "包内文件:"; \
	unzip -l $$OUT | tail -n +2 | head -20

project-list:
	@echo "已加载的项目（来自 projects/ 目录扫描）："
	@for d in projects/*/; do \
		if [ -f "$$d/project.yaml" ]; then \
			id=$$(awk '/^id:/ {print $$2; exit}' $$d/project.yaml); \
			name=$$(awk -F: '/^name:/ {print $$2; exit}' $$d/project.yaml | sed 's/^ *//'); \
			version=$$(awk '/^version:/ {print $$2; exit}' $$d/project.yaml | tr -d '"'); \
			printf "  · %-15s v%-8s %s\n" "$$id" "$$version" "$$name"; \
		fi; \
	done

#!/usr/bin/env bash
# =============================================================================
# AlitaSense · M1.04 PG 初始化脚本
# =============================================================================
# 用法：
#   bash scripts/init_db.sh                 # docker compose 默认连接
#   bash scripts/init_db.sh --reset         # 先 DROP 再重建
#   bash scripts/init_db.sh --no-seed       # 只建 schema，不导数据
#
# docker-compose 首次启动时会自动跑 /docker-entrypoint-initdb.d/*.sql；
# 本脚本用于 dev 阶段重复 init / 校验环境。
# =============================================================================

set -euo pipefail

PG_HOST="${POSTGRES_HOST:-localhost}"
PG_PORT="${POSTGRES_PORT:-5432}"
PG_DB="${POSTGRES_DB:-lanxiang_business}"
PG_USER="${POSTGRES_USER:-alitasense}"
PG_PASS="${POSTGRES_PASSWORD:-changeme}"

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
SEED_DIR="$PROJECT_ROOT/data/seed"

RESET=false
RUN_SEED=true
for arg in "$@"; do
    case "$arg" in
        --reset)   RESET=true ;;
        --no-seed) RUN_SEED=false ;;
        -h|--help)
            head -n 12 "$0" | tail -n 11
            exit 0
            ;;
    esac
done

PSQL="psql -h $PG_HOST -p $PG_PORT -U $PG_USER -d $PG_DB -v ON_ERROR_STOP=1"
export PGPASSWORD="$PG_PASS"

# 等 PG 就绪（最多 30 秒）
echo "→ 等待 PG @ $PG_HOST:$PG_PORT …"
for i in $(seq 1 30); do
    if pg_isready -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB" > /dev/null 2>&1; then
        echo "  ✓ ready"
        break
    fi
    sleep 1
    if [ "$i" -eq 30 ]; then
        echo "  ✗ PG 未就绪" >&2
        exit 1
    fi
done

if [ "$RESET" = true ]; then
    echo "→ DROP existing tables…"
    $PSQL -c "DROP TABLE IF EXISTS t_guarantee, t_investment, t_board_member, t_financing,
                                   t_bid, t_punishment, t_legal_rep, t_shareholder,
                                   t_enterprise_basic CASCADE;
              DROP TYPE IF EXISTS enterprise_status, shareholder_type, legal_rep_type, position_type;"
fi

echo "→ Apply schema (01_schema.sql)…"
$PSQL -f "$SEED_DIR/01_schema.sql"

echo "→ Apply indexes (02_indexes.sql)…"
$PSQL -f "$SEED_DIR/02_indexes.sql"

if [ "$RUN_SEED" = true ]; then
    for f in "$SEED_DIR"/1*.sql; do
        if [ -f "$f" ]; then
            echo "→ Apply $(basename "$f")…"
            $PSQL -f "$f"
        fi
    done
fi

echo ""
echo "→ 表清单："
$PSQL -c "\dt"
echo ""
echo "→ 索引数："
$PSQL -tAc "SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND indexname LIKE 'idx_%';" | xargs -I{} echo "  {} 索引就位"

echo ""
echo "✓ 初始化完成"

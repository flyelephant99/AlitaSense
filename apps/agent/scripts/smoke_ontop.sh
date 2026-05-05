#!/usr/bin/env bash
# =============================================================================
# AlitaSense · M1.09 Ontop 活体烟雾测试
# =============================================================================
# 在 docker compose up 之后运行；验证 SPARQL endpoint 可应答查询。
# 用法：
#   bash apps/agent/scripts/smoke_ontop.sh
# =============================================================================

set -euo pipefail

ONTOP_URL="${ONTOP_URL:-http://localhost:8080/sparql}"
GREEN=$'\033[32m'; RED=$'\033[31m'; DIM=$'\033[2m'; BOLD=$'\033[1m'; RESET=$'\033[0m'

step() { echo "${BOLD}→${RESET} $1"; }
ok() { echo "  ${GREEN}✓${RESET} $1"; }
err() { echo "  ${RED}✗${RESET} $1" >&2; }

echo "${BOLD}AlitaSense · Ontop 活体烟雾测试${RESET}"
echo "  endpoint: $ONTOP_URL"
echo

# ─── 1. ASK 探活 ───
step "1. ASK 探活查询"
RESP=$(curl -s -G "$ONTOP_URL" --data-urlencode 'query=ASK { }' -H 'Accept: application/json' || echo "")
if echo "$RESP" | grep -q '"boolean"'; then
    ok "endpoint 应答 ASK"
else
    err "endpoint 无应答或格式异常"
    echo "$RESP" | head -3
    exit 1
fi

# ─── 2. 任意类的实例 1 行 ───
step "2. 任意类实例（验证 mapping 生效）"
QUERY='SELECT ?s WHERE { ?s a ?c } LIMIT 1'
RESP=$(curl -s -G "$ONTOP_URL" --data-urlencode "query=$QUERY" -H 'Accept: application/sparql-results+json')
if echo "$RESP" | python3 -c 'import sys, json; d=json.load(sys.stdin); print(d["results"]["bindings"][0]["s"]["value"])' 2>/dev/null; then
    ok "mapping 生效，至少返回 1 个实例 IRI"
else
    err "mapping 未返回实例（PG 是否有 seed 数据？）"
    echo "$RESP" | head -3
    exit 1
fi

# ─── 3. 实测 acceptance：Enterprise LIMIT 1 ───
step "3. M1.09 acceptance：SELECT * WHERE { ?s a :Enterprise } LIMIT 1"
QUERY='PREFIX : <http://ontofly.dev/ontology/> SELECT ?s WHERE { ?s a :Enterprise } LIMIT 1'
RESP=$(curl -s -G "$ONTOP_URL" --data-urlencode "query=$QUERY" -H 'Accept: application/sparql-results+json')
ENT=$(echo "$RESP" | python3 -c 'import sys, json; d=json.load(sys.stdin); print(d["results"]["bindings"][0]["s"]["value"])' 2>/dev/null || echo "")
if [ -n "$ENT" ]; then
    ok "返回 Enterprise 实例: $ENT"
else
    err "Enterprise 类无实例"
    echo "$RESP" | head -5
    exit 1
fi

# ─── 4. 蓝象基础属性（Q002 类） ───
step "4. 蓝象注册资本查询（Q002）"
QUERY='PREFIX : <http://ontofly.dev/ontology/>
SELECT ?cap ?ccy WHERE {
  ?e a :Enterprise ;
     :entity_name "蓝象智能科技有限公司" ;
     :hasHistoryCapital ?h .
  ?h :regist_capital ?cap ;
     :regist_capital_ccy_code ?ccy .
} LIMIT 1'
RESP=$(curl -s -G "$ONTOP_URL" --data-urlencode "query=$QUERY" -H 'Accept: application/sparql-results+json')
CAP=$(echo "$RESP" | python3 -c 'import sys, json
d=json.load(sys.stdin); b=d["results"]["bindings"]
print(b[0]["cap"]["value"], b[0]["ccy"]["value"]) if b else exit(1)' 2>/dev/null || echo "")
if [ -n "$CAP" ]; then
    ok "蓝象 注册资本/货币: $CAP"
else
    err "蓝象数据未返回（mapping/seed 数据待检查）"
fi

echo
echo "${GREEN}${BOLD}✓ Ontop 链路烟雾测试通过${RESET}"

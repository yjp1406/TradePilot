#!/usr/bin/env bash
#
# End-to-end smoke test for the trading backend.
#
# Prerequisite: the server must already be running, e.g.
#   cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000
#
# Usage:
#   ./test_api.sh                 # uses http://127.0.0.1:8000
#   BASE=http://127.0.0.1:9000 ./test_api.sh
#
# Needs: curl, python3 (used only to pull fields out of JSON).

set -euo pipefail

BASE="${BASE:-http://127.0.0.1:8000}"

say()  { printf "\n\033[1;36m== %s\033[0m\n" "$1"; }
ok()   { printf "  \033[1;32mOK\033[0m   %s\n" "$1"; }
fail() { printf "  \033[1;31mFAIL\033[0m %s\n" "$1"; exit 1; }

# Extract one top-level JSON field from stdin.
field() { python3 -c "import sys,json;print(json.load(sys.stdin)[sys.argv[1]])" "$1"; }

say "Health"
curl -fsS "$BASE/health" >/dev/null && ok "server is up" || fail "server not reachable at $BASE (is uvicorn running?)"

say "Login as demo trader"
TOKEN=$(curl -fsS -X POST "$BASE/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email":"trader@example.com","password":"trader123"}' | field access_token)
[ -n "$TOKEN" ] && ok "got access token" || fail "no token returned"
AUTH=(-H "Authorization: Bearer $TOKEN")

say "List instruments"
INSTRUMENTS=$(curl -fsS "$BASE/instruments" "${AUTH[@]}")
RID=$(printf '%s' "$INSTRUMENTS" | python3 -c "import sys,json;print(next(x['id'] for x in json.load(sys.stdin) if x['symbol']=='RELIANCE'))")
ok "RELIANCE instrument id = $RID"

say "MARKET buy 2 RELIANCE"
STATUS=$(curl -fsS -X POST "$BASE/orders" "${AUTH[@]}" \
  -H "Content-Type: application/json" \
  -d "{\"instrument_id\":$RID,\"side\":\"BUY\",\"quantity\":2,\"order_type\":\"MARKET\"}" | field status)
[ "$STATUS" = "FILLED" ] && ok "market order FILLED" || fail "expected FILLED, got $STATUS"

say "LIMIT buy below market (should rest PENDING)"
LIMIT_RES=$(curl -fsS -X POST "$BASE/orders" "${AUTH[@]}" \
  -H "Content-Type: application/json" \
  -d "{\"instrument_id\":$RID,\"side\":\"BUY\",\"quantity\":1,\"order_type\":\"LIMIT\",\"limit_price\":900}")
LIMIT_STATUS=$(printf '%s' "$LIMIT_RES" | field status)
LIMIT_ID=$(printf '%s' "$LIMIT_RES" | field id)
[ "$LIMIT_STATUS" = "PENDING" ] && ok "limit order PENDING (id $LIMIT_ID)" || fail "expected PENDING, got $LIMIT_STATUS"

say "List PENDING orders"
PENDING_COUNT=$(curl -fsS "$BASE/orders?status=PENDING" "${AUTH[@]}" | python3 -c "import sys,json;print(len(json.load(sys.stdin)))")
[ "$PENDING_COUNT" -ge 1 ] && ok "$PENDING_COUNT pending order(s)" || fail "expected >=1 pending"

say "Cancel the pending LIMIT order"
CANCEL_STATUS=$(curl -fsS -X DELETE "$BASE/orders/$LIMIT_ID" "${AUTH[@]}" | field status)
[ "$CANCEL_STATUS" = "CANCELLED" ] && ok "order CANCELLED" || fail "expected CANCELLED, got $CANCEL_STATUS"

say "Equity short should be rejected (SELL 999 unheld)"
CODE=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/orders" "${AUTH[@]}" \
  -H "Content-Type: application/json" \
  -d "{\"instrument_id\":$RID,\"side\":\"SELL\",\"quantity\":999,\"order_type\":\"MARKET\"}")
[ "$CODE" = "400" ] && ok "short correctly rejected (HTTP 400)" || fail "expected 400, got $CODE"

say "Portfolio"
curl -fsS "$BASE/portfolio" "${AUTH[@]}" | python3 -m json.tool
ok "portfolio fetched"

say "Leaderboard"
curl -fsS "$BASE/leaderboard" "${AUTH[@]}" | python3 -m json.tool
ok "leaderboard fetched"

printf "\n\033[1;32mAll smoke tests passed.\033[0m\n"

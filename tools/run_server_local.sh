#!/usr/bin/env bash
# Serverni (APP_MODE=server) va Telegram botni shu kompyuterda ishga tushirish — sinov uchun.
# Ma'lumot: data/server/meat.db. To'xtatish: Ctrl+C.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
export PYTHONUNBUFFERED=1 APP_MODE=server DATA_DIR="$PWD/data/server" DATABASE_URL="sqlite:///$PWD/data/server/meat.db"
export API_URL="http://127.0.0.1:${SERVER_PORT:-8000}" WEBAPP_URL="${WEBAPP_URL:-}"
mkdir -p "$DATA_DIR"
PY="$PWD/.venv/bin/python"
cd backend
"$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "${SERVER_PORT:-8000}" --log-level warning &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for _ in $(seq 50); do curl -sf "$API_URL/api/health" >/dev/null && break; sleep 0.2; done
echo "Server: $API_URL   (sinxron kaliti: .env dagi SYNC_KEY)"
"$PY" bot.py

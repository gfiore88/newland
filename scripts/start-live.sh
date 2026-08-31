#!/usr/bin/env bash
set -euo pipefail

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8765}"
MODEL="${MODEL:-dashscope:qwen-flash-character}"
FALLBACK_1="${FALLBACK_1:-ollama:qwen2.5:latest}"
FALLBACK_2="${FALLBACK_2:-ollama:qwen2.5:3b}"
CHRONICLE_MODEL="${CHRONICLE_MODEL:-dashscope:qwen-flash-character}"
CHRONICLE_FALLBACK="${CHRONICLE_FALLBACK:-ollama:qwen2.5:latest}"
CLOUD_TOKEN_CAP="${CLOUD_TOKEN_CAP:-200000}"
DB_PATH="${1:-data/newland.db}"

echo "🌿 Liberazione eventuale porta ${PORT}..."
lsof -ti:"${PORT}" | xargs kill -9 2>/dev/null || true

args=(
  --db "$DB_PATH" live
  --host "$HOST"
  --port "$PORT"
  --model "$MODEL"
  --model "$FALLBACK_1"
  --model "$FALLBACK_2"
  --chronicle-model "$CHRONICLE_MODEL"
  --chronicle-model "$CHRONICLE_FALLBACK"
)

if [[ "$MODEL" == dashscope:* ]]; then
  args+=(--allow-cloud-live --cloud-token-cap "$CLOUD_TOKEN_CAP")
fi

echo "🚀 Avvio Newland Live su http://${HOST}:${PORT}"
echo "   Menti Agenti: Primario=${MODEL} ➔ Fallback=${FALLBACK_1} ➔ Riserva=${FALLBACK_2}"
echo "   Cronista Silenzioso: ${CHRONICLE_MODEL} (fallback: ${CHRONICLE_FALLBACK})"
echo "   Cloud Token Cap: ${CLOUD_TOKEN_CAP} token"
exec uv run newland "${args[@]}"

#!/usr/bin/env bash
set -e
mkdir -p /tmp/data

echo "[start] baixando modelo de $MODEL_URL ..."
curl -L "$MODEL_URL" -o "/tmp/data/$MODEL_FILENAME"

if echo "$MODEL_FILENAME" | grep -q "\.gz$"; then
  echo "[start] descompactando $MODEL_FILENAME ..."
  gunzip -f "/tmp/data/$MODEL_FILENAME"
  MODEL_FILE="/tmp/data/${MODEL_FILENAME%.gz}"
else
  MODEL_FILE="/tmp/data/$MODEL_FILENAME"
fi

echo "[start] iniciando gunicorn ..."
gunicorn backend:app --timeout 180 --workers 2 &
GUNICORN_PID=$!

echo "[start] aguardando API subir ..."
for i in {1..40}; do
  if curl -sSf http://localhost:10000/api/status > /dev/null; then
    break
  fi
  sleep 1
done

echo "[start] carregando modelo via /api/load_model: $MODEL_FILE"
curl -sS -X POST -H "Content-Type: application/json" \
  -d "{\"model_path\":\"$MODEL_FILE\"}" \
  http://localhost:10000/api/load_model || true

wait $GUNICORN_PID

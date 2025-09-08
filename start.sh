#!/usr/bin/env bash
set -e

echo "[env] MODEL_URL=$MODEL_URL"
echo "[env] MODEL_FILENAME=$MODEL_FILENAME"

mkdir -p /tmp/data

echo "[start] baixando modelo de $MODEL_URL ..."
curl -L "$MODEL_URL" -o "/tmp/data/$MODEL_FILENAME"

# Se vier .gz, descompacta
if echo "$MODEL_FILENAME" | grep -q "\.gz$"; then
  echo "[start] descompactando $MODEL_FILENAME ..."
  gunzip -f "/tmp/data/$MODEL_FILENAME"
  MODEL_FILE="/tmp/data/${MODEL_FILENAME%.gz}"
else
  MODEL_FILE="/tmp/data/$MODEL_FILENAME"
fi

# Converte encoding para UTF-8 (NILC geralmente é Latin-1)
# O nome final será com sufixo .utf8.txt
UTF8_FILE="${MODEL_FILE%.txt}.utf8.txt"
echo "[start] convertendo encoding para UTF-8 -> $UTF8_FILE"
iconv -f ISO-8859-1 -t UTF-8 "$MODEL_FILE" -o "$UTF8_FILE" || {
  echo "[warn] iconv falhou, tentando recode"
  recode latin1..utf8 "$MODEL_FILE"
  cp "$MODEL_FILE" "$UTF8_FILE"
}

echo "[start] tamanhos:"
wc -c "$MODEL_FILE" || true
wc -c "$UTF8_FILE" || true

echo "[start] iniciando gunicorn ..."
gunicorn backend:app --timeout 180 --workers 2 &
GUNICORN_PID=$!

echo "[start] aguardando API subir ..."
for i in {1..60}; do
  if curl -sSf http://localhost:10000/api/status > /dev/null; then
    break
  fi
  sleep 1
done

echo "[start] carregando modelo via /api/load_model: $UTF8_FILE"
curl -sS -X POST -H "Content-Type: application/json" \
  -d "{\"model_path\":\"$UTF8_FILE\"}" \
  http://localhost:10000/api/load_model || true

wait $GUNICORN_PID

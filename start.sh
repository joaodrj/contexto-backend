#!/usr/bin/env bash
set -e

echo "[env] MODEL_URL=$MODEL_URL"
echo "[env] MODEL_FILENAME=$MODEL_FILENAME"

mkdir -p /tmp/data

echo "[start] baixando modelo de $MODEL_URL ..."
curl -L "$MODEL_URL" -o "/tmp/data/$MODEL_FILENAME"

MODEL_PATH="/tmp/data/$MODEL_FILENAME"

# 1) Se for .gz (pelo nome ou pelo magic bytes), descompacta.
if echo "$MODEL_FILENAME" | grep -qi '\.gz$' || head -c2 "$MODEL_PATH" | od -An -t x1 | grep -q '1f 8b'; then
  echo "[start] detectado GZIP, descompactando..."
  gunzip -f "$MODEL_PATH"
  MODEL_PATH="${MODEL_PATH%.gz}"
fi

# 2) Se for ZIP (pelo nome ou pelos bytes 'PK'), extrai o primeiro .txt
if echo "$MODEL_FILENAME" | grep -qi '\.zip$' || head -c2 "$MODEL_PATH" | od -An -t x1 | grep -qi '50 4b'; then
  echo "[start] detectado ZIP, extraindo..."
  # Usa Python para extrair de forma portátil
  python - <<'PY'
import sys, zipfile, os
zp = sys.argv[1]
with zipfile.ZipFile(zp, 'r') as z:
    # prioridade para .txt; senão pega o primeiro arquivo
    names = z.namelist()
    cand = next((n for n in names if n.lower().endswith('.txt')), names[0])
    out = '/tmp/data/' + os.path.basename(cand)
    z.extract(cand, '/tmp/data')
    # move para raiz de /tmp/data
    if '/tmp/data/' + cand != out:
        os.replace('/tmp/data/' + cand, out)
    print(out)
PY
  MODEL_PATH=$(tail -n1)
fi

# 3) Agora MODEL_PATH deve apontar para um TXT. Converte Latin-1 -> UTF-8 (NILC costuma ser Latin-1).
UTF8_FILE="${MODEL_PATH%.txt}.utf8.txt"
echo "[start] convertendo para UTF-8 -> $UTF8_FILE"
if iconv -f ISO-8859-1 -t UTF-8 "$MODEL_PATH" -o "$UTF8_FILE"; then
  :
else
  echo "[warn] iconv indisponível; convertendo via Python"
  python - <<PY
from pathlib import Path
p = Path("$MODEL_PATH")
data = p.read_bytes()
# tenta latin1 -> utf8; se já for utf8, salva do jeito que está
try:
    txt = data.decode('latin1')
except UnicodeDecodeError:
    try:
        txt = data.decode('utf-8')
    except UnicodeDecodeError:
        txt = data.decode('latin1', errors='ignore')
Path("$UTF8_FILE").write_text(txt, encoding='utf-8')
PY
fi

echo "[start] tamanhos:"
wc -c "$MODEL_PATH" || true
wc -c "$UTF8_FILE" || true

echo "[start] iniciando gunicorn (1 worker) ..."
gunicorn backend:app --timeout 300 --workers 1 &
GUNICORN_PID=$!

echo "[start] aguardando API subir ..."
for i in {1..120}; do
  if curl -sSf http://localhost:10000/api/status > /dev/null; then
    break
  fi
  sleep 1
done

echo "[start] carregando modelo via /api/load_model: $UTF8_FILE"
curl -sS -X POST -H "Content-Type: application/json" \
  -d "{\"model_path\":\"$UTF8_FILE\"}" \
  http://localhost:10000/api/load_model || true

echo "[start] esperando model_loaded=true ..."
for i in {1..600}; do
  ok=$(curl -s http://localhost:10000/api/status | grep -o '"model_loaded":true' || true)
  if [ "$ok" = '"model_loaded":true' ]; then
    echo "[start] modelo carregado com sucesso ✅"
    break
  fi
  sleep 1
done

wait $GUNICORN_PID

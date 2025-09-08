#!/usr/bin/env bash
set -e

echo "[env] MODEL_URL=$MODEL_URL"
echo "[env] MODEL_FILENAME=$MODEL_FILENAME"

mkdir -p /tmp/data

echo "[start] baixando modelo de $MODEL_URL ..."
curl -L "$MODEL_URL" -o "/tmp/data/$MODEL_FILENAME"

MODEL_PATH="/tmp/data/$MODEL_FILENAME"

# 1) Descompacta GZIP se necessário (checa extensão OU magic bytes 1f 8b)
if echo "$MODEL_FILENAME" | grep -qi '\.gz$' || head -c2 "$MODEL_PATH" | od -An -t x1 | grep -q '1f 8b'; then
  echo "[start] detectado GZIP, descompactando..."
  gunzip -f "$MODEL_PATH"
  MODEL_PATH="${MODEL_PATH%.gz}"
fi

# 2) Extrai ZIP se necessário (checa extensão OU magic bytes 50 4b)
if echo "$MODEL_FILENAME" | grep -qi '\.zip$' || head -c2 "$MODEL_PATH" | od -An -t x1 | grep -qi '50 4b'; then
  echo "[start] detectado ZIP, extraindo..."
  MODEL_PATH=$(
    ZIP_FILE="$MODEL_PATH" python - <<'PY'
import os, zipfile, sys
zp = os.environ['ZIP_FILE']
with zipfile.ZipFile(zp, 'r') as z:
    # pega o primeiro .txt; se não houver, pega o primeiro arquivo não-diretório
    names = [n for n in z.namelist() if not n.endswith('/')]
    if not names:
        raise SystemExit("ZIP vazio")
    cand = next((n for n in names if n.lower().endswith('.txt')), names[0])
    out_dir = '/tmp/data'
    out_path = os.path.join(out_dir, os.path.basename(cand))
    z.extract(cand, out_dir)
    src = os.path.join(out_dir, cand)
    # move para /tmp/data/<nome_base>
    if src != out_path:
        os.replace(src, out_path)
    print(out_path)
PY
  )
fi

# 3) Converte para UTF-8 (muitos modelos NILC vêm em Latin-1)
UTF8_FILE="${MODEL_PATH%.txt}.utf8.txt"
echo "[start] convertendo encoding para UTF-8 -> $UTF8_FILE"
if command -v iconv >/dev/null 2>&1; then
  if ! iconv -f ISO-8859-1 -t UTF-8 "$MODEL_PATH" -o "$UTF8_FILE"; then
    echo "[warn] iconv falhou; tentando via Python"
    python - <<PY
from pathlib import Path
p = Path("$MODEL_PATH")
data = p.read_bytes()
for enc in ("latin1","utf-8"):
    try:
        txt = data.decode(enc)
        break
    except UnicodeDecodeError:
        pass
else:
    txt = data.decode("latin1", errors="ignore")
Path("$UTF8_FILE").write_text(txt, encoding="utf-8")
PY
  fi
else
  echo "[warn] iconv não encontrado; convertendo via Python"
  python - <<PY
from pathlib import Path
p = Path("$MODEL_PATH")
data = p.read_bytes()
for enc in ("latin1","utf-8"):
    try:
        txt = data.decode(enc)
        break
    except UnicodeDecodeError:
        pass
else:
    txt = data.decode("latin1", errors="ignore")
Path("$UTF8_FILE").write_text(txt, encoding="utf-8")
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

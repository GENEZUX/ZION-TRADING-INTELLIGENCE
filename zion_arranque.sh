#!/usr/bin/env bash
set -u
BASE="/g/SAION/ZION-TRADING-INTELLIGENCE"
cd "$BASE" || exit 1
mkdir -p logs

echo "== ZION BEAST: arranque total =="

echo "-- 1/5 dependencias --"
python -c "import fastapi, uvicorn, numpy, pandas" 2>/dev/null || \
  python -m pip install -q fastapi uvicorn numpy pandas

echo "-- 2/5 autoprueba del arnes (evidencia) --"
python backtest_honesto.py || echo "AVISO: el arnes reprobo su autoprueba"

echo "-- 3/5 liberando puertos 5500/8002 --"
for p in 5500 8002; do
  pid=$(netstat -ano 2>/dev/null | grep ":$p " | grep LISTENING | awk '{print $NF}' | head -1)
  [ -n "$pid" ] && taskkill //PID "$pid" //F 2>/dev/null
done
sleep 1

echo "-- 4/5 levantando servicios --"
if [ -f web_publica/index.html ]; then
  (cd web_publica && python -m http.server 5500 --bind 127.0.0.1 > ../logs/web.log 2>&1 &)
  echo "web -> http://127.0.0.1:5500/"
else
  echo "AVISO: falta web_publica/index.html"
fi
(python -m uvicorn api:app --host 127.0.0.1 --port 8002 > logs/api.log 2>&1 &)
echo "api -> http://127.0.0.1:8002/api/metricas"

echo "-- 5/5 verificacion --"
sleep 3
curl -s http://127.0.0.1:8002/api/salud && echo "" || echo "API caida: ver logs/api.log"
curl -s http://127.0.0.1:8002/api/metricas | head -c 400 && echo ""
curl -s -o /dev/null -w "web HTTP %{http_code}\n" http://127.0.0.1:5500/
echo "== LISTO: abre el panel publicado y pulsa 'Conectar con mi API' =="

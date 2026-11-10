#!/usr/bin/env bash
cd /g/SAION/ZION-TRADING-INTELLIGENCE/web_publica || exit 1
test -f index.html || { echo "ERROR: No se encuentra index.html"; exit 1; }
echo "Iniciando ZION Web en http://127.0.0.1:5500/"
python -m http.server 5500 --bind 127.0.0.1

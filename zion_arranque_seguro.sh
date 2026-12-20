#!/usr/bin/env bash

set -e

cd /g/SAION/ZION-TRADING-INTELLIGENCE

PY="./.venv/Scripts/python.exe"

echo "ZION TRADING INTELLIGENCE"
echo "LOCAL API - SOLO LECTURA"

"$PY" - <<'PYTHON'
import socket
import urllib.request
import json

with socket.socket() as sock:
    sock.settimeout(2)

    if sock.connect_ex(("127.0.0.1", 8002)) == 0:

        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:8002/api/status",
                timeout=3
            ) as r:
                print(json.load(r))
        except Exception:
            pass

        raise SystemExit(
            "PUERTO 8002 OCUPADO. "
            "NO SE TERMINARA NINGUN PROCESO."
        )

print("PUERTO 8002 DISPONIBLE")
PYTHON

exec "$PY" -m uvicorn \
    src.api.main:app \
    --host 127.0.0.1 \
    --port 8002

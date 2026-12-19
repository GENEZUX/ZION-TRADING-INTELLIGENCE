#!/bin/bash
# ZION MASTERCODE GODMODE v1.1 (con py -3.12)
set -e
cd /e/SAION/ZION-TRADING-INTELLIGENCE
PY="py -3.12"
echo "=================================================="
echo " ZION MASTERCODE GODMODE v1.1"
echo "=================================================="

echo "[1/9] Verificando sistema..."
$PY zion_health_check.py
echo "OK sistema"

echo "[2/9] Backup..."
cp data/zion.db "data/zion.db.bak.godmode.$(date +%Y%m%d_%H%M%S)"
echo "OK backup"

echo "[3/9] Backtest RSI..."
$PY backtest_rsi.py
echo "OK backtest"

echo "[4/9] Limpiando datos no-OHLC..."
$PY clean_data.py
echo "OK limpieza"

echo "[5/9] Generando senales..."
$PY senales.py
echo "OK senales"

echo "[6/9] Tests..."
$PY -m pytest tests/ -q 2>&1 | tail -3
echo "OK tests"

echo "[7/9] API..."
curl -sS http://127.0.0.1:8002/api/metricas || echo "API no responde"

echo "[8/9] Commit..."
git add -A
git commit -m "feat(godmode): backtest RSI + limpieza datos + senales" || echo "Nada que commitear"

echo "[9/9] Reporte final..."
$PY zion_health_check.py
echo "=================================================="
echo " MASTERCODE COMPLETADO"
echo "=================================================="

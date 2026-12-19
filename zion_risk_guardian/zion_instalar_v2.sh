#!/usr/bin/env bash
# ============================================================================
#  ZION INSTALAR V2 (corregido) — genera un único script Python y lo ejecuta.
#  Uso:  bash zion_instalar_v2.sh [--demo] [--instalar-deps] [--sin-abrir]
# ============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RAIZ="$(dirname "$SCRIPT_DIR")"
CSV="$RAIZ/ZProMax_cartera_v2.csv"
PY="$(command -v python || command -v python3 || true)"
[ -n "$PY" ] || { echo "[ERROR] Python no encontrado." >&2; exit 1; }

DEMO=0; DEPS=0; ABRIR=1
for arg in "$@"; do
  case "$arg" in
    --demo) DEMO=1 ;;
    --instalar-deps) DEPS=1 ;;
    --sin-abrir) ABRIR=0 ;;
    -h|--help) sed -n '3,9p' "$0"; exit 0 ;;
    *) echo "[AVISO] Argumento desconocido: $arg" >&2 ;;
  esac
done

# --------------------------------------------------- 1) asegurar cartera
if [ ! -f "$CSV" ]; then
  echo "[*] No existe $CSV → creando cartera sim..."
  cat > "$CSV" <<'EOF'
symbol,quantity,avg_price
BTC,0.75,65116.00
ETH,6.0,3350.00
SOL,45.0,138.75
NVDA,60.0,122.20
VOO,1.0,13385.00
USD,25000.0,1.00
EOF
fi

# --------------------------------------------------- 2) generar módulo único
cat > "$SCRIPT_DIR/zion_guardian_completo.py" <<'PYEOF'
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZION GUARDIAN COMPLETO v2.0
============================
Flujo completo en UN solo archivo:
  1) Ejecuta risk_guardian.py (análisis de riesgo) si existe.
  2) Precios en tiempo real:
       - Cripto (BTC/ETH/SOL): CoinGecko (gratis, sin clave).
       - Acciones (NVDA/VOO): Twelve Data → Finnhub → Alpha Vantage → yfinance.
  3) Alertas diarias de desviación frente a los objetivos.
  4) Centro de investigación con enlaces contextuales según el estado.
  5) Dashboard HTML autónomo (Tailwind vía CDN) + apertura en navegador.

Todo en modo SOLO LECTURA: no se ejecutan órdenes ni se modifican archivos.
"""
from __future__ import annotations
import argparse
import csv
import datetime
import html
import json
import os
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent
RAIZ = BASE.parent
CSV_POR_DEFECTO = RAIZ / "ZProMax_cartera_v2.csv"
RUTA_HTML = BASE / "zion_dashboard.html"

# ---------------------------------------------------------------- configuración
PESOS_OBJETIVO = {"BTC": 0.30, "ETH": 0.22, "VOO": 0.24,
                  "NVDA": 0.13, "SOL": 0.11}
PRECIOS_DEMO = {"BTC": 68430.24, "ETH": 3520.68, "SOL": 145.82,
                "NVDA": 128.44, "VOO": 13385.00, "USD": 1.00}
CRIPTO_IDS = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana"}
EFECTIVO = "USD"
TOPE_MAX_ACTIVO = 0.40
HHI_MAX = 0.25
UMBRAL_PP = 4.0
UMBRAL_REL = 0.25
CASH_BAJO, CASH_ALTO = 0.15, 0.25

# ------------------------------------------------------------------ precios
def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))

def precios_cripto(simbolos: list[str]) -> dict[str, float]:
    ids = [CRIPTO_IDS[s] for s in simbolos if s in CRIPTO_IDS]
    if not ids:
        return {}
    data = _get_json("https://api.coingecko.com/api/v3/simple/price?"
                     f"ids={','.join(ids)}&vs_currencies=usd")
    inv = {v: k for k, v in CRIPTO_IDS.items()}
    return {inv[k]: float(v["usd"]) for k, v in data.items() if k in inv}

def _twelve_data(acciones: list[str]):
    key = os.environ.get("TWELVE_DATA_API_KEY", "").strip()
    if not key:
        return None
    try:
        d = _get_json("https://api.twelvedata.com/price?symbol="
                      + ",".join(acciones) + "&apikey=" + key)
        if d.get("status") == "ok":
            return {s: float(v["price"]) for s, v in d.items()
                    if s != "status" and isinstance(v, dict) and v.get("price")}
    except Exception:
        pass
    return None

def _finnhub(acciones: list[str]):
    key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not key:
        return None
    out = {}
    for s in acciones:
        try:
            d = _get_json(f"https://finnhub.io/api/v1/quote?symbol={s}&token={key}")
            if d.get("c") is not None:
                out[s] = float(d["c"])
        except Exception:
            continue
    return out or None

def _alpha_vantage(acciones: list[str]):
    key = os.environ.get("ALPHA_VANTAGE_API_KEY", "").strip()
    if not key:
        return None
    out = {}
    for s in acciones:
        try:
            d = _get_json("https://www.alphavantage.co/query?"
                          f"function=GLOBAL_QUOTE&symbol={s}&apikey={key}")
            if d.get("Global Quote", {}).get("05. price"):
                out[s] = float(d["Global Quote"]["05. price"])
        except Exception:
            continue
    return out or None

def _yfinance(acciones: list[str]):
    try:
        import yfinance as yf
    except ImportError:
        return None
    out = {}
    for s in acciones:
        try:
            ticker = yf.Ticker(s)
            fi = ticker.fast_info
            precio = None
            try:
                precio = fi.last_price
            except Exception:
                try:
                    precio = fi.get("last_price")
                except Exception:
                    pass
            if not precio:
                precio = ticker.info.get("regularMarketPrice")
            if precio:
                out[s] = float(precio)
        except Exception:
            continue
    return out or None

PROVEEDORES_ACCIONES = [
    ("Twelve Data", _twelve_data),
    ("Finnhub", _finnhub),
    ("Alpha Vantage", _alpha_vantage),
    ("yfinance", _yfinance),
]

def obtener_precios_reales(simbolos: list[str]) -> tuple[dict, str]:
    """Devuelve (precios, nombre_proveedor). Los que fallen se omiten."""
    resultados = {}
    cripto = [s for s in simbolos if s in CRIPTO_IDS]
    acciones = [s for s in simbolos if s not in CRIPTO_IDS]
    proveedor = []

    if cripto:
        try:
            resultados.update(precios_cripto(cripto))
            proveedor.append("CoinGecko")
        except Exception as e:
            print(f"⚠ CoinGecko no disponible ({e}) → sin precios cripto")

    if acciones:
        p_acc = None
        for nombre, fn in PROVEEDORES_ACCIONES:
            try:
                parcial = fn(acciones)
                if parcial:
                    resultados.update(parcial)
                    p_acc = nombre
                    break
            except Exception:
                continue
        if p_acc:
            proveedor.append(p_acc)
        else:
            print("⚠ Ningún proveedor de acciones respondió. "
                  "Usa: export TWELVE_DATA_API_KEY='tu_clave'  "
                  "(o instala yfinance).")

    return resultados, ("+".join(proveedor) if proveedor else "demo")

# ------------------------------------------------------------------ cartera
def cargar_cartera(ruta: Path) -> list[dict]:
    if not ruta.exists():
        sys.exit(f"ERROR: no existe el archivo: {ruta}")
    filas = []
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        for fila in csv.DictReader(f):
            filas.append({k.strip(): v.strip() for k, v in fila.items()})
    return filas

def calcular_detalle(filas, precios_reales=None, proveedor=""):
    """Prioridad de precio: real → demo → avg_price del CSV. Añade coste."""
    precios_reales = precios_reales or {}
    detalle, invertido, efectivo = [], 0.0, 0.0
    for r in filas:
        sym = r["symbol"].strip().upper()
        qty = float(r["quantity"])
        precio_csv = float(r["avg_price"])
        precio = precios_reales.get(sym) or PRECIOS_DEMO.get(sym, precio_csv)
        valor = qty * precio
        coste = qty * precio_csv
        if sym == EFECTIVO:
            tipo = "efectivo"
            efectivo += valor
        else:
            invertido += valor
            tipo = ("real" if sym in precios_reales
                    else "demo" if sym in PRECIOS_DEMO else "avg_price")
        detalle.append({"sym": sym, "qty": qty, "px": precio, "valor": valor,
                        "coste": coste, "tipo": tipo})
    return detalle, invertido, efectivo

def validar_pesos(pesos):
    suma = sum(pesos.values())
    hhi = sum(w ** 2 for w in pesos.values())
    violaciones = [f"{k} {v*100:.1f}% > tope {TOPE_MAX_ACTIVO*100:.0f}%"
                   for k, v in pesos.items() if v > TOPE_MAX_ACTIVO]
    if abs(suma - 1.0) > 1e-6:
        violaciones.append(f"suma de pesos = {suma:.4f} (debe ser 1.00)")
    return (hhi < HHI_MAX and not violaciones), hhi, violaciones

def redondear_operacion(sym: str, unidades: float) -> float:
    if sym in ("BTC", "ETH"):
        return round(unidades, 3)
    if sym == "SOL":
        return round(unidades, 2)
    return round(unidades, 3)

def calcular_operaciones(detalle, invertido):
    actual = {d["sym"]: d for d in detalle if d["sym"] != EFECTIVO}
    ops = []
    for sym, w in PESOS_OBJETIVO.items():
        obs = actual.get(sym)
        if obs is None:
            continue
        delta = w * invertido - obs["valor"]
        if abs(delta) < 0.005:
            continue
        accion = "COMPRAR" if delta > 0 else "VENDER"
        unidades = abs(delta) / obs["px"]
        ops.append({"sym": sym, "accion": accion, "unidades": unidades,
                    "redondeo": redondear_operacion(sym, unidades),
                    "usd": abs(delta), "px": obs["px"]})
    total_vender = sum(o["usd"] for o in ops if o["accion"] == "VENDER")
    total_comprar = sum(o["usd"] for o in ops if o["accion"] == "COMPRAR")

    resultante, total_resultante = {}, 0.0
    for sym, obs in actual.items():
        op = next((o for o in ops if o["sym"] == sym), None)
        qty = obs["qty"]
        if op:
            qty = (qty + op["unidades"] if op["accion"] == "COMPRAR"
                   else qty - op["unidades"])
        resultante[sym] = qty
        total_resultante += qty * obs["px"]

    pesos_final = {sym: (qty * actual[sym]["px"]) / total_resultante
                   for sym, qty in resultante.items()} if total_resultante else {}
    hhi_final = sum(w ** 2 for w in pesos_final.values())
    btc_final = pesos_final.get("BTC", 0.0)
    cumple = btc_final <= TOPE_MAX_ACTIVO and hhi_final < HHI_MAX
    return {"ops": ops, "total_vender": total_vender,
            "total_comprar": total_comprar, "resultante": resultante,
            "pesos_final": pesos_final, "hhi_final": hhi_final,
            "btc_final": btc_final, "cumple": cumple,
            "total_resultante": total_resultante}

def proponer_rebalanceo(detalle, invertido, efectivo):
    ok, hhi_obj, violaciones = validar_pesos(PESOS_OBJETIVO)
    if not ok:
        sys.exit(f"ERROR: objetivos inválidos -> {violaciones}")
    r = calcular_operaciones(detalle, invertido)

    print("\n" + "=" * 70)
    print(" ZION REBALANCEO — PROPUESTA DECIDIDA")
    print(f" Modo: SOLO LECTURA · Invertido: ${invertido:,.2f} · Efectivo: ${efectivo:,.2f}")
    print("=" * 70)

    print("\n--- DETALLE ACTUAL (fuente de precio) ---")
    print(f"  {'Activo':<6}{'Cant.':>10}{'Precio':>12}{'Fuente':>10}{'Valor':>14}{'Peso':>8}")
    print("  " + "-" * 60)
    for d in detalle:
        peso = (d["valor"] / invertido if d["sym"] != EFECTIVO
                else d["valor"] / (invertido + efectivo)) if (invertido + efectivo) else 0
        print(f"  {d['sym']:<6}{d['qty']:>10.4f}{d['px']:>12,.2f}"
              f"{d['tipo']:>10}{d['valor']:>14,.2f}{peso*100:>7.1f}%")

    print("\n--- PESOS OBJETIVO (sobre invertido) ---")
    for sym, w in PESOS_OBJETIVO.items():
        print(f"  {sym:<6}{w*100:>7.1f}%   ${w * invertido:>12,.2f}")
    print(f"  HHI objetivo: {hhi_obj:.4f} (máx {HHI_MAX})")

    print("\n--- OPERACIONES PROPUESTAS ---")
    for o in r["ops"]:
        print(f"  {o['accion']:<7} {o['sym']:<5} {o['unidades']:>10.3f} "
              f"(sug.: {o['redondeo']})  ${o['usd']:>10,.2f}")
    balance = r["total_comprar"] - r["total_vender"]
    print(f"\n  Total VENDER : ${r['total_vender']:,.2f}")
    print(f"  Total COMPRAR: ${r['total_comprar']:,.2f}")
    print(f"  Balance      : ${balance:,.2f} (0 = efectivo intacto)")

    print("\n--- CARTERA RESULTANTE ---")
    actual = {d["sym"]: d for d in detalle if d["sym"] != EFECTIVO}
    for sym, qty in r["resultante"].items():
        valor = qty * actual[sym]["px"]
        print(f"  {sym:<6}{qty:>12.4f}  ${valor:>12,.2f}  "
              f"{valor / r['total_resultante'] * 100 if r['total_resultante'] else 0:>6.1f}%")
    print(f"\n  Invertido final : ${r['total_resultante']:,.2f}")
    print(f"  Efectivo        : ${efectivo:,.2f}")
    print(f"  BTC             : {r['btc_final']*100:.1f}% (máx {TOPE_MAX_ACTIVO*100:.0f}%)")
    print(f"  HHI final       : {r['hhi_final']:.4f} (máx {HHI_MAX})")
    print(f"  → {'✅ CUMPLE restricciones' if r['cumple'] else '❌ NO cumple'}")

# ------------------------------------------------------------------ alertas
def alertas_desviacion(detalle, invertido, efectivo):
    lineas = []
    if invertido <= 0:
        lineas.append("  ⚠ Invertido en 0; no se pueden calcular ponderaciones.")
        lineas.append("  Desviación total: n/d")
        return lineas

    pesos = {d["sym"]: d["valor"] / invertido for d in detalle
             if d["sym"] != EFECTIVO}
    hhi = sum(w ** 2 for w in pesos.values())
    cash_pct = efectivo / (invertido + efectivo) if (invertido + efectivo) else 0

    for sym, w_obj in PESOS_OBJETIVO.items():
        w_act = pesos.get(sym, 0.0)
        desv_pp = (w_act - w_obj) * 100
        desv_rel = abs(w_act - w_obj) / w_obj if w_obj else 0
        if abs(desv_pp) >= UMBRAL_PP or desv_rel >= UMBRAL_REL:
            nivel = "🔴 ALTA" if abs(desv_pp) >= 8 else "⚠ MEDIA"
            lineas.append(f"  {nivel}: {sym} pesa {w_act*100:.1f}% "
                          f"(objetivo {w_obj*100:.1f}%, desvío {desv_pp:+.1f} pp)")
    if pesos.get("BTC", 0) > TOPE_MAX_ACTIVO:
        lineas.append(f"  🔴 BTC supera el tope de {TOPE_MAX_ACTIVO*100:.0f}%")
    if hhi >= HHI_MAX:
        lineas.append(f"  🔴 Cartera concentrada: HHI {hhi:.3f} ≥ {HHI_MAX}")
    if cash_pct < CASH_BAJO:
        lineas.append(f"  ⚠ Efectivo bajo: {cash_pct*100:.1f}% (<{CASH_BAJO*100:.0f}%)")
    elif cash_pct > CASH_ALTO:
        lineas.append(f"  ℹ Efectivo alto: {cash_pct*100:.1f}% (>{CASH_ALTO*100:.0f}%)")
    desv_total = sum(abs(pesos.get(s, 0) - w) for s, w in PESOS_OBJETIVO.items())
    lineas.append(f"  Desviación total frente a objetivos: {desv_total*100:.1f} pp")
    return lineas

# ------------------------------------------------------------- investigación
RECURSOS_BASE = [
    ("Macro semanal (J.P. Morgan)",
     "https://www.jpmorgan.com/insights/global-research/weekly-market-recap"),
    ("Screener Finviz", "https://finviz.com/screener.ashx"),
    ("Datos alternativos Quiver", "https://www.quiverquant.com"),
    ("Backtesting PortfolioVisualizer",
     "https://www.portfoliovisualizer.com/backtest-portfolio"),
    ("Comparador ETFs (ETFDB)", "https://etfdb.com/"),
]

RECURSOS_ACTIVOS = {
    "BTC": [("TradingView · BTC/USD", "https://www.tradingview.com/symbols/BTCUSD/"),
            ("CoinGecko · Bitcoin", "https://www.coingecko.com/es/coins/bitcoin"),
            ("CoinDesk · Noticias", "https://www.coindesk.com")],
    "ETH": [("TradingView · ETH/USD", "https://www.tradingview.com/symbols/ETHUSD/"),
            ("CoinGecko · Ethereum", "https://www.coingecko.com/es/coins/ethereum")],
    "SOL": [("TradingView · SOL/USD", "https://www.tradingview.com/symbols/SOLUSD/"),
            ("CoinGecko · Solana", "https://www.coingecko.com/es/coins/solana")],
    "NVDA": [("TradingView · NVDA", "https://www.tradingview.com/symbols/NASDAQ-NVDA/"),
             ("Finviz · NVDA", "https://finviz.com/quote.ashx?t=NVDA"),
             ("Yahoo Finance · NVDA", "https://finance.yahoo.com/quote/NVDA")],
    "VOO": [("TradingView · VOO", "https://www.tradingview.com/symbols/AMEX-VOO/"),
            ("Finviz · VOO", "https://finviz.com/quote.ashx?t=VOO"),
            ("ETFDB · VOO", "https://etfdb.com/etf/VOO/")],
}

def recursos_investigacion(detalle, invertido, efectivo):
    cards = []
    if invertido <= 0:
        cards.append({"titulo": "Herramientas generales",
                      "motivo": "Investigación y seguimiento diario.",
                      "urls": RECURSOS_BASE})
        return cards

    pesos = {d["sym"]: d["valor"] / invertido for d in detalle
             if d["sym"] != EFECTIVO}
    hhi = sum(w ** 2 for w in pesos.values())
    cash_pct = efectivo / (invertido + efectivo) if (invertido + efectivo) else 0

    mayor = max(pesos.items(), key=lambda kv: kv[1])
    if mayor[1] >= 0.35:
        urls = list(RECURSOS_ACTIVOS.get(mayor[0], []))
        urls.append(("Bogleheads · Diversificación",
                     "https://www.bogleheads.org/wiki/Diversification"))
        cards.append({"titulo": f"Concentración en {mayor[0]} ({mayor[1]*100:.1f}%)",
                      "motivo": "Un solo activo domina el resultado de la cartera.",
                      "urls": urls})

    if hhi >= 0.20:
        cards.append({"titulo": f"Cartera concentrada (HHI {hhi:.2f})",
                      "motivo": "Prueba pesos alternativos con backtesting histórico.",
                      "urls": [("PortfolioVisualizer · Backtest",
                                "https://www.portfoliovisualizer.com/backtest-portfolio"),
                               ("Bogleheads · Wiki",
                                "https://www.bogleheads.org/wiki/Diversification")]})

    if cash_pct > CASH_ALTO:
        cards.append({"titulo": f"Efectivo ocioso ({cash_pct*100:.1f}%)",
                      "motivo": "Rentabiliza el colchón sin aumentar riesgo de mercado.",
                      "urls": [("YieldFinder · Cuentas", "https://yieldfinder.app/"),
                               ("Bankrate · CDs", "https://www.bankrate.com/cd/")]})
    elif cash_pct < CASH_BAJO:
        cards.append({"titulo": f"Colchón bajo ({cash_pct*100:.1f}%)",
                      "motivo": "Considera reforzar liquidez antes de nuevas compras.",
                      "urls": [("Bankrate · Ahorro",
                                "https://www.bankrate.com/banking/savings/")]})

    desvios = [sym for sym, w_obj in PESOS_OBJETIVO.items()
               if abs(pesos.get(sym, 0.0) - w_obj) * 100 >= UMBRAL_PP]
    if desvios:
        urls = []
        for sym in desvios:
            urls += RECURSOS_ACTIVOS.get(sym, [])
        cards.append({"titulo": f"Revisar desviaciones ({', '.join(desvios)})",
                      "motivo": "Estos activos se alejaron de su objetivo de rebalanceo.",
                      "urls": urls})

    cards.insert(0, {"titulo": "Herramientas generales",
                     "motivo": "Investigación y seguimiento diario.",
                     "urls": RECURSOS_BASE})

    print("\n--- CENTRO DE INVESTIGACIÓN (enlaces contextuales) ---")
    for c in cards:
        print(f"\n  ▸ {c['titulo']} — {c['motivo']}")
        for label, url in c["urls"]:
            print(f"      • {label}: {url}")
    return cards

# ---------------------------------------------------------------- dashboard
def generar_dashboard_html(detalle, invertido, efectivo, proveedor, cards, ruta_html):
    r = calcular_operaciones(detalle, invertido)
    alertas = alertas_desviacion(detalle, invertido, efectivo)
    ahora = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    total = invertido + efectivo
    cash_pct = efectivo / total * 100 if total else 0
    pnl = sum(d["valor"] - d["coste"] for d in detalle
              if d["sym"] != EFECTIVO)
    hhi_actual = sum((d["valor"] / invertido) ** 2
                     for d in detalle if d["sym"] != EFECTIVO) if invertido else 0
    desv_total = sum(abs((d["valor"] / invertido) - PESOS_OBJETIVO.get(d["sym"], 0))
                     for d in detalle if d["sym"] != EFECTIVO) * 100 if invertido else 0

    # --- filas de tabla de cartera
    filas = ""
    for d in detalle:
        if d["sym"] == EFECTIVO:
            continue
        peso = d["valor"] / invertido if invertido else 0
        obj = PESOS_OBJETIVO.get(d["sym"])
        desv = (peso - obj) * 100 if obj else 0.0
        if abs(desv) < 2:
            badge = '<span class="inline-flex items-center rounded-full bg-emerald-500/15 px-2 py-0.5 text-xs font-medium text-emerald-300">OK</span>'
        elif abs(desv) < UMBRAL_PP:
            badge = '<span class="inline-flex items-center rounded-full bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-300">Aviso</span>'
        else:
            badge = '<span class="inline-flex items-center rounded-full bg-rose-500/15 px-2 py-0.5 text-xs font-medium text-rose-300">Alerta</span>'
        color = {"real": "text-emerald-300", "demo": "text-amber-300",
                 "avg_price": "text-slate-400"}.get(d["tipo"], "text-sky-300")
        filas += (
            f'<tr class="border-t border-slate-800">'
            f'<td class="px-4 py-3 font-semibold text-white">{html.escape(d["sym"])}</td>'
            f'<td class="px-4 py-3 text-right tabular-nums">{d["qty"]:,.4f}</td>'
            f'<td class="px-4 py-3 text-right tabular-nums">${d["px"]:,.2f}</td>'
            f'<td class="px-4 py-3 text-xs {color}">{d["tipo"]}</td>'
            f'<td class="px-4 py-3 text-right tabular-nums">${d["valor"]:,.2f}</td>'
            f'<td class="px-4 py-3 text-right tabular-nums">{peso*100:.1f}%</td>'
            f'<td class="px-4 py-3 text-right tabular-nums text-slate-400">{obj*100:.1f}%</td>'
            f'<td class="px-4 py-3 text-right tabular-nums">{desv:+.1f} pp</td>'
            f'<td class="px-4 py-3 text-right">{badge}</td></tr>'
        )

    # --- filas de operaciones
    filas_ops = ""
    for o in r["ops"]:
        color = "text-emerald-300" if o["accion"] == "COMPRAR" else "text-rose-300"
        filas_ops += (
            f'<tr class="border-t border-slate-800">'
            f'<td class="px-4 py-3 font-semibold {color}">{o["accion"]}</td>'
            f'<td class="px-4 py-3 font-semibold text-white">{html.escape(o["sym"])}</td>'
            f'<td class="px-4 py-3 text-right tabular-nums">{o["unidades"]:,.4f}</td>'
            f'<td class="px-4 py-3 text-right tabular-nums text-slate-400">(sug. {o["redondeo"]})</td>'
            f'<td class="px-4 py-3 text-right tabular-nums">${o["usd"]:,.2f}</td></tr>'
        )
    if not filas_ops:
        filas_ops = '<tr><td colspan="5" class="px-4 py-4 text-center text-slate-400">Sin operaciones necesarias.</td></tr>'

    # --- alertas
    lis_alertas = ""
    alertas_reales = alertas[:-1]
    if not alertas_reales:
        lis_alertas = '<li class="text-emerald-300">✔ Cartera alineada con objetivos (sin alertas críticas).</li>'
    else:
        for a in alertas_reales:
            lis_alertas += f'<li class="text-slate-300">{html.escape(a.strip())}</li>'
    lis_alertas += f'<li class="text-slate-500 text-sm">{html.escape(alertas[-1].strip())}</li>'

    # --- recursos
    grid_recursos = ""
    for c in (cards or [{"titulo": "Herramientas generales",
                         "motivo": "Investigación y seguimiento diario.",
                         "urls": RECURSOS_BASE}]):
        enlaces = "".join(
            f'<a href="{html.escape(url)}" target="_blank" rel="noopener" '
            f'class="inline-flex items-center gap-1 text-sm text-emerald-300 hover:text-emerald-200 hover:underline">'
            f'{html.escape(label)} →</a>'
            for label, url in c["urls"])
        grid_recursos += (
            f'<div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">'
            f'<h3 class="text-sm font-semibold text-white">{html.escape(c["titulo"])}</h3>'
            f'<p class="mt-1 text-xs text-slate-400">{html.escape(c["motivo"])}</p>'
            f'<div class="mt-3 flex flex-wrap gap-2">{enlaces}</div></div>'
        )

    estado_html = ('<p class="mt-2 text-sm font-semibold text-emerald-300">✅ CUMPLE</p>'
                   if r["cumple"] else
                   '<p class="mt-2 text-sm font-semibold text-rose-300">❌ NO CUMPLE</p>')

    html_doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ZION · Dashboard de cartera</title>
<script src="https://unpkg.com/@tailwindcss/browser@4"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
</head>
<body class="min-h-screen bg-slate-950 text-slate-100" style="font-family:'Inter',system-ui,sans-serif">
  <main class="mx-auto max-w-6xl px-6 py-10">
    <header class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <p class="text-xs font-semibold uppercase tracking-widest text-emerald-400">ZION Risk Guardian</p>
        <h1 class="mt-1 text-3xl font-extrabold text-white">Dashboard de cartera</h1>
        <p class="mt-1 text-sm text-slate-400">Generado {ahora} · Modo solo lectura</p>
      </div>
      <div class="flex flex-wrap gap-2 text-xs">
        <span class="rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-300">Precios: {html.escape(proveedor)}</span>
        <span class="rounded-full border border-emerald-700/40 bg-emerald-500/10 px-3 py-1 text-emerald-300">Sin ejecución de órdenes</span>
      </div>
    </header>

    <section class="mt-8 grid grid-cols-2 gap-4 md:grid-cols-4">
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <p class="text-xs text-slate-400">Capital total</p>
        <p class="mt-1 text-2xl font-bold tabular-nums">${total:,.2f}</p></div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <p class="text-xs text-slate-400">Invertido</p>
        <p class="mt-1 text-2xl font-bold tabular-nums text-emerald-300">${invertido:,.2f}</p>
        <p class="text-xs text-slate-500">{cash_pct:.1f}% del total</p></div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <p class="text-xs text-slate-400">Efectivo</p>
        <p class="mt-1 text-2xl font-bold tabular-nums text-sky-300">${efectivo:,.2f}</p>
        <p class="text-xs text-slate-500">{cash_pct:.1f}% del total</p></div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <p class="text-xs text-slate-400">P&L latente</p>
        <p class="mt-1 text-2xl font-bold tabular-nums {'text-emerald-300' if pnl >= 0 else 'text-rose-300'}">${pnl:+,.2f}</p></div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <p class="text-xs text-slate-400">HHI</p>
        <p class="mt-1 text-2xl font-bold tabular-nums">{hhi_actual:.4f}</p>
        <p class="text-xs text-slate-500">máx {HHI_MAX}</p></div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <p class="text-xs text-slate-400">BTC (objetivo)</p>
        <p class="mt-1 text-2xl font-bold tabular-nums">{r['btc_final']*100:.1f}%</p>
        <p class="text-xs text-slate-500">máx {TOPE_MAX_ACTIVO*100:.0f}%</p></div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <p class="text-xs text-slate-400">Desviación total</p>
        <p class="mt-1 text-2xl font-bold tabular-nums">{desv_total:.1f} pp</p></div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
        <p class="text-xs text-slate-400">Estado</p>
        {estado_html}</div>
    </section>

    <section class="mt-10">
      <h2 class="text-lg font-bold text-white">Cartera actual</h2>
      <div class="mt-4 overflow-x-auto rounded-2xl border border-slate-800">
        <table class="w-full min-w-[760px] text-sm">
          <thead class="bg-slate-900/80 text-left text-xs uppercase tracking-wider text-slate-400">
            <tr><th class="px-4 py-3">Activo</th><th class="px-4 py-3 text-right">Cant.</th>
                <th class="px-4 py-3 text-right">Precio</th><th class="px-4 py-3">Fuente</th>
                <th class="px-4 py-3 text-right">Valor</th><th class="px-4 py-3 text-right">Peso</th>
                <th class="px-4 py-3 text-right">Objetivo</th><th class="px-4 py-3 text-right">Desv.</th>
                <th class="px-4 py-3 text-right">Estado</th></tr>
          </thead>
          <tbody>{filas}</tbody>
        </table>
      </div>
    </section>

    <section class="mt-10 grid gap-6 lg:grid-cols-2">
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 class="text-lg font-bold text-white">Alertas diarias</h2>
        <ul class="mt-4 space-y-2 text-sm">{lis_alertas}</ul>
      </div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 class="text-lg font-bold text-white">Propuesta de rebalanceo</h2>
        <div class="mt-4 overflow-x-auto">
          <table class="w-full min-w-[480px] text-sm">
            <thead class="text-left text-xs uppercase tracking-wider text-slate-400">
              <tr><th class="py-2">Operación</th><th>Activo</th><th class="text-right">Cantidad</th>
                  <th class="text-right">Sugerida</th><th class="text-right">USD</th></tr>
            </thead>
            <tbody>{filas_ops}</tbody>
          </table>
        </div>
        <p class="mt-4 text-xs text-slate-500">Total VENDER ${r['total_vender']:,.2f} · COMPRAR ${r['total_comprar']:,.2f} · Balance ${r['total_comprar'] - r['total_vender']:,.2f}</p>
      </div>
    </section>

    <section class="mt-10">
      <h2 class="text-lg font-bold text-white">Centro de investigación</h2>
      <div class="mt-4 grid gap-4 md:grid-cols-2">{grid_recursos}</div>
    </section>

    <footer class="mt-12 border-t border-slate-800 pt-6 text-xs text-slate-500">
      ZION Risk Guardian · Dashboard generado localmente · Ninguna orden se ejecuta automáticamente.
    </footer>
  </main>
</body>
</html>"""

    ruta_html.parent.mkdir(parents=True, exist_ok=True)
    ruta_html.write_text(html_doc, encoding="utf-8")
    return ruta_html

# ------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="ZION Guardian Completo v2.0")
    ap.add_argument("--demo", action="store_true",
                    help="Sin internet: usa precios demo/CSV")
    ap.add_argument("--sin-riesgo", action="store_true",
                    help="Omite ejecutar risk_guardian.py")
    ap.add_argument("--ruta-html", type=Path, default=RUTA_HTML,
                    help="Ruta de salida del dashboard HTML")
    ap.add_argument("--sin-abrir", action="store_true",
                    help="No abre el navegador al final")
    args = ap.parse_args()

    # 1) Análisis de riesgo previo (si existe el motor)
    if not args.sin_riesgo and (BASE / "risk_guardian.py").exists():
        r = subprocess.run([sys.executable, str(BASE / "risk_guardian.py")],
                           cwd=str(BASE))
        if r.returncode != 0:
            sys.exit(r.returncode)
        print("\n" + "#" * 70)
        print("# SIGUIENTE ETAPA: PROPUESTA DE REBALANCEO")
        print("#" * 70)

    # 2) Cargar cartera
    filas = cargar_cartera(CSV_POR_DEFECTO)
    simbolos = sorted({f["symbol"].strip().upper() for f in filas
                       if f["symbol"].strip().upper() != EFECTIVO})

    # 3) Precios en tiempo real
    precios, proveedor = {}, "demo"
    if not args.demo:
        try:
            precios, proveedor = obtener_precios_reales(simbolos)
            if precios:
                print(f"[+] Precios REALES ({proveedor}): "
                      + ", ".join(f"{k} ${v:,.2f}" for k, v in precios.items()))
            else:
                print("[-] Sin precios reales disponibles → se usan demo/CSV.")
        except Exception as e:
            print(f"[-] Falló la obtención de precios reales: {e}")

    detalle, invertido, efectivo = calcular_detalle(filas, precios, proveedor)

    # 4) Alertas diarias
    print("\n--- ALERTAS DIARIAS (desviación vs objetivos) ---")
    for linea in alertas_desviacion(detalle, invertido, efectivo):
        print(linea)

    # 5) Recursos contextuales
    cards = recursos_investigacion(detalle, invertido, efectivo)

    # 6) Propuesta de rebalanceo
    proponer_rebalanceo(detalle, invertido, efectivo)

    # 7) Dashboard HTML
    html_file = generar_dashboard_html(detalle, invertido, efectivo,
                                       proveedor, cards, args.ruta_html)
    print(f"\n[+] Dashboard HTML generado: {html_file}")
    if not args.sin_abrir:
        try:
            webbrowser.open(html_file.resolve().as_uri())
        except Exception:
            pass

if __name__ == "__main__":
    main()
PYEOF
echo "[*] zion_guardian_completo.py  (módulo único) OK"

# --------------------------------------------------- 3) deps opcionales
if [ "$DEPS" = "1" ]; then
  echo "[*] Instalando yfinance (fallback de acciones)..."
  "$PY" -m pip install --quiet yfinance || true
fi

# --------------------------------------------------- 4) ejecutar
echo ""
run_args=()
[ "$DEMO" = "1" ] && run_args+=(--demo)
[ "$ABRIR" = "0" ] && run_args+=(--sin-abrir)
"$PY" "$SCRIPT_DIR/zion_guardian_completo.py" "${run_args[@]}"

echo ""
echo "=" * 70
echo " [OK] Flujo ZION v2 completado."
echo " Dashboard: $SCRIPT_DIR/zion_dashboard.html"
echo ""
echo " Para usar Twelve Data como proveedor estable de acciones (recomendado):"
echo "   export TWELVE_DATA_API_KEY='tu_clave_gratis'   # twelvedata.com"
echo "   export FINNHUB_API_KEY='tu_clave_gratis'       # finnhub.io (alternativa)"
echo "   export ALPHA_VANTAGE_API_KEY='tu_clave_gratis' # alphavantage.co (último recurso)"
echo "=" * 70

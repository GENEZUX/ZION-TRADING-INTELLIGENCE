#!/usr/bin/env python3
"""
ZION MASTER QUANT ENGINE - UNIFIED RUNTIME v3.3
=================================================
Ejecución autónoma y blindada para SAION Systems LLC.
Modo: Diagnóstico, Simulación y Control de Tesorería.
"""

import csv
import datetime
import json
import os
import urllib.request
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 28

BASE_DIR = Path(__file__).resolve().parent
ARCHIVO_CSV = BASE_DIR / "ZProMax_cartera_v2.csv"
DIR_REPORTES = BASE_DIR / "reportes"
LEDGER_SIM = BASE_DIR / "simulacion_ordenes.csv"

OBJETIVOS = {
    "BTC": D("0.33"),
    "ETH": D("0.20"),
    "SOL": D("0.07"),
    "NVDA": D("0.10"),
    "VOO": D("0.30"),
}

COMISION_CRIPTO = D("0.0087")
COMISION_ACCION_BASE = D("0.0005278")
TAF_POR_ACCION = D("0.000166")
TAF_MAX = D("9.79")

def obtener_precios():
    precios = {}
    headers = {"User-Agent": "ZionSovereigntyBot/3.3"}
    
    # CoinGecko
    try:
        url_cg = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,solana&vs_currencies=usd"
        req = urllib.request.Request(url_cg, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
        precios["BTC"] = D(str(data["bitcoin"]["usd"]))
        precios["ETH"] = D(str(data["ethereum"]["usd"]))
        precios["SOL"] = D(str(data["solana"]["usd"]))
    except Exception:
        precios.update({"BTC": D("72891.00"), "ETH": D("2014.60"), "SOL": D("81.98")})

    # Yahoo Finance
    for ticker in ("NVDA", "VOO"):
        try:
            url_yf = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d"
            req = urllib.request.Request(url_yf, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
            precios[ticker] = D(str(data["chart"]["result"][0]["meta"]["regularMarketPrice"]))
        except Exception:
            precios[ticker] = D("168.24") if ticker == "NVDA" else D("686.48")
            
    return precios

def main():
    print("[*] Iniciando ZION Master Engine...")
    precios = obtener_precios()
    
    if not ARCHIVO_CSV.is_file():
        raise SystemExit(f"ERROR: No se encuentra {ARCHIVO_CSV}")

    with ARCHIVO_CSV.open(encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f))

    posiciones = []
    efectivo = D("0")
    for fila in filas:
        s = fila["symbol"].strip().upper()
        qty = D(fila["quantity"])
        coste = D(fila["avg_price"])
        if s == "USD":
            efectivo += qty * coste
        else:
            posiciones.append({"symbol": s, "quantity": qty})

    valores = {p["symbol"]: p["quantity"] * precios[p["symbol"]] for p in posiciones}
    invertido = sum(valores.values(), D("0"))
    capital = invertido + efectivo

    plan = []
    for s, obj in OBJETIVOS.items():
        actual = valores.get(s, D("0"))
        dif = (invertido * obj) - actual
        plan.append({
            "symbol": s,
            "accion": "COMPRAR" if dif > 0 else "VENDER",
            "monto": abs(dif),
            "unidades": abs(dif) / precios[s] if dif != 0 else D("0")
        })

    ahora = datetime.datetime.now()
    reporte = [
        "=" * 75,
        "  ZION MASTER QUANT ENGINE — REPORTE SOBERANO",
        "=" * 75,
        f"Timestamp: {ahora.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Capital Total: ${capital:,.2f} | Invertido: ${invertido:,.2f} | Efectivo: ${efectivo:,.2f}",
        "-" * 75,
        f"{'Activo':<6} | {'Acción':<8} | {'Monto USD':<12} | {'Unidades':<12}",
        "-" * 75
    ]
    
    for p in plan:
        reporte.append(f"{p['symbol']:<6} | {p['accion']:<8} | ${p['monto']:<11,.2f} | {p['unidades']:<10.4f}")
        
    reporte.append("=" * 75)
    texto_final = "\n".join(reporte)
    print(texto_final)

    DIR_REPORTES.mkdir(exist_ok=True)
    ruta = DIR_REPORTES / f"master_report_{ahora.strftime('%Y%m%d_%H%M')}.txt"
    ruta.write_text(texto_final, encoding="utf-8")
    print(f"\n[✓] Reporte guardado en: {ruta}")

if __name__ == "__main__":
    main()

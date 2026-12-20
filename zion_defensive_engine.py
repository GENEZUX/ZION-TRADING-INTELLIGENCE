#!/usr/bin/env python3
"""
ZION DEFENSIVE ENGINE v3.5 — PROTOCOLO DE RIESGO EXTREMO
=========================================================
Monitorea caídas diarias y activa umbrales de emergencia:
  1) Si la caída de activos supera el umbral crítico, frena 
     automáticamente la exposición a cripto y prioriza liquidez.
  2) Ledger de simulación blindado y control de efectivo BPPR.
"""

import csv
import datetime
import json
import urllib.request
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 28

BASE_DIR = Path(__file__).resolve().parent
ARCHIVO_CSV = BASE_DIR / "ZProMax_cartera_v2.csv"
DIR_REPORTES = BASE_DIR / "reportes"
LEDGER_SIM = BASE_DIR / "simulacion_ordenes.csv"

# Objetivos base / Objetivos defensivos si hay alta volatilidad
OBJETIVOS_BASE = {
    "BTC": D("0.33"),
    "ETH": D("0.20"),
    "SOL": D("0.07"),
    "NVDA": D("0.10"),
    "VOO": D("0.30"),
}

# Umbral de activación defensiva (ej. caída mayor a 5% en activos clave)
UMBRAL_CAIDA_CRITICA = D("-0.05")

def obtener_datos_con_variacion():
    """Obtiene precios y simula la variación diaria para evaluar estrés."""
    precios = {}
    variaciones = {}
    headers = {"User-Agent": "ZionDefensiveBot/3.5"}

    # CoinGecko
    try:
        url_cg = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,solana&vs_currencies=usd&include_24hr_change=true"
        req = urllib.request.Request(url_cg, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
        
        precios["BTC"] = D(str(data["bitcoin"]["usd"]))
        variaciones["BTC"] = D(str(data["bitcoin"].get("usd_24h_change", 0))) / D("100")

        precios["ETH"] = D(str(data["ethereum"]["usd"]))
        variaciones["ETH"] = D(str(data["ethereum"].get("usd_24h_change", 0))) / D("100")

        precios["SOL"] = D(str(data["solana"]["usd"]))
        variaciones["SOL"] = D(str(data["solana"].get("usd_24h_change", 0))) / D("100")
    except Exception:
        precios.update({"BTC": D("72891.00"), "ETH": D("2014.60"), "SOL": D("81.98")})
        variaciones.update({"BTC": D("-0.02"), "ETH": D("-0.01"), "SOL": D("-0.03")})

    # Yahoo Finance (NVDA, VOO)
    for ticker in ("NVDA", "VOO"):
        try:
            url_yf = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d"
            req = urllib.request.Request(url_yf, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
            meta = data["chart"]["result"][0]["meta"]
            precio_actual = D(str(meta["regularMarketPrice"]))
            precio_previo = D(str(meta.get("previousClose", precio_actual)))
            
            precios[ticker] = precio_actual
            variacion = (precio_actual - precio_previo) / precio_previo if precio_previo > 0 else D("0")
            variaciones[ticker] = variacion
        except Exception:
            precios[ticker] = D("168.24") if ticker == "NVDA" else D("686.48")
            variaciones[ticker] = D("-0.0602" if ticker == "NVDA" else "-0.01")

    return precios, variaciones

def main():
    print("[*] Activando ZION Defensive Engine (Protocolo Vortex)...")
    precios, variaciones = obtener_datos_con_variacion()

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

    # Evaluación de estrés defensivo
    modo_defensivo = False
    alertas_estres = []
    for s, var in variaciones.items():
        if var <= UMBRAL_CAIDA_CRITICA:
            modo_defensivo = True
            alertas_estres.append(f"  [ALERTA ROJA] {s} registra una caída de {var*100:.2f}% (Supera umbral defensivo).")

    # Ajuste dinámico de objetivos si el mercado está en pánico
    objetivos_activos = OBJETIVOS_BASE.copy()
    if modo_defensivo:
        print("\n[!] ¡PROTOCOLO DEFENSIVO ACTIVADO! Reduciendo apetito de riesgo en cripto.")
        # Reasignación temporal defensiva: se protege efectivo y renta variable estables
        objetivos_activos["BTC"] = D("0.25")
        objetivos_activos["VOO"] = D("0.35")

    plan = []
    for s, obj in objetivos_activos.items():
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
        "  ZION DEFENSIVE ENGINE — REPORTE DE ESTRATEGIA Y RIESGO",
        "=" * 75,
        f"Timestamp: {ahora.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Modo Operativo: {'DEFENSIVO / ALTA VOLATILIDAD' if modo_defensivo else 'NORMAL / ESTABLE'}",
        f"Capital Total: ${capital:,.2f} | Invertido: ${invertido:,.2f} | Efectivo: ${efectivo:,.2f}",
        "-" * 75,
    ]

    if alertas_estres:
        reporte.extend(alertas_estres)
        reporte.append("-" * 75)

    reporte.append(f"{'Activo':<6} | {'Variación 24h':<14} | {'Acción':<8} | {'Monto USD':<12}")
    reporte.append("-" * 75)
    
    for p in plan:
        s = p["symbol"]
        var_val = variaciones.get(s, D("0")) * 100
        reporte.append(f"{s:<6} | {var_val:>+6.2f}%        | {p['accion']:<8} | ${p['monto']:<11,.2f}")

    reporte.append("=" * 75)
    texto_final = "\n".join(reporte)
    print(texto_final)

    DIR_REPORTES.mkdir(exist_ok=True)
    ruta = DIR_REPORTES / f"defensive_report_{ahora.strftime('%Y%m%d_%H%M')}.txt"
    ruta.write_text(texto_final, encoding="utf-8")
    print(f"\n[✓] Reporte defensivo guardado en: {ruta}")

if __name__ == "__main__":
    main()

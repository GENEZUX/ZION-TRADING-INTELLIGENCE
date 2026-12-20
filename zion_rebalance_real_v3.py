#!/usr/bin/env python3
"""
ZION REBALANCE ENGINE v3.1 — MOTOR SOBERANO DE TESORERÍA & ENTORNO BLINDADO
===========================================================================
Características:
  1) Carga de configuración y secretos de forma segura (.env).
  2) Conexión en vivo a CoinGecko y Yahoo Finance.
  3) Modelado contable con comisiones de red y corretaje (Netos y Déficit).
  4) Generación automática de reporte histórico en la carpeta reportes/.

MODO: DIAGNÓSTICO SEGURO / PREPARACIÓN DE TESORERÍA
"""

import csv
import datetime
import json
import os
import urllib.request
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 28

# ============================================================
# CARGA DE VARIABLES DE ENTORNO (Soporte .env básico)
# ============================================================
env_path = Path(".env")
if env_path.is_file():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ.setdefault(k, v)

# ============================================================
# CONFIGURACIÓN
# ============================================================
ARCHIVO_CSV = Path("ZProMax_cartera_v2.csv")
DIR_REPORTES = Path("reportes")
DIR_REPORTES.mkdir(exist_ok=True)

# Asignación objetivo estructural (% del capital INVERTIDO)
OBJETIVOS = {
    "BTC": D("0.33"),
    "ETH": D("0.20"),
    "SOL": D("0.07"),
    "NVDA": D("0.10"),
    "VOO": D("0.30"),
}

# Comisiones configurables desde el archivo .env o valores por defecto
COMISION_CRIPTO = D(os.getenv("ZION_COMMISSION_CRYPTO", "0.0087"))       # 0.87%
COMISION_ACCION_BASE = D(os.getenv("ZION_COMMISSION_STOCK", "0.0005278")) # Base broker
TAF_POR_ACCION = D("0.000166")
TAF_MAX = D("9.79")


# ============================================================
# 1. PRECIOS EN VIVO (CoinGecko + Yahoo Finance)
# ============================================================
def obtener_precios_en_vivo():
    precios = {}
    headers = {"User-Agent": "ZionSovereigntyBot/3.1"}

    # CoinGecko: BTC, ETH, SOL
    url_cg = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,solana&vs_currencies=usd"
    try:
        req = urllib.request.Request(url_cg, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode())
        precios["BTC"] = D(str(data["bitcoin"]["usd"]))
        precios["ETH"] = D(str(data["ethereum"]["usd"]))
        precios["SOL"] = D(str(data["solana"]["usd"]))
    except Exception as e:
        print(f"[!] Alerta API CoinGecko: {e}. Usando respaldos de seguridad.")
        precios.setdefault("BTC", D("74712.00"))
        precios.setdefault("ETH", D("2118.73"))
        precios.setdefault("SOL", D("86.05"))

    # Yahoo Finance: NVDA, VOO
    for ticker in ("NVDA", "VOO"):
        url_yf = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d"
        try:
            req = urllib.request.Request(url_yf, headers=headers)
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode())
            precio = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
            precios[ticker] = D(str(precio))
        except Exception as e:
            print(f"[!] Alerta API Yahoo Finance ({ticker}): {e}. Usando respaldo.")
            precios[ticker] = D("178.67") if ticker == "NVDA" else D("691.87")

    return precios


# ============================================================
# 2. LECTURA DE CARTERA
# ============================================================
def leer_cartera():
    if not ARCHIVO_CSV.is_file():
        raise SystemExit(f"ERROR CRÍTICO: No se encuentra {ARCHIVO_CSV}")

    with ARCHIVO_CSV.open(encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f))

    if not filas:
        raise SystemExit("ERROR: El archivo de cartera CSV está vacío.")

    posiciones = []
    efectivo = D("0")
    vistos = set()

    for fila in filas:
        simbolo = fila["symbol"].strip().upper()
        if simbolo in vistos:
            raise SystemExit(f"ERROR: Símbolo duplicado detectado: {simbolo}")
        vistos.add(simbolo)

        qty = D(fila["quantity"])
        coste = D(fila["avg_price"])

        if not qty.is_finite() or not coste.is_finite() or qty < 0 or coste <= 0:
            raise SystemExit(f"ERROR: Datos corruptos para el símbolo {simbolo}")

        if simbolo == "USD":
            efectivo += qty * coste
        else:
            posiciones.append({"symbol": simbolo, "quantity": qty, "avg_price": coste})

    if not posiciones:
        raise SystemExit("ERROR: No hay posiciones válidas en la cartera.")

    return posiciones, efectivo


# ============================================================
# 3. CÁLCULO DE COMISIONES Y NETOS
# ============================================================
def calcular_comision(simbolo, qty, valor):
    if simbolo in {"BTC", "ETH", "SOL"}:
        return valor * COMISION_CRIPTO
    base = valor * COMISION_ACCION_BASE
    taf = min(qty * TAF_POR_ACCION, TAF_MAX)
    return base + taf


# ============================================================
# 4. MOTOR DE ANÁLISIS Y TESORERÍA
# ============================================================
def analizar_tesoreria(posiciones, efectivo, precios):
    valores = {}
    cantidades = {}
    invertido = D("0")

    for p in posiciones:
        s = p["symbol"]
        if s not in precios:
            raise SystemExit(f"ERROR: Símbolo {s} sin cotización en vivo.")
        cantidades[s] = p["quantity"]
        valores[s] = p["quantity"] * precios[s]
        invertido += valores[s]

    capital_total = invertido + efectivo

    plan = []
    for s, obj_pct in OBJETIVOS.items():
        actual = valores.get(s, D("0"))
        objetivo = invertido * obj_pct
        diff = objetivo - actual
        plan.append({
            "symbol": s,
            "actual": actual,
            "objetivo": objetivo,
            "accion": "COMPRAR" if diff > 0 else "VENDER",
            "bruto": abs(diff),
            "unidades": abs(diff) / precios[s] if diff != 0 else D("0"),
        })

    total_ventas = D("0")
    total_compras = D("0")
    costo_ventas = D("0")
    costo_compras = D("0")

    for p in plan:
        s = p["symbol"]
        if p["accion"] == "VENDER" and p["bruto"] > 0:
            comision = calcular_comision(s, cantidades.get(s, D("0")), p["bruto"])
            p["comision"] = comision
            total_ventas += p["bruto"]
            costo_ventas += comision
        elif p["accion"] == "COMPRAR" and p["bruto"] > 0:
            unidades_compra = p["bruto"] / precios[s]
            comision = calcular_comision(s, unidades_compra, p["bruto"])
            p["comision"] = comision
            total_compras += p["bruto"]
            costo_compras += comision
        else:
            p["comision"] = D("0")

    neto_ventas = total_ventas - costo_ventas
    costo_compras_total = total_compras + costo_compras
    deficit_liquidez = costo_compras_total - neto_ventas

    return {
        "valores": valores,
        "cantidades": cantidades,
        "invertido": invertido,
        "efectivo": efectivo,
        "capital_total": capital_total,
        "plan": plan,
        "total_ventas": total_ventas,
        "total_compras": total_compras,
        "costo_ventas": costo_ventas,
        "costo_compras": costo_compras,
        "neto_ventas": neto_ventas,
        "costo_compras_total": costo_compras_total,
        "deficit_liquidez": deficit_liquidez,
    }


# ============================================================
# 5. CONSTRUCTOR DEL REPORTE SOBERANO
# ============================================================
def construir_reporte(precios, r):
    ahora = datetime.datetime.now()
    lineas = []
    lineas.append("=" * 75)
    lineas.append("   ZION TRADING INTELLIGENCE — MOTOR SOBERANO DE TESORERÍA V3.1")
    lineas.append("=" * 75)
    lineas.append(f"Timestamp: {ahora.strftime('%Y-%m-%d %H:%M:%S')}")
    lineas.append("Entidad: SAION Systems LLC / Entorno Protegido .env")
    lineas.append("")

    lineas.append("[1] COTIZACIONES EN TIEMPO REAL")
    lineas.append(f"{'Activo':<6} | {'Precio USD':>14}")
    lineas.append("-" * 25)
    for s, precio in precios.items():
        lineas.append(f"{s:<6} | ${precio:>13,.2f}")
    lineas.append("")

    lineas.append("[2] VALORACIÓN REAL DE ACTIVOS")
    lineas.append(f"{'Activo':<6} | {'Cantidad':<10} | {'Valor USD':<14} | {'Peso %'}")
    lineas.append("-" * 48)
    for s, valor in sorted(r["valores"].items(), key=lambda x: x[1], reverse=True):
        peso = valor / r["invertido"] * 100
        qty = r["cantidades"][s]
        lineas.append(f"{s:<6} | {qty:<10.4f} | ${valor:<13,.2f} | {peso:5.2f}%")
    lineas.append("-" * 48)
    lineas.append(f"Capital Invertido:    ${r['invertido']:,.2f}")
    lineas.append(f"Efectivo Disponible:  ${r['efectivo']:,.2f}")
    lineas.append(f"CAPITAL TOTAL REAL:   ${r['capital_total']:,.2f}")
    lineas.append("")

    # Alertas
    peso_btc = r["valores"].get("BTC", D("0")) / r["invertido"] * 100
    cripto_total = sum((r["valores"].get(s, D("0")) for s in ("BTC", "ETH", "SOL")), D("0"))
    peso_cripto = cripto_total / r["invertido"] * 100

    lineas.append("[3] ALERTAS DE RIESGO Y CONCENTRACIÓN")
    if peso_btc > 40:
        lineas.append(f"  [ALERTA CRÍTICA] BTC se encuentra en {peso_btc:.2f}% (Umbral máximo: 40%).")
    if peso_cripto > 70:
        lineas.append(f"  [ALERTA CRÍTICA] Exposición cripto total en {peso_cripto:.2f}% (Umbral: 70%).")
    lineas.append("")

    lineas.append("[4] PLAN DE REBALANCEO TÁCTICO (BRUTO VS NETO)")
    lineas.append(f"{'Activo':<6} | {'Acción':<8} | {'Bruto USD':<12} | {'Comisión':<10} | {'Neto USD':<12} | {'Unidades'}")
    lineas.append("-" * 72)
    for p in r["plan"]:
        neto = p["bruto"] - p["comision"] if p["accion"] == "VENDER" else p["bruto"] + p["comision"]
        lineas.append(
            f"{p['symbol']:<6} | {p['accion']:<8} | ${p['bruto']:<11,.2f} | "
            f"${p['comision']:<9,.2f} | ${neto:<11,.2f} | {p['unidades']:<10.4f}"
        )
    lineas.append("-" * 72)
    lineas.append(f"TOTAL VENTAS (Bruto):  ${r['total_ventas']:,.2f}  | Costo Comisiones: ${r['costo_ventas']:,.2f}")
    lineas.append(f"TOTAL COMPRAS (Bruto): ${r['total_compras']:,.2f}  | Costo Comisiones: ${r['costo_compras']:,.2f}")
    lineas.append("")

    lineas.append("[5] REQUERIMIENTO DE LIQUIDEZ / BANCO POPULAR")
    lineas.append(f"  Total Neto Recibido por Ventas: ${r['neto_ventas']:,.2f}")
    lineas.append(f"  Costo Total de Compras:         ${r['costo_compras_total']:,.2f}")
    lineas.append(f"  Déficit Operativo:              ${r['deficit_liquidez']:,.2f}")
    lineas.append(f"  Efectivo en Reserva (BPPR/USD): ${r['efectivo']:,.2f}")
    
    if r["deficit_liquidez"] > r["efectivo"]:
        lineas.append("  [!!] ATENCIÓN: El efectivo disponible es insuficiente para cubrir el déficit.")
    else:
        lineas.append("  [OK] El efectivo cubre holgadamente el déficit de rebalanceo.")

    lineas.append("")
    lineas.append("=" * 75)
    return "\n".join(lineas)


# ============================================================
# 6. MAIN & PERSISTENCIA
# ============================================================
def main():
    print("[*] Iniciando ZION Rebalance Engine v3.1 (.env secure)...")
    precios = obtener_precios_en_vivo()
    posiciones, efectivo = leer_cartera()
    resultado = analizar_tesoreria(posiciones, efectivo, precios)

    reporte_texto = construir_reporte(precios, resultado)
    print(reporte_texto)

    # Guardado de histórico automático
    nombre_archivo = f"reporte_v3.1_{datetime.datetime.now():%Y%m%d_%H%M}.txt"
    ruta_salida = DIR_REPORTES / nombre_archivo
    ruta_salida.write_text(reporte_texto, encoding="utf-8")
    print(f"[✔] Reporte soberano almacenado en: {ruta_salida}")


if __name__ == "__main__":
    main()

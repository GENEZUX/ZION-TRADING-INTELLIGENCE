#!/usr/bin/env python3
"""
ZION REBALANCE ENGINE v2.0
===========================
Mejoras respecto a v1:
  1) Guarda el reporte en un archivo con fecha/hora (histórico).
  2) Modela comisiones de venta/compra (configurables) y
     muestra montos NETOS.

MODO: SOLO LECTURA. No modifica el CSV ni ejecuta órdenes.
"""

import csv
import datetime
import json
import urllib.request
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 28

# ============================================================
# CONFIGURACION
# ============================================================
ARCHIVO_CSV = Path("ZProMax_cartera_v2.csv")
DIR_REPORTES = Path("reportes")          # carpeta donde se guardan

# Asignación objetivo (% del capital INVERTIDO)
OBJETIVOS = {
    "BTC": D("0.33"),
    "ETH": D("0.20"),
    "SOL": D("0.07"),
    "NVDA": D("0.10"),
    "VOO": D("0.30"),
}

# Comisiones (SUPUESTOS configurables, no tarifas verificadas).
COMISION_CRIPTO = D("0.0087")          # 0.87% sobre monto (Binance/Coinbase aprox.)
COMISION_ACCION_BASE = D("0.0005278")  # fracción del monto (broker acciones)
TAF_POR_ACCION = D("0.000166")         # TAF por acción
TAF_MAX = D("9.79")                    # tope TAF por orden


# ============================================================
# 1. PRECIOS EN VIVO (CoinGecko + Yahoo Finance)
# ============================================================
def obtener_precios_en_vivo():
    precios = {}
    headers = {"User-Agent": "Mozilla/5.0 (ZionTradingBot)"}

    # CoinGecko: BTC, ETH, SOL
    url_cg = (
        "https://api.coingecko.com/api/v3/simple/price"
        "?ids=bitcoin,ethereum,solana&vs_currencies=usd"
    )
    try:
        req = urllib.request.Request(url_cg, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
        precios["BTC"] = D(str(data["bitcoin"]["usd"]))
        precios["ETH"] = D(str(data["ethereum"]["usd"]))
        precios["SOL"] = D(str(data["solana"]["usd"]))
    except Exception as e:
        print(f"[!] CoinGecko falló ({e}); usando respaldos.")
        precios.setdefault("BTC", D("74712.00"))
        precios.setdefault("ETH", D("2118.73"))
        precios.setdefault("SOL", D("86.05"))

    # Yahoo Finance: NVDA, VOO
    for ticker in ("NVDA", "VOO"):
        url_yf = (
            f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
            "?interval=1d"
        )
        try:
            req = urllib.request.Request(url_yf, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode())
            precio = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
            precios[ticker] = D(str(precio))
        except Exception as e:
            print(f"[!] Yahoo Finance falló para {ticker} ({e}); usando respaldo.")
            precios[ticker] = D("178.67" if ticker == "NVDA" else "691.87")

    return precios


# ============================================================
# 2. LECTURA DE CARTERA
# ============================================================
def leer_cartera():
    if not ARCHIVO_CSV.is_file():
        raise SystemExit(f"ERROR: No existe {ARCHIVO_CSV}")

    with ARCHIVO_CSV.open(encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f))

    if not filas:
        raise SystemExit("ERROR: CSV vacío")

    posiciones = []
    efectivo = D("0")
    vistos = set()

    for fila in filas:
        simbolo = fila["symbol"].strip().upper()
        if simbolo in vistos:
            raise SystemExit(f"ERROR: Símbolo duplicado: {simbolo}")
        vistos.add(simbolo)

        qty = D(fila["quantity"])
        coste = D(fila["avg_price"])

        if not qty.is_finite() or not coste.is_finite() or qty < 0 or coste <= 0:
            raise SystemExit(f"ERROR: Datos inválidos para {simbolo}")

        if simbolo == "USD":
            efectivo += qty * coste
        else:
            posiciones.append({"symbol": simbolo, "quantity": qty, "avg_price": coste})

    if not posiciones:
        raise SystemExit("ERROR: No hay posiciones de activos")

    return posiciones, efectivo


# ============================================================
# 3. CALCULO DE COMISIONES
# ============================================================
def costo_salida(simbolo, qty, valor):
    if simbolo in {"BTC", "ETH", "SOL"}:
        return valor * COMISION_CRIPTO

    base = valor * COMISION_ACCION_BASE
    taf = min(qty * TAF_POR_ACCION, TAF_MAX)
    return base + taf


# ============================================================
# 4. VALORACION + PLAN DE REBALANCEO
# ============================================================
def analizar(posiciones, efectivo, precios):
    valores = {}
    cantidades = {}
    invertido = D("0")

    for p in posiciones:
        s = p["symbol"]
        if s not in precios:
            raise SystemExit(f"ERROR: Sin precio para {s}")
        cantidades[s] = p["quantity"]
        valores[s] = p["quantity"] * precios[s]
        invertido += valores[s]

    capital = invertido + efectivo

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
            costo = costo_salida(s, cantidades.get(s, D("0")), p["bruto"])
            p["comision"] = costo
            total_ventas += p["bruto"]
            costo_ventas += costo
        elif p["accion"] == "COMPRAR" and p["bruto"] > 0:
            unidad_compra = p["bruto"] / precios[s]
            costo = costo_salida(s, unidad_compra, p["bruto"])
            p["comision"] = costo
            total_compras += p["bruto"]
            costo_compras += costo
        else:
            p["comision"] = D("0")

    return {
        "valores": valores,
        "cantidades": cantidades,
        "invertido": invertido,
        "efectivo": efectivo,
        "capital": capital,
        "plan": plan,
        "total_ventas": total_ventas,
        "total_compras": total_compras,
        "costo_ventas": costo_ventas,
        "costo_compras": costo_compras,
    }


# ============================================================
# 5. CONSTRUCCION DEL REPORTE
# ============================================================
def construir_reporte(precios, r):
    ahora = datetime.datetime.now()
    lineas = []
    lineas.append("=" * 75)
 REPORTE REAL CON COMISIONES")LANCE ENGINE v2.0
    lineas.append("=" * 75)
    lineas.append(f"Generado: {ahora.strftime('%Y-%m-%d %H:%M:%S')}")
 Sin órdenes ejecutadas")SOLO LECTURA
    lineas.append("")

    lineas.append("[1] PRECIOS EN VIVO")
    lineas.append(f"{'Activo':<6}{'Precio USD':>14}")
    lineas.append("-" * 22)
    for s, precio in precios.items():
        lineas.append(f"{s:<6}${precio:>13,.2f}")
    lineas.append("")

    lineas.append("[2] VALORACION REAL")
    lineas.append(f"{'Activo':<6}{'Cant':>10}{'Valor':>14}{'Peso':>9}")
    lineas.append("-" * 41)
    for s, valor in sorted(r["valores"].items(), key=lambda x: x[1], reverse=True):
        peso = valor / r["invertido"] * 100
        lineas.append(
            f"{s:<6}{r['cantidades'][s]:>10.4f}${valor:>13,.2f}{peso:>8.2f}%"
        )
    lineas.append("-" * 41)
    lineas.append(f"{'Invertido':<6}{'':>10}${r['invertido']:>13,.2f}")
    lineas.append(f"{'Efectivo':<6}{'':>10}${r['efectivo']:>13,.2f}")
    lineas.append(f"{'CAPITAL':<6}{'':>10}${r['capital']:>13,.2f}")
    lineas.append("")

    peso_btc = r["valores"].get("BTC", D("0")) / r["invertido"] * 100
    cripto = sum((r["valores"].get(s, D("0")) for s in ("BTC", "ETH", "SOL")), D("0"))
    peso_cripto = cripto / r["invertido"] * 100

    lineas.append("[3] ALERTAS DE CONCENTRACION")
    if peso_btc > 40:
        lineas.append(f"  [!] BTC = {peso_btc:.2f}% (límite recomendado: 40%)")
    if peso_cripto > 70:
        lineas.append(f"  [!] Cripto total = {peso_cripto:.2f}% (límite: 70%)")
    lineas.append("")

    lineas.append("[4] PLAN DE REBALANCEO (BRUTO + COMISIONES)")
    lineas.append(
        f"{'Activo':<6}{'Acción':>9}{'Bruto':>13}{'Comisión':>12}"
        f"{'Neto':>13}{'Unidades':>11}"
    )
    lineas.append("-" * 66)
    for p in r["plan"]:
        neto = p["bruto"] - p["comision"] if p["accion"] == "VENDER" else p["bruto"] + p["comision"]
        lineas.append(
            f"{p['symbol']:<6}{p['accion']:>9}${p['bruto']:>12,.2f}"
            f"${p['comision']:>11,.2f}${neto:>12,.2f}"
            f"{p['unidades']:>11.4f}"
        )
    lineas.append("-" * 66)
    lineas.append(f"TOTAL VENTAS    ${r['total_ventas']:,.2f}  (comisiones: ${r['costo_ventas']:,.2f})")
    lineas.append(f"TOTAL COMPRAS   ${r['total_compras']:,.2f}  (comisiones: ${r['costo_compras']:,.2f})")

    neto_ventas = r["total_ventas"] - r["costo_ventas"]
    costo_compras = r["total_compras"] + r["costo_compras"]
    deficit = costo_compras - neto_ventas
    lineas.append("")
    lineas.append("[5] LIQUIDEZ NECESARIA")
    lineas.append(f"  Neto recibido por ventas: ${neto_ventas:,.2f}")
    lineas.append(f"  Costo total de compras:   ${costo_compras:,.2f}")
    lineas.append(f"  Déficit cubierto con efectivo: ${deficit:,.2f}")
    lineas.append(f"  Efectivo disponible:       ${r['efectivo']:,.2f}")
    if deficit > r["efectivo"]:
        lineas.append("  [!!] El efectivo NO alcanza para cubrir el déficit.")
    else:
        lineas.append("  [OK] El efectivo cubre el déficit sin problema.")
    lineas.append("")
    lineas.append("Supuestos: comisiones configurables (no tarifas verificadas).")
    lineas.append("Este plan NO es asesoría financiera ni una orden de ejecución.")
    lineas.append("=" * 75)

    return "\n".join(lineas)


# ============================================================
# 6. MAIN
# ============================================================
def main():
    precios = obtener_precios_en_vivo()
    posiciones, efectivo = leer_cartera()
    r = analizar(posiciones, efectivo, precios)

    reporte = construir_reporte(precios, r)
    print(reporte)

    DIR_REPORTES.mkdir(exist_ok=True)
    nombre = f"reporte_{datetime.datetime.now():%Y%m%d_%H%M}.txt"
    ruta = DIR_REPORTES / nombre
    ruta.write_text(reporte, encoding="utf-8")
    print(f"\n[] Reporte guardado en: {ruta}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
==============================================================
MOTOR SOBERANO ZION v3.2 — INTEGRADO
==============================================================
Diagnóstico en vivo (CoinGecko + Yahoo Finance)
+ Reporte con comisiones y liquidez (reportes/)
+ Ejecución SIMULADA:
    - Alpaca Paper (NVDA/VOO) si hay claves en .env
    - Ledger local para cripto (BTC/ETH/SOL)

MODO: PAPER / SIMULADO. NUNCA envía órdenes reales.
==============================================================
"""

import csv
import datetime
import json
import os
import sys
import urllib.request
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from pathlib import Path

getcontext().prec = 28

BASE_DIR = Path(__file__).resolve().parent
ARCHIVO_CSV = BASE_DIR / "ZProMax_cartera_v2.csv"
ENV_FILE = BASE_DIR / ".env"
DIR_REPORTES = BASE_DIR / "reportes"
LEDGER_SIM = BASE_DIR / "simulacion_ordenes.csv"

# ---------- Configuración ----------
OBJETIVOS = {
    "BTC": D("0.33"),
    "ETH": D("0.20"),
    "SOL": D("0.07"),
    "NVDA": D("0.10"),
    "VOO": D("0.30"),
}

COMISION_CRIPTO = D("0.0087")          # 0.87% supuesto
COMISION_ACCION_BASE = D("0.0005278")  # fracción del monto
TAF_POR_ACCION = D("0.000166")
TAF_MAX = D("9.79")

PAPER = True  # Forzado a True: este script SIEMPRE opera en modo papel


# ============================================================
# 1. PRECIOS EN VIVO
# ============================================================
def obtener_precios_en_vivo():
    precios = {}
    headers = {"User-Agent": "Mozilla/5.0 (ZionTradingBot)"}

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
# 2. CARGA SEGURA DE .env
# ============================================================
def cargar_env():
    claves = {}
    if ENV_FILE.is_file():
        for linea in ENV_FILE.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            k, _, v = linea.partition("=")
            claves[k.strip()] = v.strip().strip('"').strip("'")
    return claves


def get_alpaca_client():
    """Cliente Alpaca PAPER (dinero ficticio). Sin claves => devuelve None."""
    env = cargar_env()
    key = env.get("ALPACA_API_KEY") or os.environ.get("ALPACA_API_KEY")
    secret = env.get("ALPACA_SECRET_KEY") or os.environ.get("ALPACA_SECRET_KEY")

    if not key or not secret:
        print("[!] Alpaca: no hay claves en .env. Solo ledger cripto (NVDA/VOO se omiten).")
        return None

    try:
        from alpaca.trading.client import TradingClient
    except ImportError:
        print("[!] Alpaca: paquete 'alpaca-py' no instalado. Omitiendo NVDA/VOO.")
        return None

    return TradingClient(key, secret, paper=True)


# ============================================================
# 3. LECTURA DE CARTERA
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
# 4. COMISIONES Y ANÁLISIS
# ============================================================
def costo_salida(simbolo, qty, valor):
    if simbolo in {"BTC", "ETH", "SOL"}:
        return valor * COMISION_CRIPTO
    base = valor * COMISION_ACCION_BASE
    taf = min(qty * TAF_POR_ACCION, TAF_MAX)
    return base + taf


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
        unidades = abs(diff) / precios[s] if diff != 0 else D("0")
        plan.append({
            "symbol": s,
            "accion": "COMPRAR" if diff > 0 else "VENDER",
            "monto": abs(diff),
            "unidades": unidades,
        })

    total_ventas = D("0")
    total_compras = D("0")
    costo_ventas = D("0")
    costo_compras = D("0")

    for p in plan:
        s = p["symbol"]
        if p["accion"] == "VENDER" and p["monto"] > 0:
            costo = costo_salida(s, cantidades.get(s, D("0")), p["monto"])
            p["comision"] = costo
            total_ventas += p["monto"]
            costo_ventas += costo
        elif p["accion"] == "COMPRAR" and p["monto"] > 0:
            costo = costo_salida(s, p["unidades"], p["monto"])
            p["comision"] = costo
            total_compras += p["monto"]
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
# 5. REPORTE
# ============================================================
def construir_reporte(precios, r):
    ahora = datetime.datetime.now()
    L = []
    L.append("=" * 75)
    L.append("  ZION MOTOR SOBERANO v3.2 — REPORTE INTEGRADO (PAPER)")
    L.append("=" * 75)
    L.append(f"Generado: {ahora.strftime('%Y-%m-%d %H:%M:%S')}")
    L.append("MODO: SOLO DIAGNÓSTICO + SIMULACIÓN.")
    L.append("Ninguna orden real fue enviada.")
    L.append("")

    L.append("[1] PRECIOS EN VIVO")
    L.append(f"{'Activo':<6}{'Precio USD':>14}")
    L.append("-" * 22)
    for s, precio in precios.items():
        L.append(f"{s:<6}${precio:>13,.2f}")
    L.append("")

    L.append("[2] VALORACIÓN REAL")
    L.append(f"{'Activo':<6}{'Cant':>10}{'Valor':>14}{'Peso':>9}")
    L.append("-" * 41)
    for s, valor in sorted(r["valores"].items(), key=lambda x: x[1], reverse=True):
        peso = valor / r["invertido"] * 100
        L.append(f"{s:<6}{r['cantidades'][s]:>10.4f}${valor:>13,.2f}{peso:>8.2f}%")
    L.append("-" * 41)
    L.append(f"{'Invertido':<6}{'':>10}${r['invertido']:>13,.2f}")
    L.append(f"{'Efectivo':<6}{'':>10}${r['efectivo']:>13,.2f}")
    L.append(f"{'CAPITAL':<6}{'':>10}${r['capital']:>13,.2f}")
    L.append("")

    peso_btc = r["valores"].get("BTC", D("0")) / r["invertido"] * 100
    cripto = sum((r["valores"].get(s, D("0")) for s in ("BTC", "ETH", "SOL")), D("0"))
    peso_cripto = cripto / r["invertido"] * 100

    L.append("[3] ALERTAS DE CONCENTRACIÓN")
    if peso_btc > 40:
        L.append(f"  [!] BTC = {peso_btc:.2f}% (límite recomendado: 40%)")
    if peso_cripto > 70:
        L.append(f"  [!] Cripto total = {peso_cripto:.2f}% (límite: 70%)")
    L.append("")

    L.append("[4] PLAN DE REBALANCEO (BRUTO + COMISIONES)")
    L.append(f"{'Activo':<6}{'Acción':>9}{'Bruto':>13}{'Comisión':>12}{'Unidades':>11}")
    L.append("-" * 53)
    for p in r["plan"]:
        L.append(
            f"{p['symbol']:<6}{p['accion']:>9}${p['monto']:>12,.2f}"
            f"${p['comision']:>11,.2f}{p['unidades']:>11.4f}"
        )
    L.append("-" * 53)
    L.append(f"TOTAL VENTAS  ${r['total_ventas']:,.2f}  (comisiones: ${r['costo_ventas']:,.2f})")
    L.append(f"TOTAL COMPRAS ${r['total_compras']:,.2f}  (comisiones: ${r['costo_compras']:,.2f})")

    neto_ventas = r["total_ventas"] - r["costo_ventas"]
    costo_compras = r["total_compras"] + r["costo_compras"]
    deficit = costo_compras - neto_ventas

    L.append("")
    L.append("[5] LIQUIDEZ NECESARIA")
    L.append(f"  Neto recibido por ventas: ${neto_ventas:,.2f}")
    L.append(f"  Costo total de compras:   ${costo_compras:,.2f}")
    L.append(f"  Déficit cubierto con efectivo: ${deficit:,.2f}")
    L.append(f"  Efectivo disponible:       ${r['efectivo']:,.2f}")
    if deficit > r["efectivo"]:
        L.append("  [!!] El efectivo NO alcanza para cubrir el déficit.")
    else:
        L.append("  [OK] El efectivo cubre el déficit sin problema.")
    L.append("")
    L.append("Supuestos: comisiones configurables (no tarifas verificadas).")
    L.append("=" * 75)

    return "\n".join(L)


# ============================================================
# 6. EJECUCIÓN SIMULADA (Alpaca + ledger)
# ============================================================
def registrar_ledger_cripto(simbolo, accion, monto, precio_actual):
    es_nuevo = not LEDGER_SIM.is_file()
    with LEDGER_SIM.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if es_nuevo:
            writer.writerow([
                "timestamp", "simbolo", "accion", "monto_usd",
                "precio_usd", "unidades", "estado"
            ])
        unidades = D(str(monto)) / D(str(precio_actual))
        writer.writerow([
            datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            simbolo, accion, f"{float(monto):.2f}",
            f"{float(precio_actual):.2f}",
            f"{float(unidades):.6f}",
            "SIMULADA"
        ])
    return unidades


def ejecutar_plan_simulado(plan, precios, cliente_alpaca=None):
    print("\n" + "=" * 70)
    print("  EJECUCIÓN SIMULADA (PAPER) — ZION × ALPACA")
    print("=" * 70)

    if cliente_alpaca is None:
        print("  [info] Sin Alpaca configurado. NVDA/VOO se marcarán como 'OMITIDOS'.")

    for op in plan:
        simbolo = op["symbol"]
        accion = op["accion"]
        monto = op["monto"]
        precio = precios.get(simbolo)
        if not precio or monto <= 0:
            continue

        if simbolo in ("NVDA", "VOO") and cliente_alpaca is not None:
            try:
                from alpaca.trading.requests import LimitOrderRequest
                from alpaca.trading.enums import OrderSide, TimeInForce

                qty = (D(str(monto)) / D(str(precio))).quantize(
                    D("0.0001"), rounding=ROUND_HALF_UP
                )
                if accion == "VENDER":
                    posiciones = {p.symbol: p.qty for p in cliente_alpaca.get_all_positions()}
                    disp = D(str(posiciones.get(simbolo, "0")))
                    if qty > disp:
                        qty = disp
                    if qty <= 0:
                        print(f"  [skip] {simbolo}: sin posición en Alpaca")
                        continue

                side = OrderSide.BUY if accion == "COMPRAR" else OrderSide.SELL
                colchon = D("1.003") if side == OrderSide.BUY else D("0.997")
                limit_price = D(str(precio)) * colchon
                orden = cliente_alpaca.submit_order(LimitOrderRequest(
                    symbol=simbolo,
                    qty=float(qty),
                    side=side,
                    time_in_force=TimeInForce.DAY,
                    limit_price=float(limit_price.quantize(D("0.01"))),
                ))
                print(f"  [Alpaca] {simbolo} {accion} ${float(monto):,.2f} "
                      f"-> {orden.status} (id: {orden.id})")
            except Exception as e:
                print(f"  [Alpaca-error] {simbolo} {accion}: {e}")
        elif simbolo in ("NVDA", "VOO"):
            print(f"  [OMITIDO] {simbolo} {accion} ${float(monto):,.2f} "
                  f"(sin Alpaca configurado)")
        else:
            unidades = registrar_ledger_cripto(simbolo, accion, monto, precio)
            print(f"  [Ledger-sim] {simbolo} {accion} ${float(monto):,.2f} "
                  f"({float(unidades):.6f} uds) — REGISTRADA")

    print("=" * 70)
    print("  Escenario PAPER — ninguna orden real fue enviada.")


# ============================================================
# 7. MAIN — PASADA ÚNICA
# ============================================================
def main():
    print("[*] Consultando precios en vivo (CoinGecko + Yahoo Finance)...")
    precios = obtener_precios_en_vivo()

    posiciones, efectivo = leer_cartera()
    r = analizar(posiciones, efectivo, precios)

    reporte = construir_reporte(precios, r)
    print(reporte)

    # Guardar reporte
    DIR_REPORTES.mkdir(exist_ok=True)
    nombre = f"reporte_v3.2_{datetime.datetime.now():%Y%m%d_%H%M}.txt"
    ruta = DIR_REPORTES / nombre
    ruta.write_text(reporte, encoding="utf-8")
    print(f"\n[✓] Reporte guardado en: {ruta}")

    # Ejecución simulada
    cliente = get_alpaca_client()
    ejecutar_plan_simulado(r["plan"], precios, cliente)


if __name__ == "__main__":
    main()

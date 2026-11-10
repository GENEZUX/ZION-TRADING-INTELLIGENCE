#!/usr/bin/env python3
# ZION RISK GUARDIAN V1.1
# Adaptado a columnas del CSV: symbol, quantity, avg_price
# Modo SOLO LECTURA: no modifica archivos, no usa internet.
import pandas as pd
import numpy as np

# Ruta con letra de unidad (obligatorio en Python de Windows)
CSV = r"G:/SAION/ZION-TRADING-INTELLIGENCE/ZProMax_cartera_v2.csv"

# Precios de referencia = los mismos de la demo de ZProMax
PRECIOS_DEMO = {
    "BTC": 68430.24, "ETH": 3520.68, "SOL": 145.82,
    "NVDA": 128.44,
}
VAR_DEMO = {
    "BTC": 2.84, "ETH": 1.62, "SOL": -1.27, "NVDA": 3.12,
}
CRIPTO = {"BTC","ETH","SOL","BNB","XRP","ADA","DOGE","LTC",
          "AVAX","MATIC","LINK","DOT","ATOM","UNI","SUI",
          "APT","ARB","OP","PEPE","SHIB","NEAR","INJ"}
CASH_SYMBOLS = {"USD","USDT","USDC","CASH","MONEY"}

try:
    df = pd.read_csv(CSV, encoding="utf-8-sig")
except Exception as e:
    print("ERROR al leer el CSV:", e)
    raise SystemExit(1)

# Verificar columnas
faltan = {"symbol","quantity","avg_price"} - set(df.columns)
if faltan:
    print("ERROR: faltan columnas:", faltan)
    print("Columnas encontradas:", list(df.columns))
    raise SystemExit(1)

df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0)
df["avg_price"] = pd.to_numeric(df["avg_price"], errors="coerce").fillna(0)
df["coste"] = df["quantity"] * df["avg_price"]

# Precio actual: demo si se conoce, si no avg_price como proxy
def precio_actual(sym):
    if sym in PRECIOS_DEMO:
        return PRECIOS_DEMO[sym], "demo"
    return float(df.loc[df["symbol"]==sym, "avg_price"].iloc[0]), "avg_price"

precios, fuentes = [], []
for sym in df["symbol"]:
    if sym in CASH_SYMBOLS:
        precios.append(1.0); fuentes.append("efectivo")
    else:
        p, f = precio_actual(sym)
        precios.append(p); fuentes.append(f)
df["precio_actual"] = precios
df["fuente"] = fuentes
mascara = (df["precio_actual"] > 10000) & (~df["symbol"].isin(["BTC"]))
df.loc[mascara, "precio_actual"] = df.loc[mascara, "precio_actual"] / 100
df.loc[mascara, "fuente"] = "centavos->usd"
df["valor"] = df["quantity"] * df["precio_actual"]
df["es_efectivo"] = df["symbol"].isin(CASH_SYMBOLS)

total = float(df["valor"].sum())
cash = float(df.loc[df["es_efectivo"], "valor"].sum())
invertido = total - cash
df["peso"] = df["valor"] / total if total > 0 else 0.0
df["pnl"] = df["valor"] - df["coste"]
df["pnl_pct"] = np.where(df["coste"] > 0, df["pnl"] / df["coste"] * 100, 0.0)
df["var_demo"] = df["symbol"].map(VAR_DEMO).fillna(0.0)

# ==============================================================
# MODELO DE COSTOS v1.2 — INTEGRADO ANTES DEL RESUMEN
# Cuentas reales declaradas: crypto -> Kraken | equities -> IBKR
# ==============================================================
from dataclasses import dataclass

@dataclass(frozen=True)
class VenueCost:
    nombre: str
    comision_pct: float          # % por lado (taker)
    comision_fija: float         # USD por orden
    taf_por_accion: float        # solo ventas
    sec_por_dolar: float         # solo ventas
    spread_bps: float            # medio spread (por lado)
    slippage_bps: float          # impacto (por lado)

ALPACA_ETF    = VenueCost("Alpaca_ETF", 0.0, 0.0, 0.000166, 0.0000278, 1.0, 3.0)
ALPACA_ACCION = VenueCost("Alpaca_MidCap", 0.0, 0.0, 0.000166, 0.0000278, 8.0, 15.0)
LIQUID_ACCION = VenueCost("Alpaca_Liquid", 0.0, 0.0, 0.000166, 0.0000278, 2.0, 3.0)
IBKR_LITE     = VenueCost("IBKR_Lite", 0.0, 0.0, 0.000166, 0.0000278, 2.0, 3.0)
KRAKEN_TAKER  = VenueCost("Kraken_Taker", 0.0080, 0.0, 0.0, 0.0, 2.0, 5.0)
KRAKEN_ALT    = VenueCost("Kraken_Alt", 0.0080, 0.0, 0.0, 0.0, 20.0, 40.0)

def venue_para(symbol):
    s = symbol.upper()
    if s in CASH_SYMBOLS:
        return None
    if s in {"BTC","ETH","SOL","BNB","XRP","ADA","DOGE","LTC","AVAX","LINK","DOT","ATOM","UNI","SUI","APT","ARB","OP","PEPE","SHIB","NEAR","INJ"}:
        return KRAKEN_TAKER          # cuenta real: Kraken (majors)
    if s in {"VOO","QQQ","SPY","IVV","VTI"}:
        return IBKR_LITE             # cuenta real: IBKR Lite
    if s in {"NVDA","AAPL","MSFT","AMZN","GOOGL","META","TSLA","AMD"}:
        return IBKR_LITE
    return ALPACA_ACCION             # fallback conservador

def costo_rt(notional, qty, venue):
    if venue is None or notional <= 0:
        return {"total_usd": 0.0, "pct_rt": 0.0}
    comision = notional * venue.comision_pct * 2 + venue.comision_fija * 2
    taf = min(qty * venue.taf_por_accion, 9.79)
    sec = notional * venue.sec_por_dolar
    spread = notional * (venue.spread_bps * 2) / 1e4
    slippage = notional * (venue.slippage_bps * 2) / 1e4
    total = comision + taf + sec + spread + slippage
    return {"total_usd": total, "pct_rt": total / notional * 100}

df["notional_mkt"] = df["quantity"] * df["precio_actual"]
df["venue_modelo"] = df["symbol"].map(lambda s: venue_para(s).nombre if venue_para(s) else "efectivo")
costos = [costo_rt(r.notional_mkt, r.quantity, venue_para(r.symbol)) for r in df.itertuples()]
df["costo_rt_usd"] = [c["total_usd"] for c in costos]
df["costo_rt_pct"] = [c["pct_rt"] for c in costos]
df["pnl_neto"] = df["pnl"] - df["costo_rt_usd"]

# Baseline Alpaca solo informativo
def baseline_alpaca(symbol):
    s = symbol.upper()
    if s in CASH_SYMBOLS:
        return None
    return ALPACA_ETF if s in {"VOO","QQQ","SPY","IVV","VTI"} else LIQUID_ACCION
costos_base = [costo_rt(r.notional_mkt, r.quantity, baseline_alpaca(r.symbol)) for r in df.itertuples()]
df["baseline_rt_pct"] = [c["pct_rt"] for c in costos_base]
df["exceso_vs_alpaca_pct"] = df["costo_rt_pct"] - df["baseline_rt_pct"]

print("\n" + "="*60)
print(" MODELO DE COSTOS v1.2 — Kraken/IBKR (declarado)")
print("="*60)
print(df[["symbol","notional_mkt","venue_modelo","costo_rt_pct","baseline_rt_pct","exceso_vs_alpaca_pct"]].round(3).to_string(index=False))
print("\n⚠ Símbolos con exceso > 0.75% vs baseline Alpaca:")
alertas = df[df["exceso_vs_alpaca_pct"] > 0.75]
print(alertas[["symbol","costo_rt_pct","baseline_rt_pct","exceso_vs_alpaca_pct"]].to_string(index=False) if len(alertas) else "  Ninguna")
# ==============================================================


print("=" * 62)
print(" ZION RISK GUARDIAN V1.1 — MOTOR DE RIESGO")
print(" Modo: SOLO LECTURA · Datos: simulación ZProMax")
print("=" * 62)
print(f"\nArchivo: {CSV}")
print(f"Filas  : {len(df)}   Activos invertidos: {int((~df['es_efectivo']).sum())}")

print("\n--- DETALLE POR ACTIVO ---")
hdr = f"  {'Activo':<8}{'Cant.':>8}{'Precio':>10}{'Fuente':>9}{'Valor':>12}{'Peso':>7}{'P&L':>10}{'Var%':>7}"
print(hdr)
print("  " + "-" * 70)
for _, r in df.sort_values("valor", ascending=False).iterrows():
    est = "EFEC" if r["es_efectivo"] else ""
    print(f"  {r['symbol']:<8}{r['quantity']:>8.2f}{r['precio_actual']:>10.2f}"
          f"{r['fuente']:>9}{r['valor']:>12,.2f}{r['peso']*100:>6.1f}%"
          f"{r['pnl']:>10,.2f}{r['var_demo']:>6.2f}% {est}")

print("\n" + "=" * 62)
print(" RESUMEN")
print("=" * 62)
print(f"  Capital total simulado : ${total:,.2f}")
print(f"  Efectivo              : ${cash:,.2f}  ({cash/total*100:.1f}%)" if total else "  Efectivo: $0.00")
print(f"  Invertido             : ${invertido:,.2f}  ({invertido/total*100:.1f}%)" if total else "")
pnl_total = float(df.loc[~df["es_efectivo"], "pnl_neto"].sum())
coste_total = float(df.loc[~df["es_efectivo"], "coste"].sum())
print(f"  P&L latente           : ${pnl_total:,.2f}  ({pnl_total/coste_total*100:+.2f}% sobre coste)" if coste_total else "")

var_pond = float((df.loc[~df["es_efectivo"], "valor"] * df.loc[~df["es_efectivo"], "var_demo"]).sum()) / invertido if invertido else 0
print(f"  Var. diaria aprox.    : {var_pond:+.2f}% (ponderada por valor)")

print("\n" + "=" * 62)
print(" CONCENTRACIÓN (sobre invertido)")
print("=" * 62)
inv = df.loc[~df["es_efectivo"]]
pesos_inv = inv["valor"] / invertido if invertido else inv["valor"] * 0
top1 = float(pesos_inv.max()) if len(pesos_inv) else 0
top3 = float(pesos_inv.nlargest(3).sum()) if len(pesos_inv) else 0
hhi = float((pesos_inv ** 2).sum())
print(f"  Mayor posición: {top1*100:.1f}%")
print(f"  Top 3 posiciones: {top3*100:.1f}%")
print(f"  Índice HHI: {hhi:.4f} (0=disperso, 1=un solo activo)")

print("\n" + "=" * 62)
print(" ALERTAS DE RIESGO")
print("=" * 62)
alertas = []
if top1 >= 0.40: alertas.append(f"⚠  ALTA CONCENTRACIÓN: un activo pesa {top1*100:.1f}% (umbral 40%)")
if hhi >= 0.25: alertas.append(f"⚠  CARTERA CONCENTRADA: HHI {hhi:.2f} (umbral 0.25)")
if cash / total < 0.05: alertas.append(f"⚠  LIQUIDEZ BAJA: efectivo {cash/total*100:.1f}% (<5%)")
if cash / total > 0.60: alertas.append(f"ℹ  LIQUIDEZ ALTA: {cash/total*100:.1f}% en efectivo (capital ocioso)")
if (df["valor"] < 0).any(): alertas.append("⚠  EXISTEN VALORES NEGATIVOS")
if (df["coste"] <= 0).any(): alertas.append("ℹ  Hay activos sin coste registrado")
if not alertas: alertas.append("✔  Sin alertas críticas según umbrales por defecto")
for a in alertas: print("  " + a)

print("\n" + "=" * 62)
print(" VERDAD OPERATIVA")
print("=" * 62)
print("  Motor sobre datos SIMULADOS (demo ZProMax).")
print("  No ejecuta órdenes, no conecta cuentas reales.")
print("  Ningún archivo modificado. Revisión completa.")
print("=" * 62)




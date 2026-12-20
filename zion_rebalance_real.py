import csv
import json
import urllib.request
from decimal import Decimal as D
from pathlib import Path

def obtener_precios_en_vivo():
    precios = {}
    
    # 1. CoinGecko para Criptomonedas (BTC, ETH, SOL)
    url_cg = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,solana&vs_currencies=usd"
    try:
        req = urllib.request.Request(url_cg, headers={"User-Agent": "Mozilla/5.0 (ZionTradingBot)"})
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode())
            precios["BTC"] = D(str(data["bitcoin"]["usd"]))
            precios["ETH"] = D(str(data["ethereum"]["usd"]))
            precios["SOL"] = D(str(data["solana"]["usd"]))
    except Exception as e:
        print(f"[!] Advertencia CoinGecko: {e}. Usando respaldos.")
        precios.setdefault("BTC", D("74800.00"))
        precios.setdefault("ETH", D("2127.35"))
        precios.setdefault("SOL", D("86.07"))

    # 2. Yahoo Finance para Acciones / ETFs (NVDA, VOO)
    for ticker in ["NVDA", "VOO"]:
        url_yf = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d"
        try:
            req = urllib.request.Request(url_yf, headers={"User-Agent": "Mozilla/5.0 (ZionTradingBot)"})
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode())
                precio_actual = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
                precios[ticker] = D(str(precio_actual))
        except Exception as e:
            print(f"[!] Advertencia Yahoo Finance para {ticker}: {e}. Usando respaldo.")
            if ticker == "NVDA":
                precios["NVDA"] = D("178.67")
            elif ticker == "VOO":
                precios["VOO"] = D("691.83")

    return precios

def ejecutar_auditoria_y_rebalanceo():
    archivo = Path("ZProMax_cartera_v2.csv")
    if not archivo.is_file():
        raise SystemExit("ERROR: No se encontró el archivo ZProMax_cartera_v2.csv")

    print("\n[*] Conectando a APIs en tiempo real (CoinGecko y Yahoo Finance)...")
    precios = obtener_precios_en_vivo()

    with archivo.open(encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f))

    if not filas:
        raise SystemExit("ERROR: El archivo CSV está vacío.")

    # Distribución objetivo deseada
    objetivos_pct = {
        "BTC": D("0.33"),  # 33%
        "ETH": D("0.20"),  # 20%
        "SOL": D("0.07"),  # 7%
        "NVDA": D("0.10"), # 10%
        "VOO": D("0.30"),  # 30%
    }

    valores = {}
    cantidades = {}
    efectivo = D("0")

    for fila in filas:
        simbolo = fila["symbol"].strip().upper()
        qty = D(fila["quantity"])
        coste = D(fila["avg_price"])

        if not qty.is_finite() or qty < 0 or not coste.is_finite() or coste <= 0:
            raise SystemExit(f"ERROR: Datos inválidos para {simbolo}")

        if simbolo == "USD":
            efectivo += qty * coste
        elif simbolo in precios:
            cantidades[simbolo] = qty
            valores[simbolo] = qty * precios[simbolo]
        else:
            raise SystemExit(f"ERROR: Símbolo {simbolo} sin precio configurado.")

    invertido = sum(valores.values(), D("0"))
    capital_total = invertido + efectivo

    if invertido <= 0:
        raise SystemExit("ERROR: Capital invertido no válido.")

    print("\n" + "="*60)
    print("      ZION TRADING INTELLIGENCE - AUDITORÍA REAL & REBALANCEO")
    print("="*60)
    print(f"{'Activo':<6} | {'Cant':<8} | {'Precio USD':<10} | {'Valor Actual':<12} | {'Peso %'}")
    print("-"*60)

    for simbolo, valor in sorted(valores.items(), key=lambda x: x[1], reverse=True):
        peso = (valor / invertido) * 100
        qty = cantidades[simbolo]
        precio = precios[simbolo]
        print(f"{simbolo:<6} | {qty:<8.2f} | ${precio:<9,.2f} | ${valor:<11,.2f} | {peso:5.2f}%")

    print("-"*60)
    print(f"Capital Invertido:   ${invertido:,.2f}")
    print(f"Efectivo Disponible: ${efectivo:,.2f}")
    print(f"Capital Total REAL:  ${capital_total:,.2f}")

    # Alertas de concentración
    peso_btc = valores.get("BTC", D("0")) / invertido * 100
    cripto_total = sum((valores.get(s, D("0")) for s in ("BTC", "ETH", "SOL")), D("0"))
    peso_cripto = cripto_total / invertido * 100

    print("\n--- ALERTAS DE CONCENTRACIÓN ---")
    if peso_btc > 40:
        print(f"[ALERTA CRÍTICA] BTC representa el {peso_btc:.2f}% (Supera el límite recomendado del 40%).")
    if peso_cripto > 70:
        print(f"[ALERTA CRÍTICA] Cripto total representa el {peso_cripto:.2f}% (Supera el 70%).")

    # Plan de Rebalanceo Concreto
    print("\n" + "="*75)
    print("                      PLAN DE REbalanceo OBJETIVO")
    print("="*75)
    print(f"{'Activo':<6} | {'Obj %':<6} | {'Valor Objetivo':<15} | {'Valor Actual':<15} | {'Acción Requerida'}")
    print("-"*75)

    for simbolo, obj_pct in objetivos_pct.items():
        valor_objetivo = invertido * obj_pct
        valor_actual = valores.get(simbolo, D("0"))
        diferencia = valor_objetivo - valor_actual

        if diferencia > 0:
            accion = f"COMPRAR  ${diferencia:,.2f}"
        else:
            accion = f"VENDER   ${abs(diferencia):,.2f}"

        print(f"{simbolo:<6} | {obj_pct*100:5.0f}% | ${valor_objetivo:<14,.2f} | ${valor_actual:<14,.2f} | {accion}")

    print("="*75)
    print("===== FIN DEL REPORTE =====")

if __name__ == "__main__":
    ejecutar_auditoria_y_rebalanceo()

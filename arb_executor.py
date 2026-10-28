"""ZION - Calculador de funding arbitrage (NO ejecuta ordenes).

Lee la senal mas reciente de funding_signals, calcula fees de Binance,
funding esperado, break-even, y emite una checklist de ejecucion.

Uso:
    python arb_executor.py                    # capital default $1000
    python arb_executor.py --capital 5000     # capital en USD
    python arb_executor.py --min-score 10     # umbral de score
"""
import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("data/zion.db")

# Fees Binance (usuario regular, sin BNB)
SPOT_MAKER = 0.0010
SPOT_TAKER = 0.0010
PERP_MAKER = 0.0002
PERP_TAKER = 0.0005
BNB_DESCUENTO = 0.10  # 10% si pagas en BNB

# Funding cada 8h -> 3 veces al dia
FUNDING_PERIODOS_DIA = 3


def leer_senal(min_score, activos):
    """Lee la mejor senal. Si `activos` no es None, filtra por esa lista."""
    if not DB_PATH.exists():
        print("ERROR: no existe data/zion.db")
        sys.exit(1)
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        cur.execute("SELECT MAX(captured_at_utc) FROM funding_signals")
        row = cur.fetchone()
        if not row or not row[0]:
            print("ERROR: funding_signals vacia")
            sys.exit(1)
        snap = row[0]

        if activos:
            placeholders = ",".join("?" for _ in activos)
            cur.execute(f"""
                SELECT kind, base_asset, venue_long, venue_short,
                       edge_apr, score, captured_at_utc
                FROM funding_signals
                WHERE captured_at_utc = ?
                  AND kind IN ('squeeze', 'euphoria')
                  AND score >= ?
                  AND base_asset IN ({placeholders})
                ORDER BY score DESC
                LIMIT 1
            """, (snap, min_score, *activos))
        else:
            cur.execute("""
                SELECT kind, base_asset, venue_long, venue_short,
                       edge_apr, score, captured_at_utc
                FROM funding_signals
                WHERE captured_at_utc = ?
                  AND kind IN ('squeeze', 'euphoria')
                  AND score >= ?
                ORDER BY score DESC
                LIMIT 1
            """, (snap, min_score))

        r = cur.fetchone()
        if not r:
            etiqueta = f" en {','.join(activos)}" if activos else ""
            print(f"ERROR: no hay senales{etiqueta} con score >= {min_score}")
            return None
        return {
            "kind": r[0], "base_asset": r[1],
            "venue_long": r[2], "venue_short": r[3],
            "edge_apr": r[4], "score": r[5],
            "captured_at_utc": r[6],
        }
    finally:
        conn.close()


def calcular(senal, capital, usar_bnb):
    # Direccion: squeeze (funding negativo) -> long perp + short spot
    #             euphoria (funding positivo) -> short perp + long spot
    funding_apr = senal["edge_apr"] or 0
    funding_diario_pct = funding_apr / 365  # % diario sobre notional

    # Fees de las dos patas (abrir + cerrar)
    spot_taker = SPOT_TAKER * (1 - BNB_DESCUENTO if usar_bnb else 1)
    perp_taker = PERP_TAKER * (1 - BNB_DESCUENTO if usar_bnb else 1)

    # Costo de abrir y cerrar (2 operaciones por pata)
    fee_spot = capital * spot_taker * 2
    fee_perp = capital * perp_taker * 2
    fee_total = fee_spot + fee_perp

    # Funding esperado por dia (sobre el notional = capital, 1x).
    # En squeeze (funding negativo) cobras estando long perp.
    # En euphoria (funding positivo) cobras estando short perp.
    # En ambos casos, el ingreso es el valor absoluto del funding.
    funding_dia_usd = capital * (abs(funding_diario_pct) / 100)

    # Break-even: dias de funding para cubrir fees
    break_even = fee_total / funding_dia_usd if funding_dia_usd > 0 else None

    return {
        "funding_apr": funding_apr,
        "funding_diario_pct": funding_diario_pct,
        "funding_dia_usd": funding_dia_usd,
        "fee_spot": fee_spot,
        "fee_perp": fee_perp,
        "fee_total": fee_total,
        "break_even_dias": break_even,
        "spot_taker_pct": spot_taker * 100,
        "perp_taker_pct": perp_taker * 100,
    }


def checklist(senal, calc, capital):
    direccion = "LONG perp + SHORT spot" if senal["kind"] == "squeeze" else "SHORT perp + LONG spot"
    activo = senal["base_asset"]
    print()
    print("=" * 60)
    print(f"CHECKLIST DE EJECUCION - {activo} ({senal['kind']})")
    print("=" * 60)
    print(f"Capital de referencia: ${capital:,.2f}")
    print(f"Direccion: {direccion}")
    print(f"Funding actual: {calc['funding_apr']:+.2f}% TAE ({calc['funding_diario_pct']:+.4f}%/dia)")
    print(f"Funding esperado: ${calc['funding_dia_usd']:+.4f}/dia")
    print()
    print("Fees (ida y vuelta):")
    print(f"  Spot taker: {calc['spot_taker_pct']:.4f}% -> ${calc['fee_spot']:.4f}")
    print(f"  Perp taker: {calc['perp_taker_pct']:.4f}% -> ${calc['fee_perp']:.4f}")
    print(f"  Total: ${calc['fee_total']:.4f}")
    print()
    if calc["break_even_dias"] is None:
        print("BREAK-EVEN: N/A (funding <= 0, no cobras)")
    else:
        print(f"BREAK-EVEN: {calc['break_even_dias']:.2f} dias de funding")
        if calc["break_even_dias"] > 7:
            print("  ADVERTENCIA: mas de 7 dias. El funding puede invertirse antes.")
        elif calc["break_even_dias"] < 0.5:
            print("  ADVERTENCIA: funding extremo. Probablemente no sostenible.")
        else:
            print("  Rango razonable.")
    print()
    print("Pasos (manual, en Binance):")
    print(f"  1. Abrir {direccion.split(' + ')[0].lower()} de {activo} por ${capital:,.2f}")
    print(f"  2. Abrir {direccion.split(' + ')[1].lower()} de {activo} por ${capital:,.2f}")
    print(f"  3. Verificar que ambas posiciones estan abiertas y con 1x")
    print(f"  4. Poner alarma para revisar funding cada 8h")
    print(f"  5. Cerrar ambas si el funding se invierte o el break-even > 7 dias")
    print()
    print("NO EJECUTADO. Esto es un calculo, no una orden.")


def main():
    ap = argparse.ArgumentParser(description="ZION arb executor (calculador)")
    ap.add_argument("--capital", type=float, default=1000.0)
    ap.add_argument("--min-score", type=float, default=10.0)
    ap.add_argument("--bnb", action="store_true", help="Asumir descuento BNB del 10 por ciento")
    ap.add_argument("--activos", type=str, default="BTC,ETH",
                    help="Lista de activos separados por coma (default: BTC,ETH)")
    ap.add_argument("--todos", action="store_true",
                    help="No filtrar: considerar todos los activos")
    args = ap.parse_args()

    if args.todos:
        activos = None
        print("Filtro: sin filtro (todos los activos)")
    else:
        activos = tuple(a.strip().upper() for a in args.activos.split(",") if a.strip())
        print(f"Filtro: solo {activos}")

    senal = leer_senal(args.min_score, activos)
    if senal is None:
        print()
        print("No hay oportunidad en los activos seleccionados. Eso es informacion util:")
        print("si no hay senal en BTC/ETH, no hay nada sostenible que ejecutar hoy.")
        sys.exit(2)

    print(f"Senal: {senal['base_asset']} ({senal['kind']}) score={senal['score']:.2f}")
    print(f"Snapshot: {senal['captured_at_utc']}")

    calc = calcular(senal, args.capital, args.bnb)
    checklist(senal, calc, args.capital)


if __name__ == "__main__":
    main()

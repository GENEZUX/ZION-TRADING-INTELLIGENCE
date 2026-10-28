"""ZION — Fetcher de perpetuos desde Binance Futuros (USDT-M).

Produce un JSON con el mismo esquema que data/perp_snapshot_2026-10-22.json:
{
  "captured_at_utc": "...",
  "source": "binance-fapi",
  "note": "...",
  "perps": [
    {venue, symbol, name, max_leverage, mark_price, change_24h_pct,
     funding_rate, funding_apr, open_interest_usd, volume_24h_usd}, ...
  ]
}

Uso:
    python src/ingest/perp_snapshot.py
    python src/ingest/perp_snapshot.py --min-vol 50000000
    python src/ingest/perp_snapshot.py --out data/perp_snapshot_TEST.json

Falla ruidoso: si Binance no responde o el JSON sale con <10 perps,
NO escribe archivo y sale con exit code 1.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import requests
except ImportError:
    print("ERROR: falta 'requests'. Instala con: pip install requests", file=sys.stderr)
    sys.exit(1)

BASE = "https://fapi.binance.com"
TIMEOUT = 10
RETRIES = 3
MIN_PERPS = 10
DEFAULT_MIN_VOL = 10_000_000   # $10M volumen 24h
FUNDING_PERIODS_PER_DAY = 3     # Binance: cada 8h


def _get(path: str, params: dict | None = None) -> Any:
    """GET con retries y backoff. Lanza RuntimeError si falla todo."""
    url = BASE + path
    last_err = None
    for intento in range(RETRIES):
        try:
            r = requests.get(url, params=params, timeout=TIMEOUT)
            if r.status_code == 200:
                return r.json()
            last_err = f"HTTP {r.status_code}: {r.text[:200]}"
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
        if intento < RETRIES - 1:
            time.sleep(2 ** intento)
    raise RuntimeError(f"Fallaron {RETRIES} intentos en {path}: {last_err}")


def _name_from_symbol(symbol: str) -> str:
    """BTCUSDT -> BTC. Quita el quote 'USDT' del final."""
    if symbol.endswith("USDT"):
        return symbol[:-4]
    return symbol


def fetch_perps(min_vol_usd: float = DEFAULT_MIN_VOL) -> dict:
    print(f"[{datetime.now(timezone.utc).isoformat()}] Descargando de Binance Futuros...")

    # 1. Exchange info: para saber qué símbolos son perpetuos USDT-M activos
    info = _get("/fapi/v1/exchangeInfo")
    perp_symbols = {
        s["symbol"]: {
            "max_leverage": None,   # se rellena luego si se puede
            "name": _name_from_symbol(s["symbol"]),
        }
        for s in info.get("symbols", [])
        if s.get("contractType") == "PERPETUAL"
        and s.get("quoteAsset") == "USDT"
        and s.get("status") == "TRADING"
    }
    print(f"  {len(perp_symbols)} perpetuos USDT-M activos")

    # 2. premiumIndex: mark_price + funding_rate
    premios = _get("/fapi/v1/premiumIndex")
    premios_by = {p["symbol"]: p for p in premios if p["symbol"] in perp_symbols}

    # 3. ticker/24hr: change_24h_pct + volume_24h_usd
    tickers = _get("/fapi/v1/ticker/24hr")
    tickers_by = {t["symbol"]: t for t in tickers if t["symbol"] in perp_symbols}

    # 4. openInterest: /fapi/v1/openInterest EXIGE 'symbol' y devuelve
    #    un solo par. No es masivo. Se pide por símbolo más abajo,
    #    solo para los que pasen el filtro de volumen (evita ~400 requests).

    # 5. Ensamblar
    perps = []
    skipped_sin_datos = 0
    skipped_por_volumen = 0

    for sym, meta in perp_symbols.items():
        premio = premios_by.get(sym)
        ticker = tickers_by.get(sym)
        if not premio or not ticker:
            skipped_sin_datos += 1
            continue

        try:
            mark = float(premio.get("markPrice") or 0)
            funding = float(premio.get("lastFundingRate") or 0)
            vol_24h = float(ticker.get("quoteVolume") or 0)
            change_pct = float(ticker.get("priceChangePercent") or 0)
        except (TypeError, ValueError):
            skipped_sin_datos += 1
            continue

        if vol_24h < min_vol_usd:
            skipped_por_volumen += 1
            continue

        perps.append({
            "venue": "binance",
            "symbol": meta["name"],
            "name": meta["name"],
            "max_leverage": meta["max_leverage"],
            "mark_price": mark,
            "change_24h_pct": change_pct,
            "funding_rate": funding,
            "funding_apr": round(funding * FUNDING_PERIODS_PER_DAY * 365 * 100, 4),
            "open_interest_usd": 0.0,  # se rellena abajo (por símbolo, solo los que pasan)
            "volume_24h_usd": round(vol_24h, 2),
        })

    print(f"  {len(perps)} perps pasan filtro de volumen (>= ${min_vol_usd:,.0f})")
    print(f"  {skipped_por_volumen} descartados por bajo volumen")
    print(f"  {skipped_sin_datos} descartados por datos incompletos")

    # 6. Open interest por símbolo (solo los que pasaron filtro)
    #    /fapi/v1/openInterest devuelve OI en contratos, no USD.
    #    Notional = OI_contratos * mark_price (asumiendo 1 contrato = 1 unidad base)
    #    Binance: contract size varía por símbolo. Para USDT-M, quantity * price = USD.
    #    Pero /fapi/v1/openInterest no tiene rate limit agresivo; 30-50 requests está bien.
    print(f"  Rellenando open_interest_usd ({len(perps)} requests, 8 workers)...")

    def _fetch_oi(item):
        p, sym_full = item
        try:
            data = _get("/fapi/v1/openInterest", params={"symbol": sym_full})
            oi_contratos = float(data.get("openInterest") or 0)
            p["open_interest_usd"] = round(oi_contratos * p["mark_price"], 2)
            return (sym_full, None)
        except Exception as e:
            return (sym_full, str(e))

    con = [(p, p["symbol"] + "USDT") for p in perps]
    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = {ex.submit(_fetch_oi, item): item for item in con}
        for fut in as_completed(futures):
            sym_full, err = fut.result()
            if err:
                print(f"    WARN OI {sym_full}: {err}", file=sys.stderr)

    # 7. Payload final
    return {
        "captured_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "binance-fapi",
        "note": f"Fetcher ZION. Universo: USDT-M perpetuos, vol24h >= ${min_vol_usd:,.0f}. "
                f"funding_apr = funding_rate * {FUNDING_PERIODS_PER_DAY} * 365 * 100.",
        "perps": perps,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="ZION — fetcher de perpetuos Binance")
    ap.add_argument("--min-vol", type=float, default=DEFAULT_MIN_VOL,
                    help=f"Volumen 24h mínimo en USD (default: {DEFAULT_MIN_VOL:,.0f})")
    ap.add_argument("--out", type=str, default=None,
                    help="Ruta de salida (default: data/perp_snapshot_YYYY-MM-DD.json)")
    args = ap.parse_args()

    try:
        payload = fetch_perps(min_vol_usd=args.min_vol)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    if len(payload["perps"]) < MIN_PERPS:
        print(f"ERROR: solo {len(payload['perps'])} perps en el payload "
              f"(minimo {MIN_PERPS}). No se escribe archivo.", file=sys.stderr)
        return 1

    if args.out:
        out = Path(args.out)
    else:
        fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        out = Path("data") / f"perp_snapshot_{fecha}.json"

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nOK: {len(payload['perps'])} perps escritos en {out}")
    print(f"  captured_at_utc: {payload['captured_at_utc']}")
    print(f"  tamaño: {out.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

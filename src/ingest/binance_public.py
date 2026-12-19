import requests
import sqlite3
import json
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "zion.db"

def get_utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def guardar_en_db(instrument_id, asset_class, open_p, high_p, low_p, close_p, volume, source_id, event_time=None):
    if close_p is None or close_p == 0:
        return
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        now = get_utc_now()
        run_id = f"binance_{source_id}"
        if not event_time:
            event_time = now
        conn.execute("INSERT OR IGNORE INTO runs (run_id, kind, started_at_utc, code_version, params_json, status) VALUES (?,?,?,?,?,?)",
                     (run_id, "ingest", now, "binance_public", "{}", "ok"))
        payload = json.dumps({"open": float(open_p), "high": float(high_p), "low": float(low_p), "close": float(close_p), "volume": float(volume), "instrument": instrument_id, "asset_class": asset_class, "event_time": event_time, "source": source_id}).encode("utf-8")
        cur = conn.execute("INSERT INTO raw_records (source_id, run_id, raw_payload, raw_payload_hash, ingested_at_utc) VALUES (?, ?, ?, ?, ?)",
            (source_id, run_id, payload, str(hash(payload)), now))
        raw_id = cur.lastrowid
        conn.execute("INSERT OR IGNORE INTO normalized_records (raw_id, source_id, instrument_id, asset_class, event_time_utc, interval, open, high, low, close, volume, quality_status, ingested_at_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (raw_id, source_id, instrument_id, asset_class, event_time, "1m", float(open_p), float(high_p), float(low_p), float(close_p), float(volume), "ok", now))
        conn.commit()
    except Exception as e:
        print(f"  [ERROR] {instrument_id}: {e}")
    finally:
        conn.close()

def ingestar_binance():
    print(" -> [CRIPTO] Binance (BTC/USDT, 1m)...")
    url = "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1m&limit=1"
    try:
        res = requests.get(url, timeout=15)
        data = res.json()
        if not isinstance(data, list) or not data:
            print("  [ERROR] Binance no devolvio datos")
            return
        kline = data[0]
        ts = int(kline[0]) / 1000.0
        fecha = datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        guardar_en_db("BTC/USDT", "crypto", kline[1], kline[2], kline[3], kline[4], kline[5], "binance", event_time=fecha)
        print(f"  [OK] BTC/USDT: ${float(kline[4]):.2f}")
    except Exception as e:
        print(f"  [ERROR] Binance: {e}")

if __name__ == "__main__":
    print("=== BINANCE INGESTA OHLC ===")
    ingestar_binance()
    print("=== FIN ===")

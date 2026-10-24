#!/usr/bin/env python3
import sqlite3, json, sys
from pathlib import Path

DB = Path(__file__).resolve().parent / "data" / "zion.db"
APPLY = "--apply" in sys.argv

def parse_list_ohlc(p):
    if not isinstance(p, list) or len(p) < 7: return None
    try:
        return {"instrument_id": "BTC/USD", "asset_class": "crypto",
                "event_time": str(p[0]), "interval": "1m",
                "open": float(p[1]), "high": float(p[2]),
                "low": float(p[3]), "close": float(p[4]),
                "volume": float(p[6])}
    except (ValueError, TypeError): return None

def parse_dict(p, ing):
    if not isinstance(p, dict): return None
    o, h, l, c = (p.get(k) for k in ("open","high","low","close"))
    if None in (o, h, l, c): return None
    try:
        return {"instrument_id": p.get("instrument","UNKNOWN"),
                "asset_class": p.get("asset_class","unknown"),
                "event_time": str(p.get("event_time", ing)),
                "interval": p.get("interval","1d"),
                "open": float(o), "high": float(h),
                "low": float(l), "close": float(c),
                "volume": float(p.get("volume") or 0.0)}
    except (ValueError, TypeError): return None

def main():
    if not DB.is_file(): print("ERROR: DB no encontrada"); return 1
    print("MODO:", "ESCRITURA" if APPLY else "SIMULACION (no escribe)")
    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT r.raw_id, r.source_id, r.raw_payload, r.ingested_at_utc FROM raw_records r LEFT JOIN normalized_records n ON n.raw_id = r.raw_id WHERE n.raw_id IS NULL").fetchall()
    print("Huerfanos encontrados:", len(rows))
    ok = skip = err = 0
    for row in rows:
        try:
            p = row["raw_payload"]
            if isinstance(p, bytes): p = json.loads(p.decode("utf-8"))
            elif isinstance(p, str): p = json.loads(p)
            rec = parse_list_ohlc(p) if isinstance(p, list) else parse_dict(p, row["ingested_at_utc"])
            if rec is None: skip += 1; continue
            if APPLY:
                conn.execute("INSERT OR IGNORE INTO normalized_records (raw_id, source_id, instrument_id, asset_class, event_time_utc, interval, open, high, low, close, volume, quality_status, ingested_at_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (row["raw_id"], row["source_id"], rec["instrument_id"], rec["asset_class"], rec["event_time"], rec["interval"], rec["open"], rec["high"], rec["low"], rec["close"], rec["volume"], "ok", row["ingested_at_utc"]))
            ok += 1
        except Exception as e:
            err += 1; print("Error raw_id", row["raw_id"], ":", e)
    if APPLY: conn.commit()
    print("Procesados:", ok, "| Sin precios:", skip, "| Errores:", err)
    if not APPLY: print("Nada escrito. Para aplicar: python normalize_orphans.py --apply")
    conn.close()

if __name__ == "__main__":
    raise SystemExit(main())

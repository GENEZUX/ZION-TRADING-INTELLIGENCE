import sqlite3, json
from datetime import datetime, timezone

DB = "data/zion.db"
conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row
conn.execute("PRAGMA foreign_keys = ON")

rows = conn.execute("""
    SELECT r.raw_id, r.raw_payload, r.ingested_at_utc
    FROM raw_records r
    LEFT JOIN normalized_records n ON n.raw_id = r.raw_id
    WHERE r.source_id = 'kraken_public' AND n.raw_id IS NULL
""").fetchall()

print(f"Huérfanos kraken_public: {len(rows)}")

ins = dup = err = 0
for row in rows:
    try:
        c = json.loads(row["raw_payload"])
        if not isinstance(c, list) or len(c) < 7:
            err += 1
            continue
        ts_unix = int(c[0])
        et = datetime.fromtimestamp(ts_unix, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        ya = conn.execute(
            "SELECT 1 FROM normalized_records WHERE source_id=? AND instrument_id=? AND interval=? AND event_time_utc=?",
            ("kraken_public", "BTC/USD", "1m", et),
        ).fetchone()
        if ya:
            dup += 1
            continue

        conn.execute(
            "INSERT INTO normalized_records ("
            "raw_id, source_id, instrument_id, asset_class, event_time_utc, interval, "
            "open, high, low, close, volume, volume_unit, quality_status, ingested_at_utc"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (row["raw_id"], "kraken_public", "BTC/USD", "crypto", et, "1m",
             float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[6]),
             "base", "ok", row["ingested_at_utc"]),
        )
        ins += 1
    except Exception as e:
        err += 1
        print(f"raw_id={row['raw_id']}: {e}")

conn.commit()
conn.close()
print(f"✅ Insertadas: {ins}")
print(f"🔁 Duplicadas: {dup}")
print(f"❌ Errores: {err}")

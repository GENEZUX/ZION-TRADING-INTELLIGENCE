#!/usr/bin/env python3
"""Exporta UNA serie limpia: 1 instrumento + 1 fuente + 1 intervalo, sin duplicados.
Uso:
  python exportar_serie.py                                # desglose completo
  python exportar_serie.py BTC/USD kraken 1h salida.csv   # exporta esa serie"""
import sqlite3, sys
import pandas as pd

con = sqlite3.connect("file:data/zion.db?mode=ro", uri=True)

if len(sys.argv) < 4:
    print("instrument_id | source_id | interval | filas | primera | ultima")
    for r in con.execute("""
        SELECT instrument_id, source_id, interval, COUNT(*),
               MIN(event_time_utc), MAX(event_time_utc)
        FROM normalized_records
        WHERE quality_status = 'ok'
        GROUP BY instrument_id, source_id, interval
        ORDER BY COUNT(*) DESC"""):
        print(f"  {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]}")
    sys.exit(0)

inst, src, itv = sys.argv[1], sys.argv[2], sys.argv[3]
salida = sys.argv[4] if len(sys.argv) > 4 else "serie_limpia.csv"
df = pd.read_sql_query("""
    SELECT event_time_utc AS ts, close
    FROM normalized_records
    WHERE instrument_id = ? AND source_id = ? AND interval = ?
      AND quality_status = 'ok'
    ORDER BY event_time_utc""", con, params=(inst, src, itv))
con.close()
df = df.drop_duplicates(subset="ts").reset_index(drop=True)
if len(df) < 400:
    raise SystemExit(f"ERROR: {inst}/{src}/{itv} tiene {len(df)} velas; se necesitan 400+")
df.to_csv(salida, index=False)
print(f"OK: {len(df)} velas limpias de {inst} ({src}, {itv}) -> {salida}")

import sqlite3, json
c = sqlite3.connect("file:data/zion.db?mode=ro", uri=True)
rows = c.execute("SELECT close FROM normalized_records WHERE source_id=? AND instrument_id=? ORDER BY event_time_utc DESC LIMIT 50", ("kraken_public", "BTC/USD")).fetchall()
c.close()
if len(rows) < 15:
    print(json.dumps({"error": "Datos insuficientes", "velas": len(rows)}))
    exit(0)
closes = [r[0] for r in reversed(rows)]
deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
gains = [d if d > 0 else 0 for d in deltas[-14:]]
losses = [-d if d < 0 else 0 for d in deltas[-14:]]
avg_gain = sum(gains) / 14
avg_loss = sum(losses) / 14
if avg_loss == 0:
    rsi_actual = 100
else:
    rsi_actual = 100 - 100 / (1 + avg_gain / avg_loss)
senal = "BUY" if rsi_actual < 30 else ("SELL" if rsi_actual > 70 else "HOLD")
print(json.dumps({"instrument": "BTC/USD", "fuente": "kraken_public", "rsi": round(rsi_actual, 2), "senal": senal, "precio": closes[-1], "velas_usadas": len(closes)}))

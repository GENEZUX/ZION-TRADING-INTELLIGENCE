import sqlite3
c = sqlite3.connect("file:data/zion.db?mode=ro", uri=True)
rows = c.execute("SELECT close FROM normalized_records WHERE source_id=? AND instrument_id=? ORDER BY event_time_utc", ("kraken_public", "BTC/USD")).fetchall()
c.close()
if len(rows) < 50:
    print(f"Datos insuficientes: {len(rows)} velas")
    exit(0)
closes = [r[0] for r in rows]
def rsi(prices, period=14):
    if len(prices) < period + 1: return [50.0] * len(prices)
    deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    gains = [d if d > 0 else 0 for d in deltas]
    losses = [-d if d < 0 else 0 for d in deltas]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    rsi_vals = [50.0] * (period + 1)
    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        if avg_loss == 0: rsi_vals.append(100.0)
        else: rsi_vals.append(100 - 100 / (1 + avg_gain / avg_loss))
    return rsi_vals
rsi_vals = rsi(closes)
capital = 10000.0
position = 0.0
trades = 0
wins = 0
for i in range(1, len(closes)):
    r = rsi_vals[i] if i < len(rsi_vals) else 50
    if r < 30 and position == 0:
        position = capital / closes[i]
        capital = 0
        trades += 1
    elif r > 70 and position > 0:
        capital = position * closes[i]
        position = 0
        if capital > 10000: wins += 1
if position > 0:
    capital = position * closes[-1]
print(f"Backtest RSI: {trades} trades, {wins} wins, capital final: {capital:.2f} USD")

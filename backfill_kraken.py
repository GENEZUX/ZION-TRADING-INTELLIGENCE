import requests, pandas as pd

pair, interval = "XBTUSD", 60  # 60 = 1h
url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={interval}"
r = requests.get(url, timeout=20)
r.raise_for_status()
j = r.json()

if j.get("error"):
    print("Kraken error:", j["error"])

# Kraken no siempre devuelve "XBTUSD", a veces "XXBTZUSD" -> detecta automatico
result = j["result"]
pair_key = next(k for k in result.keys() if k != "last")
print(f"Clave detectada: {pair_key}")

ohlc = result[pair_key]
print(f"Kraken devolvió {len(ohlc)} velas de 1h")
print("Primera:", ohlc[0])
print("Ultima:", ohlc[-1])

df = pd.DataFrame(ohlc, columns=["ts","open","high","low","close","vwap","vol","count"])
df["ts"] = pd.to_datetime(df["ts"].astype(int), unit="s", utc=True)
df[["ts","close"]].to_csv("btc_kraken_backfill_1h.csv", index=False)
print("OK -> btc_kraken_backfill_1h.csv")

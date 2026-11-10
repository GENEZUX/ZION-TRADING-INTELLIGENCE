import requests, pandas as pd
r = requests.get("https://api.kraken.com/0/public/OHLC",
                 params={"pair": "XBTUSD", "interval": 1440}, timeout=30)
r.raise_for_status()
j = r.json()
k = next(x for x in j["result"] if x != "last")
d = pd.DataFrame(j["result"][k], columns=["ts","o","h","l","c","vwap","vol","n"])
d["ts"] = pd.to_datetime(d["ts"].astype(int), unit="s", utc=True)
d[["ts","h","l","c"]].rename(columns={"h":"high","l":"low","c":"close"}).to_csv(
    "btc_kraken_daily.csv", index=False)
print("OK", len(d), "velas", d["ts"].iloc[0].date(), "->", d["ts"].iloc[-1].date())

import pandas as pd
df = pd.read_csv("btc_1m_1678.csv", parse_dates=["ts"])
df = df.set_index("ts").sort_index()
for tf in ["5min","15min","1h"]:
    ohlc = df["close"].resample(tf).ohlc()
    ohlc = ohlc.dropna()
    print(f"\n=== {tf} -> {len(ohlc)} velas ===")
    if len(ohlc) >= 400:
        ohlc["close"].to_csv(f"btc_{tf}.csv", header=True)
        print(f"guardado btc_{tf}.csv")
    else:
        print(f"insuficiente para arnes (necesita 400+)")

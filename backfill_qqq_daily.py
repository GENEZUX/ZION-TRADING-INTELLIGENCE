import io, requests, pandas as pd
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

def from_yahoo_chart():
    url = "https://query1.finance.yahoo.com/v8/finance/chart/QQQ"
    r = requests.get(url, params={"range": "5y", "interval": "1d",
                                  "includeAdjustedClose": "true"},
                     headers=UA, timeout=30)
    r.raise_for_status()
    j = r.json()["chart"]["result"][0]
    ts = j["timestamp"]
    quote = j["indicators"]["quote"][0]["close"]
    adjc = j["indicators"].get("adjclose")
    adj = (adjc[0]["adjclose"] if adjc else quote)
    df = pd.DataFrame({"ts": pd.to_datetime(ts, unit="s", utc=True), "close": adj})
    return df.dropna()

def from_yfinance():
    import yfinance as yf
    df = yf.Ticker("QQQ").history(period="5y", auto_adjust=True).reset_index()
    df.columns = [str(c).lower() for c in df.columns]
    dcol = "date" if "date" in df.columns else df.columns[0]
    df["ts"] = pd.to_datetime(df[dcol], utc=True)
    return df[["ts", "close"]].dropna()

def from_stooq():
    for host in ("https://stooq.com/q/d/l/", "https://stooq.pl/q/d/l/"):
        try:
            r = requests.get(host, params={"s": "qqq.us", "i": "d"}, headers=UA, timeout=30)
            if r.status_code == 200 and "Date" in r.text[:300]:
                df = pd.read_csv(io.StringIO(r.text)).rename(columns={"Date": "ts", "Close": "close"})
                df["ts"] = pd.to_datetime(df["ts"], utc=True)
                return df[["ts", "close"]]
        except Exception:
            continue
    raise RuntimeError("stooq no disponible")

df = None
for name, fn in (("yahoo_chart", from_yahoo_chart), ("yfinance", from_yfinance), ("stooq", from_stooq)):
    try:
        df = fn()
        print(f"origen OK: {name}")
        break
    except Exception as e:
        print(f"{name} fallo: {type(e).__name__}: {e}")

if df is None:
    raise SystemExit("ERROR: ninguna fuente respondio")

df = df.dropna().drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
df.to_csv("qqq_daily_5y.csv", index=False)
print(f"OK: {len(df)} velas -> qqq_daily_5y.csv")
print("primer:", df["ts"].iloc[0].date(), " ultimo:", df["ts"].iloc[-1].date())
print(df.tail(5).to_string(index=False))

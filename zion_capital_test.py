import ccxt
import sqlite3
import math
import time
import json
import os

from pathlib import Path
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
ROOT = BASE / "data" / "capital_test"
ROOT.mkdir(parents=True, exist_ok=True)

DB = ROOT / "capital_test.db"

INITIAL = 200.0
FEE = 0.004
SLIPPAGE = 0.0005
STOP = 0.02
TARGET = 0.04
MAX_RISK = 2.0
DAILY_LIMIT = 6.0
MAX_DRAWDOWN = 20.0
DURATION = 14 * 86400

SYMBOL = "BTC/USD"
INTERVAL = "5m"

exchange = ccxt.kraken({
    "enableRateLimit": True,
    "timeout": 20000
})

conn = sqlite3.connect(DB, timeout=10)

conn.execute("""
CREATE TABLE IF NOT EXISTS state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    payload TEXT NOT NULL
)
""")

conn.execute("""
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp_utc TEXT,
    action TEXT,
    price REAL,
    quantity REAL,
    fee REAL,
    cash REAL,
    equity REAL,
    reason TEXT
)
""")

conn.commit()


def utc():
    return datetime.now(timezone.utc).isoformat()


def load():
    row = conn.execute(
        "SELECT payload FROM state WHERE id=1"
    ).fetchone()

    if row:
        return json.loads(row[0])

    return {
        "started": time.time(),
        "cash": INITIAL,
        "qty": 0.0,
        "entry": 0.0,
        "entry_cost": 0.0,
        "fees": 0.0,
        "realized": 0.0,
        "peak": INITIAL,
        "day": "",
        "day_start": INITIAL,
        "last_candle": 0,
        "trades": 0,
        "wins": 0,
        "losses": 0,
        "halted": False
    }


def equity(price):
    return s["cash"] + s["qty"] * price * (
        1 - SLIPPAGE
    ) * (1 - FEE)


def save():
    conn.execute("""
        INSERT INTO state(id,payload)
        VALUES(1,?)
        ON CONFLICT(id) DO UPDATE
        SET payload=excluded.payload
    """, (json.dumps(s),))

    conn.commit()


def event(action, price, qty, fee, reason):

    conn.execute("""
        INSERT INTO events (
            timestamp_utc, action, price,
            quantity, fee, cash,
            equity, reason
        )
        VALUES(?,?,?,?,?,?,?,?)
    """, (
        utc(), action, price, qty,
        fee, s["cash"], equity(price), reason
    ))


def ema(values, period):
    alpha = 2 / (period + 1)
    result = [values[0]]

    for x in values[1:]:
        result.append(
            x * alpha + result[-1] * (1-alpha)
        )

    return result


def buy(price):

    fill = price * (1 + SLIPPAGE)

    stop_fill = fill * (1 - STOP) * (
        1 - SLIPPAGE
    )

    risk_per_unit = (
        fill * (1 + FEE)
        - stop_fill * (1 - FEE)
    )

    qty = min(
        MAX_RISK / risk_per_unit,
        s["cash"] / (fill * (1 + FEE))
    )

    cost = qty * fill
    fee = cost * FEE

    if cost < 10:
        return

    s["cash"] -= cost + fee
    s["qty"] = qty
    s["entry"] = fill
    s["entry_cost"] = cost + fee
    s["fees"] += fee

    event("BUY_PAPER", fill, qty, fee, "EMA_CROSS")


def sell(price, reason):

    qty = s["qty"]

    if qty <= 0:
        return

    fill = price * (1 - SLIPPAGE)
    gross = qty * fill
    fee = gross * FEE

    proceeds = gross - fee
    pnl = proceeds - s["entry_cost"]

    s["cash"] += proceeds
    s["realized"] += pnl
    s["fees"] += fee
    s["qty"] = 0
    s["entry"] = 0
    s["entry_cost"] = 0
    s["trades"] += 1

    if pnl > 0:
        s["wins"] += 1
    elif pnl < 0:
        s["losses"] += 1

    event("SELL_PAPER", fill, qty, fee, reason)


def report(price, signal, status):

    current = equity(price)

    result = {
        "timestamp_utc": utc(),
        "mode": "PAPER_ONLY",
        "real_execution": False,
        "status": status,
        "symbol": SYMBOL,
        "price": price,
        "signal": signal,
        "initial_capital": INITIAL,
        "cash": round(s["cash"], 4),
        "position_btc": s["qty"],
        "equity": round(current, 4),
        "net_pnl": round(current - INITIAL, 4),
        "roi_pct": round(
            (current / INITIAL - 1) * 100, 4
        ),
        "realized_pnl": round(s["realized"], 4),
        "fees": round(s["fees"], 4),
        "drawdown_usd": round(
            s["peak"] - current, 4
        ),
        "closed_trades": s["trades"],
        "wins": s["wins"],
        "losses": s["losses"],
        "elapsed_days": round(
            (time.time() - s["started"]) / 86400, 4
        ),
        "halted": s["halted"]
    }

    temp = ROOT / "status.tmp"
    temp.write_text(json.dumps(result, indent=2))
    os.replace(temp, ROOT / "status.json")

    print(json.dumps(result), flush=True)


s = load()
save()

print("ZION CAPITAL TEST - PAPER ONLY", flush=True)
print("CAPITAL INICIAL: $200 VIRTUAL", flush=True)
print("REAL EXECUTION: DISABLED", flush=True)

while True:
    try:
        s = load()

        trades = exchange.fetch_trades(
            SYMBOL, limit=20
        )

        valid_trades = [
            t for t in trades
            if t.get("timestamp") is not None
            and t.get("price") is not None
            and math.isfinite(float(t["price"]))
            and float(t["price"]) > 0
        ]

        if not valid_trades:
            raise RuntimeError("SIN TRADES VALIDOS")

        ticker = max(
            valid_trades,
            key=lambda t: t["timestamp"]
        )

        price = float(ticker["price"])

        if not math.isfinite(price) or price <= 0:
            raise RuntimeError("PRECIO INVALIDO")

        ticker_ts = ticker.get("timestamp")

        if (
            ticker_ts is None or
            not 0 <= time.time()*1000-ticker_ts <= 120000
        ):
            raise RuntimeError("TRADE NO FRESCO")

        current = equity(price)

        day = datetime.now(timezone.utc).date().isoformat()

        if day != s["day"]:
            s["day"] = day
            s["day_start"] = current

        s["peak"] = max(s["peak"], current)

        stop_reason = None

        if time.time() - s["started"] >= DURATION:
            stop_reason = "TEST_COMPLETE"

        elif (ROOT / "STOP").exists():
            stop_reason = "MANUAL_KILL_SWITCH"

        elif s["peak"] - current >= MAX_DRAWDOWN:
            stop_reason = "MAX_DRAWDOWN"

        elif s["halted"]:
            stop_reason = "PREVIOUS_HALT"

        if stop_reason:
            sell(price, stop_reason)
            s["halted"] = True
            save()
            report(price, "STOP", stop_reason)
            break

        if s["day_start"] - current >= DAILY_LIMIT:
            sell(price, "DAILY_LOSS_LIMIT")
            save()
            report(price, "HOLD", "DAILY_PAUSE")
            time.sleep(60)
            continue

        if s["qty"] > 0:
            if price <= s["entry"] * (1 - STOP):
                sell(price, "STOP_LOSS")
            elif price >= s["entry"] * (1 + TARGET):
                sell(price, "TAKE_PROFIT")

        save()

        candles = exchange.fetch_ohlcv(
            SYMBOL,
            timeframe=INTERVAL,
            limit=150
        )

        now_ms = int(time.time() * 1000)

        candles = [
            c for c in candles
            if c[0] + 300000 <= now_ms
        ]

        if len(candles) < 50:
            raise RuntimeError("VELAS INSUFICIENTES")

        if any(
            candles[i][0]-candles[i-1][0] != 300000
            for i in range(1,len(candles))
        ):
            raise RuntimeError("GAPS DETECTADOS")

        if now_ms - candles[-1][0] - 300000 > 900000:
            raise RuntimeError("VELAS OBSOLETAS")

        closes = [float(c[4]) for c in candles]

        if not all(
            math.isfinite(c) and c > 0
            for c in closes
        ):
            raise RuntimeError("CIERRES INVALIDOS")

        fast = ema(closes, 9)
        slow = ema(closes, 21)

        signal = "HOLD"

        if fast[-2] <= slow[-2] and fast[-1] > slow[-1]:
            signal = "BUY"

        elif fast[-2] >= slow[-2] and fast[-1] < slow[-1]:
            signal = "SELL"

        if candles[-1][0] > s["last_candle"]:

            # Al iniciar, esperar una vela nueva.
            if s["last_candle"] != 0:

                if signal == "BUY" and s["qty"] == 0:
                    if s["day_start"] - equity(price) <= (
                        DAILY_LIMIT - MAX_RISK
                    ) and s["peak"] - equity(price) <= (
                        MAX_DRAWDOWN - MAX_RISK
                    ):
                        buy(price)

                elif signal == "SELL" and s["qty"] > 0:
                    sell(price, "EMA_CROSS_EXIT")

            s["last_candle"] = candles[-1][0]

        save()
        report(price, signal, "RUNNING")

    except Exception as exc:
        conn.rollback()
        print(utc(), "DATA_ERROR", str(exc), flush=True)

    time.sleep(60)

conn.close()

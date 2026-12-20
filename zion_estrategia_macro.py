import sqlite3, urllib.request, json, csv, io, datetime

DB = r"G:/SAION/ZION-TRADING-INTELLIGENCE/data/zion.db"
con = sqlite3.connect(DB)
con.execute("CREATE TABLE IF NOT EXISTS nvda_daily (date TEXT PRIMARY KEY, close REAL, ret_1d REAL, ret_5d REAL)")

def fetch_nvda():
    # Fuente: Yahoo Chart API v8 (JSON)
    try:
        url = "https://query2.finance.yahoo.com/v8/finance/chart/NVDA?range=1y&interval=1d&includePrePost=false"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        raw = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
        res = raw["chart"]["result"][0]
        vals = []
        for ts, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]):
            if c is not None:
                d = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d")
                vals.append((d, float(c)))
        return vals
    except Exception as e:
        print("NVDA_WARN:", e)
        return []

print("\n=== ESTRATEGIA MACRO ZION v1.3 ===")
nvda = fetch_nvda()
if nvda:
    nvda.sort()
    for i, (d, c) in enumerate(nvda):
        r1 = (c / nvda[i-1][1] - 1) if i > 0 else None
        r5 = (c / nvda[i-5][1] - 1) if i >= 5 else None
        con.execute("INSERT OR REPLACE INTO nvda_daily VALUES (?,?,?,?)", (d, c, r1, r5))
    con.commit()
    print(f"[OK] NVDA: {len(nvda)} sesiones | cierre ${nvda[-1][1]:.2f} ({nvda[-1][0]})")
else:
    print("[AVISO] Sin NVDA; se usará solo ETF.")

etf_rows = con.execute("""
    SELECT date, SUM(inflow_millions),
           COALESCE(SUM(CASE WHEN ticker='IBIT' THEN inflow_millions END),0)
    FROM etf_flows GROUP BY date ORDER BY date DESC LIMIT 14
""").fetchall()
etf_map = {d: (tot, ibit) for d, tot, ibit in etf_rows}
nvda_map = {d: (r1, r5) for d, _, r1, r5 in con.execute("SELECT * FROM nvda_daily")}

# Fix crítico: definir last_* ANTES del loop (ya no habrá NameError)
last_d, last_tot, last_ibit = etf_rows[0]
r5_last = nvda_map.get(last_d, (None, None))[1]

# Carry-forward: si la señal es de una fecha sin dato, usa el entorno más reciente
def env_for(d):
    if d in etf_map:
        tot, ibit = etf_map[d]
        if tot < -50: return "OUTFLOW_FUERTE", tot, ibit, ""
        if tot < 0: return "OUTFLOW", tot, ibit, ""
        if tot > 0: return "INFLOW", tot, ibit, ""
        return "PLANO", tot, ibit, ""
    return ("OUTFLOW_FUERTE" if last_tot < -50 else ("OUTFLOW" if last_tot < 0 else "INFLOW")), last_tot, last_ibit, " (carry)"

print("\n=== SEÑALES RECIENTES x ENTORNO ETF + NVDA ===")
for kind, asset, edge, score, ts in con.execute("SELECT kind, base_asset, edge_apr, score, captured_at_utc FROM funding_signals ORDER BY rowid DESC LIMIT 15"):
    d_key = (ts or "")[:10]
    env, tot, ibit, mark = env_for(d_key)
    r5 = nvda_map.get(d_key, (None, None))[1]
    r5s = f"{r5*100:+5.1f}%" if isinstance(r5, (int, float)) else "   N/D"
    print(f"  [{env:14}{mark}] {kind:16} {asset:8} | edge={edge:7.2f} | score={score:5.2f} | ETF={tot:+7.1f}M | NVDA5d={r5s}")

print(f"\n=== VEREDICTO OPERATIVO ({last_d}) ===")
print(f"  ETF Total: {last_tot:+.2f}M (IBIT: {last_ibit:+.2f}M) | NVDA 5d: {f'{r5_last*100:+.2f}%' if r5_last is not None else 'N/D'}")
if last_tot < -50:
    print("  -> REGIMEN DEFENSIVO: Riesgo max 0.5% ($186.50). Prohibido LONG direccional; priorizar coberturas SHORT.")
elif last_tot < 0:
    print("  -> REGIMEN CAUTELOSO: Riesgo max 0.75% ($279.75).")
else:
    print("  -> REGIMEN NEUTRAL: Riesgo max 1.0% ($373.00).")

# Diagnóstico IBIT del último día (para explicar el +0.00M del 18-nov)
print("\n  Detalle IBIT último día:")
for r in con.execute("SELECT ticker, inflow_millions FROM etf_flows WHERE date=? ORDER BY ticker", (last_d,)):
    print(f"    {r[0]:6} {r[1]:+8.2f}M")
con.close()

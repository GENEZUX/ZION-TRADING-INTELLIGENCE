import sqlite3, uuid
from datetime import datetime, timezone

ZION_DB = r"G:\SAION\ZION-TRADING-INTELLIGENCE\data\zion.db"
GATE_DB = r"C:\Users\josee\ZION_ENGINEERING_LAB\EXECUTION_GATE\zion_ledger.db"

now_iso = datetime.now(timezone.utc).isoformat()
now_z   = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

c1 = sqlite3.connect(ZION_DB)
cap_row = c1.execute('SELECT SUM(quantity * avg_price) FROM cartera').fetchone()
cap_total = cap_row[0] if cap_row and cap_row[0] is not None else 37300.0

etf_row = c1.execute('SELECT date, SUM(inflow_millions) FROM etf_flows GROUP BY date ORDER BY date DESC LIMIT 1').fetchone()
fecha_etf, flujo_neto = etf_row[0], etf_row[1]

btc_row = c1.execute("SELECT avg_price FROM cartera WHERE symbol='BTC'").fetchone()
btc_price = btc_row[0] if btc_row and btc_row[0] is not None else 65000.0

if flujo_neto < -50.0:
    side = 'SELL'
    usd_riesgo = round(cap_total * 0.005, 2)
    regimen = 'DEFENSIVO'
else:
    side = 'BUY'
    usd_riesgo = round(cap_total * 0.01, 2)
    regimen = 'NEUTRAL'

qty_btc = f"{usd_riesgo / btc_price:.4f}"
clave_senal = f"{side} {qty_btc} BTC (${usd_riesgo}) | Regimen {regimen} (ETF {fecha_etf}:"

# Verificar idempotencia en zion_ledger.db antes de insertar
c2 = sqlite3.connect(GATE_DB)
dup = c2.execute(
    "SELECT id, created, detail FROM ledger WHERE event='PROPOSAL_CREATED' AND detail LIKE ? ORDER BY id DESC LIMIT 1",
    (f"%{clave_senal}%",)
).fetchone()

if dup:
    print(f"[SKIP - IDEMPOTENTE] Ya existe propuesta para esta fecha/señal -> Ledger #{dup[0]} ({dup[1]}): {dup[2]}")
    c1.close()
    c2.close()
    raise SystemExit(0)

orden_id = f"orden_{uuid.uuid4().hex[:12]}"
c1.execute("""
    INSERT INTO ordenes_simuladas (orden_id, instrumento, senal, monto_usd, estado, dry_run, creada_utc, resultado)
    VALUES (?, 'BTC/USD', ?, ?, 'PENDIENTE_APROBACION', 1, ?, ?)
""", (orden_id, side, usd_riesgo, now_z, f"{regimen} | ETF {flujo_neto:+.2f}M"))
c1.commit()
c1.close()

cur = c2.execute("INSERT INTO proposals (created, side, quantity, status) VALUES (?, ?, ?, 'PENDING')", (now_iso, side, qty_btc))
prop_id = cur.lastrowid
detalle = f"ID {prop_id} | {side} {qty_btc} BTC (${usd_riesgo}) | Regimen {regimen} (ETF {fecha_etf}: {flujo_neto:+.2f}M)"
c2.execute("INSERT INTO ledger (created, event, detail) VALUES (?, 'PROPOSAL_CREATED', ?)", (now_iso, detalle))
c2.commit()
c2.close()

print(f"[OK] Propuesta #{prop_id} inyectada en Execution Gate: {detalle}")

#!/usr/bin/env python3
"""ZION API local v2 - SOLO LECTURA, esquema real cableado.
Arranque: python -m uvicorn api:app --host 127.0.0.1 --port 8002"""
import os, sqlite3, subprocess, sys, time
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

ORIGEN = "https://zpromax-zion.genesismetaworks.chatgpt.site"
BASE = os.path.dirname(os.path.abspath(__file__))
BD = os.path.join(BASE, "data", "zion.db")

app = FastAPI(title="ZION API local", docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware,
                   allow_origins=[ORIGEN, "http://127.0.0.1:5500", "http://localhost:5500"],
                   allow_methods=["GET", "OPTIONS"], allow_headers=["*"])

@app.middleware("http")
async def pna(request, call_next):
    if request.method == "OPTIONS" and \
       request.headers.get("access-control-request-private-network") == "true":
        r = Response(status_code=200)
        r.headers["Access-Control-Allow-Private-Network"] = "true"
        r.headers["Access-Control-Allow-Origin"] = ORIGEN
        r.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        r.headers["Access-Control-Allow-Headers"] = "*"
        return r
    resp = await call_next(request)
    resp.headers["Access-Control-Allow-Private-Network"] = "true"
    return resp

def q1(con, sql):
    try:
        return con.execute(sql).fetchone()[0]
    except sqlite3.Error:
        return 0

def metricas_reales():
    if not os.path.exists(BD):
        return {"ok": False, "error": "data/zion.db no existe"}
    con = sqlite3.connect(f"file:{BD}?mode=ro", uri=True)
    try:
        return {
            "ok": True,
            "total_velas": q1(con, "SELECT COUNT(*) FROM normalized_records"),
            "velas_ok": q1(con, "SELECT COUNT(*) FROM normalized_records WHERE quality_status='ok'"),
            "velas_reales": q1(con, "SELECT COUNT(*) FROM normalized_records WHERE source_id != 'synthetic'"),
            "velas_sinteticas": q1(con, "SELECT COUNT(*) FROM normalized_records WHERE source_id = 'synthetic'"),
            "instrumentos": q1(con, "SELECT COUNT(DISTINCT instrument_id) FROM normalized_records"),
            "total_runs": q1(con, "SELECT COUNT(*) FROM runs"),
            "total_cuarentena": q1(con, "SELECT COUNT(*) FROM quarantine"),
            "filas_etf": q1(con, "SELECT COUNT(*) FROM etf_flows"),
            "filas_funding": q1(con, "SELECT COUNT(*) FROM funding_signals"),
            "perp_snapshots": q1(con, "SELECT COUNT(*) FROM perp_snapshots"),
            "ordenes_simuladas": q1(con, "SELECT COUNT(*) FROM ordenes_simuladas"),
            "retiros": q1(con, "SELECT COUNT(*) FROM retiros_ledger"),
            "ultima_evidencia_utc": q1(con, "SELECT MAX(at_utc) FROM evidence_log"),
            "ultima_vela_utc": q1(con, "SELECT MAX(ingested_at_utc) FROM normalized_records"),
            "capital_real_usd": 0.0,
            "ordenes_reales": 0,
            "modo": "investigacion_solo_lectura",
        }
    finally:
        con.close()

@app.get("/api/metricas")
def metricas():
    m = metricas_reales()
    if m.get("ok"):
        m["velas"] = m["total_velas"]      # doble contrato para el panel
        m["runs"] = m["total_runs"]
        m["cuarentena"] = m["total_cuarentena"]
    return m

@app.get("/api/salud")
def salud():
    return {"ok": True, "servicio": "zion-api", "ts": int(time.time())}

_cache = {"ts": 0, "datos": None}

@app.get("/api/puerta")
def puerta_estado():
    if time.time() - _cache["ts"] < 300 and _cache["datos"]:
        return _cache["datos"]
    try:
        out = subprocess.run([sys.executable, os.path.join(BASE, "backtest_v3.py")],
                             capture_output=True, text=True, timeout=180, cwd=BASE)
        datos = {"ok": out.returncode == 0, "evidencia": out.stdout[-4000:],
                 "error": out.stderr[-1000:]}
    except Exception as e:
        datos = {"ok": False, "error": str(e)}
    _cache.update(ts=time.time(), datos=datos)
    return datos

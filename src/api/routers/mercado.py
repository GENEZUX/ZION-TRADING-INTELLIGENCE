from fastapi import APIRouter
import sqlite3
from pathlib import Path

try:
    from src.analisis.voltex import ejecutar_bucle_voltex
except ImportError:
    ejecutar_bucle_voltex = None

router = APIRouter()
REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "data" / "zion.db"

def get_db():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn

@router.get("/api/mercado")
def get_mercado():
    conn = get_db()
    try:
        rows = conn.execute("SELECT asset_class, instrument_id, close as precio, event_time_utc FROM normalized_records WHERE norm_id IN (SELECT MAX(norm_id) FROM normalized_records GROUP BY instrument_id) ORDER BY asset_class").fetchall()
        return {"status": "success", "mercado": [dict(row) for row in rows]}
    finally:
        conn.close()

@router.get("/api/voltex/{instrument_id}")
def get_voltex(instrument_id: str):
    if not ejecutar_bucle_voltex:
        return {"error": "Motor Voltex no encontrado"}
    normalizado = instrument_id.replace("-", "/") if "/" not in instrument_id else instrument_id
    return ejecutar_bucle_voltex(normalizado)

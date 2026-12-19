import os
import uuid
import sqlite3
from datetime import datetime, timezone

import ccxt
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()
DB_PATH = "data/zion.db"

MAX_ORDEN_USD = 10.0
REAL_TRADING_ENABLED = os.getenv("ZION_REAL_TRADING", "false").lower() == "true"


class OrdenRealRequest(BaseModel):
    instrumento: str
    senal: str
    monto_usd: float
    confirmar: bool = False


def get_exchange():
    api_key = os.getenv("KRAKEN_API_KEY")
    secret = os.getenv("KRAKEN_API_SECRET")

    if not api_key or not secret:
        raise HTTPException(status_code=400, detail="Faltan KRAKEN_API_KEY o KRAKEN_API_SECRET")

    return ccxt.kraken({
        "apiKey": api_key,
        "secret": secret,
        "enableRateLimit": True,
    })


@router.post("/api/ejecutar/real")
def ejecutar_orden_real(req: OrdenRealRequest):
    if not REAL_TRADING_ENABLED:
        raise HTTPException(
            status_code=403,
            detail="Trading real desactivado. Configura ZION_REAL_TRADING=true para habilitarlo."
        )

    if not req.confirmar:
        raise HTTPException(
            status_code=400,
            detail="Debes enviar confirmar=true para ejecutar una orden real."
        )

    if req.senal.upper() not in ("BUY", "SELL"):
        raise HTTPException(status_code=400, detail="Señal inválida")

    if req.monto_usd <= 0 or req.monto_usd > MAX_ORDEN_USD:
        raise HTTPException(
            status_code=400,
            detail=f"El monto debe estar entre $1 y ${MAX_ORDEN_USD}."
        )

    exchange = get_exchange()
    exchange.load_markets()

    symbol = "BTC/USD" if req.instrumento.upper() in ("BTCUSD", "BTC-USD", "BTC/USD") else req.instrumento

    if symbol not in exchange.markets:
        raise HTTPException(status_code=400, detail=f"Instrumento no soportado: {symbol}")

    ticker = exchange.fetch_ticker(symbol)
    precio = ticker["last"]

    if not precio or precio <= 0:
        raise HTTPException(status_code=502, detail="No se pudo obtener precio real")

    cantidad = round(req.monto_usd / precio, 8)

    try:
        orden = exchange.create_order(
            symbol=symbol,
            type="market",
            side=req.senal.lower(),
            amount=cantidad,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Error del exchange: {e}")

    orden_id = f"real_{uuid.uuid4().hex[:12]}"
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ordenes_reales (
            orden_id TEXT PRIMARY KEY,
            exchange_order_id TEXT,
            instrumento TEXT,
            senal TEXT,
            monto_usd REAL,
            cantidad REAL,
            precio_entrada REAL,
            estado TEXT,
            creada_utc TEXT,
            resultado TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO ordenes_reales VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            orden_id,
            orden.get("id"),
            symbol,
            req.senal.upper(),
            req.monto_usd,
            cantidad,
            precio,
            "EJECUTADA",
            ahora,
            "Abierta",
        ),
    )
    conn.commit()
    conn.close()

    return {
        "status": "ejecutada",
        "orden_id": orden_id,
        "exchange_order_id": orden.get("id"),
        "exchange": "kraken",
        "instrumento": symbol,
        "senal": req.senal.upper(),
        "monto_usd": req.monto_usd,
        "cantidad": cantidad,
        "precio_entrada": precio,
        "advertencia": "Orden real. Revisa tu cuenta en Kraken antes de operar más.",
    }


@router.get("/api/ejecutar/ordenes-reales")
def listar_ordenes_reales():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    try:
        rows = conn.execute(
            "SELECT * FROM ordenes_reales ORDER BY creada_utc DESC LIMIT 50"
        ).fetchall()
        return {"total": len(rows), "ordenes": [dict(r) for r in rows]}
    finally:
        conn.close()
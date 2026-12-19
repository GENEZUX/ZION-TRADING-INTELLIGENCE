import sqlite3
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()
DB_PATH = "data/zion.db"


class OrdenRequest(BaseModel):
    instrumento: str
    senal: str
    monto_usd: float
    dry_run: bool = True


@router.post("/api/ejecutar/senal")
def ejecutar_senal(req: OrdenRequest):
    if req.senal.upper() not in ("BUY", "SELL"):
        return {"error": "Señal inválida"}

    if req.monto_usd <= 0 or req.monto_usd > 100:
        return {"error": "Monto debe estar entre $1 y $100 en modo inicial"}

    orden_id = f"orden_{uuid.uuid4().hex[:12]}"
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ordenes_simuladas (
            orden_id TEXT PRIMARY KEY,
            instrumento TEXT,
            senal TEXT,
            monto_usd REAL,
            estado TEXT,
            dry_run INTEGER,
            creada_utc TEXT,
            resultado TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO ordenes_simuladas VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            orden_id,
            req.instrumento,
            req.senal.upper(),
            req.monto_usd,
            "SIMULADA",
            int(req.dry_run),
            ahora,
            "Pendiente de cierre",
        ),
    )
    conn.commit()
    conn.close()

    return {
        "status": "aceptada",
        "orden_id": orden_id,
        "modo": "PAPER_TRADING" if req.dry_run else "REAL_NO_IMPLEMENTADO",
        "instrumento": req.instrumento,
        "senal": req.senal.upper(),
        "monto_usd": req.monto_usd,
        "mensaje": "Orden registrada para medir PnL. No se movio dinero real.",
    }

class CierreRequest(BaseModel):
    orden_id: str
    precio_salida: float


@router.post("/api/ejecutar/cerrar")
def cerrar_orden(req: CierreRequest):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    orden = conn.execute(
        "SELECT * FROM ordenes_simuladas WHERE orden_id = ?",
        (req.orden_id,),
    ).fetchone()

    if not orden:
        conn.close()
        return {"error": "Orden no encontrada"}

    if orden["estado"] != "SIMULADA":
        conn.close()
        return {"error": "La orden ya fue cerrada"}

    precio_entrada = 80327.40
    cantidad = orden["monto_usd"] / precio_entrada

    if orden["senal"] == "BUY":
        pnl = (req.precio_salida - precio_entrada) * cantidad
    else:
        pnl = (precio_entrada - req.precio_salida) * cantidad

    resultado = "WIN" if pnl > 0 else ("LOSS" if pnl < 0 else "NEUTRO")

    conn.execute(
        "UPDATE ordenes_simuladas SET estado = ?, resultado = ? WHERE orden_id = ?",
        ("CERRADA", f"PnL: {pnl:.2f} USD | {resultado}", req.orden_id),
    )
    conn.commit()
    conn.close()

    return {
        "status": "cerrada",
        "orden_id": req.orden_id,
        "senal": orden["senal"],
        "precio_entrada": precio_entrada,
        "precio_salida": req.precio_salida,
        "pnl_usd": round(pnl, 2),
        "resultado": resultado,
    }

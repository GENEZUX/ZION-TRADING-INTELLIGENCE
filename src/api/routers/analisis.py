from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3

from fastapi import APIRouter


router = APIRouter()
REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "data" / "zion.db"

INSTRUMENTO = "BTC/USD"
MINIMO_VELAS = 15
LIMITE_VELAS = 50


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _intervalo_segundos(intervalo: str) -> int:
    match = re.fullmatch(r"(\d+)([mhd])", intervalo or "")
    if not match:
        return 300

    cantidad = int(match.group(1))
    factor = {"m": 60, "h": 3600, "d": 86400}[match.group(2)]
    return cantidad * factor


def _umbral_frescura(intervalo: str) -> int:
    # Tres intervalos de tolerancia, con un mínimo de cinco minutos.
    return max(300, _intervalo_segundos(intervalo) * 3)


@router.get("/api/analisis")
def get_analisis():
    if not DB_PATH.exists():
        return {
            "status": "error",
            "error": "Base de datos no encontrada",
        }

    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row

    try:
        serie = conn.execute(
            """
            SELECT
                source_id,
                interval,
                MAX(event_time_utc) AS ultimo_evento,
                COUNT(*) AS total
            FROM normalized_records
            WHERE instrument_id = ?
              AND quality_status = 'ok'
              AND close IS NOT NULL
            GROUP BY source_id, interval
            HAVING COUNT(*) >= ?
            ORDER BY ultimo_evento DESC
            LIMIT 1
            """,
            (INSTRUMENTO, MINIMO_VELAS),
        ).fetchone()

        if serie is None:
            return {
                "status": "insufficient_data",
                "instrument": INSTRUMENTO,
                "minimo": MINIMO_VELAS,
            }

        rows = conn.execute(
            """
            SELECT event_time_utc, close
            FROM normalized_records
            WHERE source_id = ?
              AND instrument_id = ?
              AND interval = ?
              AND quality_status = 'ok'
              AND close IS NOT NULL
            ORDER BY event_time_utc DESC
            LIMIT ?
            """,
            (
                serie["source_id"],
                INSTRUMENTO,
                serie["interval"],
                LIMITE_VELAS,
            ),
        ).fetchall()
    finally:
        conn.close()

    if len(rows) < MINIMO_VELAS:
        return {
            "status": "insufficient_data",
            "instrument": INSTRUMENTO,
            "velas": len(rows),
            "minimo": MINIMO_VELAS,
        }

    latest = rows[0]
    chronological = list(reversed(rows))
    closes = [float(row["close"]) for row in chronological]

    deltas = [
        closes[index] - closes[index - 1]
        for index in range(1, len(closes))
    ]
    gains = [max(delta, 0.0) for delta in deltas[-14:]]
    losses = [max(-delta, 0.0) for delta in deltas[-14:]]

    avg_gain = sum(gains) / 14
    avg_loss = sum(losses) / 14
    rsi = 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)

    signal_calculada = "BUY" if rsi < 30 else ("SELL" if rsi > 70 else "HOLD")

    event_time = _parse_utc(latest["event_time_utc"])
    edad_segundos = max(
        0,
        int((datetime.now(timezone.utc) - event_time).total_seconds()),
    )
    umbral = _umbral_frescura(serie["interval"])
    datos_frescos = edad_segundos <= umbral

    return {
        "status": "success" if datos_frescos else "stale",
        "instrument": INSTRUMENTO,
        "fuente": serie["source_id"],
        "intervalo": serie["interval"],
        "rsi": round(rsi, 2),
        "senal": signal_calculada if datos_frescos else "NO_DISPONIBLE",
        "precio": float(latest["close"]),
        "event_time_utc": latest["event_time_utc"],
        "edad_datos_segundos": edad_segundos,
        "umbral_frescura_segundos": umbral,
        "datos_frescos": datos_frescos,
        "velas_usadas": len(closes),
    }

import sqlite3
import math
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = REPO_ROOT / "data" / "zion.db"

def ejecutar_bucle_voltex(instrument_id: str):
    """Bucle Voltex-1: A → B → C → D → Señal con huella de auditoría"""
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    
    # Etapa A: Leer datos del activo
    rows = conn.execute("""
        SELECT event_time_utc, close 
        FROM normalized_records 
        WHERE instrument_id = ? AND quality_status = 'ok'
        ORDER BY event_time_utc DESC LIMIT 30
    """, (instrument_id,)).fetchall()
    
    if len(rows) < 5:
        conn.close()
        return {"error": "Datos insuficientes para analizar"}
    
    # Etapa B: Cálculos
    precios = [r["close"] for r in reversed(rows)]
    tiempos = [r["event_time_utc"] for r in reversed(rows)]
    precio_actual = precios[-1]
    precio_anterior = precios[-2]
    cambio = (precio_actual - precio_anterior) / precio_anterior if precio_anterior != 0 else 0
    
    # Etapa C: Tendencia y volatilidad
    retornos = [(precios[i] - precios[i-1])/precios[i-1] for i in range(1, len(precios)) if precios[i-1] != 0]
    media = sum(retornos)/len(retornos) if retornos else 0
    volatilidad = math.sqrt(sum((r - media)**2 for r in retornos)/len(retornos)) if retornos else 0
    
    # Etapa D: Decisión
    if cambio > 0.001 and volatilidad < 0.02:
        señal = "COMPRA"
    elif cambio < -0.001:
        señal = "VENTA"
    else:
        señal = "ESPERA"
    
    conn.close()
    
    return {
        "motor": "Voltex-1",
        "instrumento": instrument_id,
        "precio_actual": round(precio_actual, 4),
        "cambio_reciente_pct": round(cambio * 100, 4),
        "volatilidad": round(volatilidad * 100, 4),
        "señal": señal,
        "confianza": "alta" if señal != "ESPERA" else "neutral",
        "huella_utc": tiempos[-1]
    }

import time
import subprocess
import sys
from datetime import datetime

# --- CONFIGURACION DEL MODO DIOS ---
INTERVALO_SEGUNDOS = 60
PYTHON = "py"
ARG = "-3.12"

def log(msg):
    ahora = datetime.now().strftime("%H:%M:%S")
    print(f"[{ahora}] {msg}")

def ejecutar_script(nombre, ruta, extra_args=None):
    log(f"Ejecutando {nombre}...")
    cmd = [PYTHON, ARG, ruta] + (extra_args or [])
    try:
        resultado = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if resultado.returncode == 0:
            log(f"OK {nombre} completado.")
        else:
            log(f"AVISO {nombre} termino con advertencias.")
            if resultado.stderr:
                print(resultado.stderr)
    except Exception as e:
        log(f"ERROR critico en {nombre}: {e}")

if __name__ == "__main__":
    print("==================================================")
    print(" ZION BEAST - MODO AUTONOMO (GODZILLA)")
    print("==================================================")
    print(f"Intervalo de actualizacion: {INTERVALO_SEGUNDOS} segundos.")
    print("Presiona Ctrl+C para detener el bucle de forma segura.")
    print("==================================================\n")

    try:
        while True:
            log("--- INICIANDO CICLO DE INGESTA GLOBAL ---")

            # 1. Ingesta Global (Kraken, Yahoo, HKMA)
            ejecutar_script("Godzilla Global", "godzilla_feed.py")
            ejecutar_script("Binance", "src/ingest/binance_public.py")

            # 2. Normalizar huerfanos (Kraken OHLCV -> normalized_records)
            ejecutar_script("Normalizador", "normalize_orphans.py", extra_args=["--apply"])

            log(f"--- CICLO COMPLETADO. Esperando {INTERVALO_SEGUNDOS}s ---\n")
            time.sleep(INTERVALO_SEGUNDOS)

    except KeyboardInterrupt:
        print("\n\nDetencion manual detectada. Bucle detenido.")
        sys.exit(0)

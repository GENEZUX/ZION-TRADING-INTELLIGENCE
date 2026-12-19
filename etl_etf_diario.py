import subprocess
import os
import sys
from datetime import datetime

PYTHON_EXE = r"C:\Python315\python.exe"
RUTA_PROYECTO = r"G:\SAION\ZION-TRADING-INTELLIGENCE"
SITE_PACKAGES = r"C:\Users\josee\AppData\Roaming\Python\Python315\site-packages"

env = os.environ.copy()
env["PYTHONPATH"] = RUTA_PROYECTO + ";" + SITE_PACKAGES

def run_ingesta():
    print(f"[{datetime.now()}] Iniciando ingesta diaria de ETF...")
    try:
        script_path = os.path.join(RUTA_PROYECTO, "src", "ingest", "etf_farside.py")
        if not os.path.exists(script_path):
            print(f"⚠️ No se encontró: {script_path}")
            return
        subprocess.run([PYTHON_EXE, script_path], check=True, env=env, cwd=RUTA_PROYECTO)

        # --- Fetch fresco de perpetuos desde Binance (falla suave) ---
        print(f"[{datetime.now()}] Actualizando snapshot de perpetuos (Binance)...")
        script_fetcher = os.path.join(RUTA_PROYECTO, "src", "ingest", "perp_snapshot.py")
        if os.path.exists(script_fetcher):
            try:
                rc = subprocess.run(
                    [PYTHON_EXE, script_fetcher],
                    check=False,
                    env=env,
                    cwd=RUTA_PROYECTO,
                    timeout=120,
                ).returncode
                if rc == 0:
                    print(f"[{datetime.now()}] Snapshot de perpetuos actualizado.")
                else:
                    print(f"[{datetime.now()}] WARN: fetcher de perpetuos salio con rc={rc}. "
                          f"Se usara el snapshot mas reciente disponible.")
            except subprocess.TimeoutExpired:
                print(f"[{datetime.now()}] WARN: fetcher de perpetuos excedio 120s.")
            except Exception as e:
                print(f"[{datetime.now()}] WARN: fetcher de perpetuos fallo: {e}")
        else:
            print(f"[{datetime.now()}] WARN: no se encontro {script_fetcher}")

        print(f"[{datetime.now()}] Corriendo scan de funding (perp_funding)...")
        script_funding = os.path.join(RUTA_PROYECTO, "run_funding_scan.py")
        if os.path.exists(script_funding):
            try:
                subprocess.run(
                    [PYTHON_EXE, script_funding],
                    check=False,
                    env=env,
                    cwd=RUTA_PROYECTO,
                    timeout=180,
                )
                print(f"[{datetime.now()}] ✅ Funding scan completado.")
            except subprocess.TimeoutExpired:
                print(f"⚠️ Funding scan excedió 3 minutos. Se omite esta corrida.")
            except Exception as e:
                print(f"⚠️ Funding scan falló (no crítico): {e}")
        else:
            print(f"⚠️ No se encontró {script_funding}. Se omite el paso de funding.")

        print(f"[{datetime.now()}] Regenerando panel HTML...")
        script_html = os.path.join(RUTA_PROYECTO, "generar_web.py")
        if os.path.exists(script_html):
            subprocess.run([PYTHON_EXE, script_html], check=True, env=env, cwd=RUTA_PROYECTO)

        print(f"[{datetime.now()}] ✅ Ingesta y actualización completadas con éxito.")
    except subprocess.CalledProcessError as e:
        print(f"❌ Error ejecutando subproceso: {e}")
    except Exception as e:
        print(f"❌ Error inesperado: {e}")

if __name__ == "__main__":
    run_ingesta()

"""
Descarga los flujos diarios de los ETFs de Bitcoin desde Farside Investors
y los guarda en la tabla etf_flows de zion.db.
"""
import os
import re
import sqlite3
import sys
from datetime import datetime

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError as e:
    print(f"❌ Falta una dependencia: {e}")
    print("   Instala con: pip install requests beautifulsoup4")
    sys.exit(1)

FARSIDE_URL = "https://farside.co.uk/bitcoin-etf-flow-all-data/"
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "zion.db")


def descargar_html():
    print("📡 Descargando datos de Farside...")
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ZION-Bot/1.0"}
    r = requests.get(FARSIDE_URL, headers=headers, timeout=30)
    r.raise_for_status()
    return r.text


def parsear_tabla(html):
    soup = BeautifulSoup(html, 'html.parser')
    tabla = soup.find('table', class_='etf')
    if not tabla:
        print("⚠️ No se encontró la tabla con class='etf'.")
        return []

    thead = tabla.find('thead')
    if not thead:
        print("⚠️ No hay thead.")
        return []

    todos = []
    for span in thead.find_all('span', class_='tabletext'):
        t = span.get_text(strip=True)
        if t:
            todos.append(t)

    # Excluir 'Date' y 'Total'
    tickers = [t for t in todos if t not in ('Date', 'Total', '')]
    print(f"📋 Tickers reales: {tickers}")
    if not tickers:
        return []

    tbody = tabla.find('tbody')
    if not tbody:
        print("⚠️ No hay tbody.")
        return []

    meses = {'Jan': '01', 'Feb': '02', 'Mar': '03', 'Apr': '04', 'May': '05', 'Jun': '06',
             'Jul': '07', 'Aug': '08', 'Sep': '09', 'Oct': '10', 'Nov': '11', 'Dec': '12'}

    registros = []
    filas_ok = 0
    filas_rotas = 0
    for fila in tbody.find_all('tr'):
        celdas = fila.find_all('td')
        # Descartar filas corruptas (más de 20 celdas = HTML mal cerrado)
        if len(celdas) < 2 or len(celdas) > 20:
            if len(celdas) > 20:
                filas_rotas += 1
            continue

        fecha_txt = celdas[0].get_text(strip=True)
        m = re.match(r'(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})', fecha_txt)
        if not m:
            continue
        mes = meses.get(m.group(2), '01')
        fecha_iso = f"{m.group(3)}-{mes}-{m.group(1).zfill(2)}"

        for i, ticker in enumerate(tickers):
            idx = i + 1
            if idx >= len(celdas):
                break
            valor_txt = celdas[idx].get_text(strip=True).replace(",", "").replace("$", "").strip()
            if valor_txt in ("", "-", "—", "N/A"):
                continue
            # Convert accounting parentheses: (95.1) -> -95.1
            if valor_txt.startswith('(') and valor_txt.endswith(')'):
                valor_txt = '-' + valor_txt[1:-1].strip()
            try:
                inflow = float(valor_txt)
                registros.append((ticker, fecha_iso, inflow))
            except ValueError:
                continue
        filas_ok += 1

    print(f"✅ Filas procesadas: {filas_ok} | Filas corruptas descartadas: {filas_rotas}")
    print(f"📊 Total registros a insertar: {len(registros)}")
    return registros


def guardar_en_db(registros):
    print(f"💾 Guardando {len(registros)} registros en {DB_PATH}...")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    insertados = 0
    for ticker, fecha, inflow in registros:
        try:
            cur.execute("""
                INSERT OR REPLACE INTO etf_flows (ticker, date, inflow_millions, source)
                VALUES (?, ?, ?, 'farside')
            """, (ticker, fecha, inflow))
            insertados += 1
        except Exception as e:
            print(f"  ⚠️ Error insertando {ticker} {fecha}: {e}")
    conn.commit()
    conn.close()
    print(f"✅ {insertados} registros insertados/actualizados.")


def main():
    print(f"[{datetime.now()}] Iniciando ingesta de flujos ETF desde Farside...")
    try:
        html = descargar_html()
        registros = parsear_tabla(html)
        if not registros:
            print("⚠️ No se extrajeron registros. Revisa el HTML descargado.")
            return
        guardar_en_db(registros)
        print(f"[{datetime.now()}] ✅ Ingesta completada.")
    except Exception as e:
        print(f"❌ Error: {e}")


if __name__ == "__main__":
    main()

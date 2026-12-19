import sqlite3
from datetime import datetime
import os

DB_PATH = "zion.db"

def registrar_compra_simulada(symbol="ETH", quantity=1.5, price=3200.0):
    if not os.path.exists(DB_PATH):
        print(f"❌ No se encontró la base de datos en {DB_PATH}.")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cartera (
            symbol TEXT PRIMARY KEY,
            quantity REAL,
            avg_price REAL,
            ultima_actualizacion TEXT
        )
    """)

    cursor.execute("SELECT quantity, avg_price FROM cartera WHERE symbol = ?", (symbol,))
    row = cursor.fetchone()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if row:
        current_qty, current_avg = row
        nuevo_qty = current_qty + quantity
        nuevo_avg = ((current_qty * current_avg) + (quantity * price)) / nuevo_qty
        cursor.execute("UPDATE cartera SET quantity = ?, avg_price = ?, ultima_actualizacion = ? WHERE symbol = ?", (nuevo_qty, nuevo_avg, now, symbol))
        print(f"🔄 Activo {symbol} actualizado: Cantidad = {nuevo_qty}, Promedio = ${nuevo_avg}")
    else:
        cursor.execute("INSERT INTO cartera (symbol, quantity, avg_price, ultima_actualizacion) VALUES (?, ?, ?, ?)", (symbol, quantity, price, now))
        print(f"✅ ¡Compra registrada! {quantity} {symbol} a ${price} USD.")

    conn.commit()
    conn.close()

if __name__ == "__main__":
    registrar_compra_simulada(symbol="ETH", quantity=1.5, price=3200.0)

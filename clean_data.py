import sqlite3
c = sqlite3.connect("data/zion.db")
n = c.execute("DELETE FROM normalized_records WHERE instrument_id LIKE ? OR instrument_id LIKE ?", ("HK_%", "US_GDP%")).rowcount
c.commit()
c.close()
print(f"Borrados {n} registros no-OHLC")

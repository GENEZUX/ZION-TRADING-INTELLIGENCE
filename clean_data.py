import sqlite3
c = sqlite3.connect("data/zion.db")
c.execute("PRAGMA foreign_keys = ON")
n_norm = c.execute("DELETE FROM normalized_records WHERE instrument_id LIKE ? OR instrument_id LIKE ?", ("HK_%", "US_GDP%")).rowcount
n_raw = c.execute("DELETE FROM raw_records WHERE source_id = ? OR raw_payload LIKE ?", ("hkma", "%HK_GDP%")).rowcount
c.commit()
c.close()
print(f"Borrados {n_norm} normalized + {n_raw} raw (sin crear huerfanos nuevos)")

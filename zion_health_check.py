#!/usr/bin/env python3
"""ZION HealthCheck - Read Only"""
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent / "data" / "zion.db"

def main():
    print("=== ZION HEALTHCHECK ===")
    print(f"DB: {DB}")
    if not DB.is_file():
        print("ERROR: Base de datos no encontrada")
        return 1
    conn = sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)
    try:
        print("Integridad:", conn.execute("PRAGMA quick_check").fetchone()[0])
        print("Raw records:", conn.execute("SELECT COUNT(*) FROM raw_records").fetchone()[0])
        print("Normalized:", conn.execute("SELECT COUNT(*) FROM normalized_records").fetchone()[0])
        huerfanos = conn.execute("SELECT COUNT(*) FROM raw_records r LEFT JOIN normalized_records n ON n.raw_id = r.raw_id WHERE n.raw_id IS NULL").fetchone()[0]
        print("Huerfanos:", huerfanos)
    finally:
        conn.close()
    print("=== FIN ===")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

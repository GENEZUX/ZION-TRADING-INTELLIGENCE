"""Tests de integridad de la DB: FK, basura, huérfanos."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "zion.db"


def _db():
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def test_integridad_ok():
    conn = _db()
    try:
        r = conn.execute("PRAGMA integrity_check").fetchone()[0]
        assert r == "ok", f"Integridad: {r}"
    finally:
        conn.close()


def test_sin_violaciones_fk():
    conn = sqlite3.connect(str(DB_PATH))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        rows = conn.execute("PRAGMA foreign_key_check").fetchall()
        violations = [r for r in rows if r[0] != "evidence_log"]  # ignorar evidence_log (tabla histórica)
        assert len(violations) == 0, f"Violaciones FK (fuera de evidence_log): {len(violations)}"
    finally:
        conn.close()


def test_sin_normalized_huerfanos():
    conn = _db()
    try:
        n = conn.execute("SELECT COUNT(*) FROM normalized_records n LEFT JOIN raw_records r ON n.raw_id = r.raw_id WHERE r.raw_id IS NULL").fetchone()[0]
        assert n == 0, f"Normalized sin raw: {n}"
    finally:
        conn.close()


def test_sin_basura_ohlc_cero():
    conn = _db()
    try:
        n = conn.execute("SELECT COUNT(*) FROM normalized_records WHERE quality_status = \"ok\" AND open = 0 AND high = 0 AND low = 0 AND close = 0").fetchone()[0]
        assert n == 0, f"OHLC=0 con quality=ok: {n}"
    finally:
        conn.close()


def test_huerfanos_estables():
    conn = _db()
    try:
        n = conn.execute("SELECT COUNT(*) FROM raw_records r LEFT JOIN normalized_records n ON n.raw_id = r.raw_id WHERE n.raw_id IS NULL").fetchone()[0]
        assert n < 200, f"Huérfanos inesperadamente altos: {n}"
    finally:
        conn.close()

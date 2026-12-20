import base64
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ZION_DB = Path(r"G:\SAION\ZION-TRADING-INTELLIGENCE\data\zion.db")
GATE_DB = Path(r"C:\Users\josee\ZION_ENGINEERING_LAB\EXECUTION_GATE\zion_ledger.db")
BACKUP_DIR = Path(r"G:\SAION\ZION-TRADING-INTELLIGENCE\logs")
JSON_REPORT = BACKUP_DIR / "guardian_status.json"
TXT_REPORT = Path.home() / "zion_data_guardian_reporte.txt"
NODE_PID_PATH = Path(r"G:\CICI SOFÍA BARBOSA ❤️ MI ESPOSA - Dola_files\NethereumFull\node.pid")
MAX_ETF_AGE_HOURS = 24.0


def sha256_file(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_ts_utc(ts_str: str | None) -> datetime | None:
    if not ts_str or not isinstance(ts_str, str):
        return None
    s = ts_str.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
            try:
                return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


def check_db(path: Path) -> dict:
    info = {
        "path": str(path),
        "exists": path.exists(),
        "size_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": sha256_file(path),
        "integrity_check": None,
        "tables": {},
    }
    if not path.exists():
        return info

    con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        ic = con.execute("PRAGMA integrity_check").fetchone()
        info["integrity_check"] = ic[0] if ic else "UNKNOWN"
        tables = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        for t in tables:
            cnt = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            info["tables"][t] = cnt
    finally:
        con.close()
    return info


def check_etf_freshness(path: Path, now_utc: datetime) -> dict:
    res = {
        "max_ingested_at": None,
        "age_hours": None,
        "stale": True,
        "alert": None,
    }
    if not path.exists():
        res["alert"] = "ALERTA: zion.db no existe."
        return res

    con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        cols = [c[1] for c in con.execute("PRAGMA table_info(etf_flows)").fetchall()]
        if "ingested_at" not in cols:
            res["alert"] = "ALERTA: columna ingested_at no encontrada en etf_flows."
            return res
        row = con.execute("SELECT MAX(ingested_at) FROM etf_flows").fetchone()
        last_ts = row[0] if row else None
        res["max_ingested_at"] = last_ts
        dt = parse_ts_utc(last_ts)
        if dt is None:
            res["alert"] = f"ALERTA: no se pudo parsear MAX(ingested_at)={last_ts!r}."
            return res
        age_h = round((now_utc - dt).total_seconds() / 3600.0, 2)
        res["age_hours"] = age_h
        if age_h > MAX_ETF_AGE_HOURS:
            res["stale"] = True
            res["alert"] = f"ALERTA: etf_flows tiene {age_h}h desde la última ingesta (límite: {MAX_ETF_AGE_HOURS}h)."
        else:
            res["stale"] = False
    finally:
        con.close()
    return res


def make_backup(src: Path, dest_dir: Path) -> dict:
    dest_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dst = dest_dir / f"zion_guardian_backup_{ts}.db"

    src_con = sqlite3.connect(f"{src.as_uri()}?mode=ro", uri=True, timeout=10)
    dst_con = sqlite3.connect(str(dst))
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()

    size = dst.stat().st_size if dst.exists() else 0
    return {
        "ok": dst.exists() and size > 0,
        "backup_path": str(dst),
        "size_bytes": size,
        "sha256": sha256_file(dst),
    }


def check_env_and_pid() -> dict:
    sec = os.environ.get("KRAKEN_API_SECRET", "").strip()
    key = os.environ.get("KRAKEN_API_KEY", "").strip()
    if not key or not sec:
        kraken_state = "MISSING"
    elif len(sec) % 4 != 0:
        kraken_state = "INVALID_BASE64_PADDING"
    else:
        try:
            base64.b64decode(sec, validate=True)
            kraken_state = "VALID_BASE64_FORMAT"
        except Exception:
            kraken_state = "INVALID_BASE64"

    pid_exists = NODE_PID_PATH.exists()
    pid_val = NODE_PID_PATH.read_text(encoding="utf-8", errors="ignore").strip() if pid_exists else None

    return {
        "kraken_api_key_set": bool(key),
        "kraken_secret_format": kraken_state,
        "fossil_node_pid_present": pid_exists,
        "fossil_node_pid_value": pid_val,
    }


def main() -> None:
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()

    zion_info = check_db(ZION_DB)
    gate_info = check_db(GATE_DB)
    etf_freshness = check_etf_freshness(ZION_DB, now_dt)
    env_info = check_env_and_pid()

    alerts = []
    if zion_info["exists"] and zion_info["integrity_check"] != "ok":
        alerts.append(f"ALERTA: integridad de zion.db = {zion_info['integrity_check']}")
    if gate_info["exists"] and gate_info["integrity_check"] != "ok":
        alerts.append(f"ALERTA: integridad de zion_ledger.db = {gate_info['integrity_check']}")
    if etf_freshness["alert"]:
        alerts.append(etf_freshness["alert"])

    backup_info = None
    if ZION_DB.exists():
        try:
            backup_info = make_backup(ZION_DB, BACKUP_DIR)
            if not backup_info["ok"]:
                alerts.append("ALERTA: respaldo SQLite vacío o inexistente.")
        except Exception as exc:
            backup_info = {"ok": False, "error": str(exc)}
            alerts.append(f"ALERTA: fallo al crear respaldo SQLite: {exc}")
    else:
        alerts.append("ALERTA: no se pudo respaldar porque zion.db no existe.")

    if env_info["fossil_node_pid_present"]:
        alerts.append(f"AVISO: existe node.pid residual ({env_info['fossil_node_pid_value']}).")
    if env_info["kraken_secret_format"] not in ("VALID_BASE64_FORMAT", "MISSING"):
        alerts.append(f"AVISO: KRAKEN_API_SECRET reporta {env_info['kraken_secret_format']}.")

    report = {
        "checked_at_utc": now_iso,
        "alerts": alerts,
        "etf_freshness": etf_freshness,
        "zion_db": zion_info,
        "gate_db": gate_info,
        "latest_backup": backup_info,
        "environment": env_info,
    }

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    JSON_REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        "=== ZION DATA GUARDIAN ===",
        f"UTC: {now_iso}",
        f"ZION.DB: integrity={zion_info['integrity_check']} | sha256={zion_info['sha256']}",
        f"GATE.DB: integrity={gate_info['integrity_check']} | sha256={gate_info['sha256']}",
        f"ETF_INGESTA: max={etf_freshness['max_ingested_at']} | age_hours={etf_freshness['age_hours']} | stale={etf_freshness['stale']}",
        f"BACKUP: {backup_info}",
        f"ENV: {env_info}",
        f"ALERTS ({len(alerts)}):",
    ] + [f"  - {a}" for a in alerts]

    txt_out = "\n".join(lines) + "\n"
    TXT_REPORT.write_text(txt_out, encoding="utf-8")
    print(txt_out, end="")
    print(f"[JSON] {JSON_REPORT}")
    print(f"[TXT]  {TXT_REPORT}")


if __name__ == "__main__":
    main()

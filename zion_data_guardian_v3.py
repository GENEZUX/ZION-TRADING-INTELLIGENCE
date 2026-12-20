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
JSON_REPORT = BACKUP_DIR / "guardian_v3_status.json"
TXT_REPORT = Path.home() / "zion_data_guardian_reporte.txt"
NODE_PID_PATH = Path(r"G:\CICI SOFÍA BARBOSA ❤️ MI ESPOSA - Dola_files\NethereumFull\node.pid")

MAX_ETF_AGE_HOURS = 24.0
NEGATIVE_FLOW_THRESHOLD_M = -50.0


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


def check_etf_flows(path: Path, now_utc: datetime) -> dict:
    res = {
        "max_ingested_at": None,
        "age_hours": None,
        "stale": True,
        "latest_date": None,
        "latest_total_millions": None,
        "ibit_present": False,
        "ibit_millions": None,
        "partial_day_ibit_suspected": False,
        "negative_flow_alert": False,
        "alerts": [],
    }
    if not path.exists():
        res["alerts"].append("ALERTA: zion.db no existe.")
        return res

    con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        cols = [c[1] for c in con.execute("PRAGMA table_info(etf_flows)").fetchall()]
        if "ingested_at" in cols:
            last_ts = con.execute("SELECT MAX(ingested_at) FROM etf_flows").fetchone()[0]
            res["max_ingested_at"] = last_ts
            dt = parse_ts_utc(last_ts)
            if dt is None:
                res["alerts"].append(f"ALERTA: no se pudo parsear MAX(ingested_at)={last_ts!r}.")
            else:
                age_h = round((now_utc - dt).total_seconds() / 3600.0, 2)
                res["age_hours"] = age_h
                res["stale"] = age_h > MAX_ETF_AGE_HOURS
                if res["stale"]:
                    res["alerts"].append(
                        f"ALERTA: etf_flows tiene {age_h}h desde la última ingesta (límite: {MAX_ETF_AGE_HOURS}h)."
                    )

        latest_row = con.execute(
            "SELECT date, SUM(inflow_millions) FROM etf_flows GROUP BY date ORDER BY date DESC LIMIT 1"
        ).fetchone()
        if latest_row and latest_row[0] is not None:
            latest_date, latest_tot = latest_row[0], float(latest_row[1] or 0.0)
            res["latest_date"] = latest_date
            res["latest_total_millions"] = round(latest_tot, 2)

            if latest_tot < NEGATIVE_FLOW_THRESHOLD_M:
                res["negative_flow_alert"] = True
                res["alerts"].append(
                    f"ALERTA_FLUJO_NEGATIVO: ETF {latest_date} en {latest_tot:+.2f}M (por debajo de {NEGATIVE_FLOW_THRESHOLD_M:+.1f}M)."
                )

            ibit_rows = con.execute(
                "SELECT inflow_millions FROM etf_flows WHERE date=? AND UPPER(ticker)='IBIT'",
                (latest_date,),
            ).fetchall()
            if not ibit_rows:
                res["ibit_present"] = False
                res["ibit_millions"] = 0.0
                res["partial_day_ibit_suspected"] = True
                res["alerts"].append(
                    f"ALERTA_DIA_PARCIAL: {latest_date} no tiene fila de IBIT (total {latest_tot:+.2f}M puede ser parcial)."
                )
            else:
                ibit_val = float(ibit_rows[0][0] or 0.0)
                res["ibit_present"] = True
                res["ibit_millions"] = round(ibit_val, 2)
                if ibit_val == 0.0:
                    res["partial_day_ibit_suspected"] = True
                    res["alerts"].append(
                        f"ALERTA_DIA_PARCIAL: {latest_date} reporta IBIT en +0.00M (posible dato tardío o día parcial)."
                    )
    finally:
        con.close()
    return res


def check_ledger_deletions(path: Path) -> dict:
    res = {
        "exists": path.exists(),
        "tables": {},
        "alerts": [],
    }
    if not path.exists():
        return res

    con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=10)
    try:
        seq_map = {}
        has_seq = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'"
        ).fetchone()
        if has_seq:
            for name, seq_val in con.execute("SELECT name, seq FROM sqlite_sequence").fetchall():
                seq_map[name] = seq_val

        for tbl in ("ledger", "proposals"):
            exists_tbl = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
            ).fetchone()
            if not exists_tbl:
                continue
            row_cnt, max_id, min_id = con.execute(
                f'SELECT COUNT(*), COALESCE(MAX(id), 0), COALESCE(MIN(id), 0) FROM "{tbl}"'
            ).fetchone()
            seq_val = seq_map.get(tbl, max_id)
            expected_span = (max_id - min_id + 1) if row_cnt > 0 else 0
            missing_by_seq = max(0, int(seq_val) - int(row_cnt))
            missing_by_span = max(0, int(expected_span) - int(row_cnt))

            res["tables"][tbl] = {
                "rows": int(row_cnt),
                "min_id": int(min_id),
                "max_id": int(max_id),
                "sequence_seq": int(seq_val),
                "missing_vs_seq": missing_by_seq,
                "missing_vs_id_span": missing_by_span,
            }
            if missing_by_seq > 0 or missing_by_span > 0:
                res["alerts"].append(
                    f"ALERTA_BORRADO_LEDGER [{tbl}]: rows={row_cnt}, max_id={max_id}, seq={seq_val}, faltantes_vs_seq={missing_by_seq}, huecos_id={missing_by_span}."
                )
    finally:
        con.close()
    return res


def make_backup(src: Path, dest_dir: Path) -> dict:
    dest_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dst = dest_dir / f"zion_guardian_v3_backup_{ts}.db"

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
    etf_info = check_etf_flows(ZION_DB, now_dt)
    ledger_info = check_ledger_deletions(GATE_DB)
    env_info = check_env_and_pid()

    alerts = []
    if zion_info["exists"] and zion_info["integrity_check"] != "ok":
        alerts.append(f"ALERTA: integridad de zion.db = {zion_info['integrity_check']}")
    if gate_info["exists"] and gate_info["integrity_check"] != "ok":
        alerts.append(f"ALERTA: integridad de zion_ledger.db = {gate_info['integrity_check']}")

    alerts.extend(etf_info["alerts"])
    alerts.extend(ledger_info["alerts"])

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
        "version": "v3",
        "checked_at_utc": now_iso,
        "alerts": alerts,
        "etf_flows_check": etf_info,
        "ledger_deletion_check": ledger_info,
        "zion_db": zion_info,
        "gate_db": gate_info,
        "latest_backup": backup_info,
        "environment": env_info,
    }

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    JSON_REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        "=== ZION DATA GUARDIAN v3 ===",
        f"UTC: {now_iso}",
        f"ZION.DB: integrity={zion_info['integrity_check']} | sha256={zion_info['sha256']}",
        f"GATE.DB: integrity={gate_info['integrity_check']} | sha256={gate_info['sha256']}",
        f"ETF_FRESHNESS: max_ingested={etf_info['max_ingested_at']} | age_hours={etf_info['age_hours']} | stale={etf_info['stale']}",
        f"ETF_FLOWS: date={etf_info['latest_date']} | total={etf_info['latest_total_millions']}M | ibit_present={etf_info['ibit_present']} | ibit={etf_info['ibit_millions']}M | partial_suspected={etf_info['partial_day_ibit_suspected']}",
        f"LEDGER_DELETIONS: {ledger_info['tables']}",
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

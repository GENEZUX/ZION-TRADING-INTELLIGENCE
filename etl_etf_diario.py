import argparse
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PYTHON_EXE = r"C:\Python315\python.exe"
RUTA_PROYECTO = r"G:\SAION\ZION-TRADING-INTELLIGENCE"
SITE_PACKAGES = r"C:\Users\josee\AppData\Roaming\Python\Python315\site-packages"
DB_PATH = Path(RUTA_PROYECTO) / "data" / "zion.db"
LOGS_DIR = Path(RUTA_PROYECTO) / "logs"
STATUS_PATH = Path(RUTA_PROYECTO) / "data" / "last_etl_status.json"
MAX_PERP_AGE_HOURS = 24.0

_TELEGRAM_KEYS = frozenset({"TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"})

env = os.environ.copy()
env["PYTHONPATH"] = RUTA_PROYECTO + ";" + SITE_PACKAGES


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _log(msg: str, log_fp=None) -> None:
    line = f"[{_utc_now().strftime('%Y-%m-%dT%H:%M:%SZ')}] {msg}"
    print(line, flush=True)
    if log_fp is not None:
        log_fp.write(line + "\n")
        log_fp.flush()


def _load_telegram_env() -> dict[str, str]:
    """Lee solo TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID desde .env (sin exponer otras claves)."""
    found = {k: os.environ[k].strip() for k in _TELEGRAM_KEYS if os.environ.get(k, "").strip()}
    env_file = Path(RUTA_PROYECTO) / ".env"
    if not env_file.is_file():
        return found
    for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k in _TELEGRAM_KEYS and k not in found:
            val = v.strip().strip('"').strip("'")
            if val:
                found[k] = val
    return found


def _send_telegram_alert(text: str, log_fp=None) -> bool:
    creds = _load_telegram_env()
    token = creds.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = creds.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        _log("INFO: Telegram no configurado (falta TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID); alerta queda solo en log.", log_fp)
        return False
    try:
        import requests
    except ImportError:
        _log("WARN: requests no instalado; no se pudo enviar alerta a Telegram.", log_fp)
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            timeout=15,
        )
        if r.status_code == 200:
            _log("OK: alerta enviada a Telegram.", log_fp)
            return True
        _log(f"WARN: Telegram respondio HTTP {r.status_code}: {r.text[:200]}", log_fp)
        return False
    except Exception as exc:
        _log(f"WARN: error enviando alerta a Telegram: {exc}", log_fp)
        return False


def check_perp_freshness(
    db_path: Path = DB_PATH,
    max_age_hours: float = MAX_PERP_AGE_HOURS,
    now_utc: datetime | None = None,
) -> dict:
    """Verifica en modo solo lectura si perp_snapshots tiene datos recientes."""
    ref = now_utc or _utc_now()
    if not db_path.is_file():
        return {"ok": False, "reason": "db_missing", "db_path": str(db_path), "last_ts_utc": None, "age_hours": None}
    uri = db_path.as_uri() + "?mode=ro&immutable=1"
    with sqlite3.connect(uri, uri=True) as con:
        row = con.execute("SELECT MAX(captured_at_utc) FROM perp_snapshots").fetchone()
    last_ts = row[0] if row else None
    if not last_ts:
        return {"ok": False, "reason": "empty_table", "db_path": str(db_path), "last_ts_utc": None, "age_hours": None}
    parsed = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    age_h = (ref - parsed).total_seconds() / 3600.0
    return {
        "ok": age_h <= max_age_hours,
        "reason": "ok" if age_h <= max_age_hours else "stale",
        "db_path": str(db_path),
        "last_ts_utc": last_ts,
        "age_hours": round(age_h, 2),
        "max_age_hours": max_age_hours,
    }


def _run_step(name: str, cmd: list[str], timeout: int, log_fp) -> tuple[int | None, str | None]:
    _log(f"STEP {name}: {' '.join(cmd)}", log_fp)
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            env=env,
            cwd=RUTA_PROYECTO,
            timeout=timeout,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        msg = f"{name} excedio timeout de {timeout}s"
        _log(f"ERROR: {msg}", log_fp)
        return None, msg
    except Exception as exc:
        msg = f"{name} lanzo excepcion: {exc}"
        _log(f"ERROR: {msg}", log_fp)
        return None, msg

    if proc.stdout:
        log_fp.write(f"--- [{name} stdout] ---\n{proc.stdout}\n")
    if proc.stderr:
        log_fp.write(f"--- [{name} stderr] ---\n{proc.stderr}\n")
    log_fp.flush()
    _log(f"STEP {name} exit={proc.returncode}", log_fp)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        return proc.returncode, " | ".join(tail) if tail else f"rc={proc.returncode}"
    return 0, None


def run_ingesta(notify: bool = True, max_age_hours: float = MAX_PERP_AGE_HOURS) -> int:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    started_at = _utc_now()
    log_path = LOGS_DIR / f"etl_etf_diario_{started_at.strftime('%Y%m%d_%H%M%S')}.log"
    steps: dict[str, dict] = {}
    errors: list[str] = []

    with log_path.open("a", encoding="utf-8") as log_fp:
        _log("Iniciando ingesta diaria de ETF + perpetuos...", log_fp)

        # 1. ETF Farside (critico)
        script_path = os.path.join(RUTA_PROYECTO, "src", "ingest", "etf_farside.py")
        if not os.path.exists(script_path):
            msg = f"No se encontro {script_path}"
            _log(f"ERROR: {msg}", log_fp)
            errors.append(msg)
            steps["etf_farside"] = {"rc": None, "error": msg}
        else:
            rc, err = _run_step("etf_farside", [PYTHON_EXE, script_path], timeout=300, log_fp=log_fp)
            steps["etf_farside"] = {"rc": rc, "error": err}
            if err:
                errors.append(f"etf_farside: {err}")

        # 2. Fetch fresco de perpetuos desde Binance (no detiene funding/web, pero SI falla el exit code)
        script_fetcher = os.path.join(RUTA_PROYECTO, "src", "ingest", "perp_snapshot.py")
        if not os.path.exists(script_fetcher):
            msg = f"No se encontro {script_fetcher}"
            _log(f"ERROR: {msg}", log_fp)
            errors.append(msg)
            steps["perp_snapshot"] = {"rc": None, "error": msg}
        else:
            rc, err = _run_step("perp_snapshot", [PYTHON_EXE, script_fetcher], timeout=120, log_fp=log_fp)
            steps["perp_snapshot"] = {"rc": rc, "error": err}
            if err:
                errors.append(f"perp_snapshot: {err}")

        # 3. Scan de funding (ingiere perp_snapshot hacia zion.db)
        script_funding = os.path.join(RUTA_PROYECTO, "run_funding_scan.py")
        if not os.path.exists(script_funding):
            msg = f"No se encontro {script_funding}"
            _log(f"ERROR: {msg}", log_fp)
            errors.append(msg)
            steps["funding_scan"] = {"rc": None, "error": msg}
        else:
            rc, err = _run_step("funding_scan", [PYTHON_EXE, script_funding], timeout=180, log_fp=log_fp)
            steps["funding_scan"] = {"rc": rc, "error": err}
            if err:
                errors.append(f"funding_scan: {err}")

        # 4. Regenerar panel HTML
        script_html = os.path.join(RUTA_PROYECTO, "generar_web.py")
        if not os.path.exists(script_html):
            msg = f"No se encontro {script_html}"
            _log(f"ERROR: {msg}", log_fp)
            errors.append(msg)
            steps["generar_web"] = {"rc": None, "error": msg}
        else:
            rc, err = _run_step("generar_web", [PYTHON_EXE, script_html], timeout=180, log_fp=log_fp)
            steps["generar_web"] = {"rc": rc, "error": err}
            if err:
                errors.append(f"generar_web: {err}")

        # 5. Verificacion de frescura de perp_snapshots (alerta si > max_age_hours)
        freshness = check_perp_freshness(max_age_hours=max_age_hours)
        _log(f"Frescura perp_snapshots: {json.dumps(freshness, ensure_ascii=False)}", log_fp)
        if not freshness["ok"]:
            errors.append(f"perp_snapshots {freshness['reason']}: last={freshness['last_ts_utc']} age_h={freshness['age_hours']}")

        status_payload = {
            "started_at_utc": started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "finished_at_utc": _utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ok": len(errors) == 0,
            "log_file": str(log_path),
            "steps": steps,
            "freshness": freshness,
            "errors": errors,
        }
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATUS_PATH.write_text(json.dumps(status_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        if errors:
            summary = "ZION ETL ALERTA:\n" + "\n".join(f"- {e}" for e in errors) + f"\nLog: {log_path}"
            _log(f"FALLO ETL ({len(errors)} error/es): {'; '.join(errors)}", log_fp)
            if notify:
                _send_telegram_alert(summary, log_fp)
            return 1

        _log("OK: Ingesta y actualizacion completadas sin errores.", log_fp)
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="ZION ETL diario ETF + perpetuos")
    ap.add_argument("--check-freshness", action="store_true", help="Solo verifica frescura de perp_snapshots (solo lectura)")
    ap.add_argument("--max-age-hours", type=float, default=MAX_PERP_AGE_HOURS, help="Umbral de frescura en horas")
    ap.add_argument("--no-notify", action="store_true", help="No envia alerta a Telegram")
    args = ap.parse_args()

    if args.check_freshness:
        res = check_perp_freshness(max_age_hours=args.max_age_hours)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        if not res["ok"] and not args.no_notify:
            _send_telegram_alert(
                f"ZION ALERTA perp_snapshots {res['reason']}: last={res['last_ts_utc']} age_h={res['age_hours']} (max={res['max_age_hours']}h)"
            )
        return 0 if res["ok"] else 1

    return run_ingesta(notify=not args.no_notify, max_age_hours=args.max_age_hours)


if __name__ == "__main__":
    raise SystemExit(main())

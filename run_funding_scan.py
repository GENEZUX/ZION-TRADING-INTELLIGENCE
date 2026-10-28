"""ZION — Runner del escaneo de funding en perpetuos.

Uso:
    python run_funding_scan.py                                  # ultimo snapshot conocido
    python run_funding_scan.py data/perp_snapshot_2026-10-22.json
    python run_funding_scan.py <snapshot.json> --json out.json  # volcar resultado
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src" / "analyze"))

from perp_funding import run, print_report  # noqa: E402

def _snapshot_mas_reciente() -> Path:
    """Devuelve el perp_snapshot_*.json mas reciente en data/. Fallback al del 22-oct."""
    candidatos = sorted(Path("data").glob("perp_snapshot_*.json"))
    if candidatos:
        return candidatos[-1]
    # Fallback duro: si no hay ninguno, usar el historico del 22-oct
    return Path("data/perp_snapshot_2026-10-22.json")


DEFAULT_SNAPSHOT = _snapshot_mas_reciente()


def main() -> int:
    ap = argparse.ArgumentParser(description="ZION funding scan")
    ap.add_argument("snapshot", nargs="?", default=str(DEFAULT_SNAPSHOT),
                    help="ruta al snapshot JSON de perpetuos")
    ap.add_argument("--json", dest="json_out", help="volcar el resultado a un JSON")
    args = ap.parse_args()

    snap = Path(args.snapshot)
    if not snap.exists():
        print(f"[ERROR] snapshot no encontrado: {snap}", file=sys.stderr)
        return 1

    result = run(snap)
    print_report(result)

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[OK] resultado volcado en {args.json_out}")

    # ⚠️ FIX: log JSON con snapshot_ts + corrida_ts en UTC
    try:
        import json as _json
        from datetime import datetime as _dt, timezone as _tz
        log_path = Path("data/last_funding_run.json")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        # Obtener el nombre del snapshot de los argumentos (si están disponibles)
        snap_name = "unknown"
        try:
            snap_name = Path(args.snapshot).name
        except Exception:
            pass
        payload = {
            "corrida_ts_utc": _dt.now(_tz.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "snapshot_file": snap_name,
            "snapshot_ts_utc": None,
        }
        # Extraer fecha del nombre sin regex problemática
        if "perp_snapshot_" in snap_name:
            try:
                base = snap_name.replace("perp_snapshot_", "").replace(".json", "")
                payload["snapshot_ts_utc"] = base + " (fecha del archivo)"
            except Exception:
                pass
        log_path.write_text(_json.dumps(payload, indent=2), encoding="utf-8")
        print(f"[INFO] Log escrito: {log_path} -> {payload['corrida_ts_utc']}")
    except Exception as e:
        print(f"[WARN] No se pudo escribir last_funding_run.json: {e}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

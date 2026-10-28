"""ZION - Alertas de funding desde data/zion.db hacia Telegram (o stdout)."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("data/zion.db")
PENDIENTES_PATH = Path("data/alertas_pendientes.json")
LOG_PATH = Path("data/alertas_enviadas.log")

DEFAULT_MIN_SCORE = 10.0
DEFAULT_KINDS = ("squeeze", "euphoria")


# Variables que ESTE script necesita. Nada mas del .env se toca.
# (KRAKEN_API_KEY / KRAKEN_API_SECRET NO se cargan: no son de este script.)
_CLAVES_PERMITIDAS = frozenset({
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "ALERTAS_MIN_SCORE",
    "ALERTAS_KINDS",
})


def _cargar_env():
    """Lee SOLO las claves de _CLAVES_PERMITIDAS desde .env.

    No vuelca el resto del archivo a os.environ: si el .env tiene llaves de
    otros servicios (Kraken, exchanges, etc.), este proceso nunca las ve.
    """
    p = Path(".env")
    if not p.exists():
        return
    for linea in p.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        k, v = linea.split("=", 1)
        k = k.strip()
        if k not in _CLAVES_PERMITIDAS:
            continue
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def _leer_senales(min_score, kinds):
    if not DB_PATH.exists():
        return []
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        cur.execute("SELECT MAX(captured_at_utc) FROM funding_signals")
        row = cur.fetchone()
        if not row or not row[0]:
            return []
        snap = row[0]
        placeholders = ",".join("?" for _ in kinds)
        cur.execute(
            f"""SELECT kind, base_asset, venue_long, venue_short,
                       edge_apr, score, captured_at_utc
                FROM funding_signals
                WHERE captured_at_utc = ?
                  AND kind IN ({placeholders})
                  AND score >= ?
                ORDER BY score DESC""",
            (snap, *kinds, min_score),
        )
        return [
            {"kind": r[0], "base_asset": r[1], "venue_long": r[2],
             "venue_short": r[3], "edge_apr": r[4], "score": r[5],
             "captured_at_utc": r[6]}
            for r in cur.fetchall()
        ]
    finally:
        conn.close()


def _enviar_telegram(texto):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False
    try:
        import requests
    except ImportError:
        print("WARN: requests no instalado", file=sys.stderr)
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        r = requests.post(url, json={
            "chat_id": chat_id,
            "text": texto,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }, timeout=15)
        if r.status_code == 200:
            return True
        print(f"WARN: Telegram respondio {r.status_code}: {r.text[:200]}",
              file=sys.stderr)
        return False
    except Exception as e:
        print(f"WARN: error enviando a Telegram: {e}", file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser(description="ZION - alertas de funding")
    ap.add_argument("--dry-run", action="store_true",
                    help="Solo imprime, no manda a Telegram")
    ap.add_argument("--min-score", type=float, default=None)
    ap.add_argument("--kinds", type=str, default=None)
    args = ap.parse_args()

    _cargar_env()

    min_score = args.min_score
    if min_score is None:
        try:
            min_score = float(os.environ.get("ALERTAS_MIN_SCORE", DEFAULT_MIN_SCORE))
        except ValueError:
            min_score = DEFAULT_MIN_SCORE

    kinds_str = args.kinds or os.environ.get("ALERTAS_KINDS", ",".join(DEFAULT_KINDS))
    kinds = tuple(k.strip() for k in kinds_str.split(",") if k.strip())

    print(f"[{datetime.now(timezone.utc).isoformat()}] "
          f"Alertas funding: min_score={min_score} kinds={kinds}")

    senales = _leer_senales(min_score, kinds)
    if not senales:
        print("  (sin senales que superen el umbral)")
        return 0

    print(f"  {len(senales)} senales superan umbral")

    pendientes = _cargar_pendientes()
    nuevas = [s for s in senales if _clave(s) not in pendientes]
    print(f"  {len(nuevas)} son nuevas (no enviadas antes)")

    if not nuevas:
        print("  nada que enviar")
        return 0

    lineas = ["ZION - Alertas de funding",
              datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
              ""]
    for s in nuevas:
        lineas.append(_formatear(s))
    texto = "\n".join(lineas)

    print()
    print("--- Mensaje a enviar ---")
    print(texto)
    print("------------------------")

    enviado = False
    if args.dry_run:
        print("\n[dry-run] no se envia a Telegram")
    else:
        enviado = _enviar_telegram(texto)
        if enviado:
            print("\nOK: enviado a Telegram")

    if not args.dry_run:
        for s in nuevas:
            pendientes[_clave(s)] = {
                "kind": s["kind"], "base_asset": s["base_asset"],
                "score": s["score"],
                "enviado_ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "via": "telegram" if enviado else "stdout",
            }
        _guardar_pendientes(pendientes)
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now(timezone.utc).isoformat()}] "
                    f"enviadas={len(nuevas)} via="
                    f"{'telegram' if enviado else 'stdout'}\n")

    return 0




def _cargar_pendientes():
    if not PENDIENTES_PATH.exists():
        return {}
    try:
        return json.loads(PENDIENTES_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _guardar_pendientes(d):
    PENDIENTES_PATH.parent.mkdir(parents=True, exist_ok=True)
    PENDIENTES_PATH.write_text(
        json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _clave(s):
    return f"{s['kind']}:{s['base_asset']}:{s['captured_at_utc']}"


def _formatear(s):
    icon = {"squeeze": "S", "euphoria": "E",
            "arbitrage": "A", "trampa_rotacion": "T"}.get(s["kind"], "*")
    edge = s["edge_apr"] or 0
    signo = "+" if edge >= 0 else ""
    if s["kind"] == "arbitrage":
        detalle = (f"{s['venue_long']}->{s['venue_short']} "
                   f"{signo}{edge:.2f}% TAE")
    elif s["kind"] in ("squeeze", "euphoria"):
        detalle = f"funding {signo}{edge:.2f}% TAE"
    else:
        detalle = f"{signo}{edge:.2f}%"
    return (f"[{icon}] {s['kind'].upper()} {s['base_asset']}@binance: "
            f"{detalle} (score {s['score']:.2f})")


if __name__ == "__main__":
    sys.exit(main())

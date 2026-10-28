"""Consulta el saldo real en Kraken (solo lectura).

Endpoint: POST /0/private/Balance
Permisos necesarios en la API key: Funds -> Query (solo lectura)
NO ejecuta órdenes, NO retira, NO modifica nada.

Uso:
    python _kraken_balance.py --dry-run    # solo valida formato de llaves, no llama a Kraken
    python _kraken_balance.py              # llama a Kraken y muestra saldos
"""
import argparse
import base64
import hashlib
import hmac
import sys
import time
import urllib.parse
from pathlib import Path

import requests

ENV_PATH = Path(".env")
API_URL = "https://api.kraken.com"
BALANCE_PATH = "/0/private/Balance"


def cargar_llaves():
    """Lee KRAKEN_API_KEY y KRAKEN_API_SECRET del .env."""
    if not ENV_PATH.exists():
        print("ERROR: no existe .env")
        sys.exit(1)

    llaves = {}
    for linea in ENV_PATH.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        k, v = linea.split("=", 1)
        k = k.strip()
        if k in ("KRAKEN_API_KEY", "KRAKEN_API_SECRET"):
            llaves[k] = v.strip().strip('"').strip("'")

    if "KRAKEN_API_KEY" not in llaves or "KRAKEN_API_SECRET" not in llaves:
        print("ERROR: faltan KRAKEN_API_KEY o KRAKEN_API_SECRET en .env")
        sys.exit(1)

    return llaves["KRAKEN_API_KEY"], llaves["KRAKEN_API_SECRET"]


def verificar_formato(key, secret):
    """Verifica longitudes y que no haya whitespace, sin exponer los valores."""
    print("Verificando formato de llaves (sin mostrar valores):")
    print(f"  KRAKEN_API_KEY:    {len(key)} chars")
    print(f"  KRAKEN_API_SECRET: {len(secret)} chars")

    problemas = []
    if key != key.strip():
        problemas.append("KRAKEN_API_KEY tiene espacios al inicio o al final")
    if secret != secret.strip():
        problemas.append("KRAKEN_API_SECRET tiene espacios al inicio o al final")
    if any(c.isspace() for c in key):
        problemas.append("KRAKEN_API_KEY tiene espacios internos")
    if any(c.isspace() for c in secret):
        problemas.append("KRAKEN_API_SECRET tiene espacios internos")
    if len(key) < 20:
        problemas.append(f"KRAKEN_API_KEY sospechosamente corta ({len(key)} chars)")
    if len(secret) < 40:
        problemas.append(f"KRAKEN_API_SECRET sospechosamente corta ({len(secret)} chars)")

    if problemas:
        print()
        print("PROBLEMAS DETECTADOS:")
        for p in problemas:
            print(f"  - {p}")
        return False

    print("  formato OK (sin espacios, longitudes plausibles)")
    return True


def firmar(urlpath, data, secret_b64):
    """Genera API-Sign segun la documentacion de Kraken."""
    postdata = urllib.parse.urlencode(data)
    encoded = (str(data["nonce"]) + postdata).encode()
    message = urlpath.encode() + hashlib.sha256(encoded).digest()
    mac = hmac.new(base64.b64decode(secret_b64), message, hashlib.sha512)
    return base64.b64encode(mac.digest()).decode()


def consultar_balance(key, secret):
    """Llama a /0/private/Balance. Solo lectura."""
    data = {"nonce": str(int(time.time() * 1000))}
    headers = {
        "API-Key": key,
        "API-Sign": firmar(BALANCE_PATH, data, secret),
    }
    print()
    print("Llamando a Kraken /0/private/Balance (solo lectura)...")
    r = requests.post(API_URL + BALANCE_PATH, data=data, headers=headers, timeout=15)
    print(f"HTTP {r.status_code}")

    try:
        payload = r.json()
    except Exception:
        print(f"ERROR: respuesta no es JSON: {r.text[:200]}")
        return False

    errores = payload.get("error", [])
    if errores:
        print(f"ERROR de Kraken: {errores}")
        print()
        if any("Invalid key" in e for e in errores):
            print("Causa probable: la API key no existe, fue revocada, o tiene whitespace.")
            print("Solucion: Kraken -> Settings -> API -> verificar o regenerar la key.")
        elif any("Invalid signature" in e for e in errores):
            print("Causa probable: el secret no coincide con la key, o el .env tiene caracteres raros.")
        elif any("Invalid nonce" in e for e in errores):
            print("Causa probable: otra instancia uso la misma key hace poco. Reintenta en unos segundos.")
        elif any("Permission denied" in e for e in errores):
            print("Causa probable: la key no tiene permiso 'Query Funds'.")
            print("Solucion: Kraken -> Settings -> API -> editar key -> activar 'Query Funds'.")
        return False

    saldos = payload.get("result", {})
    print(f"OK: {len(saldos)} activos con saldo")
    print()
    print("Saldos (solo los > 0):")
    for activo, cantidad in sorted(saldos.items()):
        try:
            if float(cantidad) > 0:
                print(f"  {activo:12s} {cantidad}")
        except (TypeError, ValueError):
            print(f"  {activo:12s} {cantidad}  (no numerico)")
    return True


def main():
    ap = argparse.ArgumentParser(description="Kraken balance (solo lectura)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Solo valida formato de llaves, no llama a Kraken")
    args = ap.parse_args()

    key, secret = cargar_llaves()

    if not verificar_formato(key, secret):
        sys.exit(1)

    if args.dry_run:
        print()
        print("[dry-run] formato OK. No se llamo a Kraken.")
        print("Para consultar el saldo real: python _kraken_balance.py")
        return

    if not consultar_balance(key, secret):
        sys.exit(1)


if __name__ == "__main__":
    main()

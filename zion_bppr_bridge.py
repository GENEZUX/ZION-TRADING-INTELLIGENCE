import os, time, urllib.parse, hashlib, hmac, base64, urllib.request, json, sqlite3

ZION_DB = r"G:\SAION\ZION-TRADING-INTELLIGENCE\data\zion.db"
GATE_DB = r"C:\Users\josee\ZION_ENGINEERING_LAB\EXECUTION_GATE\zion_ledger.db"

c1 = sqlite3.connect(ZION_DB)
print("=== 1. RETIROS_LEDGER (zion.db) ===")
print("Cols:", [c[1] for c in c1.execute("PRAGMA table_info(retiros_ledger)")])
for r in c1.execute("SELECT * FROM retiros_ledger"):
    print("Row :", r)
c1.close()

if os.path.exists(GATE_DB):
    c2 = sqlite3.connect(GATE_DB)
    print("\n=== 2. ZION_LEDGER.DB (Execution Gate) ===")
    for (t,) in c2.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        print(f"Tabla {t}:", [c[1] for c in c2.execute(f'PRAGMA table_info("{t}")')])
        for r in c2.execute(f'SELECT * FROM "{t}" ORDER BY rowid DESC LIMIT 3'):
            print("   Row:", r)
    c2.close()

api_key = os.environ.get("KRAKEN_API_KEY", "").strip()
api_sec = os.environ.get("KRAKEN_API_SECRET", "").strip()

if not api_key or not api_sec:
    print("\n=== 3. CONEXION KRAKEN ===")
    print("[PENDIENTE] Exporta KRAKEN_API_KEY y KRAKEN_API_SECRET para leer saldo real.")
elif len(api_sec) % 4 != 0:
    print("\n=== 3. CONEXION KRAKEN ===")
    print("[ERROR] KRAKEN_API_SECRET no parece base64 válido. Revisa el valor exportado.")
else:
    url_path = "/0/private/Balance"
    nonce = str(int(time.time() * 1000))
    postdata = urllib.parse.urlencode({"nonce": nonce})
    message = url_path.encode() + hashlib.sha256((nonce + postdata).encode()).digest()
    sig = base64.b64encode(hmac.new(base64.b64decode(api_sec), message, hashlib.sha512).digest()).decode()
    req = urllib.request.Request("https://kraken.com" + url_path, data=postdata.encode())
    req.add_header("API-Key", api_key)
    req.add_header("API-Sign", sig)
    print("\n=== 3. SALDO REAL KRAKEN ===")
    print(json.loads(urllib.request.urlopen(req, timeout=15).read().decode()))

#!/usr/bin/env bash
set -euo pipefail

PROJECT_WIN="G:/SAION/ZION-TRADING-INTELLIGENCE"
PROJECT_UNIX="/g/SAION/ZION-TRADING-INTELLIGENCE"
SCRIPT_WIN="${PROJECT_WIN}/src/ingest/perp_snapshot.py"
SCRIPT_UNIX="${PROJECT_UNIX}/src/ingest/perp_snapshot.py"
LOG_FILE="${PROJECT_UNIX}/logs/perps_fix_$(date +%Y%m%d_%H%M%S).log"
BACKUP_DIR="${PROJECT_UNIX}/backups"
PY=py

mkdir -p "${PROJECT_UNIX}/logs" "${BACKUP_DIR}"

echo "[1/4] Verificando sintaxis..."
if ! "${PY}" -c "import ast; ast.parse(open(r'${SCRIPT_WIN}',encoding='utf-8').read()); print('SINTAXIS OK')"; then
    echo "ERROR: sintaxis rota. Restaura un backup sano primero."
    exit 1
fi

echo "[2/4] Backup..."
cp "${SCRIPT_UNIX}" "${BACKUP_DIR}/perp_snapshot.py.bak_$(date +%Y%m%d_%H%M%S)"
echo "Backup creado."

echo "[3/4] Parcheando (workers 8->3 + progreso OI)..."
"${PY}" - "${SCRIPT_WIN}" <<'PYEOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1])
src = p.read_text(encoding="utf-8")
changed = False

if "max_workers=8" in src:
    src = src.replace("max_workers=8", "max_workers=3")
    changed = True

if "Progreso OI:" not in src:
    old = '''        for fut in as_completed(futures):
            sym_full, err = fut.result()
            if err:
                print(f"    WARN OI {sym_full}: {err}", file=sys.stderr)'''
    new = '''        _done = 0
        for fut in as_completed(futures):
            sym_full, err = fut.result()
            _done += 1
            if _done % 10 == 0:
                print(f"    Progreso OI: {_done}/{len(futures)}", flush=True)
            if err:
                print(f"    WARN OI {sym_full}: {err}", file=sys.stderr)'''
    if old in src:
        src = src.replace(old, new)
        changed = True
    else:
        print("AVISO: bloque as_completed no encontrado exacto; sin progreso.")

if changed:
    p.write_text(src, encoding="utf-8")
    print("Script parcheado.")
else:
    print("Sin cambios.")
PYEOF

echo "[4/4] Relanzando..."
cd "${PROJECT_UNIX}"
nohup "${PY}" "${SCRIPT_WIN}" > "${LOG_FILE}" 2>&1 &
NEW_PID=$!
echo "PID ${NEW_PID} | Log: ${LOG_FILE}"
sleep 30
tail -n 40 "${LOG_FILE}" || true

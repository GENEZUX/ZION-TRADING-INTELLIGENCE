#!/usr/bin/env python3
"""ZION BEAST v3 - walk-forward con salidas tipo Risk y fees por niveles.
Uso:
  python backtest_v3.py            # autoprueba sintetica
  python backtest_v3.py datos.csv  # serie real (columna close/precio)
"""
import sys
import numpy as np, pandas as pd

COMISION_BPS, SLIPPAGE_BPS, SPREAD_BPS = 1.0, 2.0, 1.5
STACK = 1000.0

# niveles de fee por ticket - AJUSTA a tu broker real
FEE_NIVELES = [(47.50, "tasa", 0.02), (190.0, "plana", 0.95), (None, "tasa", 0.005)]

N_FOLDS, FOLDS_MIN_OK, MAX_DD, MIN_SHARPE = 6, 4, 0.25, 0.5
STOP_PCT, TRAIL_START, TRAIL_PCT = 0.06, 0.20, 0.12
TIMEOUT_BARS, MIN_GAIN = 60, 0.05

def fee_usd(ticket):
    for tope, tipo, valor in FEE_NIVELES:
        if tope is None or ticket <= tope:
            return ticket * valor if tipo == "tasa" else valor
    return 0.0

def ticket_minimo(max_fee_pct=0.01):
    t = 1.0
    while t <= 1000.0:
        if fee_usd(t) <= max_fee_pct * t:
            return t
        t += 0.25
    return None

def senal(precio):
    """Momentum 20d. REEMPLAZA por tu estrategia. shift(1) obligatorio."""
    return np.sign(precio.pct_change(20)).shift(1).fillna(0.0)

def simular(ret, sig, stack=STACK):
    """Posicion de la senal + salidas barra a barra. Fill = precio que disparo
    la salida (gap incluido). Fees por nivel en entrada y salida."""
    eq = float(stack)
    pos, p, pico, armado, barras, ticket = 0, 1.0, 1.0, False, 0, 0.0
    salidas = {"stop": 0, "trail": 0, "timeout": 0, "flip": 0}
    pico_eq, max_dd = eq, 0.0
    curva = []

    def abrir(s):
        nonlocal pos, p, pico, armado, barras, ticket
        pos = 1 if s > 0 else -1
        ticket = eq
        p, pico, armado, barras = 1.0, 1.0, False, 0

    def cerrar(motivo):
        nonlocal eq, pos
        bruto = ticket * pos * (p - 1)
        fees = fee_usd(ticket) + fee_usd(max(ticket * (1 + pos * (p - 1)), 0.01))
        eq = eq + bruto - fees
        salidas[motivo] += 1
        pos = 0

    for r, s in zip(ret, sig):
        if pos != 0:
            p *= (1 + r)
            pico = max(pico, p)
            barras += 1
            if p >= 1 + TRAIL_START:
                armado = True
            if p <= 1 - STOP_PCT:
                cerrar("stop")
            elif armado and p <= pico * (1 - TRAIL_PCT):
                cerrar("trail")
            elif barras >= TIMEOUT_BARS and p < 1 + MIN_GAIN:
                cerrar("timeout")
        if pos == 0 and s != 0:
            abrir(s)
        elif pos != 0 and s != 0 and (1 if s > 0 else -1) != pos:
            cerrar("flip")
            abrir(s)
        pico_eq = max(pico_eq, eq)
        if pico_eq > 0:
            max_dd = max(max_dd, 1 - eq / pico_eq)
        curva.append(eq)
    if pos != 0:
        cerrar("flip")
        curva.append(eq)
    return curva, salidas

def metricas(curva, ret, salidas):
    eq = pd.Series(curva, dtype=float)
    rnet = eq.pct_change().dropna()
    sharpe = float(rnet.mean() / rnet.std() * np.sqrt(252)) \
        if len(rnet) > 2 and rnet.std() > 0 else 0.0
    bh = float((1 + pd.Series(ret)).prod())
    return {"ret_neto": float(eq.iloc[-1] / STACK - 1),
            "max_dd": float(1 - (eq / eq.cummax()).min()),
            "sharpe": sharpe, "ops": int(sum(salidas.values())),
            "salidas": dict(salidas),
            "bate_buyhold": bool(eq.iloc[-1] / STACK > bh)}

def puerta(precio, nombre=""):
    ret_s = precio.pct_change().dropna()
    sig = senal(precio).reindex(ret_s.index).fillna(0.0)
    cortes = np.array_split(np.arange(len(ret_s)), N_FOLDS)
    folds = []
    for c in cortes:
        if len(c) < 60:
            continue
        curva, salidas = simular(ret_s.iloc[c].values, sig.iloc[c].values)
        f = metricas(curva, ret_s.iloc[c].values, salidas)
        f["min_ops"] = max(5, len(c) // 50)
        folds.append(f)
    ok = sum(f["ret_neto"] > 0 and f["bate_buyhold"] and f["ops"] >= f["min_ops"]
             and f["max_dd"] <= MAX_DD and f["sharpe"] >= MIN_SHARPE
             for f in folds)
    aprobada = ok >= FOLDS_MIN_OK
    print(f"[{nombre}] folds OK: {ok}/{len(folds)} -> "
          + ("AVANZA a paper trading" if aprobada else "RECHAZADA"))
    for i, f in enumerate(folds):
        s = f["salidas"]
        print(f"  fold{i}: neto {f['ret_neto']:+.2%} | DD {f['max_dd']:.1%} | "
              f"sharpe {f['sharpe']:.2f} | ops {f['ops']}/{f['min_ops']} | "
              f"stop {s['stop']} trail {s['trail']} timeout {s['timeout']} flip {s['flip']}")
    return aprobada

def cargar_csv(ruta):
    df = pd.read_csv(ruta)
    col = next((c for c in df.columns if c.lower() in
                ("close", "precio", "price", "adj_close", "c")), None)
    if col is None:
        raise SystemExit(f"ERROR: sin columna de precio en {list(df.columns)}")
    s = pd.to_numeric(df[col], errors="coerce").dropna().reset_index(drop=True)
    if len(s) < 400:
        raise SystemExit(f"ERROR: {len(s)} filas; se necesitan 400+")
    return s

def autoprueba():
    rng = np.random.default_rng(7); n = 3000
    ruido = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))))
    assert not puerta(ruido, "ruido puro (DEBE reprobar)"), "ARNES ROTO: aprueba ruido"
    edge = pd.Series(100 * np.exp(np.cumsum(
        rng.normal(0.0004, 0.008, n) + 0.006 * np.sign(
            pd.Series(rng.normal(0, 1, n)).rolling(20).mean().shift(1).fillna(0)))))
    assert puerta(edge, "senal con ventaja (DEBE pasar)"), "ARNES ROTO: rechaza ventaja"
    print("ARNES v3 VERIFICADO: salidas + fees por niveles, sin regalar aprobaciones")

if __name__ == "__main__":
    tm = ticket_minimo()
    print(f"ticket minimo para fee <= 1%: ${tm}")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args:
        puerta(cargar_csv(args[0]), args[0])
    else:
        autoprueba()

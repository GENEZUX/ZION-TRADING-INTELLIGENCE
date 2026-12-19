#!/usr/bin/env python3
"""ZION BEAST - arnes walk-forward v2.
Uso:
  python backtest_honesto.py            # autoprueba sintetica
  python backtest_honesto.py datos.csv  # evalua serie real (columna close/precio)
"""
import sys
import numpy as np, pandas as pd

COMISION_BPS, SLIPPAGE_BPS, SPREAD_BPS = 1.0, 2.0, 1.5
COSTO = (COMISION_BPS + SLIPPAGE_BPS + SPREAD_BPS) / 1e4
N_FOLDS, FOLDS_MIN_OK, MAX_DD, MIN_SHARPE = 6, 4, 0.25, 0.5

def min_ops_para(n_barras):
    # adaptativo: ~1 cambio de posicion cada 50 barras, piso 5
    return max(5, n_barras // 50)

def senal(precio):
    """Momentum 20d. REEMPLAZA por tu estrategia. shift(1) obligatorio."""
    return np.sign(precio.pct_change(20)).shift(1).fillna(0.0)

def correr_fold(ret, sig):
    pos = sig.reindex(ret.index).fillna(0.0)
    ops_serie = pos.diff().abs().fillna(pos.abs())
    rnet = pos * ret - ops_serie * COSTO
    eq = (1 + rnet).cumprod()
    dd = (eq / eq.cummax() - 1).min()
    bh = (1 + ret).cumprod()
    sharpe = float(rnet.mean() / rnet.std() * np.sqrt(252)) if rnet.std() > 0 else 0.0
    return {"ret_neto": float(eq.iloc[-1] - 1), "max_dd": float(abs(dd)),
            "sharpe": sharpe, "ops": int((ops_serie > 0).sum()),
            "bate_buyhold": bool(eq.iloc[-1] > bh.iloc[-1])}

def puerta(precio, nombre=""):
    ret = precio.pct_change().dropna()
    sig = senal(precio).reindex(ret.index).fillna(0.0)
    cortes = np.array_split(np.arange(len(ret)), N_FOLDS)
    folds = []
    for c in cortes:
        if len(c) < 60:
            continue
        f = correr_fold(ret.iloc[c], sig.iloc[c])
        f["min_ops"] = min_ops_para(len(c))
        folds.append(f)
    ok = sum(f["ret_neto"] > 0 and f["bate_buyhold"] and f["ops"] >= f["min_ops"]
             and f["max_dd"] <= MAX_DD and f["sharpe"] >= MIN_SHARPE
             for f in folds)
    aprobada = ok >= FOLDS_MIN_OK
    print(f"[{nombre}] folds OK: {ok}/{len(folds)} -> "
          + ("AVANZA a paper trading" if aprobada else "RECHAZADA"))
    for i, f in enumerate(folds):
        print(f"  fold{i}: neto {f['ret_neto']:+.2%} | DD {f['max_dd']:.1%} | "
              f"sharpe {f['sharpe']:.2f} | ops {f['ops']}/{f['min_ops']}")
    return aprobada

def cargar_csv(ruta):
    df = pd.read_csv(ruta)
    col = next((c for c in df.columns if c.lower() in
                ("close", "precio", "price", "adj_close", "c")), None)
    if col is None:
        raise SystemExit(f"ERROR: sin columna de precio en {list(df.columns)}")
    s = pd.to_numeric(df[col], errors="coerce").dropna().reset_index(drop=True)
    if len(s) < 400:
        raise SystemExit(f"ERROR: {len(s)} filas; se necesitan 400+ para 6 folds")
    return s

def autoprueba():
    rng = np.random.default_rng(7); n = 3000
    ruido = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))))
    assert not puerta(ruido, "ruido puro (DEBE reprobar)"), "ARNES ROTO: aprueba ruido"
    edge = pd.Series(100 * np.exp(np.cumsum(
        rng.normal(0.0004, 0.008, n) + 0.006 * np.sign(
            pd.Series(rng.normal(0, 1, n)).rolling(20).mean().shift(1).fillna(0)))))
    assert puerta(edge, "senal con ventaja (DEBE pasar)"), "ARNES ROTO: rechaza ventaja"
    print("ARNES v2 VERIFICADO: rechaza basura, aprueba ventaja real")

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args:
        puerta(cargar_csv(args[0]), args[0])
    else:
        autoprueba()

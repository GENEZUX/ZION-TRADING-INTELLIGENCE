#!/usr/bin/env python3
"""ZION BEAST v4 - reclaim 200DMA + sizing por ATR.
Mismo arnes que v3: mismos fees, folds y puertas. Unico cambio:
senal SMA200, salida por senal, min_ops 1 por 200 barras (diario).
Uso: python backtest_v4.py [serie.csv]
"""
import sys, numpy as np, pandas as pd

FEE=[(47.5,"p",0.02),(190.0,"f",0.95),(None,"p",0.005)]
NF,MINOK,MAXDD,MINSH=6,4,0.25,0.5
STACK=1000.0

def fee(t):
    for cap,k,v in FEE:
        if cap is None or t<=cap: return t*v if k=="p" else v
    return 0.0

def tmin(mx=0.01):
    t=1.0
    while t<=1000.0:
        if fee(t)<=mx*t: return t
        t+=0.25
    return None

def yq(sym="QQQ",rng="10y"):
    import requests
    UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36"}
    r=requests.get("https://query1.finance.yahoo.com/v8/finance/chart/"+sym,
        params={"range":rng,"interval":"1d","includeAdjustedClose":"true"},headers=UA,timeout=30)
    r.raise_for_status()
    j=r.json()["chart"]["result"][0]; q=j["indicators"]["quote"][0]
    ac=j["indicators"].get("adjclose")
    c=ac[0]["adjclose"] if ac else q["close"]
    d=pd.DataFrame({"ts":pd.to_datetime(j["timestamp"],unit="s",utc=True),
                    "h":q["high"],"l":q["low"],"c":c})
    d=d.dropna(subset=["c"]).reset_index(drop=True)
    d["h"]=pd.to_numeric(d["h"],errors="coerce"); d["l"]=pd.to_numeric(d["l"],errors="coerce")
    return d

def prep(d):
    d=d.copy().reset_index(drop=True); c=d["c"]
    d["sma"]=c.rolling(200,min_periods=200).mean()
    if d[["h","l"]].notna().all().all():
        pc=c.shift(1)
        tr=pd.concat([d["h"]-d["l"],(d["h"]-pc).abs(),(d["l"]-pc).abs()],axis=1).max(axis=1)
    else:
        tr=c.diff().abs()
    d["atr"]=tr.ewm(alpha=1/14,adjust=False).mean()
    d["ap"]=(d["atr"]/c).fillna(0.02)
    d["sz"]=(0.010/d["ap"]).clip(0.2,1.0)
    d["sig"]=(c>d["sma"]).astype(float).shift(1).fillna(0.0)
    return d

def sim(ret,sig,sz,stop,trail,tstart):
    eq=STACK; st={"pos":0,"p":1.0,"pico":1.0,"arm":0,"bars":0,"tk":0.0,
        "sl":{"stop":0,"trail":0,"timeout":0,"senal":0,"fin":0},"pk":eq,"dd":0.0,"c":[]}
    def abrir(i):
        st["pos"]=1; st["tk"]=eq*float(sz[i]); st["p"]=1.0; st["pico"]=1.0
        st["arm"]=0; st["bars"]=0
    def cerrar(m):
        nonlocal eq
        p=st["p"]; pos=st["pos"]; tk=st["tk"]
        eq+=tk*pos*(p-1)-fee(tk)-fee(max(tk*(1+pos*(p-1)),0.01))
        st["sl"][m]+=1; st["pos"]=0
    for i in range(len(ret)):
        r=ret[i]; s=sig[i]
        if st["pos"]:
            st["p"]*=1+r; st["pico"]=max(st["pico"],st["p"]); st["bars"]+=1
            if st["p"]>=1+tstart[i]: st["arm"]=1
            if st["p"]<=1-stop[i]: cerrar("stop")
            elif st["arm"] and st["p"]<=st["pico"]*(1-trail[i]): cerrar("trail")
            elif st["bars"]>=60 and st["p"]<1.05: cerrar("timeout")
        if not st["pos"] and s: abrir(i)
        elif st["pos"] and not s: cerrar("senal")
        st["pk"]=max(st["pk"],eq); st["dd"]=max(st["dd"],1-eq/st["pk"]); st["c"].append(eq)
    if st["pos"]:
        cerrar("fin"); st["c"].append(eq)
    return st["c"],st["sl"]

def metricas(cu,ret,sl):
    eq=pd.Series(cu,dtype=float); rn=eq.pct_change().dropna()
    sh=float(rn.mean()/rn.std()*np.sqrt(252)) if len(rn)>2 and rn.std()>0 else 0.0
    bh=float((1+pd.Series(ret)).prod())
    return {"ret":float(eq.iloc[-1]/STACK-1),"dd":float(1-(eq/eq.cummax()).min()),
            "sh":sh,"ops":int(sum(sl.values())),"sl":sl,"bh":bool(eq.iloc[-1]/STACK>bh)}

def run(d,nm,atr_on):
    r=d["c"].pct_change().dropna(); s=d["sig"].reindex(r.index).fillna(0.0)
    cortes=np.array_split(np.arange(len(r)),NF); folds=[]; ok=0
    for c in cortes:
        if len(c)<60: continue
        idx=r.index[c]
        if atr_on:
            sz=d["sz"].reindex(idx).fillna(1.0).values
            stop=(2.0*d["ap"].reindex(idx).fillna(0.02)).values
            trail=(2.5*d["ap"].reindex(idx).fillna(0.02)).values
            ts=(1.5*d["ap"].reindex(idx).fillna(0.02)).values
        else:
            sz=np.ones(len(c)); stop=np.full(len(c),0.06)
            trail=np.full(len(c),0.12); ts=np.full(len(c),0.20)
        cu,sl=sim(r.iloc[c].values,s.iloc[c].values,sz,stop,trail,ts)
        f=metricas(cu,r.iloc[c].values,sl); f["mop"]=max(2,len(c)//200); fa=[]
        if f["ret"]<=0: fa.append("ret")
        if not f["bh"]: fa.append("bh")
        if f["ops"]<f["mop"]: fa.append("ops")
        if f["dd"]>MAXDD: fa.append("dd")
        if f["sh"]<MINSH: fa.append("sharpe")
        f["fa"]=fa
        if not fa: ok+=1
        folds.append(f)
    ap=ok>=MINOK
    print("\n[%s] folds OK: %d/%d -> %s"%(nm,ok,len(folds),
          "AVANZA a paper trading" if ap else "RECHAZADA"))
    for i,f in enumerate(folds):
        extra=(" | FALLA: "+",".join(f["fa"])) if f["fa"] else ""
        print("  fold%d: neto %+.2f%% | DD %.1f%% | sharpe %.2f | ops %d/%d | bh %s | %s%s"%(
            i,f["ret"]*100,f["dd"]*100,f["sh"],f["ops"],f["mop"],
            "Y" if f["bh"] else "N",f["sl"],extra))
    return {"variante":nm,"folds_ok":ok,"aprobada":bool(ap)}

if __name__=="__main__":
    if len(sys.argv)>1:
        d=pd.read_csv(sys.argv[1]); d.columns=[str(c).strip().lower() for c in d.columns]
        d["ts"]=pd.to_datetime(d["ts"],utc=True,errors="coerce")
        d=d.dropna(subset=["ts"]).sort_values("ts").reset_index(drop=True)
        d=d.rename(columns={"close":"c","high":"h","low":"l"})
    else:
        d=yq(); d.to_csv("qqq_daily_10y.csv",index=False); print("OK qqq_daily_10y.csv")
    d=prep(d)
    print("velas: %d | %s -> %s"%(len(d),d["ts"].iloc[0].date(),d["ts"].iloc[-1].date()))
    print("ticket minimo para fee <= 1%%: $%.2f"%tmin())
    res=[run(d,"SMA200 sizing fijo",False),run(d,"SMA200 sizing ATR",True)]
    import json, os
    os.makedirs("data",exist_ok=True)
    json.dump(res,open("data/backtest_v4_results.json","w"),indent=2,default=str)
    print("\n-> data/backtest_v4_results.json")

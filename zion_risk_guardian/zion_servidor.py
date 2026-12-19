#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZION SERVIDOR WEB v1.0
=======================
Sirve un panel dinámico + API JSON que reutiliza TODA la lógica de
zion_guardian_completo.py (precios reales → alertas → propuesta → recursos).

Uso:
  python zion_servidor.py                  # precios reales, localhost:8080
  python zion_servidor.py --demo            # sin internet (precios demo/CSV)
  python zion_servidor.py --puerto 9000
  python zion_servidor.py --host 0.0.0.0   # visible en tu red LAN (NO a Internet)

Seguridad: por defecto solo escucha en 127.0.0.1. No lo expongas a
Internet sin autenticación (aquí no hay login).
"""
from __future__ import annotations
import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import zion_guardian_completo as zion

CACHE_SEGUNDOS = 60
_cache = {"clave": None, "ts": 0.0, "data": None}
args = None


def calcular_estado(demo: bool) -> dict:
    filas = zion.cargar_cartera(zion.CSV_POR_DEFECTO)
    simbolos = sorted({f["symbol"].strip().upper() for f in filas
                       if f["symbol"].strip().upper() != zion.EFECTIVO})

    precios, proveedor = {}, "demo"
    if not demo:
        try:
            precios, proveedor = zion.obtener_precios_reales(simbolos)
        except Exception as exc:
            proveedor = f"error: {exc}"

    detalle, invertido, efectivo = zion.calcular_detalle(filas, precios, proveedor)
    r = zion.calcular_operaciones(detalle, invertido)
    alertas = zion.alertas_desviacion(detalle, invertido, efectivo)
    cards = zion.recursos_investigacion(detalle, invertido, efectivo)

    total = invertido + efectivo
    cash_pct = efectivo / total * 100 if total else 0
    pnl = sum(d["valor"] - d["coste"] for d in detalle if d["sym"] != zion.EFECTIVO)
    hhi = sum((d["valor"] / invertido) ** 2 for d in detalle
              if d["sym"] != zion.EFECTIVO) if invertido else 0

    activos, desv_total = [], 0.0
    for d in detalle:
        if d["sym"] == zion.EFECTIVO:
            continue
        peso = d["valor"] / invertido if invertido else 0
        obj = zion.PESOS_OBJETIVO.get(d["sym"])
        desv = (peso - obj) * 100 if obj else 0.0
        desv_total += abs(peso - obj) * 100
        estado = "OK" if abs(desv) < 2 else ("Aviso" if abs(desv) < zion.UMBRAL_PP else "Alerta")
        activos.append({"sym": d["sym"], "qty": d["qty"], "px": d["px"],
                        "fuente": d["tipo"], "valor": d["valor"], "peso": peso,
                        "objetivo": obj, "desv_pp": desv, "estado": estado})

    actual = {d["sym"]: d for d in detalle if d["sym"] != zion.EFECTIVO}
    resultante, total_resultante = [], r["total_resultante"]
    for sym, qty in r["resultante"].items():
        valor = qty * actual[sym]["px"]
        resultante.append({"sym": sym, "qty": qty, "valor": valor,
                           "peso": valor / total_resultante if total_resultante else 0})

    return {"generado": time.strftime("%d/%m/%Y %H:%M:%S"),
            "proveedor": proveedor, "demo": demo,
            "total": total, "invertido": invertido, "efectivo": efectivo,
            "cash_pct": cash_pct, "pnl": pnl, "hhi": hhi,
            "desv_total": desv_total, "cumple": r["cumple"],
            "btc_final": r["btc_final"], "hhi_final": r["hhi_final"],
            "activos": activos, "alertas": alertas,
            "operaciones": {"ops": r["ops"],
                            "total_vender": r["total_vender"],
                            "total_comprar": r["total_comprar"],
                            "balance": r["total_comprar"] - r["total_vender"]},
            "resultante": resultante, "recursos": cards}


class Handler(BaseHTTPRequestHandler):
    server_version = "ZION/1.0"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._responder_html(PAGINA_HTML, "text/html; charset=utf-8")
        elif self.path.startswith("/api/estado"):
            self._responder_api()
        else:
            self.send_error(404, "No encontrado")

    def _responder_html(self, cuerpo, tipo):
        data = cuerpo.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _responder_api(self):
        global _cache
        ahora = time.time()
        if (_cache["data"] is None or ahora - _cache["ts"] > CACHE_SEGUNDOS
                or _cache["clave"] != args.demo):
            _cache = {"clave": args.demo, "ts": ahora,
                      "data": calcular_estado(args.demo)}
        data = json.dumps(_cache["data"], ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if args.permitir_origen:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


PAGINA_HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ZION · Panel en vivo</title>
<script src="https://unpkg.com/@tailwindcss/browser@4"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
</head>
<body class="min-h-screen bg-slate-950 text-slate-100" style="font-family:'Inter',system-ui,sans-serif">
  <main class="mx-auto max-w-6xl px-6 py-10">
    <header class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <p class="text-xs font-semibold uppercase tracking-widest text-emerald-400">ZION Risk Guardian</p>
        <h1 class="mt-1 text-3xl font-extrabold text-white">Panel de cartera en vivo</h1>
        <p class="mt-1 text-sm text-slate-400">Actualización automática cada 30 s</p>
      </div>
      <div class="flex flex-wrap items-center gap-2 text-xs">
        <span class="rounded-full border border-emerald-700/40 bg-emerald-500/10 px-3 py-1 text-emerald-300">🟢 en vivo</span>
        <span id="chipProveedor" class="rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-300">Precios: …</span>
        <span id="chipGenerado" class="rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-slate-400">…</span>
      </div>
    </header>

    <section class="mt-8 grid grid-cols-2 gap-4 md:grid-cols-4" id="stats"></section>

    <section class="mt-10">
      <h2 class="text-lg font-bold text-white">Cartera actual</h2>
      <div class="mt-4 overflow-x-auto rounded-2xl border border-slate-800">
        <table class="w-full min-w-[760px] text-sm">
          <thead class="bg-slate-900/80 text-left text-xs uppercase tracking-wider text-slate-400">
            <tr>
              <th class="px-4 py-3">Activo</th><th class="px-4 py-3 text-right">Cant.</th>
              <th class="px-4 py-3 text-right">Precio</th><th class="px-4 py-3">Fuente</th>
              <th class="px-4 py-3 text-right">Valor</th><th class="px-4 py-3 text-right">Peso</th>
              <th class="px-4 py-3 text-right">Objetivo</th><th class="px-4 py-3 text-right">Desv.</th>
              <th class="px-4 py-3 text-right">Estado</th>
            </tr>
          </thead>
          <tbody id="tablaActivos"></tbody>
        </table>
      </div>
    </section>

    <section class="mt-10 grid gap-6 lg:grid-cols-2">
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 class="text-lg font-bold text-white">Alertas diarias</h2>
        <ul id="listaAlertas" class="mt-4 space-y-2 text-sm"></ul>
      </div>
      <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 class="text-lg font-bold text-white">Propuesta de rebalanceo</h2>
        <div class="mt-4 overflow-x-auto">
          <table class="w-full min-w-[480px] text-sm">
            <thead class="text-left text-xs uppercase tracking-wider text-slate-400">
              <tr>
                <th class="py-2">Operación</th><th>Activo</th>
                <th class="text-right">Cantidad</th><th class="text-right">USD</th>
              </tr>
            </thead>
            <tbody id="tablaOps"></tbody>
          </table>
        </div>
        <p id="resumenOps" class="mt-4 text-xs text-slate-500"></p>
      </div>
    </section>

    <section class="mt-10">
      <h2 class="text-lg font-bold text-white">Centro de investigación</h2>
      <div id="gridRecursos" class="mt-4 grid gap-4 md:grid-cols-2"></div>
    </section>

    <footer class="mt-12 border-t border-slate-800 pt-6 text-xs text-slate-500">
      ZION Risk Guardian · API local: <code class="text-emerald-400">/api/estado</code> · Ninguna orden se ejecuta automáticamente.
    </footer>
  </main>

<script>
const $ = s => document.querySelector(s);
const fmtMoney = n => new Intl.NumberFormat('en-US', {style:'currency', currency:'USD'}).format(n || 0);
const fmtNum = (n, d=4) => (n ?? 0).toLocaleString('en-US', {minimumFractionDigits:d, maximumFractionDigits:d});
const fmtPct = n => (n * 100).toFixed(1) + '%';
const esc = v => (v ?? '').toString().replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

function badgeEstado(e){
  const map = {OK:['bg-emerald-500/15','text-emerald-300'], Aviso:['bg-amber-500/15','text-amber-300'], Alerta:['bg-rose-500/15','text-rose-300']};
  const c = map[e] || map.OK;
  return `<span class="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${c[0]} ${c[1]}">${esc(e)}</span>`;
}

function pintarStats(d){
  const c = d.cumple ? 'text-emerald-300' : 'text-rose-300';
  const pnlColor = d.pnl >= 0 ? 'text-emerald-300' : 'text-rose-300';
  const items = [
    ['Capital total', fmtMoney(d.total), ''],
    ['Invertido', fmtMoney(d.invertido), fmtPct(d.invertido / (d.total || 1))],
    ['Efectivo', fmtMoney(d.efectivo), fmtPct(d.cash_pct / 100)],
    ['P&L latente', fmtMoney(d.pnl), pnlColor],
    ['HHI', d.hhi.toFixed(4), 'máx 0.25'],
    ['BTC (objetivo)', fmtPct(d.btc_final), 'máx 40%'],
    ['Desviación total', d.desv_total.toFixed(1) + ' pp', ''],
    ['Estado', d.cumple ? '✅ CUMPLE' : '❌ NO CUMPLE', c],
  ];
  $('#stats').innerHTML = items.map(([t, v, sub]) => `
    <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
      <p class="text-xs text-slate-400">${esc(t)}</p>
      <p class="mt-1 text-2xl font-bold tabular-nums ${esc(sub)}">${esc(v)}</p>
    </div>`).join('');
}

function pintarActivos(d){
  $('#tablaActivos').innerHTML = d.activos.map(a => `
    <tr class="border-t border-slate-800">
      <td class="px-4 py-3 font-semibold text-white">${esc(a.sym)}</td>
      <td class="px-4 py-3 text-right tabular-nums">${fmtNum(a.qty)}</td>
      <td class="px-4 py-3 text-right tabular-nums">${fmtMoney(a.px)}</td>
      <td class="px-4 py-3 text-xs ${a.fuente === 'real' ? 'text-emerald-300' : a.fuente === 'demo' ? 'text-amber-300' : 'text-slate-400'}">${esc(a.fuente)}</td>
      <td class="px-4 py-3 text-right tabular-nums">${fmtMoney(a.valor)}</td>
      <td class="px-4 py-3 text-right tabular-nums">${fmtPct(a.peso)}</td>
      <td class="px-4 py-3 text-right tabular-nums text-slate-400">${a.objetivo != null ? fmtPct(a.objetivo) : '—'}</td>
      <td class="px-4 py-3 text-right tabular-nums">${a.desv_pp >= 0 ? '+' : ''}${a.desv_pp.toFixed(1)} pp</td>
      <td class="px-4 py-3 text-right">${badgeEstado(a.estado)}</td>
    </tr>`).join('');
}

function pintarAlertas(d){
  const criticas = d.alertas.slice(0, -1);
  const total = d.alertas[d.alertas.length - 1] || '';
  $('#listaAlertas').innerHTML = (criticas.length ? criticas : ['✔ Cartera alineada con objetivos (sin alertas críticas).'])
    .map(a => `<li class="text-slate-300">${esc(a.trim())}</li>`).join('')
    + `<li class="text-slate-500 text-sm">${esc(total.trim())}</li>`;
}

function pintarOps(d){
  const ops = d.operaciones.ops || [];
  $('#tablaOps').innerHTML = ops.length ? ops.map(o => `
    <tr class="border-t border-slate-800">
      <td class="px-4 py-3 font-semibold ${o.accion === 'COMPRAR' ? 'text-emerald-300' : 'text-rose-300'}">${o.accion}</td>
      <td class="px-4 py-3 font-semibold text-white">${esc(o.sym)}</td>
      <td class="px-4 py-3 text-right tabular-nums">${fmtNum(o.redondeo)}</td>
      <td class="px-4 py-3 text-right tabular-nums">${fmtMoney(o.usd)}</td>
    </tr>`).join('')
    : '<tr><td colspan="4" class="px-4 py-4 text-center text-slate-400">Sin operaciones necesarias.</td></tr>';
  $('#resumenOps').textContent = `Total VENDER ${fmtMoney(d.operaciones.total_vender)} · COMPRAR ${fmtMoney(d.operaciones.total_comprar)} · Balance ${fmtMoney(d.operaciones.balance)}`;
}

function pintarRecursos(d){
  $('#gridRecursos').innerHTML = d.recursos.map(c => `
    <div class="rounded-2xl border border-slate-800 bg-slate-900/60 p-5">
      <h3 class="text-sm font-semibold text-white">${esc(c.titulo)}</h3>
      <p class="mt-1 text-xs text-slate-400">${esc(c.motivo)}</p>
      <div class="mt-3 flex flex-wrap gap-2">
        ${c.urls.map(([label, url]) => `<a href="${esc(url)}" target="_blank" rel="noopener" class="inline-flex items-center gap-1 text-sm text-emerald-300 hover:text-emerald-200 hover:underline">${esc(label)} →</a>`).join('')}
      </div>
    </div>`).join('');
}

async function refrescar(){
  try {
    const res = await fetch('/api/estado', {cache: 'no-store'});
    const d = await res.json();
    $('#chipProveedor').textContent = 'Precios: ' + d.proveedor;
    $('#chipGenerado').textContent = 'Generado ' + d.generado;
    pintarStats(d); pintarActivos(d); pintarAlertas(d); pintarOps(d); pintarRecursos(d);
  } catch (e) {
    $('#chipGenerado').textContent = 'Sin conexión: ' + e.message;
  }
  setTimeout(refrescar, 30000);
}
refrescar();
</script>
</body>
</html>"""


def main():
    global args
    ap = argparse.ArgumentParser(description="ZION Servidor Web v1.0")
    ap.add_argument("--demo", action="store_true", help="Sin internet (precios demo/CSV)")
    ap.add_argument("--host", default="127.0.0.1", help="IP a escuchar")
    ap.add_argument("--puerto", type=int, default=8080, help="Puerto")
    ap.add_argument("--permitir-origen", action="store_true",
                    help="Añade Access-Control-Allow-Origin: *")
    args = ap.parse_args()

    print(f"ZION Servidor activo → http://{args.host}:{args.puerto}")
    print(f"  Modo demo: {'SÍ (sin internet)' if args.demo else 'NO (precios reales)'}")
    print("  Endpoints: /  y  /api/estado")
    print("  Detener: Ctrl+C")

    servidor = ThreadingHTTPServer((args.host, args.puerto), Handler)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nDetenido.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()

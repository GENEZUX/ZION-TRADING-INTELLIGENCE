import sqlite3
import math
import json
from pathlib import Path
from datetime import datetime

DB_PATH = Path("data/zion.db")
OUTPUT_PATH = Path("web_publica/index.html")
OUTPUT_PATH.parent.mkdir(exist_ok=True)

def ultima_ingesta_etf():
    """Timestamp de la última ingesta de ETF.
    Prueba primero data/zion.db y, si no tiene la tabla, cae a zion.db (raíz).
    """
    candidatos = [str(DB_PATH), "zion.db"]
    for db_path in candidatos:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            try:
                row = conn.execute("SELECT MAX(ingested_at) FROM etf_flows").fetchone()
                if row and row[0]:
                    return row[0]
            finally:
                conn.close()
        except Exception:
            # Si la tabla no existe en esta DB, probamos la siguiente
            continue
    print("[WARN] ultima_ingesta_etf: no se encontró etf_flows en ninguna DB")
    return None


def ultima_corrida_funding():
    """Devuelve (corrida_ts_utc, snapshot_ts_utc) desde el JSON de log."""
    try:
        import json as _json
        log_path = Path("data/last_funding_run.json")
        if not log_path.exists():
            return (None, None)
        data = _json.loads(log_path.read_text(encoding="utf-8"))
        snap_ts = data.get("snapshot_ts_utc")
        if (not snap_ts) or ("fecha del archivo" in str(snap_ts)):
            try:
                snaps = sorted(Path("data").glob("perp_snapshot_*.json"))
                if snaps:
                    sd = _json.loads(snaps[-1].read_text(encoding="utf-8"))
                    snap_ts = sd.get("captured_at_utc") or sd.get("captured_at") or snap_ts
            except Exception:
                pass
        return (data.get("corrida_ts_utc"), snap_ts)
    except Exception as e:
        print(f"[WARN] ultima_corrida_funding: {e}")
        return (None, None)
    except Exception as e:
        print(f"[WARN] ultima_corrida_funding: {e}")
        return None


def edad_snapshot_horas(snapshot_ts):
    """Devuelve la edad del snapshot en horas, o None si no se puede calcular."""
    if not snapshot_ts:
        return None
    from datetime import datetime as _dt
    from datetime import timezone as _tz
    txt = str(snapshot_ts).strip()
    if " (fecha del archivo)" in txt:
        txt = txt.split(" (fecha del archivo)")[0].strip()
    if len(txt) == 10:
        try:
            import json as _json2
            snaps = sorted(Path("data").glob("perp_snapshot_*.json"))
            if snaps:
                sd = _json2.loads(snaps[-1].read_text(encoding="utf-8"))
                cap = sd.get("captured_at_utc") or sd.get("captured_at")
                if cap:
                    txt = str(cap).strip()
        except Exception:
            pass
    try:
        snap_dt = _dt.fromisoformat(txt.replace("Z", "+00:00"))
        if snap_dt.tzinfo is None:
            snap_dt = snap_dt.replace(tzinfo=_tz.utc)
        return (_dt.now(_tz.utc) - snap_dt).total_seconds() / 3600.0
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S UTC", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
        try:
            snap_dt = _dt.strptime(txt, fmt).replace(tzinfo=_tz.utc)
            return (_dt.now(_tz.utc) - snap_dt).total_seconds() / 3600.0
        except ValueError:
            continue
    return None


def calcular_riesgo():
    # ZION_RISK_ALIGN_PATCH_V1
    # Align risk/correlation calculations by 5-minute buckets and filter low-sample series.
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT instrument_id, source_id, event_time_utc, close "
            "FROM normalized_records WHERE quality_status = 'ok' "
            "ORDER BY event_time_utc ASC"
        ).fetchall()

        raw_count = {}
        bucketed = {}

        for inst, source, ts, close in rows:
            if close is None:
                continue
            try:
                cf = float(close)
            except Exception:
                continue
            if cf <= 0:
                continue

            key = f"{inst} ({source})"
            raw_count[key] = raw_count.get(key, 0) + 1

            s = str(ts)
            if len(s) >= 16 and s[10] == "T" and s[13] == ":":
                try:
                    hour = int(s[11:13])
                    minute = int(s[14:16])
                    bm = (minute // 5) * 5
                    bkey = f"{s[:10]}T{hour:02d}:{bm:02d}:00Z"
                except Exception:
                    bkey = s[:10]
            else:
                bkey = s[:10]

            bucketed.setdefault(key, {})[bkey] = cf

        metricas = {}
        bucket_series = {}
        MIN_BUCKET = 30
        MIN_SYNTHETIC_RAW = 100

        for key, buckets in bucketed.items():
            if "synthetic" in key and raw_count.get(key, 0) < MIN_SYNTHETIC_RAW:
                print(f"[SKIP] {key}: synthetic raw < {MIN_SYNTHETIC_RAW}")
                continue

            sorted_keys = sorted(buckets.keys())
            prices = [buckets[k] for k in sorted_keys]

            if len(prices) < MIN_BUCKET:
                continue

            retornos = [
                (prices[i] - prices[i - 1]) / prices[i - 1]
                for i in range(1, len(prices))
                if prices[i - 1] != 0
            ]

            if not retornos:
                continue

            media = sum(retornos) / len(retornos)
            varianza = sum((r - media) ** 2 for r in retornos) / len(retornos)
            volatilidad = math.sqrt(varianza)
            var_95 = media - (1.65 * volatilidad)

            metricas[key] = {
                "volatilidad": round(volatilidad * 100, 4),
                "var_95": round(var_95 * 100, 4),
                "datos": len(prices),
            }

            bucket_series[key] = {k: buckets[k] for k in sorted_keys}

        correlaciones = {}
        MIN_CORR_POINTS = 24
        activos = [a for a in bucket_series.keys() if "synthetic" not in a]

        for i in range(len(activos)):
            for j in range(i + 1, len(activos)):
                a, b = activos[i], activos[j]
                common = sorted(set(bucket_series[a].keys()) & set(bucket_series[b].keys()))

                if len(common) < MIN_CORR_POINTS + 1:
                    continue

                pa = [bucket_series[a][k] for k in common]
                pb = [bucket_series[b][k] for k in common]

                ra = [
                    (pa[x] - pa[x - 1]) / pa[x - 1]
                    for x in range(1, len(pa))
                    if pa[x - 1] != 0
                ]
                rb = [
                    (pb[x] - pb[x - 1]) / pb[x - 1]
                    for x in range(1, len(pb))
                    if pb[x - 1] != 0
                ]

                n = min(len(ra), len(rb))
                if n < MIN_CORR_POINTS:
                    continue

                ra = ra[:n]
                rb = rb[:n]

                ma = sum(ra) / n
                mb = sum(rb) / n

                cov = sum((ra[k] - ma) * (rb[k] - mb) for k in range(n)) / n
                va = sum((x - ma) ** 2 for x in ra) / n
                vb = sum((x - mb) ** 2 for x in rb) / n

                if va > 0 and vb > 0:
                    correlaciones[f"{a} vs {b}"] = round(cov / (math.sqrt(va) * math.sqrt(vb)), 4)

        return metricas, correlaciones
    finally:
        conn.close()


def cargar_senales_funding():
    """Lee las senales del ultimo snapshot de perpetuos. Vacio si no hay tablas."""
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        existe = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='funding_signals'"
        ).fetchone()[0]
        if not existe:
            return [], None
        rows = conn.execute(
            """SELECT kind, base_asset, venue_long, venue_short, edge_apr, score,
                      rationale, risk_flags_json, captured_at_utc
               FROM funding_signals
               WHERE captured_at_utc = (SELECT MAX(captured_at_utc) FROM funding_signals)
               ORDER BY score DESC"""
        ).fetchall()
        senales = [{
            "kind": r[0], "base_asset": r[1], "venue_long": r[2], "venue_short": r[3],
            "edge_apr": r[4], "score": r[5], "rationale": r[6],
            "flags": json.loads(r[7] or "[]"), "captured": r[8],
        } for r in rows]
        captured = senales[0]["captured"] if senales else None
        return senales, captured
    except sqlite3.Error:
        return [], None
    finally:
        conn.close()


def _bloque_funding(titulo, senales, vacio="(sin senales)"):
    if not senales:
        return f'<h3 class="grp">{titulo}</h3><p class="none">{vacio}</p>'
    html = f'<h3 class="grp">{titulo}</h3>'
    html += ('<table><thead><tr><th>Activo</th><th>Edge / Intensidad</th>'
             '<th>Score</th><th>Detalle</th></tr></thead><tbody>')
    for s in senales:
        flags = "".join(f' <span class="flag">{f}</span>' for f in s["flags"])
        valor = f"{s['edge_apr']:+.2f}% TAE" if s["kind"] == "arbitrage" else f"{s['edge_apr']:+.1f}%"
        html += (f"<tr><td><strong>{s['base_asset']}</strong></td>"
                 f"<td class='green'>{valor}</td>"
                 f"<td>{s['score']}</td>"
                 f"<td>{s['rationale']}{flags}</td></tr>")
    html += "</tbody></table>"
    return html


def _seccion_funding(senales, captured):
    html = "<h2>Se&ntilde;ales de Funding en Perpetuos</h2>"
    if not senales:
        return html + ('<p class="none">Sin escaneos de funding registrados. '
                       'Ejecuta <code>python run_funding_scan.py</code>.</p>')
    html += f'<p class="sub">Snapshot: {captured}</p>'
    arb = [s for s in senales if s["kind"] == "arbitrage"]
    sq = [s for s in senales if s["kind"] == "squeeze"]
    eu = [s for s in senales if s["kind"] == "euphoria"]
    tr = [s for s in senales if s["kind"] == "trampa_rotacion"]
    html += _bloque_funding("Arbitraje delta-neutral", arb,
                            "(sin divergencias ejecutables)")
    html += _bloque_funding("Squeeze de shorts", sq)
    html += _bloque_funding("Euforia de longs", eu)
    html += _bloque_funding("Trampas de rotaci&oacute;n &mdash; no entrar", tr,
                            "(sin rotaci&oacute;n an&oacute;mala)")
    return html


def generar_html():
    metricas, correlaciones = calcular_riesgo()
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    velas = conn.execute("SELECT COUNT(*) FROM normalized_records").fetchone()[0]
    runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    cuarentena = conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
    conn.close()

    senales_funding, captured_funding = cargar_senales_funding()

    fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ultima_etf = ultima_ingesta_etf()
    _fund_corrida, _fund_snapshot = ultima_corrida_funding()
    # Etiquetamos UTC explícitamente
    ultima_fund = f"{_fund_corrida} (snapshot: {_fund_snapshot or 'N/A'})" if _fund_corrida else None
    ultima_etf_utc = f"{ultima_etf} UTC" if ultima_etf else "N/A"
    _edad_h = edad_snapshot_horas(_fund_snapshot)
    if _edad_h is None:
        _banner_frescura = ""
    elif _edad_h > 24:
        _banner_frescura = (
            '<div style="background:#8b0000;color:#fff;padding:12px 16px;'
            'border-radius:6px;margin:12px 0;font-weight:bold;">'
            'ALERTA: SNAPSHOT DE FUNDING OBSOLETO: tiene {:.1f} horas '
            '(mas de 24h). Las senales de squeeze/euforia/arbitraje '
            'pueden no ser ejecutables hoy.</div>'
        ).format(_edad_h)
    else:
        _banner_frescura = (
            '<div style="background:#1e4d1e;color:#d4ffd4;padding:8px 12px;'
            'border-radius:6px;margin:12px 0;font-size:0.9em;">'
            'Snapshot de funding fresco: {:.1f}h de antiguedad.</div>'
        ).format(_edad_h)

    
    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>ZION Trading Intelligence - Web</title>
    <style>
        body {{ background: #0d1117; color: #c9d1d9; font-family: 'Segoe UI', sans-serif; padding: 40px; }}
        .container {{ max-width: 1200px; margin: 0 auto; }}
        h1 {{ color: #e6b800; border-bottom: 1px solid #30363d; padding-bottom: 20px; }}
        .grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; margin-bottom: 30px; }}
        .card {{ background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 20px; text-align: center; }}
        .card h3 {{ margin: 0; color: #8b949e; font-size: 14px; text-transform: uppercase; }}
        .card .num {{ font-size: 36px; font-weight: bold; color: #58a6ff; margin-top: 10px; }}
        table {{ width: 100%; border-collapse: collapse; margin-bottom: 30px; }}
        th, td {{ text-align: left; padding: 12px; border-bottom: 1px solid #30363d; }}
        th {{ color: #8b949e; font-size: 13px; text-transform: uppercase; }}
        .red {{ color: #f85149; }}
        .green {{ color: #3fb950; }}
        .sub {{ color: #8b949e; font-size: 13px; margin-top: -8px; }}
        .grp {{ color: #e6b800; font-size: 15px; margin-top: 26px; margin-bottom: 6px; }}
        .flag {{ display: inline-block; background: #21262d; color: #8b949e; border: 1px solid #30363d; border-radius: 4px; padding: 2px 7px; font-size: 11px; margin-left: 6px; }}
        .none {{ color: #8b949e; font-style: italic; padding: 10px 0; }}
        .footer {{ text-align: center; color: #8b949e; font-size: 12px; margin-top: 40px; }}
    </style>
</head>
<body>
        {_banner_frescura}
    <div class="container">
        <h1>ZION Trading Intelligence</h1>
        <p>Reporte generado el {fecha}</p>
        <p style="font-size:0.85em;color:#888;">
          Última ingesta ETF: <b>{ultima_etf_utc}</b> &nbsp;|&nbsp;
          Última corrida funding: <b>{ultima_fund or 'N/A'}</b>
        </p>
        
        <div class="grid">
            <div class="card"><h3>Velas</h3><div class="num">{velas}</div></div>
            <div class="card"><h3>Runs</h3><div class="num">{runs}</div></div>
            <div class="card"><h3>Cuarentena</h3><div class="num">{cuarentena}</div></div>
        </div>

        <h2>Motor de Riesgo</h2>
        <table>
            <thead><tr><th>Activo</th><th>Volatilidad</th><th>VaR 95%</th><th>Datos</th></tr></thead>
            <tbody>"""
    
    for activo, m in sorted(metricas.items()):
        color = "red" if m['volatilidad'] > 2 else "green"
        html += f"<tr><td>{activo}</td><td class='{color}'>{m['volatilidad']}%</td><td class='red'>{m['var_95']}%</td><td>{m['datos']}</td></tr>"
    
    html += """</tbody></table>
        <h2>Matriz de Correlación</h2>
        <table>
            <thead><tr><th>Par</th><th>Correlación</th></tr></thead>
            <tbody>"""
            
    for par, corr in sorted(correlaciones.items()):
        color = "red" if abs(corr) > 0.7 else "green"
        html += f"<tr><td>{par}</td><td class='{color}'>{corr}</td></tr>"

    html += """</tbody></table>"""
    html += _seccion_funding(senales_funding, captured_funding)
    html += """
        <div class="footer">ZION Trading Intelligence - Generado por la Bestia</div>
    </div>
</body>
</html>"""
    
    OUTPUT_PATH.write_text(html, encoding="utf-8")
    print(f"✅ Web generada en: {OUTPUT_PATH}")

if __name__ == "__main__":
    generar_html()

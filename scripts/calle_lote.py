"""Lote Mapillary 2023+ para las vías PRIORITARIAS (método v2 de scripts/poc/calle_*.py, sin cambios de método).
 1. <slug>_cobertura.geojson (todas): un Point por estación de 50 m y calzada, con_foto 2023+ a <=25 m (usa data/mapillary/<slug>/meta.json).
 2. <slug>.geojson (vías con pct_cubierto >= 50 en docs/evaluacion/mapillary_cobertura.csv): ancho por imagen por tramo.
Token SOLO por env MLY. Reanudable. Uso (desde la raíz): MLY=... python scripts/calle_lote.py [--solo Vía ...] [--min-pct 50] [--forzar]"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import os
import resource
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
os.chdir(RAIZ)
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts" / "poc")]
os.environ.setdefault("MLY", "")
import calle_fetch as cf  # noqa: E402
import calle_medir as cm  # noqa: E402
import numpy as np  # noqa: E402
from shapely.geometry import LineString, Point  # noqa: E402

from platinus import mapa  # noqa: E402
from platinus.prioritarias import PRIORITARIAS  # noqa: E402

SALIDA = RAIZ / "data" / "resultados" / "mapillary"
CSV_COB = RAIZ / "docs" / "evaluacion" / "mapillary_cobertura.csv"
DIST = 25.0


def estaciones(via, paso=50.0):
    """Como calle_fetch.estaciones, pero incluye calzadas de doble sentido ('ambos'); omite 'otro' (enlaces, glorietas)."""
    from platinus import corridor
    c = corridor.identificar(via)
    out = []
    for v in c.vias:
        sen = c.sentidos.get(v.id)
        if v.linea is None or sen not in ("A→B", "B→A", "ambos"):
            continue
        L = v.linea.length
        for d in np.arange(paso / 2, L, paso):
            p0, p1, q = v.linea.interpolate(d), v.linea.interpolate(min(d + 3, L)), v.linea.interpolate(max(d - 3, 0))
            dx, dy = p1.x - q.x, p1.y - q.y
            n = float(np.hypot(dx, dy)) or 1.0
            out.append((f"{v.id}:{int(d)}", float(p0.x), float(p0.y), dx / n, dy / n, sen))
    return out


def _slug_meta(via):
    from platinus import fuente_mapillary as fm
    return fm.slug(via)


def cobertura_geojson(via, ests, meta_nombre="meta.json"):
    meta = json.loads((RAIZ / "data" / "mapillary" / _slug_meta(via) / meta_nombre).read_text())
    imgs = meta["imagenes"]
    if imgs:
        xy = [cm.L2U.transform(*r["computed_geometry"]["coordinates"][:2]) for r in imgs]
        pts = [Point(p) for p in xy]
        fechas = [r["captured_at"] for r in imgs]
    feats = []
    for s, x, y, _ux, _uy, sen in ests:
        near = [i for i, p in enumerate(pts) if abs(p.x - x) < DIST and abs(p.y - y) < DIST and p.distance(Point(x, y)) <= DIST] if imgs else []
        f = max((fechas[i] for i in near), default=None)
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(c, 6) for c in cf.U2L.transform(x, y)]},
                      "properties": {"estacion": s, "sentido": sen, "con_foto": bool(near), "n_fotos": len(near),
                                     "fecha_mas_reciente": datetime.datetime.fromtimestamp(f / 1000, datetime.UTC).strftime("%Y-%m-%d") if f else None}})
    return {"type": "FeatureCollection", "features": feats}


H_MIN, H_MAX = 1.2, 3.5  # altura de cámara plausible (m) para la mediana global; fuera -> se rechaza, no se usa
RECHAZOS: Counter = Counter()  # motivo -> n de fotos/secuencias descartadas (se imprime por vía)


def tiene_segmentacion(dets):
    """Mapillary solo segmenta semánticamente (calzada, cielo...) fotos recientes; las antiguas traen solo objetos (postes, señales)."""
    return any(d["value"] == "construction--flat--road" for d in dets)


def _proc_seguro(im):
    """procesar_imagen; una foto con metadatos/detecciones rotos o SIN segmentación semántica se descarta (None) en vez de tumbar la vía."""
    try:
        if (im.get("height") or 0) <= 0 or (im.get("width") or 0) <= 0:
            return None
        if not tiene_segmentacion(cm.det_cache(im["id"])):
            RECHAZOS["sin_segmentacion_" + str(datetime.datetime.fromtimestamp(int(im["captured_at"]) / 1000, datetime.UTC).year)] += 1
            return None
        return cm.procesar_imagen(im)
    except Exception:  # noqa: BLE001
        return None


def _puntos(mask, r, h, gx, gy, hd):
    """cm.puntos; foto con horizonte bajo el borde inferior (sin suelo visible) -> sin puntos."""
    try:
        return cm.puntos(mask, r, h, gx, gy, hd)
    except ValueError:
        return np.empty((0, 2))


def medir_estaciones(ests):
    """Réplica en función del bloque principal de calle_medir.py (mismo método v2)."""
    sel = [cm.elegir(e) for e in ests]
    imgs = {c[1]["id"]: c[1] for s in sel for c in s}
    with ThreadPoolExecutor(6) as ex:
        proc = {k: v for k, v in zip(imgs, ex.map(_proc_seguro, imgs.values()), strict=False) if v is not None}
    hs = {}
    sel = [[c for c in s if c[1]["id"] in proc] for s in sel]
    for i, r in proc.items():
        hs.setdefault(imgs[i]["sequence"], []).extend(cm.h_imagen(r))
    gl = [x for v in hs.values() for x in v]
    h_glob = float(np.median(gl)) if len(gl) >= 10 else 1.5
    if not H_MIN <= h_glob <= H_MAX:  # mediana absurda (p. ej. 8.68 m): sin altura válida, las secuencias sin h propia se rechazan
        RECHAZOS["h_global_implausible"] += 1
        h_glob = None
    h_seq = {s: (float(np.median(v)), len(v)) for s, v in hs.items() if len(v) >= 5 and 1.0 <= np.median(v) <= 2.2}
    if h_glob is not None:
        h_seq.update({s: (h_glob, 0) for s in hs if s not in h_seq})
    sin_h = sum(c[1]["sequence"] not in h_seq for s in sel for c in s)
    if sin_h:
        RECHAZOS["foto_sin_altura"] += sin_h
    sel = [[c for c in s if c[1]["sequence"] in h_seq] for s in sel]
    out = []
    for e, s in zip(ests, sel, strict=False):
        row = {"s": e["s"], "sen": e["sen"], "fotos": [], "fechas": [], "lum": []}
        P, muestras_islas = [], []
        for c in s:
            im = c[1]
            r = proc[im["id"]]
            g = cm.L2U.transform(*im["computed_geometry"]["coordinates"])
            hd = np.radians(im["computed_compass_angle"])
            h = h_seq[im["sequence"]][0]
            P.append(_puntos(r["road"], r, h, g[0], g[1], hd))
            muestras_islas.append(_puntos(r["isla"], r, h, g[0], g[1], hd))
            row["fotos"].append(im["id"])
            row["fechas"].append(datetime.datetime.fromtimestamp(int(im["captured_at"]) / 1000, datetime.UTC).strftime("%Y-%m-%d"))
            if r["lum"]:
                row["lum"].append(r["lum"])
        row["res"] = cm.ancho_union(e, np.vstack(P), np.vstack(muestras_islas)) if P else None
        out.append(row)
    return out, h_glob


def contrato(ests, filas):
    """Un Feature por tramo de 50 m: pareja A→B + B→A más cercana (<60 m); calzada sin pareja -> ancho_m null, completo false."""
    rows = list(zip(ests, filas, strict=False))
    A = [(e, r) for e, r in rows if e["sen"] in ("A→B", "ambos")]
    B = [(e, r) for e, r in rows if e["sen"] == "B→A"]
    usados = set()
    feats = []

    def lado(x):
        return None if not x else round(x["w"], 1)

    def emitir(e, r, fb):
        ra, rb = r["res"], (fb[1]["res"] if fb else None)
        if not ra and not rb:
            return
        pa = np.array([e["x"], e["y"]])
        u = np.array([e["ux"], e["uy"]])
        n = np.array([-u[1], u[0]])
        sa, sb = (ra, rb) if e["sen"] != "B→A" else (rb, ra)
        if e["sen"] == "ambos":
            sa = sb = None
        if fb is None:
            sa, sb = (ra, None) if e["sen"] != "B→A" else (None, ra)
        fechas = r["fechas"] + (fb[1]["fechas"] if fb else [])
        nf = len(r["fotos"]) + (len(fb[1]["fotos"]) if fb else 0)
        lum = [muestra[0] for rr in ([r] + ([fb[1]] if fb else [])) for muestra in rr["lum"]]
        p = {"metodo": "imagen", "material": "desconocido", "estacion": e["s"], "ancho_sentido_a_m": lado(sa), "ancho_sentido_b_m": lado(sb),
             "fecha_mas_reciente": max(fechas) if fechas else None, "n_fotos": nf,
             "anios_fotos": sorted({int(f[:4]) for f in fechas}) if fechas else [],
             "anio_foto_mas_antigua": int(min(fechas)[:4]) if fechas else None,
             "luminancia_calzada": round(float(np.median(lum)), 0) if lum else None}
        if e["sen"] == "ambos" or fb is None:  # calzada única (doble sentido o sin calzada opuesta a <60 m): la corrida transversal es el ancho total
            mid = pa
            if ra:
                p.update(nota="calzada única", ancho_m=round(ra["w"], 1), ancho_min_m=round(ra["p10"], 1), ancho_max_m=round(ra["p90"], 1), camellon_m=None, completo=True,
                         confianza=round(float(np.clip(0.1 * nf - (ra["p90"] - ra["p10"]) / ra["w"] * 0.5, 0.05, 0.7)), 2))
        elif ra and rb:
            pb = np.array([fb[0]["x"], fb[0]["y"]])
            mid = (pa + pb) / 2
            t = ra["w"] + rb["w"]
            sep = abs((pb - pa) @ n)
            p.update(ancho_m=round(t, 1), ancho_min_m=round(ra["p10"] + rb["p10"], 1), ancho_max_m=round(ra["p90"] + rb["p90"], 1),
                     camellon_m=round(max(0.0, sep - t / 2), 1), completo=True,
                     confianza=round(float(np.clip(0.1 * nf - (ra["p90"] - ra["p10"] + rb["p90"] - rb["p10"]) / t * 0.5, 0.05, 0.7)), 2))
        else:
            mid = pa
            w = ra or rb
            p.update(ancho_m=None, ancho_min_m=round(w["p10"], 1), ancho_max_m=round(w["p90"], 1), camellon_m=None, completo=False, confianza=0.05,
                     nota="solo una calzada con fotos propias (la otra sin foto <=10 m o sin pareja)")
        ln = LineString([cf.U2L.transform(*(mid - 25 * u)), cf.U2L.transform(*(mid + 25 * u))])
        feats.append({"type": "Feature", "geometry": ln.__geo_interface__, "properties": p})

    for e, r in A:
        c = [(np.hypot(f[0]["x"] - e["x"], f[0]["y"] - e["y"]), j) for j, f in enumerate(B)]
        c = [k for k in c if k[0] < 60 and e["sen"] != "ambos"]
        j = min(c)[1] if c else None
        if j is not None:
            usados.add(j)
        emitir(e, r, B[j] if j is not None else None)
    for j, (e, r) in enumerate(B):
        if j not in usados:
            emitir(e, r, None)
    return {"type": "FeatureCollection", "features": feats}


def _dump(ruta, obj):
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, ruta)


def _error(via, err):
    f = SALIDA / "_errores.csv"
    nuevo = not f.exists()
    with f.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if nuevo:
            w.writerow(["via", "error"])
        w.writerow([via, str(err).replace("\n", " | ")[:300]])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", nargs="*")
    ap.add_argument("--min-pct", type=float, default=50.0)
    ap.add_argument("--forzar", action="store_true")
    ap.add_argument("--todos", action="store_true",
                    help="fotos 2011+ (meta_todos.json, % de mapillary_cobertura_todos_anios.csv) -> data/resultados/mapillary_todos/")
    ap.add_argument("--sin-medir", action="store_true", help="solo cobertura (no requiere token)")
    a = ap.parse_args()
    if not a.sin_medir and not os.environ.get("MLY"):
        sys.exit("falta variable de entorno MLY")
    global SALIDA
    meta_nombre, col = "meta.json", "pct_cubierto"
    csv_cob = CSV_COB
    if a.todos:
        SALIDA = RAIZ / "data" / "resultados" / "mapillary_todos"
        csv_cob = RAIZ / "docs" / "evaluacion" / "mapillary_cobertura_todos_anios.csv"
        meta_nombre, col, cf.INICIO = "meta_todos.json", "pct_todos", "2011-01-01T00:00:00Z"
    cob = {r["via"]: float(r[col] or 0) for r in csv.DictReader(csv_cob.open(encoding="utf-8"))}
    SALIDA.mkdir(parents=True, exist_ok=True)
    for via in a.solo or PRIORITARIAS:
        slug = mapa._etiqueta(via)
        f_cob, f_med = SALIDA / f"{slug}_cobertura.geojson", SALIDA / f"{slug}.geojson"
        quiere_med = (not a.sin_medir) and cob.get(via, 0) >= a.min_pct
        if not a.forzar and f_cob.exists() and (f_med.exists() or not quiere_med):
            continue
        t0 = time.time()
        try:
            ests = estaciones(via)
            _dump(f_cob, cobertura_geojson(via, ests, meta_nombre))
            if quiere_med:
                with ThreadPoolExecutor(6) as ex:
                    met = list(ex.map(cf.consulta, ests))
                errs = sum(1 for m in met if m["err"])
                if errs > len(met) * 0.2:
                    raise RuntimeError(f"{errs}/{len(met)} consultas Mapillary con error")
                filas, hg = medir_estaciones(met)
                fc = contrato(met, filas)
                _dump(f_med, fc)
                n = len(fc["features"])
                c = sum(1 for x in fc["features"] if x["properties"]["completo"])
                print(f"{via}: {len(ests)} est, {n} tramos, {c} completos, h {hg if hg is None else round(hg, 2)}, rechazos {dict(RECHAZOS)}, {time.time()-t0:.0f}s, RAM {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1e6:.1f}GB", flush=True)
            else:
                print(f"{via}: cobertura {len(ests)} est", flush=True)
        except Exception as ex:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            tb = traceback.extract_tb(ex.__traceback__)[-1]
            _error(via, f"{type(ex).__name__}: {ex} ({Path(tb.filename).name}:{tb.lineno})")
            print("ERROR", via, str(ex)[:100], flush=True)


if __name__ == "__main__":
    main()

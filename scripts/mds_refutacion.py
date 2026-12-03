# ruff: noqa: E501, B023
"""Prueba de refutación MDS (docs/research/mds-refutacion.md): criterio fijado antes de correr.
Violación = semiancho del motor > semiancho libre de edificios − 1.0 m, por tramo de 50 m y lado.
Salidas: docs/evaluacion/mds_tramos.csv, mds_tasas.csv y columnas tope_mds_m2/cobertura_mds_pct en rango_m2.csv.
Uso: python scripts/mds_refutacion.py [vA vB]   (por defecto v5 v6; v6 define la clase de ancho)"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Polygon, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

from platinus import config, corridor, fuente_mds, techos

RAIZ = Path(__file__).resolve().parent.parent
RES = config.DATA_DIR / "resultados"
TRAMO_M, RANGO_M, PASO_M, COLCHON_HUELLA_M = 50.0, fuente_mds.RANGO_PERFIL_M, fuente_mds.PASO_PERFIL_M, 3.0
MARGEN_M = 1.0  # criterio fijo
CLASES = (("<12", 0, 12), ("12-15", 12, 15), (">=15", 15, 1e9))
A_UTM = Transformer.from_crs(4326, config.CRS_CALCULO, always_xy=True)


def huellas_utm(bbox):
    geos, _arbol = techos.huellas() or ([], None)
    x0, y0, x1, y1 = bbox
    caja = shapely.box(x0, y0, x1, y1)
    out = [g for g in geos if g.intersects(caja)]
    ruta = config.DATA_DIR / "huellas_ms" / "ms_hermosillo.geojson"
    if ruta.exists():
        for f in json.loads(ruta.read_text())["features"]:
            c = np.asarray(f["geometry"]["coordinates"][0])
            x, y = A_UTM.transform(c[:, 0], c[:, 1])
            if x0 < np.mean(x) < x1 and y0 < np.mean(y) < y1:
                out.append(Polygon(np.column_stack([x, y])))
    return STRtree(out) if out else None


def poligono_motor(v: dict):
    gs = []
    for k in ("medido", "inferido", "estimado"):
        g = (v.get("geometrias_categorias") or {}).get(k)
        if g:
            s = shape(g)
            gs.append(shapely.transform(s, lambda c: np.column_stack(A_UTM.transform(c[:, 0], c[:, 1]))))
    return unary_union(gs) if gs else None


def semis_motor(poly, p, n):
    """(semi_izq, semi_der) del polígono que contiene el eje (≤ 3 m) o None."""
    if poly is None:
        return None
    rayo = LineString([(p[0] - RANGO_M * n[0], p[1] - RANGO_M * n[1]), (p[0] + RANGO_M * n[0], p[1] + RANGO_M * n[1])])
    inter = poly.intersection(rayo)
    mejor, dmin = None, 3.0
    pt = shapely.Point(p)
    for g in shapely.get_parts(inter):
        if g.geom_type != "LineString" or g.is_empty:
            continue
        d = g.distance(pt)
        if d <= dmin:
            mejor, dmin = g, d
    if mejor is None:
        return None
    sg = [(x - p[0]) * n[0] + (y - p[1]) * n[1] for x, y in mejor.coords]
    return max(0.0, max(sg)), max(0.0, -min(sg))


def perfiles(sup, huellas, p, u, d_eje_xy):
    """Libre izq/der con edificio (primario) y con cualquier obstáculo alto. None si no evaluable."""
    n = np.array([-u[1], u[0]])
    zr = sup.mds_en(d_eje_xy[:, 0], d_eje_xy[:, 1])
    zref = float(np.nanmedian(zr)) if np.isfinite(zr).any() else np.nan
    s = np.arange(0.0, RANGO_M + 1e-9, PASO_M)
    res = []
    for lado in (1, -1):
        x, y = p[0] + lado * s * n[0], p[1] + lado * s * n[1]
        zs, zt = sup.mds_en(x, y), sup.mdt_en(x, y)
        h = fuente_mds.altura_sobre_terreno(zs, zt if np.isfinite(zt).any() else None, zref)
        if huellas is None:
            edif = np.zeros(len(s), bool)
        else:
            idx = huellas.query(shapely.points(x, y), predicate="dwithin", distance=COLCHON_HUELLA_M)
            edif = np.zeros(len(s), bool)
            edif[np.unique(idx[0])] = True
        a = fuente_mds.semiancho_libre(s, h, edif)
        b = fuente_mds.semiancho_libre(s, h, np.ones(len(s), bool))
        res.append((a, b))
    return res


def ic_boot(vias, filas, f, n=2000, seed=7):
    """Percentiles 2.5/97.5 de f(filas de vías remuestreadas) con remuestreo de vías."""
    rng = np.random.default_rng(seed)
    por_via = {v: [r for r in filas if r["via"] == v] for v in vias}
    est = []
    for _ in range(n):
        m = [r for v in rng.choice(vias, len(vias)) for r in por_via[v]]
        est.append(f(m))
    est = np.array([e for e in est if np.isfinite(e)])
    return (float(np.percentile(est, 2.5)), float(np.percentile(est, 97.5))) if len(est) else (np.nan, np.nan)


def main() -> None:
    va, vb = (sys.argv[1:3] + ["v5", "v6"][len(sys.argv[1:3]):])[:2]
    sup = fuente_mds.Superficie.local()
    cajas = [d.bounds for d in sup.mds]
    bbox = (min(b.left for b in cajas) - 100, min(b.bottom for b in cajas) - 100,
            max(b.right for b in cajas) + 100, max(b.top for b in cajas) + 100)
    huel = huellas_utm(bbox)
    filas, tope, cob = [], {}, {}
    for pb in sorted((RES / vb).glob("*.json")):
        pa = RES / va / pb.name
        if not pa.exists():
            continue
        meta = pb.with_suffix(".meta")
        nombre = json.loads(meta.read_text()).get("nombre", pb.stem) if meta.exists() else pb.stem
        va_, vb_ = json.loads(pa.read_text())["vialidades"][0], json.loads(pb.read_text())["vialidades"][0]
        polA, polB = poligono_motor(va_), poligono_motor(vb_)
        try:
            corr = corridor.identificar(nombre)
        except Exception as exc:  # noqa: BLE001
            print("sin corredor", nombre, str(exc)[:60])
            continue
        rects, total_m, eval_m = [], 0.0, 0.0
        for via in corr.vias:
            if len(via.xy) < 2:
                continue
            ln = LineString(via.xy)
            total_m += ln.length
            for k in range(int(np.ceil(ln.length / TRAMO_M))):
                d0, d1 = k * TRAMO_M, min((k + 1) * TRAMO_M, ln.length)
                dc = (d0 + d1) / 2
                pt = ln.interpolate(dc)
                if not sup.cubre(pt.x, pt.y):
                    continue
                q0, q1 = ln.interpolate(max(0, dc - 5)), ln.interpolate(min(ln.length, dc + 5))
                u = np.array([q1.x - q0.x, q1.y - q0.y])
                if np.hypot(*u) < 1e-6:
                    continue
                u /= np.hypot(*u)
                p = np.array([pt.x, pt.y])
                eje = np.array([[ln.interpolate(min(max(dc + t, 0), ln.length)).x,
                                 ln.interpolate(min(max(dc + t, 0), ln.length)).y] for t in range(-25, 26, 5)])
                (li_e, li_a), (ld_e, ld_a) = perfiles(sup, huel, p, u, eje)
                if li_e is None or ld_e is None:
                    continue
                eval_m += d1 - d0
                n = np.array([-u[1], u[0]])
                lo, hi = -ld_e[0], li_e[0]
                a = d1 - d0
                t0, t1 = u * (a / 2), -u * (a / 2)
                rects.append(Polygon([tuple(p + t0 + n * lo), tuple(p + t0 + n * hi), tuple(p + t1 + n * hi),
                                      tuple(p + t1 + n * lo)]))
                sa, sb = semis_motor(polA, p, n), semis_motor(polB, p, n)
                if sa is None or sb is None:
                    continue
                for lado, i, libre_e, libre_a in (("izq", 0, li_e, li_a), ("der", 1, ld_e, ld_a)):
                    if max(sa[i], sb[i]) <= 0:
                        continue
                    filas.append({"via": nombre, "d_m": round(dc), "lado": lado, f"semi_{va}": round(sa[i], 2),
                                  f"semi_{vb}": round(sb[i], 2), "ancho_m": round(sb[0] + sb[1], 2),
                                  "libre_m": libre_e[0], "libre_censurado": int(libre_e[1]),
                                  "libre_cualquiera_m": libre_a[0]})
        area = unary_union(rects).area if rects else 0.0
        tope[nombre], cob[nombre] = area, (100 * eval_m / total_m if total_m else 0.0)
        print(f"{nombre[:28]:28s} cob={cob[nombre]:5.1f}% tope={area:10.0f} n_tramo_lado={sum(r['via'] == nombre for r in filas)}")
    # tramos y tasas
    out = RAIZ / "docs" / "evaluacion"
    suf = "" if (va, vb) == ("v5", "v6") else f"_{va}_{vb}"  # otros pares: archivos aparte, sin tocar rango_m2
    with (out / f"mds_tramos{suf}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)

    def viol(r, v, margen=MARGEN_M, col="libre_m"):
        return r[f"semi_{v}"] > r[col] - margen

    def tasa(rs, v, **kw):
        return 100 * np.mean([viol(r, v, **kw) for r in rs]) if rs else np.nan

    def dif(rs, **kw):
        return tasa(rs, va, **kw) - tasa(rs, vb, **kw)

    tasas = []
    for nom, lo, hi in (*CLASES, ("todas", 0, 1e9)):
        rs = [r for r in filas if lo <= r["ancho_m"] < hi]
        vc = sorted({r["via"] for r in rs})
        if not rs:
            continue
        for var, kw in (("primario", {}), ("tol2m", {"margen": 2.0}), ("tol3m", {"margen": 3.0}),
                        ("cualquier_obstaculo", {"col": "libre_cualquiera_m"})):
            fila = {"clase": nom, "variante": var, "n_tramo_lado": len(rs), "n_vias": len(vc)}
            for v in (va, vb):
                a, b = ic_boot(vc, rs, lambda m, v=v: tasa(m, v, **kw))
                fila |= {f"tasa_{v}_pct": round(tasa(rs, v, **kw), 1), f"ic_{v}": f"[{a:.1f}; {b:.1f}]"}
            a, b = ic_boot(vc, rs, lambda m: dif(m, **kw))
            fila |= {f"dif_{va}_menos_{vb}_pp": round(dif(rs, **kw), 1), "ic_dif": f"[{a:.1f}; {b:.1f}]"}
            tasas.append(fila)
    with (out / f"mds_tasas{suf}.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(tasas[0]))
        w.writeheader()
        w.writerows(tasas)
    # rango_m2.csv: añade columnas sin tocar las demás
    ruta = out / "rango_m2.csv"
    if suf:
        print(f"tope total {sum(tope.values()):,.0f} m²")
        for t in tasas:
            if t["variante"] == "primario":
                print(t)
        return
    with ruta.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["tope_mds_m2"] = round(tope[r["via"]]) if r["via"] in tope else ""
        r["cobertura_mds_pct"] = round(cob[r["via"]], 1) if r["via"] in cob else ""
    flds = [c for c in rows[0] if c not in ("tope_mds_m2", "cobertura_mds_pct")] + ["tope_mds_m2", "cobertura_mds_pct"]
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=flds)
        w.writeheader()
        w.writerows(rows)
    print(f"tope total {sum(tope.values()):,.0f} m²; vías con cobertura>0: {sum(c > 0 for c in cob.values())}")
    for t in tasas:
        if t["variante"] == "primario":
            print(t)


if __name__ == "__main__":
    main()

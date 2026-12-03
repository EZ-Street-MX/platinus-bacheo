"""Evalúa el rechazo de techos (platinus/techos.py) sobre el banco común (#137). Uso:
  python scripts/eval_techos.py --particion evaluacion [--ref-geojson ms.geojson] --json salida.json
Variantes: base | osm | geom | osm+geom (SegmentadorClasico, gsd 1 m, ventanas congeladas).
FP = asfalto dentro de huellas de la referencia; con huellas OSM en el motor, la referencia OSM ya NO es
independiente
(FP ≈ 0 por construcción): se informa, no es evidencia. Independiente: --ref-geojson (p. ej. Microsoft).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import banco_comun as bc  # noqa: E402

from platinus import config, techos  # noqa: E402
from platinus.segmentacion import ASFALTO, SegmentadorClasico  # noqa: E402

VARIANTES = ["base", "osm", "geom", "osm+geom"]


def segmentar(rgb, prior, v, modo):
    config.TECHOS_MODO = "" if modo == "base" else modo
    s = SegmentadorClasico()
    s.gsd_m = 1.0
    if "osm" in modo:
        s.techos = techos.mascara_huellas(v.transform, v.shape)
    return s.clasificar(rgb, prior)[0]


def cargar_ms(ruta: Path):
    """Huellas Microsoft (GeoJSON 4326) -> (geoms UTM, STRtree, marca 'mapeada en OSM')."""
    import shapely
    from shapely.strtree import STRtree

    t = bc._T
    fc = json.loads(ruta.read_text())
    geos = [
        shapely.transform(
            shapely.geometry.shape(f["geometry"]), lambda c: np.column_stack(t(c[:, 0], c[:, 1]))
        )
        for f in fc["features"]
    ]
    geos = [g for g in geos if g.is_valid]
    og, oa = techos.huellas()
    osm = np.zeros(len(geos), bool)
    for i, g in enumerate(geos):
        osm[i] = len(oa.query(g, predicate="intersects")) > 0
    return geos, STRtree(geos), osm


def refs_ms(v, ms):
    """Negativos MS: ms_todas y ms_no_osm (sin intersecar huellas OSM), erosión 1.5 m."""
    from rasterio.features import rasterize

    geos, arbol, osm = ms
    out = []
    for nombre, solo_no_osm in (("ms_todas", False), ("ms_no_osm", True)):
        polis = []
        for i in arbol.query(v.caja):
            if solo_no_osm and osm[i]:
                continue
            p = geos[i].buffer(-bc.EDIF_EROSION_M)
            if not p.is_empty:
                polis.append(p)
        m = (
            rasterize(polis, out_shape=v.shape, transform=v.transform, dtype="uint8").astype(bool)
            if polis
            else np.zeros(v.shape, bool)
        )
        out.append(bc.Referencia(nombre, "entorno_40m", m, np.zeros(v.shape, bool), False))
    return out


def evaluar(ventanas, extra, ms=None):
    filas = []
    for v in ventanas:
        rgb, prior, cor, ent = bc.leer_ventana(v)
        if (rgb == 0).all(-1).mean() > 0.05:
            continue
        refs = bc.referencias_ventana(v, extra) + (refs_ms(v, ms) if ms else [])
        base = None
        for modo in VARIANTES:
            t0 = time.perf_counter()
            cl = segmentar(rgb, prior, v, modo)
            dt = time.perf_counter() - t0
            asf = cl == ASFALTO
            if base is None:
                base = asf
            fila = {
                "ventana": v.id,
                "calle": v.calle,
                "variante": modo,
                "tiempo_s": dt,
                "asf_cor_m2": float((asf & cor).sum()),
                "cambio_cor_m2": float(((asf ^ base) & cor).sum()),
                "base_cor_m2": float((base & cor).sum()),
            }
            for r in refs:
                m = bc.metricas(cl, None, r, cor, 1.0, ent)
                neg = r.valida & ~r.pos
                fila[r.nombre] = {
                    "fp_ent_m2": float((asf & neg & ent).sum()),
                    "fp_cor_m2": float((asf & neg & cor).sum()),
                    "neg_ent_m2": float((neg & ent).sum()),
                    "neg_cor_m2": float((neg & cor).sum()),
                    **{k: m[k] for k in ("iou", "precision", "recall") if k in m},
                }
            filas.append(fila)
    return filas


def _campo(ref):
    return lambda k: lambda f: f[ref][k]


def razon(filas, num, den, reps=2000):
    """Razón agregada de m² e IC95 % por bootstrap de calles."""
    calles = sorted({f["calle"] for f in filas})
    por = {c: [f for f in filas if f["calle"] == c] for c in calles}
    r = lambda fs: sum(num(f) for f in fs) / max(sum(den(f) for f in fs), 1)  # noqa: E731
    rng, v = random.Random(7), []
    for _ in range(reps):
        fs = [x for c in (rng.choice(calles) for _ in calles) for x in por[c]]
        if sum(den(f) for f in fs):
            v.append(r(fs))
    v.sort()
    return {
        "pct": round(100 * r(filas), 2),
        "ic95": [round(100 * v[int(0.025 * len(v))], 1), round(100 * v[int(0.975 * len(v))], 1)],
    }


def resumen(filas):
    out = {}
    for modo in VARIANTES:
        fs = [f for f in filas if f["variante"] == modo]
        o = {
            "n_ventanas": len(fs),
            "calles": len({f["calle"] for f in fs}),
            "tiempo_s_ventana": round(float(np.mean([f["tiempo_s"] for f in fs])), 3),
            "cambio_sup_pct": round(
                100 * sum(f["cambio_cor_m2"] for f in fs) / max(sum(f["base_cor_m2"] for f in fs), 1), 2
            ),
            "asf_cor_m2": sum(f["asf_cor_m2"] for f in fs),
        }
        for ref in sorted({k for f in fs for k in f if k.startswith(("edificios", "geojson", "ms_", "oam"))}):
            sub = [f for f in fs if ref in f]
            fp = _campo(ref)
            if ref.startswith("oam"):
                o[ref] = {k: sub[0][ref].get(k) for k in ("iou", "precision", "recall")}
                continue
            o[ref] = {
                "n": len(sub),
                "fp_ent": razon(sub, fp("fp_ent_m2"), fp("neg_ent_m2")),
                "fp_cor": razon(sub, fp("fp_cor_m2"), fp("neg_cor_m2")),
                "fp_ent_m2": sum(f[ref]["fp_ent_m2"] for f in sub),
                "neg_ent_m2": sum(f[ref]["neg_ent_m2"] for f in sub),
            }
        out[modo] = o
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--particion", default="evaluacion", choices=["ajuste", "evaluacion"])
    p.add_argument("--ref-geojson", type=Path)
    p.add_argument("--ref-ms", type=Path, help="GeoJSON de huellas Microsoft recortado (cargar_ms)")
    p.add_argument("--json", type=Path)
    a = p.parse_args(argv)
    vs = [v for v in bc.cargar_particion() if v.particion == a.particion]
    res = resumen(evaluar(vs, a.ref_geojson, cargar_ms(a.ref_ms) if a.ref_ms else None))
    txt = json.dumps(res, indent=1, ensure_ascii=False)
    if a.json:
        a.json.write_text(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()

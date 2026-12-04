"""Prueba: embeddings anuales AlphaEarth Foundations (Satellite Embedding V1, 10 m, 64 dims) como indicador
de asfalto/cambio 2018->2024 en las 51 vías v8. NO es medición de m2 (10 m no resuelve bordes).

Fuente: copia COG pública en Source Cooperative
(s3://us-west-2.opendata.source.coop/tge-labs/aef/v1/annual/), CC-BY 4.0. Atribución exigida:
"The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind."
Lectura por ventanas (/vsicurl/, solo bloques del bbox); los COG son "bottom-up" (se voltean aquí).

Etiquetas: máscaras v8 (ortofoto INEGI 2010) solo en píxeles sin cambio (S2 2017->2025, Landsat 2010->2017).
Uso: python scripts/aef_embeddings.py
Salidas: data/resultados/aef/*.tif y docs/evaluacion/aef_embeddings_{vias.csv,resumen.json}
"""

from __future__ import annotations

import csv
import glob
import json
import re
import sqlite3
import sys
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.windows import Window
from scipy import ndimage as ndi
from shapely.geometry import LineString, box, shape
from shapely.ops import transform as stransform
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from platinus import config  # noqa: E402

URL = "https://data.source.coop/tge-labs/aef/v1/annual"
# Teselas del índice aef_index.parquet que cubren el bbox (zona 12N, oeste y este del meridiano -111).
TESELAS = {
    2018: ("2018/12N/xgni6t9bwgp923p1j-0000008192-0000008192",
           "2018/12N/xhy3v5u5u1y2b0kfs-0000008192-0000000000"),
    2024: ("2024/12N/xut6aqrssej2530ly-0000008192-0000008192",
           "2024/12N/xo9emtyy348t0ilcg-0000008192-0000000000"),
}  # fmt: skip
ORIGEN = ((418080.0, 3194880.0), (500000.0, 3194880.0))  # esquina inferior izquierda de cada tesela (UTM 12N)
BBOX_LL = (-111.08, 28.98, -110.88, 29.18)
RES = 10.0
SUB = 5  # submuestreo 2 m para fracción de cobertura por píxel
T_UTM = Transformer.from_crs(4326, 32612, always_xy=True).transform
SAL = config.DATA_DIR / "resultados" / "aef"
EVAL = Path(__file__).resolve().parent.parent / "docs" / "evaluacion"
VEHICULARES = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street",
    "service", "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link",
}  # fmt: skip


def rejilla():
    b = stransform(T_UTM, box(*BBOX_LL)).bounds
    x0, y0 = np.ceil(b[0] / RES) * RES, np.ceil(b[1] / RES) * RES
    x1, y1 = np.floor(b[2] / RES) * RES, np.floor(b[3] / RES) * RES
    return x0, y1, int((x1 - x0) / RES), int((y1 - y0) / RES)  # x0, y1 (arriba), W, H


def leer_aef(anio, x0, y1, w, h):
    """(H, W, 64) int8 de arriba hacia abajo; -128 = sin dato. Caché en data/aef/."""
    cache = config.DATA_DIR / "aef" / f"aef_{anio}_{int(x0)}_{int(y1)}_{w}x{h}.npy"
    if cache.exists():
        return np.load(cache)
    out = np.full((h, w, 64), -128, np.int8)
    y0 = y1 - h * RES
    env = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MULTIRANGE": "YES", "GDAL_CACHEMAX": 512}
    with rasterio.Env(**env):
        for ruta, (ox, oy) in zip(TESELAS[anio], ORIGEN, strict=True):
            c0, c1 = max(0, int((x0 - ox) / RES)), min(8192, int((x0 + w * RES - ox) / RES))
            if c1 <= c0:
                continue
            r0 = int((y0 - oy) / RES)  # fila "bottom-up": 0 = sur
            with rasterio.open(f"/vsicurl/{URL}/{ruta}.tiff") as s:
                assert s.transform.e > 0, "se esperaba COG bottom-up"
                a = s.read(window=Window(c0, r0, c1 - c0, h))  # (64, h, wc), fila 0 = sur
            dc = int((ox + c0 * RES - x0) / RES)
            out[:, dc : dc + (c1 - c0)] = np.moveaxis(a[:, ::-1], 0, -1)
            print(f"  {anio} {ruta.split('/')[-1]}: {c1 - c0} cols", flush=True)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.save(cache, out)
    return out


def decuant(a):
    v = a.astype("float32")
    return (v / 127.5) ** 2 * np.sign(v)


def fraccion(geoms, x0, y1, w, h):
    """Fracción (0-1) de cada píxel de 10 m cubierta por las geometrías (rasterizado a 2 m)."""
    if not geoms:
        return np.zeros((h, w), "float32")
    t = from_origin(x0, y1, RES / SUB, RES / SUB)
    m = rasterize(((g, 1) for g in geoms), out_shape=(h * SUB, w * SUB), transform=t, dtype="uint8")
    return m.reshape(h, SUB, w, SUB).mean(axis=(1, 3), dtype="float32")


def cargar_v8():
    vias = []
    for f in sorted(glob.glob(str(config.DATA_DIR / "resultados" / "v8" / "*.json"))):
        for v in json.load(open(f))["vialidades"]:
            gc = v.get("geometrias_categorias") or {}

            def utm(g):
                if not g:
                    return None
                if g.get("type") == "FeatureCollection":
                    gs = [shape(f["geometry"]) for f in g["features"] if f.get("geometry")]
                    return stransform(T_UTM, unary_union(gs)).buffer(0) if gs else None
                return stransform(T_UTM, shape(g)).buffer(0)

            corr = [utm(v.get("geometria_bruta"))] + [utm(g) for k, g in gc.items() if k != "excluido"]
            vias.append({"nombre": v["nombre_osm"], "medido": utm(gc.get("medido")),
                         "corredor": unary_union([g for g in corr if g is not None])})  # fmt: skip
    return vias


def vias_osm(x0, y1, w, h):
    bb = box(x0, y1 - h * RES, x0 + w * RES, y1)
    out = []
    for tj, gj in sqlite3.connect(str(config.RUTA_INDICE)).execute("select tags_json,geom_json from ways"):
        t = json.loads(tj)
        if t.get("highway") not in VEHICULARES or t.get("area") == "yes":
            continue
        pts = [T_UTM(p["lon"], p["lat"]) for p in json.loads(gj)]
        if len(pts) >= 2 and (ln := LineString(pts)).intersects(bb):
            out.append(ln)
    return out


def _z(x):
    v = x[np.isfinite(x)]
    med = np.median(v)
    return (x - med) / max(1.4826 * np.median(np.abs(v - med)), 1e-4)


def puntaje_cambio(a, b):
    """Igual a platinus/expansion.py (rama de expansión): z robusto de Δ brillo, NDVI, BSI, NDBI."""

    def idx(c):
        b2, b3, b4, b8, b11 = c
        e = 1e-6
        return [(b2 + b3 + b4 + b8) / 4, (b8 - b4) / (b8 + b4 + e),
                (b11 + b4 - b8 - b2) / (b11 + b4 + b8 + b2 + e), (b11 - b8) / (b11 + b8 + e)]  # fmt: skip

    return np.sqrt(sum(_z(q - p) ** 2 for p, q in zip(idx(a), idx(b), strict=True))) / 2.0


def cubo(patron):
    ruta = sorted(glob.glob(str(config.DATA_DIR / patron)))[-1]
    z = np.load(ruta)
    c = np.stack([z[k] for k in ("B02", "B03", "B04", "B08", "B11")]).astype("float32")
    x, y = (float(v) for v in re.search(r"_(\d{6})_(\d{7})_", ruta).groups())
    return (c / 10000.0 if np.nanmax(c) > 2 else c), x, y


def pegar(src, sx0, sy1, x0, y1, w, h, relleno=np.nan):
    """Copia un ráster de 10 m (alineado a múltiplos de 10 m) en la rejilla de análisis."""
    out = np.full((h, w), relleno, dtype=src.dtype)
    dc, dr = int((sx0 - x0) / RES), int((y1 - sy1) / RES)
    rs, cs = max(0, -dr), max(0, -dc)
    rd, cd = max(0, dr), max(0, dc)
    nh, nw = min(src.shape[0] - rs, h - rd), min(src.shape[1] - cs, w - cd)
    if nh > 0 and nw > 0:
        out[rd : rd + nh, cd : cd + nw] = src[rs : rs + nh, cs : cs + nw]
    return out


def mascara_estable(x0, y1, w, h, z_max=2.0):
    """True = sin cambio (S2 2017->2025 y Landsat 2010->2017 bajo z_max, fuera de las zonas de expansión)."""
    a, sx, sy = cubo("sentinel2/compuesto_antes_*.npz")
    b, _, _ = cubo("sentinel2/compuesto_ahora_*.npz")
    p_s2 = pegar(puntaje_cambio(a, b).astype("float32"), sx, sy, x0, y1, w, h)
    l5, lx, ly = cubo("landsat/compuesto_l5_2010_*.npz")
    l8, _, _ = cubo("landsat/compuesto_l8_2017_*.npz")
    p_l = np.kron(puntaje_cambio(l5, l8).astype("float32"), np.ones((3, 3), "float32"))
    p_l = pegar(p_l, lx, ly, x0, y1, w, h)
    zonas = []
    for d in ("reciente_ciudad", "reciente_ciudad_2010_2017"):
        fc = json.load(open(config.DATA_DIR / "resultados" / d / "zona_expansion.geojson"))
        zonas += [stransform(T_UTM, shape(f["geometry"])) for f in fc["features"]]
    en_zona = fraccion(zonas, x0, y1, w, h) > 0
    return (p_s2 < z_max) & (p_l < z_max) & ~en_zona, p_s2


def guardar_tif(nombre, arr, x0, y1):
    SAL.mkdir(parents=True, exist_ok=True)
    perfil = {"driver": "GTiff", "height": arr.shape[0], "width": arr.shape[1], "count": 1,
              "dtype": "float32", "crs": "EPSG:32612", "transform": from_origin(x0, y1, RES, RES),
              "compress": "deflate", "nodata": np.nan}  # fmt: skip
    with rasterio.open(SAL / nombre, "w", **perfil) as d:
        d.write(arr.astype("float32"), 1)


def metricas(y, p, umbral=0.5):
    from sklearn.metrics import roc_auc_score

    yh = p >= umbral
    tp, fp, fn = int((yh & y).sum()), int((yh & ~y).sum()), int((~yh & y).sum())
    return {"precision": round(tp / max(tp + fp, 1), 3), "recall": round(tp / max(tp + fn, 1), 3),
            "f1": round(2 * tp / max(2 * tp + fp + fn, 1), 3), "auc": round(float(roc_auc_score(y, p)), 3),
            "n_pos": int(y.sum()), "n_neg": int((~y).sum())}  # fmt: skip


def main():
    from sklearn.linear_model import LogisticRegression

    x0, y1, w, h = rejilla()
    print(f"rejilla x0={x0} y1={y1} {w}x{h}")
    e18 = leer_aef(2018, x0, y1, w, h)
    e24 = leer_aef(2024, x0, y1, w, h)
    valido = (e18[..., 0] != -128) & (e24[..., 0] != -128)

    vias = cargar_v8()
    f_med = fraccion([v["medido"] for v in vias if v["medido"]], x0, y1, w, h)
    f_corr = fraccion([v["corredor"].buffer(5) for v in vias], x0, y1, w, h)
    cerca = ndi.distance_transform_edt(f_corr == 0) * RES <= 100  # a <= 100 m del corredor v8
    f_osm = fraccion([ln.buffer(8) for ln in vias_osm(x0, y1, w, h)], x0, y1, w, h)
    estable, p_s2 = mascara_estable(x0, y1, w, h)

    pos = valido & estable & (f_med >= 0.75)
    neg = valido & estable & cerca & (f_corr == 0) & (f_osm == 0)
    rr, cc = np.nonzero(pos | neg)
    y = pos[rr, cc]
    bloque = (rr // 100) * 1000 + (cc // 100)  # bloques de 1 km
    ub = np.unique(bloque)
    prueba_b = np.random.default_rng(0).choice(ub, size=int(0.3 * len(ub)), replace=False)
    te = np.isin(bloque, prueba_b)

    X18 = decuant(e18[rr, cc])
    clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=1.0).fit(X18[~te], y[~te])
    res = {"fecha": "2026-12-04", "rejilla": {"x0": x0, "y1": y1, "w": w, "h": h, "crs": "EPSG:32612"},
           "bloques_prueba": int(len(prueba_b)), "bloques_total": int(len(ub)),
           "aef_2018_prueba": metricas(y[te], clf.predict_proba(X18[te])[:, 1]),
           "aef_2018_entrenamiento": metricas(y[~te], clf.predict_proba(X18[~te])[:, 1])}  # fmt: skip

    # Línea base: mismo clasificador con 5 bandas S2 2017 + 4 índices (¿aportan algo los embeddings?)
    a, sx, sy = cubo("sentinel2/compuesto_antes_*.npz")
    bandas = [pegar(b_, sx, sy, x0, y1, w, h) for b_ in a]
    b2, b3, b4, b8, b11 = (b_[rr, cc] for b_ in bandas)
    e = 1e-6
    Xs = np.column_stack([b2, b3, b4, b8, b11, (b8 - b4) / (b8 + b4 + e), (b11 - b8) / (b11 + b8 + e),
                          (b11 + b4 - b8 - b2) / (b11 + b4 + b8 + b2 + e),
                          (b2 + b3 + b4 + b8) / 4])  # fmt: skip
    ok = np.isfinite(Xs).all(1)
    mu, sd = Xs[ok & ~te].mean(0), Xs[ok & ~te].std(0) + 1e-9
    cs2 = LogisticRegression(max_iter=2000, class_weight="balanced")
    cs2.fit((Xs[ok & ~te] - mu) / sd, y[ok & ~te])
    res["s2_2017_prueba"] = metricas(y[ok & te], cs2.predict_proba((Xs[ok & te] - mu) / sd)[:, 1])
    res["aef_2018_prueba_mismos_px_s2"] = metricas(y[ok & te], clf.predict_proba(X18[ok & te])[:, 1])

    # Mapas de probabilidad 2018 y 2024 (por filas para no cargar 1 GB en float32)
    prob = {}
    for anio, emb in ((2018, e18), (2024, e24)):
        p = np.full((h, w), np.nan, "float32")
        for i in range(0, h, 200):
            blk = decuant(emb[i : i + 200].reshape(-1, 64))
            p[i : i + 200] = clf.predict_proba(blk)[:, 1].reshape(-1, w)
        p[~valido] = np.nan
        prob[anio] = p
        guardar_tif(f"prob_asfalto_{anio}.tif", p, x0, y1)
    c18, c24 = prob[2018] >= 0.5, prob[2024] >= 0.5
    cos = np.concatenate(
        [(decuant(e18[i : i + 200]) * decuant(e24[i : i + 200])).sum(-1) for i in range(0, h, 200)]
    )
    guardar_tif("coseno_2018_2024.tif", np.where(valido, cos, np.nan), x0, y1)

    # Ruido de referencia: cambio de clase en píxeles estables fuera de los corredores
    ref = valido & estable & (f_corr == 0)
    res["ruido_cambio_clase_estable_fuera_corredor_pct"] = round(100 * float((c18 != c24)[ref].mean()), 2)
    en_corr = valido & estable & (f_corr > 0)
    res["ruido_cambio_clase_estable_en_corredor_pct"] = round(100 * float((c18 != c24)[en_corr].mean()), 2)
    filas = []
    for v in vias:
        bx0, by0, bx1, by1 = v["corredor"].bounds  # rasterizado solo en la ventana de la vía
        c0, r0 = max(0, int((bx0 - x0) // RES)), max(0, int((y1 - by1) // RES))
        c1, r1 = min(w, int((bx1 - x0) // RES) + 1), min(h, int((y1 - by0) // RES) + 1)
        m = np.zeros((h, w), bool)
        if c1 > c0 and r1 > r0:
            sub = fraccion([v["corredor"]], x0 + c0 * RES, y1 - r0 * RES, c1 - c0, r1 - r0)
            m[r0:r1, c0:c1] = sub >= 0.5
        m &= valido
        n = int(m.sum())
        if n == 0:
            continue
        filas.append({
            "nombre": v["nombre"], "px_10m": n,
            "frac_asfalto_2018": round(float(c18[m].mean()), 3),
            "frac_asfalto_2024": round(float(c24[m].mean()), 3),
            "pct_cambia_clase": round(100 * float((c18 != c24)[m].mean()), 2),
            "pct_no_a_asfalto": round(100 * float((~c18 & c24)[m].mean()), 2),
            "pct_asfalto_a_no": round(100 * float((c18 & ~c24)[m].mean()), 2),
            "dprob_media": round(float((prob[2024] - prob[2018])[m].mean()), 3),
            "coseno_medio": round(float(cos[m].mean()), 3),
            "pct_s2_cambio_z3": round(100 * float((p_s2[m] > 3).mean()), 2),
        })  # fmt: skip
    EVAL.mkdir(parents=True, exist_ok=True)
    with open(EVAL / "aef_embeddings_vias.csv", "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(filas[0]))
        wr.writeheader()
        wr.writerows(sorted(filas, key=lambda r: -r["pct_cambia_clase"]))
    pc = np.array([r["pct_cambia_clase"] for r in filas])
    ps = np.array([r["pct_s2_cambio_z3"] for r in filas])
    res["vias"] = {"n": len(filas), "pct_cambia_clase_mediana": round(float(np.median(pc)), 2),
                   "pct_cambia_clase_p90": round(float(np.percentile(pc, 90)), 2),
                   "corr_spearman_vs_s2_z3": round(float(_spearman(pc, ps)), 3)}  # fmt: skip
    json.dump(res, open(EVAL / "aef_embeddings_resumen.json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in res.items() if k != "rejilla"}, ensure_ascii=False))


def _spearman(a, b):
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return np.corrcoef(ra, rb)[0, 1]


if __name__ == "__main__":
    main()

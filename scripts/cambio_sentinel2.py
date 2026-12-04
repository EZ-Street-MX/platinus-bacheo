"""Indicio de cambio 2017→2025 por tramo de 50 m con Sentinel-2 L2A (10 m). HEURÍSTICA, NO MEDICIÓN.
Compuestos de mediana (seca mar-jun, nubes <5 %) 'antes' y 'ahora' (Element84 STAC, COGs /vsicurl/);
índices brillo/NDVI/BSI dentro del asfalto 2010 del motor y en una corona exterior; z-score robusto contra
todos los tramos de todas las vías. Uso (raíz): python scripts/cambio_sentinel2.py [--solo Vía ...] [--forzar]
Salida: data/resultados/sentinel2/<slug>.geojson y docs/evaluacion/cambio_sentinel2.csv"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from shapely import STRtree, make_valid
from shapely.geometry import Polygon
from shapely.ops import unary_union

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ)]

STAC = "https://earth-search.aws.element84.com/v1/search"
FUENTE = "Sentinel-2 L2A Copernicus (ESA), 10 m"
PERIODOS = {"antes": ("2017-03-01", "2017-06-30"), "ahora": ("2025-03-01", "2025-06-30")}
BANDAS = {"B02": "blue", "B03": "green", "B04": "red", "B08": "nir", "B11": "swir16"}
PASO_M, VENTANA_M, CORONA_M, CORONA_MIN_M = 50.0, 30.0, 15.0, 5.0
Z_REPAV, Z_CORONA, Z_OBRA = 3.0, 2.5, 3.0
CLASES = ("sin_cambio", "posible_repavimentacion", "posible_ampliacion", "posible_obra_nueva", "sin_datos")


# ---------- índices y clasificación (puros, probados con datos sintéticos) ----------
def indices(c: dict) -> dict:
    """c: reflectancias por banda (B02,B03,B04,B08,B11). Devuelve brillo, ndvi, bsi."""
    e = 1e-6
    brillo = (c["B02"] + c["B03"] + c["B04"] + c["B08"]) / 4
    ndvi = (c["B08"] - c["B04"]) / (c["B08"] + c["B04"] + e)
    a, b = c["B11"] + c["B04"], c["B08"] + c["B02"]
    return {"brillo": brillo, "ndvi": ndvi, "bsi": (a - b) / (a + b + e)}


def z_robusto(x: np.ndarray) -> tuple[float, float]:
    """(mediana, sigma robusta=1.4826·MAD) ignorando NaN; sigma mínima para no dividir por ~0."""
    x = x[np.isfinite(x)]
    if x.size == 0:
        return 0.0, 1.0
    m = float(np.median(x))
    return m, max(float(1.4826 * np.median(np.abs(x - m))), 1e-4)


CAMPOS_DELTA = ("brillo_dentro", "ndvi_dentro", "bsi_dentro", "brillo_corona", "ndvi_corona", "bsi_corona")


def normalizar(filas: list[dict]) -> None:
    """Añade `z_<campo>` = (delta - mediana global)/sigma robusta, con todos los tramos con datos.
    Quita así el desfase radiométrico entre fechas (la mediana global de delta se toma como 'sin cambio')."""
    for k in CAMPOS_DELTA:
        v = np.array([f.get("d_" + k, np.nan) for f in filas], float)
        m, s = z_robusto(v)
        for f, d in zip(filas, v, strict=True):
            f["z_" + k] = float((d - m) / s) if np.isfinite(d) else float("nan")


def clasificar(f: dict, n_escenas_min: int = 3) -> tuple[str, str]:
    """(clase, confianza) de una fila ya normalizada. Umbrales heurísticos."""
    z = {k: f.get("z_" + k, float("nan")) for k in CAMPOS_DELTA}
    if f.get("n_dentro", 0) < 3 or not np.isfinite(z["brillo_dentro"]) or not np.isfinite(z["ndvi_dentro"]):
        return "sin_datos", "baja"
    hay_corona = f.get("n_corona", 0) >= 5 and np.isfinite(z["brillo_corona"])
    camb_d = (
        abs(z["brillo_dentro"]) > Z_OBRA or abs(z["ndvi_dentro"]) > Z_OBRA or abs(z["bsi_dentro"]) > Z_OBRA
    )
    camb_c = hay_corona and (abs(z["brillo_corona"]) > Z_OBRA or abs(z["ndvi_corona"]) > Z_OBRA)
    if camb_d and camb_c:
        clase = "posible_obra_nueva"
    elif hay_corona and (z["ndvi_corona"] < -Z_CORONA or z["bsi_corona"] < -Z_CORONA) and _asfalto_like(f):
        clase = "posible_ampliacion"
    elif abs(z["brillo_dentro"]) > Z_REPAV:
        clase = "posible_repavimentacion"
    else:
        clase = "sin_cambio"
    ok = f.get("n_dentro", 0) >= 10 and f.get("n_escenas", 0) >= n_escenas_min
    return clase, "media" if ok else "baja"  # nunca 'alta': 10 m y sin verdad de terreno


def _asfalto_like(f: dict) -> bool:
    """La corona se acerca en brillo al asfalto 'ahora' (distancia <½ de la previa y <0.05)."""
    d0 = abs(f["brillo_corona_antes"] - f["brillo_dentro_antes"])
    d1 = abs(f["brillo_corona_ahora"] - f["brillo_dentro_ahora"])
    return d1 < 0.5 * d0 and d1 < 0.05


def resumen_via(props: list[dict]) -> dict:
    """km por clase y % de tramos con posible cambio (sobre tramos con datos)."""
    km = {c: 0.0 for c in CLASES}
    for p in props:
        km[p["clase"]] += p["longitud_m"] / 1000
    n = len(props)
    con_datos = [p for p in props if p["clase"] != "sin_datos"]
    cambio = [p for p in con_datos if p["clase"] != "sin_cambio"]
    return {
        "n_tramos": n,
        "km_total": round(sum(km.values()), 2),
        **{f"km_{c}": round(km[c], 2) for c in CLASES},
        "pct_tramos_posible_cambio": round(100 * len(cambio) / len(con_datos), 1) if con_datos else None,
    }


# ---------- descarga y compuestos ----------
def buscar_escenas(periodo: str, bbox_ll: list[float]) -> list[dict]:
    import requests

    ini, fin = PERIODOS[periodo]
    body = {
        "collections": ["sentinel-2-l2a"],
        "bbox": bbox_ll,
        "datetime": f"{ini}T00:00:00Z/{fin}T23:59:59Z",
        "query": {"eo:cloud_cover": {"lt": 5}},
        "limit": 200,
    }
    r = requests.post(STAC, json=body, timeout=60)
    r.raise_for_status()
    out = []
    for it in r.json()["features"]:
        a = it["assets"]
        if not all(k in a for k in (*BANDAS.values(), "scl")):
            continue
        out.append(
            {
                "id": it["id"],
                "fecha": it["properties"]["datetime"][:10],
                "nubes": it["properties"]["eo:cloud_cover"],
                "assets": {
                    k: v["href"].replace(
                        "s3://sentinel-cogs/", "https://sentinel-cogs.s3.us-west-2.amazonaws.com/"
                    )
                    for k, v in a.items()
                    if k in (*BANDAS.values(), "scl")
                },
                "offset": {
                    k: (v.get("raster:bands") or [{}])[0].get("offset", 0.0)
                    for k, v in a.items()
                    if k in BANDAS.values()
                },
                "scale": {
                    k: (v.get("raster:bands") or [{}])[0].get("scale", 1e-4)
                    for k, v in a.items()
                    if k in BANDAS.values()
                },
            }
        )
    return sorted(out, key=lambda s: s["fecha"])


def _leer(url: str, rejilla: tuple, scl: bool) -> np.ndarray:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds

    x0, y1, w, h = rejilla
    with rasterio.open("/vsicurl/" + url) as r:
        win = from_bounds(x0, y1 - h * 10, x0 + w * 10, y1, r.transform)
        return r.read(
            1,
            window=win,
            out_shape=(h, w),
            boundless=True,
            fill_value=0,
            resampling=Resampling.nearest if scl else Resampling.bilinear,
        ).astype("float32")


def compuesto(escenas: list[dict], rejilla: tuple, ruta: Path) -> dict:
    """Mediana por píxel (solo SCL 4-7 y datos válidos) de reflectancia por banda; caché .npz en `ruta`."""
    if ruta.exists():
        z = np.load(ruta)
        return {k: z[k] for k in z.files}
    import rasterio

    w, h = rejilla[2], rejilla[3]
    env = dict(
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
        GDAL_HTTP_MAX_RETRY="4",
        GDAL_HTTP_RETRY_DELAY="2",
    )
    if os.getenv("HTTPS_PROXY"):
        env.update(
            GDAL_HTTP_PROXY=os.environ["HTTPS_PROXY"],
            CPL_CURL_CA_BUNDLE=os.getenv("CPL_CURL_CA_BUNDLE", "/root/.ccr/ca-bundle.crt"),
        )
    cubos = {b: np.full((len(escenas), h, w), np.nan, "float32") for b in BANDAS}
    with rasterio.Env(**env):
        for i, e in enumerate(escenas):
            with ThreadPoolExecutor(6) as ex:
                futs = {
                    k: ex.submit(_leer, e["assets"][k], rejilla, k == "scl")
                    for k in (*BANDAS.values(), "scl")
                }
                arr = {k: f.result() for k, f in futs.items()}
            ok = np.isin(arr["scl"], [4, 5, 6, 7])
            for b, a in BANDAS.items():
                refl = (arr[a] * e["scale"][a] + e["offset"][a]).astype("float32")
                cubos[b][i] = np.where(ok & (arr[a] > 0), refl, np.nan)
            print(f"  {e['id']} ok", flush=True)
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        comp = {b: np.nanmedian(c, axis=0).astype("float32") for b, c in cubos.items()}
        comp["n_validas"] = np.sum(np.isfinite(cubos["B04"]), axis=0).astype("int16")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(ruta, **comp)
    return comp


# ---------- geometría por vía ----------
def tramos_via(via: str, paso: float = PASO_M) -> list[dict]:
    """Tramos de `paso` m del eje OSM (UTM 32612) por calzada (como scripts/calle_lote.py)."""
    from shapely.ops import substring

    from platinus import corridor

    c = corridor.identificar(via)
    out = []
    for v in c.vias:
        sen = c.sentidos.get(v.id)
        if v.linea is None or sen not in ("A→B", "B→A", "ambos"):
            continue
        L = v.linea.length
        for d in np.arange(0, L, paso):
            g = substring(v.linea, d, min(d + paso, L))
            if g.geom_type == "LineString" and g.length > 5:
                out.append({"via_osm_id": v.id, "sentido": sen, "tramo": f"{v.id}:{int(d)}", "linea": g})
    return out


def _partes(asfalto):
    """Polígonos válidos del asfalto 2010 con índice espacial (la unión entera es lenta por tramo)."""
    if asfalto is None:
        return [], None
    geoms = list(asfalto.geoms) if hasattr(asfalto, "geoms") else [asfalto]
    partes = []
    for g in geoms:
        g = make_valid(g)
        sub = g.geoms if hasattr(g, "geoms") else [g]
        partes += [x for x in sub if x.geom_type == "Polygon" and x.area > 0]
    return partes, (STRtree(partes) if partes else None)


def estadisticas_tramos(tramos: list[dict], asfalto, rejilla: tuple, antes: dict, ahora: dict) -> None:
    """Rellena en cada tramo medias de índices en asfalto 2010 (±30 m) y corona 5-15 m."""
    from rasterio.features import geometry_mask
    from rasterio.transform import Affine

    x0, y1, w, h = rejilla
    T = Affine(10, 0, x0, 0, -10, y1)
    ia, ib = indices(antes), indices(ahora)
    ok = (
        np.isfinite(ia["brillo"])
        & np.isfinite(ib["brillo"])
        & np.isfinite(ia["ndvi"])
        & np.isfinite(ib["ndvi"])
    )
    nv = np.minimum(antes["n_validas"], ahora["n_validas"])
    partes, arbol = _partes(asfalto)
    for t in tramos:
        t["n_dentro"] = t["n_corona"] = 0
        if asfalto is None:
            continue
        win = t["linea"].buffer(VENTANA_M, cap_style="flat")
        c0, r0 = int((win.bounds[0] - x0) // 10), int((y1 - win.bounds[3]) // 10)
        c1, r1 = int((win.bounds[2] - x0) // 10) + 1, int((y1 - win.bounds[1]) // 10) + 1
        c0, r0, c1, r1 = max(c0, 0), max(r0, 0), min(c1, w), min(r1, h)
        if c1 <= c0 or r1 <= r0:
            continue
        Tl = T * Affine.translation(c0, r0)
        shp = (r1 - r0, c1 - c0)
        cerca = win.buffer(CORONA_M + 5)
        idx = arbol.query(cerca) if arbol is not None else []
        local = unary_union([partes[i] for i in idx]).intersection(cerca) if len(idx) else Polygon()
        en_win = local.intersection(win)
        dentro = ~geometry_mask([en_win], shp, Tl) if not en_win.is_empty else np.zeros(shp, bool)
        ring = win.intersection(local.buffer(CORONA_M).difference(local.buffer(CORONA_MIN_M)))
        corona = ~geometry_mask([ring], shp, Tl) if not ring.is_empty else np.zeros(shp, bool)
        sl = (slice(r0, r1), slice(c0, c1))
        md, mc = dentro & ok[sl], corona & ok[sl] & ~dentro
        t["n_dentro"], t["n_corona"] = int(md.sum()), int(mc.sum())
        t["n_escenas"] = int(nv[sl][md].min()) if md.any() else 0
        for nom, m in (("dentro", md), ("corona", mc)):
            if not m.any():
                continue
            for k in ("brillo", "ndvi", "bsi"):
                a0, a1 = float(ia[k][sl][m].mean()), float(ib[k][sl][m].mean())
                t[f"{k}_{nom}_antes"], t[f"{k}_{nom}_ahora"], t[f"d_{k}_{nom}"] = a0, a1, a1 - a0


def _xy(g):
    xs, ys = g.xy
    return zip(xs, ys, strict=True)


def asfalto_2010(via: str):
    """Unión UTM del asfalto medido+inferido del motor guardado (reutiliza platinus.mapa._asfalto_motor)."""
    from platinus import mapa

    ref = mapa._asfalto_motor(via)
    return ref[0] if ref else None


def rejilla_de(bounds: tuple, margen: float = 80.0) -> tuple:
    x0, y0, x1, y1 = bounds
    x0, y0 = np.floor((x0 - margen) / 10) * 10, np.floor((y0 - margen) / 10) * 10
    x1, y1 = np.ceil((x1 + margen) / 10) * 10, np.ceil((y1 + margen) / 10) * 10
    return float(x0), float(y1), int((x1 - x0) / 10), int((y1 - y0) / 10)


def main():
    from pyproj import Transformer
    from shapely.ops import transform

    from platinus import mapa
    from platinus.prioritarias import PRIORITARIAS

    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", nargs="*")
    ap.add_argument("--forzar", action="store_true", help="rehace compuestos descargados")
    a = ap.parse_args()
    vias = a.solo or list(PRIORITARIAS)
    salida = mapa.config.DATA_DIR / "resultados" / "sentinel2"
    cache = mapa.config.DATA_DIR / "sentinel2"
    salida.mkdir(parents=True, exist_ok=True)
    datos, errores = {}, {}
    for via in vias:
        try:
            tr = tramos_via(via)
            asf = asfalto_2010(via)
            if not tr:
                raise RuntimeError("sin tramos de eje")
            datos[via] = (tr, asf)
        except Exception as e:  # noqa: BLE001
            errores[via] = f"{type(e).__name__}: {e}"[:150]
            print("ERROR", via, errores[via], flush=True)
    ext = [t["linea"].bounds for tr, _ in datos.values() for t in tr]
    rej = rejilla_de(
        (min(b[0] for b in ext), min(b[1] for b in ext), max(b[2] for b in ext), max(b[3] for b in ext))
    )
    u2l = Transformer.from_crs(32612, 4326, always_xy=True).transform
    bb = [*u2l(rej[0], rej[1] - rej[3] * 10), *u2l(rej[0] + rej[2] * 10, rej[1])]
    comp, info = {}, {}
    for p in PERIODOS:
        esc = buscar_escenas(p, bb)
        if len(esc) < 3:
            sys.exit(f"pocas escenas {p}: {len(esc)}")
        info[p] = {
            "fecha": f"{esc[0]['fecha']}/{esc[-1]['fecha']}",
            "n_escenas": len(esc),
            "ids": [e["id"] for e in esc],
        }
        print(p, info[p]["fecha"], len(esc), "escenas", flush=True)
        ruta = cache / f"compuesto_{p}_{int(rej[0])}_{int(rej[1])}_{rej[2]}x{rej[3]}_{len(esc)}.npz"
        if a.forzar and ruta.exists():
            ruta.unlink()
        comp[p] = compuesto(esc, rej, ruta)
    filas = []
    for via, (tr, asf) in datos.items():
        estadisticas_tramos(tr, asf, rej, comp["antes"], comp["ahora"])
        for t in tr:
            t["via"] = via
        filas += tr
    for t in filas:  # claves faltantes -> NaN
        for k in ("brillo_dentro_antes", "brillo_dentro_ahora", "brillo_corona_antes", "brillo_corona_ahora"):
            t.setdefault(k, float("nan"))
        for k in CAMPOS_DELTA:
            t.setdefault("d_" + k, float("nan"))
    normalizar(filas)
    for t in filas:
        t["clase"], t["confianza"] = clasificar(t)
    resumen = []
    r2 = lambda v: None if v is None or not np.isfinite(v) else round(float(v), 4)  # noqa: E731
    for via, (tr, _) in datos.items():
        feats, props = [], []
        for t in tr:
            p = {
                "via": via,
                "tramo": t["tramo"],
                "sentido": t["sentido"],
                "longitud_m": round(t["linea"].length, 1),
                "clase": t["clase"],
                "confianza": t["confianza"],
                "n_px_dentro": t["n_dentro"],
                "n_px_corona": t["n_corona"],
                "fecha_antes": info["antes"]["fecha"],
                "fecha_despues": info["ahora"]["fecha"],
                "fuente": FUENTE,
                "nota": "Indicio heurístico de cambio, no medición",
            }
            for k in CAMPOS_DELTA:
                p["d_" + k], p["z_" + k] = r2(t["d_" + k]), r2(t["z_" + k])
            props.append(p)
            feats.append(
                {
                    "type": "Feature",
                    "geometry": json.loads(
                        json.dumps(
                            {
                                "type": "LineString",
                                "coordinates": [
                                    [round(x, 6), round(y, 6)] for x, y in _xy(transform(u2l, t["linea"]))
                                ],
                            }
                        )
                    ),
                    "properties": p,
                }
            )
        fc = {
            "type": "FeatureCollection",
            "features": feats,
            "fecha_antes": info["antes"],
            "fecha_despues": info["ahora"],
            "umbrales": {"z_repavimentacion": Z_REPAV, "z_corona": Z_CORONA, "z_obra": Z_OBRA},
        }
        (salida / f"{mapa._etiqueta(via)}.geojson").write_text(
            json.dumps(fc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
        resumen.append(
            {
                "via": via,
                **resumen_via(props),
                "fecha_antes": info["antes"]["fecha"],
                "fecha_despues": info["ahora"]["fecha"],
            }
        )
    for via, e in errores.items():
        resumen.append({"via": via, "error": e})
    campos = [
        "via",
        "n_tramos",
        "km_total",
        *(f"km_{c}" for c in CLASES),
        "pct_tramos_posible_cambio",
        "fecha_antes",
        "fecha_despues",
        "error",
    ]
    ruta_csv = RAIZ / "docs" / "evaluacion" / "cambio_sentinel2.csv"
    with ruta_csv.open("w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, campos)
        wr.writeheader()
        wr.writerows(resumen)
    tot = {c: round(sum(r.get(f"km_{c}", 0) for r in resumen), 1) for c in CLASES}
    print(f"{len(datos)} vías, {len(errores)} errores; km por clase: {tot}")


if __name__ == "__main__":
    main()

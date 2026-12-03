"""Banco de pruebas COMÚN para comparar metodologías de detección de carpeta asfáltica (issue #137).

Auditor, no detector: define ventanas fijas (semilla fija) sobre ortofotos INEGI 2010 1 m, una partición
ajuste/evaluación registrada y métricas contra referencias INDEPENDIENTES del motor. Si una referencia no
tiene positivos (p. ej. huellas de edificios), las métricas que los requieren quedan vacías: no se inventan.

Uso (PLATINUS_DATA_DIR y PLATINUS_INDICE_OSM apuntan a data/ del repo principal):
  python -m scripts.banco_comun definir [--regenerar]
  python -m scripts.banco_comun referencias            # m² de huellas OSM (pbf local) por ventana
  python -m scripts.banco_comun evaluar --metodo clasico [--particion evaluacion|ajuste|todas] [--csv RUTA]
  python -m scripts.banco_comun evaluar --metodo geojson:RUTA.json   # salida de unificada (categorías)
  python -m scripts.banco_comun resumen --csv RUTA
Segmentador propio: from scripts.banco_comun import evaluar_metodo; evaluar_metodo(f, ...) con f(rgb, prior, gsd)->clases
(códigos de platinus.segmentacion: 0 desconocido, 1 asfalto, ...).
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import resource
import time
import tracemalloc
import warnings
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.windows import Window
from scipy import ndimage as ndi
from shapely.geometry import box, shape
from shapely.ops import transform as sh_transform

warnings.filterwarnings("ignore", category=DeprecationWarning)
RAIZ = Path(__file__).resolve().parent.parent
DIR_BANCO = RAIZ / "docs" / "evaluacion" / "banco"
PARTICION = DIR_BANCO / "particion.json"
SEMILLA = 20261202
LADO_M = 400
CORREDOR_M, PRIOR_M, ENTORNO_M = 18.0, 4.0, 40.0  # ENTORNO: banda donde se evalúan los negativos (huellas)
EDIF_EROSION_M = 1.5  # negativos conservadores: absorbe desfase de registro/inclinación de fachadas
# (nombre de búsqueda en el índice OSM, grupo, ventanas máx.)
CALLES = [
    ("Solidaridad", "bulevar", 4),
    ("Quiroga", "bulevar", 4),
    ("Navarrete", "bulevar", 3),
    ("Colosio", "bulevar", 4),
    ("Morelos", "bulevar", 3),
    ("Luis Encinas", "bulevar", 4),
    ("Monteverde", "bulevar", 2),
    ("Lázaro Cárdenas", "bulevar", 4),
    ("Francisco Serna", "bulevar", 3),
    ("Periférico Sur", "bulevar", 2),
    ("Paseo Río Sonora", "cero_historico", 3),
    ("Nayarit", "cero_historico", 2),
    ("José Carmelo", "cero_historico", 2),
    ("Camino del Seri", "cero_historico", 3),
    ("Mazatán", "cero_historico", 2),
    ("Quintana Roo", "cero_historico", 2),
]  # "cero_historico": vías con 0 % medido en el lote #126 (bug TopologyException ya corregido)
CAMPOS = (
    "ventana",
    "calle",
    "grupo",
    "particion",
    "referencia",
    "ambito",
    "pos_ref_m2",
    "neg_ref_m2",
    "area_pred_m2",
    "error_sup_m2",
    "error_sup_pct",
    "iou",
    "precision",
    "recall",
    "fp_m2",
    "fn_m2",
    "borde_m",
    "fp_en_negativos_m2",
    "fp_en_negativos_pct",
    "contradice_inferido_m2",
    "incierto_pct",
    "no_asfalto_color_pct",
    "tiempo_s",
    "ram_pico_mb",
    "boundary_iou_2px",
    "boundary_iou_1m",
    "error_absoluto_medio_area_pct",
)
_T = Transformer.from_crs(4326, 32612, always_xy=True).transform
_T_inv = Transformer.from_crs(32612, 4326, always_xy=True).transform
_ASF, _DESC = 1, 0  # = platinus.segmentacion.ASFALTO / DESCONOCIDO


def _data():
    from platinus import config

    return Path(config.DATA_DIR)


# ------------------------------------------------------------------ ventanas y partición
@dataclass
class Ventana:
    id: str
    calle: str
    grupo: str
    particion: str
    hoja: str
    x0: float  # esquina inferior izquierda UTM 12N
    y0: float
    lado_m: int = LADO_M

    @property
    def caja(self):
        return box(self.x0, self.y0, self.x0 + self.lado_m, self.y0 + self.lado_m)

    @property
    def transform(self):
        return from_origin(self.x0, self.y0 + self.lado_m, 1.0, 1.0)

    @property
    def shape(self):
        return (self.lado_m, self.lado_m)


def _hojas() -> dict[str, tuple]:
    out = {}
    for h in sorted((_data() / "ortofotos").glob("*.tif")):
        with rasterio.open(h) as r:
            meta = json.loads(h.with_suffix(".json").read_text()) if h.with_suffix(".json").exists() else {}
            if meta.get("fuente", "inegi") == "inegi":
                out[h.stem] = tuple(r.bounds)
    return out


def _lineas(caja, nombre=None):
    from platinus import vision_banco as vb

    return vb._vias(tuple(caja.bounds), None, nombre)


def definir_ventanas() -> dict:
    """Candidatas cada 200 m sobre las vías más largas, barajadas con semilla fija; sin traslape y dentro de una hoja."""
    hojas = _hojas()
    oam = _ventana_oam(hojas)  # se reserva primero: es la única con referencia de mayor resolución
    todas, ocupadas = {}, ([(oam.x0, oam.y0)] if oam else [])
    for nombre, grupo, k in CALLES:
        cand = []
        for ln in sorted(
            _lineas(box(480000, 3190000, 525000, 3245000), nombre), key=lambda x: (-x.length, x.wkt)
        ):
            for d in np.arange(100.0, max(ln.length - 100.0, 101.0), 200.0):
                p = ln.interpolate(d)
                x0, y0 = round(p.x / 50) * 50 - LADO_M // 2, round(p.y / 50) * 50 - LADO_M // 2
                hoja = next(
                    (
                        h
                        for h, b in hojas.items()
                        if b[0] <= x0 and x0 + LADO_M <= b[2] and b[1] <= y0 and y0 + LADO_M <= b[3]
                    ),
                    None,
                )
                if hoja:
                    cand.append((x0, y0, hoja))
        cand = sorted(set(cand))
        random.Random(SEMILLA ^ zlib.crc32(nombre.encode())).shuffle(cand)
        elegidas = []
        for x0, y0, hoja in cand:
            if all(
                max(abs(x0 - a), abs(y0 - b)) >= LADO_M for a, b in ocupadas
            ):  # sin traslape ni entre calles
                # presencia real de la vía en la ventana (>= 150 m)
                caja = box(x0, y0, x0 + LADO_M, y0 + LADO_M)
                if sum(l.intersection(caja).length for l in _lineas(caja, nombre)) >= 150:
                    elegidas.append((x0, y0, hoja))
                    ocupadas.append((x0, y0))
            if len(elegidas) >= k:
                break
        todas[nombre] = (grupo, elegidas)
    # partición por CALLE (no por ventana) para evitar fuga entre ventanas vecinas de la misma vía
    nombres = sorted(todas, key=lambda n: zlib.crc32(f"{SEMILLA}{n}".encode()))
    ajuste = {n for i, n in enumerate(nombres) if i % 2 == 0}
    vent = []
    for nombre, (grupo, el) in todas.items():
        for i, (x0, y0, hoja) in enumerate(el):
            slug = (
                nombre.lower()
                .replace(" ", "_")
                .replace("á", "a")
                .replace("é", "e")
                .replace("í", "i")
                .replace("ó", "o")
                .replace("ú", "u")
            )
            vent.append(
                Ventana(
                    f"{slug}_{i}", nombre, grupo, "ajuste" if nombre in ajuste else "evaluacion", hoja, x0, y0
                )
            )
    if oam:
        vent.append(oam)
    return {
        "semilla": SEMILLA,
        "lado_m": LADO_M,
        "crs": "EPSG:32612",
        "criterio": "partición por calle (hash con semilla); ventana OAM siempre en evaluación; ajuste = solo para calibrar métodos",
        "ventanas": [v.__dict__ for v in vent],
    }


def _ventana_oam(hojas) -> Ventana | None:
    d = _data() / "oam_cmp" / "ortofotos"
    for j in sorted(d.glob("*.json")):
        m = json.loads(j.read_text())
        if m.get("fuente") != "oam":
            continue
        w, s, e, n = m["huella_wgs84"]
        (x0, y0), (x1, y1) = _T(w, s), _T(e, n)
        cx, cy = round((x0 + x1) / 2 / 50) * 50, round((y0 + y1) / 2 / 50) * 50
        vx, vy = cx - LADO_M // 2, cy - LADO_M // 2
        hoja = next(
            (
                h
                for h, b in hojas.items()
                if b[0] <= vx and vx + LADO_M <= b[2] and b[1] <= vy and vy + LADO_M <= b[3]
            ),
            None,
        )
        if hoja and x1 - x0 >= LADO_M and y1 - y0 >= LADO_M:
            return Ventana("oam_2020_0", "(zona OAM 2020)", "oam", "evaluacion", hoja, vx, vy)
    return None


def cargar_particion(ruta: Path = PARTICION) -> list[Ventana]:
    return [Ventana(**v) for v in json.loads(ruta.read_text())["ventanas"]]


# ------------------------------------------------------------------ datos de una ventana
def _mascara(lineas, buf, v: Ventana):
    if not lineas:
        return np.zeros(v.shape, bool)
    return rasterize(
        [ln.buffer(buf) for ln in lineas], out_shape=v.shape, transform=v.transform, dtype="uint8"
    ).astype(bool)


def leer_ventana(v: Ventana):
    """(rgb HWC uint8, prior, corredor, entorno) de la ventana; eje OSM de la calle con búfer 4/18/40 m."""
    with rasterio.open(_data() / "ortofotos" / f"{v.hoja}.tif") as r:
        col, fila = (
            round((v.x0 - r.transform.c) / r.transform.a),
            round((r.transform.f - (v.y0 + v.lado_m)) / -r.transform.e),
        )
        rgb = np.moveaxis(r.read([1, 2, 3], window=Window(col, fila, v.lado_m, v.lado_m)), 0, -1)
    nombre = None if v.grupo == "oam" else v.calle
    lin = _lineas(v.caja, nombre)
    return rgb, _mascara(lin, PRIOR_M, v), _mascara(lin, CORREDOR_M, v), _mascara(lin, ENTORNO_M, v)


# ------------------------------------------------------------------ referencias
@dataclass
class Referencia:
    nombre: str
    ambito: str  # "corredor" (18 m), "entorno_40m" o "ventana" (completa)
    valida: np.ndarray  # donde la referencia habla
    pos: np.ndarray  # asfalto conocido (⊆ valida); vacío si la referencia solo aporta negativos
    tiene_positivos: bool


_EDIF = None


def _edificios():
    """Huellas OSM (extracto data/sonora.osm.pbf, fecha en la cabecera) en UTM, con STRtree. Sin red: reproducible."""
    global _EDIF
    if _EDIF is None:
        import osmium
        import shapely
        from shapely.strtree import STRtree

        fab, crudo = osmium.geom.WKBFactory(), []

        class H(osmium.SimpleHandler):
            def area(self, a):
                if "building" in a.tags:
                    crudo.append(fab.create_multipolygon(a))

        H().apply_file(str(_data() / "sonora.osm.pbf"), locations=True)
        geos = [
            shapely.transform(
                shapely.from_wkb(bytes.fromhex(w)), lambda c: np.column_stack(_T(c[:, 0], c[:, 1]))
            )
            for w in crudo
        ]
        geos = [
            g
            for g in geos
            if g.is_valid and 480000 < g.centroid.x < 525000 and 3190000 < g.centroid.y < 3245000
        ]
        _EDIF = (geos, STRtree(geos))
    return _EDIF


def ref_edificios(v: Ventana) -> Referencia | None:
    geos, arbol = _edificios()
    polis = []
    for i in arbol.query(v.caja):
        p = geos[i].buffer(-EDIF_EROSION_M)
        if not p.is_empty:
            polis.append(p)
    m = (
        rasterize(polis, out_shape=v.shape, transform=v.transform, dtype="uint8").astype(bool)
        if polis
        else np.zeros(v.shape, bool)
    )
    return Referencia("edificios_osm", "entorno_40m", m, np.zeros(v.shape, bool), False)


def ref_oam(v: Ventana, gsd_trabajo=0.325) -> Referencia | None:
    """Asfalto del segmentador clásico sobre OAM 6.5 cm (2020) remuestreado a 0.325 m: NO independiente del método."""
    from rasterio.warp import Resampling, reproject

    from platinus.segmentacion import SegmentadorClasico

    tifs = sorted((_data() / "oam_cmp" / "ortofotos").glob("*.tif"))
    if not tifs or v.grupo != "oam":
        return None
    n = round(v.lado_m / gsd_trabajo)
    tr = from_origin(v.x0, v.y0 + v.lado_m, gsd_trabajo, gsd_trabajo)
    rgb = np.zeros((3, n, n), np.uint8)
    with rasterio.open(tifs[0]) as r:
        for b in range(3):
            reproject(
                rasterio.band(r, b + 1),
                rgb[b],
                dst_transform=tr,
                dst_crs="EPSG:32612",
                resampling=Resampling.average,
            )
    rgb = np.moveaxis(rgb, 0, -1)
    nodata = (rgb == 0).all(-1)
    lin = _lineas(v.caja, None)
    prior = (
        rasterize([ln.buffer(PRIOR_M) for ln in lin], out_shape=(n, n), transform=tr, dtype="uint8").astype(
            bool
        )
        if lin
        else np.zeros((n, n), bool)
    )
    s = SegmentadorClasico()
    s.gsd_m = gsd_trabajo
    c = s.clasificar(rgb, prior)[0]
    frac = lambda m: ndi.zoom(m.astype(np.float32), v.lado_m / n, order=1)[: v.lado_m, : v.lado_m]  # noqa: E731
    asf, ok = frac(c == _ASF) >= 0.5, frac(~nodata) >= 0.99
    cor = leer_ventana(v)[2]
    valida = ok & cor
    return Referencia("oam_2020_clasico", "corredor", valida, asf & valida, True)


def ref_geojson(v: Ventana, ruta: Path) -> Referencia | None:
    """Referencia externa: FeatureCollection EPSG:4326 con propiedad clase = asfalto | no_asfalto
    (también calzada_segura = positivo, no_calzada = negativo; `dudosa` queda fuera de la zona válida)."""
    fc = json.loads(ruta.read_text())
    pos, neg = [], []
    for f in fc["features"]:
        g = sh_transform(lambda x, y, z=None: _T(x, y), shape(f["geometry"]))
        clase = f["properties"].get("clase")
        if clase == "dudosa" or not g.intersects(v.caja):
            continue
        (pos if clase in ("asfalto", "calzada_segura") else neg).append(g)
    if not pos and not neg:
        return None
    r = lambda gs: (
        rasterize(gs, out_shape=v.shape, transform=v.transform, dtype="uint8").astype(bool)
        if gs
        else np.zeros(v.shape, bool)
    )  # noqa: E731
    p, n = r(pos), r(neg)
    return Referencia(f"geojson:{ruta.name}", "ventana", p | n, p, bool(pos))


def referencias_ventana(v: Ventana, extra: Path | None = None) -> list[Referencia]:
    out = [ref_edificios(v), ref_oam(v), ref_geojson(v, extra) if extra else None]
    return [r for r in out if r is not None]


# ------------------------------------------------------------------ métodos
def metodo_clasico():
    from platinus import vision_banco as vb

    return lambda rgb, prior, gsd=1.0: vb._clasico(rgb, prior, gsd)


def metodo_geojson(ruta: Path):
    """Salida de unificada: {categoria: geometría 4326} (geometrias_categorias) o FeatureCollection con 'categoria'.

    Devuelve f(ventana) -> (clases, inferido): asfalto = medido ∪ inferido; incierto = clase 0 en la categoría 'incierto'."""
    from platinus import geo

    d = json.loads(Path(ruta).read_text())
    if d.get("type") == "FeatureCollection":
        d = {f["properties"]["categoria"]: f["geometry"] for f in d["features"]}
    d = d.get("geometrias_categorias", d)
    geos = {k: sh_transform(lambda x, y, z=None: _T(x, y), shape(geo.geometria_plana(g))) for k, g in d.items() if g}

    def f(v: Ventana):
        r = lambda k: (
            rasterize([geos[k]], out_shape=v.shape, transform=v.transform, dtype="uint8").astype(bool)
            if k in geos and geos[k].intersects(v.caja)
            else np.zeros(v.shape, bool)
        )  # noqa: E731
        inf = r("inferido")
        cl = np.full(v.shape, 6, np.uint8)  # OTRO
        cl[r("medido") | inf] = _ASF
        cl[r("incierto")] = _DESC
        return cl, inf

    f.por_ventana = True
    return f


# ------------------------------------------------------------------ métricas
def _borde(a):
    return a & ~ndi.binary_erosion(a)


def _dist_borde(a, b):
    """Distancia media simétrica (m) entre bordes de dos máscaras (1 px = 1 m)."""
    ba, bb = _borde(a), _borde(b)
    if not ba.any() or not bb.any():
        return float("nan")
    return float(
        (ndi.distance_transform_edt(~bb)[ba].mean() + ndi.distance_transform_edt(~ba)[bb].mean()) / 2
    )


def no_asfalto_color_pct(rgb, prior, asf):
    """% de lo marcado asfalto que es claro/rojizo/verde respecto al eje (criterio absoluto, sin referencia)."""
    a = rgb.astype(np.float32) / 255.0
    mx, s = a.max(-1), np.maximum(a.sum(-1), 1e-6)
    exg = (2 * a[..., 1] - a[..., 0] - a[..., 2]) / s
    ref = prior & ~(rgb == 0).all(-1)
    if not ref.any() or not asf.any():
        return float("nan")
    rb = a[..., 0] - a[..., 2]
    no = (mx > np.median(mx[ref]) + 0.15) | (rb > np.median(rb[ref]) + 0.05) | (exg > 0.06)
    return 100.0 * float((no & asf).sum() / asf.sum())


def metricas(clases, inferido, ref: Referencia, cor, gsd=1.0, ent=None) -> dict:
    px = gsd * gsd
    asf = clases == _ASF
    amb = {"corredor": cor, "entorno_40m": ent if ent is not None else cor}.get(ref.ambito, np.ones_like(cor))
    val = ref.valida & amb
    pr, rf = asf & val, ref.pos & val
    neg = val & ~ref.pos
    m = {
        "ambito": ref.ambito,
        "pos_ref_m2": round(rf.sum() * px, 1),
        "neg_ref_m2": round(neg.sum() * px, 1),
        "area_pred_m2": round((asf & cor).sum() * px, 1),
        "fp_en_negativos_m2": round((asf & neg).sum() * px, 1),
        "fp_en_negativos_pct": round(100 * (asf & neg).sum() / max(neg.sum(), 1), 2) if neg.any() else "",
        "contradice_inferido_m2": round((inferido & neg).sum() * px, 1) if inferido is not None else "",
        "incierto_pct": round(100 * ((clases == _DESC) & cor).sum() / max(cor.sum(), 1), 2),
    }
    if ref.tiene_positivos and rf.any():
        from platinus.metricas import medir_mascaras

        dos_px = medir_mascaras(asf, ref.pos, valida=val)
        un_m = medir_mascaras(asf, ref.pos, radio_px=max(1, round(1 / gsd)), valida=val)
        m.update(
            boundary_iou_2px=dos_px["boundary_iou"],
            boundary_iou_1m=un_m["boundary_iou"],
            error_absoluto_medio_area_pct=dos_px["error_absoluto_area_pct"],
        )
        tp = (pr & rf).sum()
        u = (pr | rf).sum()
        m.update(
            error_sup_m2=round((pr.sum() - rf.sum()) * px, 1),
            error_sup_pct=round(100 * (pr.sum() - rf.sum()) / rf.sum(), 2),
            iou=round(tp / u, 4) if u else "",
            precision=round(tp / pr.sum(), 4) if pr.any() else "",
            recall=round(tp / rf.sum(), 4),
            fp_m2=round((pr & ~rf).sum() * px, 1),
            fn_m2=round((~pr & rf).sum() * px, 1),
            borde_m=round(_dist_borde(pr, rf) * gsd, 2),
        )
    return m


def evaluar_metodo(f, ventanas: list[Ventana], extra_ref: Path | None = None, gsd=1.0) -> list[dict]:
    """f(rgb, prior, gsd) -> clases (o f.por_ventana: f(ventana) -> (clases, inferido)). Una fila por (ventana, referencia)."""
    filas = []
    for v in ventanas:
        refs = referencias_ventana(v, extra_ref)
        rgb, prior, cor, ent = leer_ventana(v)
        if (rgb == 0).all(-1).mean() > 0.05:
            continue
        tracemalloc.start()
        t0 = time.perf_counter()
        out = f(v) if getattr(f, "por_ventana", False) else f(rgb, prior, gsd)
        seg_t = time.perf_counter() - t0
        pico = tracemalloc.get_traced_memory()[1] / 2**20
        tracemalloc.stop()
        clases, inf = out if isinstance(out, tuple) else (out, None)
        col = round(no_asfalto_color_pct(rgb, prior, (clases == _ASF) & cor), 2)
        base = {
            "ventana": v.id,
            "calle": v.calle,
            "grupo": v.grupo,
            "particion": v.particion,
            "tiempo_s": round(seg_t, 2),
            "ram_pico_mb": round(pico, 1),
            "no_asfalto_color_pct": col,
        }
        if not refs:
            filas.append(
                {
                    **base,
                    "referencia": "ninguna",
                    **metricas(
                        clases,
                        inf,
                        Referencia("-", "corredor", np.zeros_like(cor), np.zeros_like(cor), False),
                        cor,
                        gsd,
                        ent,
                    ),
                }
            )
        for r in refs:
            filas.append({**base, "referencia": r.nombre, **metricas(clases, inf, r, cor, gsd, ent)})
    return filas


def guardar(filas, ruta: Path):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(filas)


def _num(x):
    return float(x) if x not in ("", None) else float("nan")


def resumen(filas, reps=2000) -> dict:
    """Por (partición, referencia): n ventanas y razones agregadas con IC 95 % por bootstrap de CALLES (conglomerados)."""
    out = {}
    rng = np.random.default_rng(SEMILLA)
    claves = sorted({(f["particion"], f["referencia"]) for f in filas})
    for part, ref in claves:
        fs = [f for f in filas if f["particion"] == part and f["referencia"] == ref]
        calles = sorted({f["calle"] for f in fs})

        def razon(sub, num, den):
            n_, d_ = (
                sum(_num(f[num]) for f in sub if f[num] != ""),
                sum(_num(f[den]) for f in sub if f[den] != ""),
            )
            return n_ / d_ if d_ else float("nan")

        res = {"n_ventanas": len(fs), "n_calles": len(calles)}
        for nombre, num, den in [
            ("fp_neg", "fp_en_negativos_m2", "neg_ref_m2"),
            ("error_sup_pct", "error_sup_m2", "pos_ref_m2"),
        ]:
            pt = razon(fs, num, den)
            if pt != pt:
                continue
            bs = []
            for _ in range(reps):
                sel = rng.choice(len(calles), len(calles))
                sub = [f for i in sel for f in fs if f["calle"] == calles[i]]
                bs.append(razon(sub, num, den))
            lo, hi = np.nanpercentile(bs, [2.5, 97.5])
            res[nombre] = {
                "valor_pct": round(100 * pt, 2),
                "ic95_pct": [round(100 * lo, 2), round(100 * hi, 2)],
            }
        for c in ("iou", "incierto_pct", "no_asfalto_color_pct", "tiempo_s"):
            v = [_num(f[c]) for f in fs if f.get(c, "") != ""]
            if v:
                res[c + "_media"] = round(float(np.nanmean(v)), 3)
        out[f"{part}|{ref}"] = res
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["definir", "referencias", "evaluar", "resumen"])
    p.add_argument("--regenerar", action="store_true")
    p.add_argument("--metodo", default="clasico")
    p.add_argument("--particion", default="todas", choices=["ajuste", "evaluacion", "todas"])
    p.add_argument("--csv", type=Path, default=DIR_BANCO / "resultados_clasico.csv")
    p.add_argument("--ref-geojson", type=Path)
    a = p.parse_args(argv)
    if a.cmd == "definir":
        if PARTICION.exists() and not a.regenerar:
            print("particion.json existe (congelada); use --regenerar para rehacerla")
            return 0
        d = definir_ventanas()
        PARTICION.parent.mkdir(parents=True, exist_ok=True)
        PARTICION.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
        print(len(d["ventanas"]), "ventanas")
        return 0
    vs = cargar_particion()
    if a.cmd == "referencias":
        for v in vs:
            r = ref_edificios(v)
            print(v.id, "sin referencia" if r is None else f"edif {r.valida.sum()} m2")
        return 0
    if a.cmd == "resumen":
        print(json.dumps(resumen(list(csv.DictReader(a.csv.open()))), indent=1, ensure_ascii=False))
        return 0
    if a.particion != "todas":
        vs = [v for v in vs if v.particion == a.particion]
    f = metodo_clasico() if a.metodo == "clasico" else metodo_geojson(Path(a.metodo.split(":", 1)[1]))
    filas = evaluar_metodo(f, vs, a.ref_geojson)
    guardar(filas, a.csv)
    print(
        len(filas),
        "filas ->",
        a.csv,
        "| ru_maxrss MB",
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

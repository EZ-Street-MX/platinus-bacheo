"""Rechazo de techos grises marcados como asfalto (#techos). Apagado por defecto (`PLATINUS_TECHOS`).

1. `mascara_huellas`: huellas OSM locales (extracto PBF, sin red) rasterizadas en la rejilla del llamador.
2. `rechazar_geometrico`: sin huellas; asfalto lejos del prior y lóbulos laterales compactos/rectangulares.
Resultado: huellas -> OTRO (negativo seguro); criterio geométrico -> DESCONOCIDO (incierto, no afirma techo).
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

from . import config

_CACHE: dict = {}


def _crudo_pbf(pbf: Path):
    import osmium
    import shapely
    from pyproj import Transformer

    t = Transformer.from_crs(4326, config.CRS_CALCULO, always_xy=True).transform
    fab, crudo = osmium.geom.WKBFactory(), []

    class H(osmium.SimpleHandler):
        def area(self, a):
            if "building" in a.tags:
                crudo.append(fab.create_multipolygon(a))

    H().apply_file(str(pbf), locations=True)
    geos = [
        shapely.transform(shapely.from_wkb(bytes.fromhex(w)), lambda c: np.column_stack(t(c[:, 0], c[:, 1])))
        for w in crudo
    ]
    return [
        g for g in geos if g.is_valid and 480000 < g.centroid.x < 525000 and 3190000 < g.centroid.y < 3245000
    ]


def ruta_cache() -> Path:
    if config.TECHOS_HUELLAS_DB:
        return Path(config.TECHOS_HUELLAS_DB)
    return config.DATA_DIR / "huellas_osm.sqlite"


def construir_cache(pbf: Path | None = None) -> int:
    """Lee el PBF local una vez y guarda las huellas (WKB, UTM) en SQLite; devuelve cuántas."""
    import shapely

    geos = _crudo_pbf(pbf or config.DATA_DIR / "sonora.osm.pbf")
    ruta = ruta_cache()
    ruta.unlink(missing_ok=True)
    with closing(sqlite3.connect(ruta)) as db:
        db.execute("CREATE TABLE huellas (wkb BLOB NOT NULL)")
        db.executemany("INSERT INTO huellas VALUES (?)", [(shapely.to_wkb(g),) for g in geos])
        db.commit()
    return len(geos)


def huellas():
    """(lista de geometrías UTM, STRtree) o None si no hay datos locales. Cacheado en memoria."""
    if "h" not in _CACHE:
        import shapely
        from shapely.strtree import STRtree

        ruta, pbf = ruta_cache(), config.DATA_DIR / "sonora.osm.pbf"
        if ruta.exists():
            with closing(sqlite3.connect(ruta)) as db:
                geos = [shapely.from_wkb(r[0]) for r in db.execute("SELECT wkb FROM huellas")]
        elif pbf.exists():
            geos = _crudo_pbf(pbf)
        else:
            geos = None
        _CACHE["h"] = (geos, STRtree(geos)) if geos else None
    return _CACHE["h"]


def mascara_huellas(transform, shape: tuple[int, int], erosion_m: float = 0.0) -> np.ndarray | None:
    """Bool HxW con las huellas OSM; None si no hay datos locales (= 'sin dato')."""
    from rasterio.features import rasterize
    from shapely.geometry import box

    h = huellas()
    if h is None:
        return None
    geos, arbol = h
    x0, y0 = transform * (0, shape[0])
    x1, y1 = transform * (shape[1], 0)
    polis = []
    for i in arbol.query(box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))):
        p = geos[i].buffer(-erosion_m) if erosion_m else geos[i]
        if not p.is_empty:
            polis.append(p)
    if not polis:
        return np.zeros(shape, bool)
    return rasterize(polis, out_shape=shape, transform=transform, dtype="uint8").astype(bool)


def _rectangularidad_y_alargamiento(yx: np.ndarray) -> tuple[float, float]:
    """Área/área del rectángulo orientado (ejes principales) y lado mayor/menor; píxeles (N,2)."""
    p = yx - yx.mean(0)
    if len(p) < 3:
        return 0.0, 1.0
    _, vec = np.linalg.eigh(np.cov(p.T))
    q = p @ vec
    lado = q.max(0) - q.min(0) + 1.0
    return float(len(p) / (lado[0] * lado[1])), float(lado.max() / max(lado.min(), 1.0))


def rechazar_geometrico(asfalto: np.ndarray, prior: np.ndarray, gsd: float) -> np.ndarray:
    """Máscara de píxeles de asfalto no viales: lejos del prior o lóbulo lateral compacto y rectangular."""
    c = config
    if not prior.any() or not asfalto.any():
        return np.zeros_like(asfalto)
    d = ndi.distance_transform_edt(~prior) * gsd
    rech = asfalto & (d > c.TECHOS_DIST_MAX_M)
    lateral = asfalto & ~rech & (d > c.TECHOS_NUCLEO_M)
    etiq, n = ndi.label(lateral)
    for i, sl in enumerate(ndi.find_objects(etiq), start=1):
        m = etiq[sl] == i
        if m.sum() * gsd * gsd > c.TECHOS_AREA_MAX_M2 or m.sum() < 8:
            continue
        rect, alarg = _rectangularidad_y_alargamiento(np.argwhere(m).astype(float))
        if rect >= c.TECHOS_RECTANG_MIN and alarg <= c.TECHOS_ALARGAMIENTO_MAX:
            rech[sl] |= m
    return rech


def aplicar(clases, prior, gsd: float, techos: np.ndarray | None, modo: str | None = None):
    """Reclasifica asfalto según `modo` ('osm', 'geom', 'osm+geom'): (clases, n_px_osm, n_px_geom)."""
    from .segmentacion import ASFALTO, DESCONOCIDO, OTRO

    modo = config.TECHOS_MODO if modo is None else modo
    n_osm = n_geo = 0
    if "osm" in modo and techos is not None:
        m = (clases == ASFALTO) & techos
        n_osm = int(m.sum())
        clases[m] = OTRO
    if "geom" in modo:
        m = rechazar_geometrico(clases == ASFALTO, prior, gsd)
        n_geo = int(m.sum())
        clases[m] = DESCONOCIDO
    return clases, n_osm, n_geo

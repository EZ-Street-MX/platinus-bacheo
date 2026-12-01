import numpy as np
import pytest

pytest.importorskip("rasterio")
raster = pytest.importorskip("platinus.raster")
pytest.importorskip("platinus.vectorizar")

import rasterio  # noqa: E402
from rasterio.transform import from_origin  # noqa: E402

from platinus import medicion  # noqa: E402
from platinus.segmentacion import SegmentadorClasico  # noqa: E402

from .sintetico import X0, Y0, fetch_falso  # noqa: E402

GSD = 0.5


def _geotiff(ruta):
    """Suelo saturado con dos calzadas de asfalto de 1000 m × 7 m (ejes en Y0±10) -> 14 000 m² exactos."""
    x_min, y_max = X0 - 100.0, Y0 + 100.0
    w, h = int(1200 / GSD), int(200 / GSD)
    rgb = np.empty((h, w, 3), np.uint8)
    rgb[:] = (180, 150, 110)
    col = lambda x: int(round((x - x_min) / GSD))  # noqa: E731
    fila = lambda y: int(round((y_max - y) / GSD))  # noqa: E731
    for yc in (Y0 + 10, Y0 - 10):
        rgb[fila(yc + 3.5) : fila(yc - 3.5), col(X0) : col(X0 + 1000)] = 70
    with rasterio.open(
        ruta, "w", driver="GTiff", height=h, width=w, count=3, dtype="uint8",
        crs="EPSG:32612", transform=from_origin(x_min, y_max, GSD, GSD),
    ) as dst:  # fmt: skip
        dst.write(np.moveaxis(rgb, -1, 0))
    return ruta


def test_medir_area_exacta(tmp_path):
    orto = raster.abrir(
        _geotiff(tmp_path / "orto.tif"), fuente="sintetico", licencia="CC0", fecha="2026-01-01"
    )
    r = medicion.medir("Bulevar Prueba", orto, SegmentadorClasico(), fetch=fetch_falso)
    assert r["tipo"] == "medicion_imagen"
    assert r["asfalto_m2"] == pytest.approx(14_000, rel=0.02)
    assert r["concreto_m2"] == 0
    assert r["cobertura_imagen_pct"] == pytest.approx(100.0, abs=1.0)
    assert r["modelo"] == "clasico" and r["version"] == "0.1" and r["fuente_imagen"] == "sintetico"
    assert r["geometria_asfalto"]["type"] in ("Polygon", "MultiPolygon")

"""Dependencia del asfalto medido respecto del ancho supuesto (zona/prior). Verdad analítica = área pintada."""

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


def _geotiff(ruta, ancho_real, extras=()):
    """Dos calzadas (ejes Y0±10, 1000 m) de ancho real `ancho_real`; `extras` = rectángulos (x0,x1,y0,y1) m."""
    x_min, y_max = X0 - 100.0, Y0 + 150.0
    w, h = int(1200 / GSD), int(300 / GSD)
    rgb = np.empty((h, w, 3), np.uint8)
    rgb[:] = (180, 150, 110)
    col = lambda x: int(round((x - x_min) / GSD))  # noqa: E731
    fila = lambda y: int(round((y_max - y) / GSD))  # noqa: E731
    rects = [(X0, X0 + 1000, yc - ancho_real / 2, yc + ancho_real / 2) for yc in (Y0 + 10, Y0 - 10)]
    for xa, xb, ya, yb in [*rects, *extras]:
        rgb[fila(yb) : fila(ya), col(xa) : col(xb)] = 70
    pintado = float((rgb[..., 0] == 70).sum() * GSD * GSD)
    with rasterio.open(
        ruta, "w", driver="GTiff", height=h, width=w, count=3, dtype="uint8",
        crs="EPSG:32612", transform=from_origin(x_min, y_max, GSD, GSD),
    ) as dst:  # fmt: skip
        dst.write(np.moveaxis(rgb, -1, 0))
    return ruta, pintado


def _medir(ruta):
    orto = raster.abrir(ruta, fuente="sintetico", licencia="CC0", fecha="2026-01-01")
    return medicion.medir("Bulevar Prueba", orto, SegmentadorClasico(), fetch=fetch_falso)


@pytest.mark.parametrize("ancho_real", [4.0, 7.0, 14.0, 20.0])
def test_calzada_real_distinta_del_nominal(tmp_path, ancho_real):
    ruta, verdad = _geotiff(tmp_path / "o.tif", ancho_real)
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(verdad, rel=0.01)
    assert "asfalto_toca_borde_zona" not in r["banderas"]


def test_plaza_ancha_mas_alla_del_margen_se_mide_completa(tmp_path):
    """Plaza 86 m al norte de la calzada: sin ampliación adaptativa se perdían ~3700 m² de ~19 000."""
    plaza = (X0 + 400, X0 + 460, Y0 + 13.5, Y0 + 100)
    ruta, verdad = _geotiff(tmp_path / "o.tif", 7.0, (plaza,))
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(verdad, rel=0.01)
    assert r["ampliaciones_zona"] >= 1
    assert "asfalto_toca_borde_zona" not in r["banderas"]


def test_plaza_enorme_se_marca_si_agota_ampliaciones(tmp_path):
    plaza = (X0 + 400, X0 + 460, Y0 + 13.5, Y0 + 148)
    ruta, verdad = _geotiff(tmp_path / "o.tif", 7.0, (plaza,))
    r = _medir(ruta)
    assert r["asfalto_m2"] <= verdad * 1.01
    if r["asfalto_m2"] < verdad * 0.99:
        assert "asfalto_toca_borde_zona" in r["banderas"]
        assert any("borde de la zona" in a for a in r["advertencias"])


def test_ensanche_dentro_del_margen_no_levanta_bandera(tmp_path):
    ensanche = (X0 + 400, X0 + 440, Y0 + 13.5, Y0 + 30)  # 16 m: dentro de los 25 m de margen
    ruta, verdad = _geotiff(tmp_path / "o.tif", 7.0, (ensanche,))
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(verdad, rel=0.01)
    assert "asfalto_toca_borde_zona" not in r["banderas"]

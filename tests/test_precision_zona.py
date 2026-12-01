"""Dependencia del asfalto medido respecto del ancho supuesto. Verdad analítica = área pintada."""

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
    """Dos calzadas (ejes Y0±10, 1000 m) de ancho real dado; `extras` = rectángulos (x0,x1,y0,y1)."""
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


# Envolvente = ancho OSM width=7 + MARGEN_CALZADA_M 3.5 = 10.5 m por calzada; lo más ancho es contiguo.
ENVOLVENTE_M2 = 2 * 1000 * 10.5


@pytest.mark.parametrize("ancho_real", [4.0, 7.0])
def test_calzada_dentro_de_envolvente_se_mide_completa(tmp_path, ancho_real):
    ruta, verdad = _geotiff(tmp_path / "o.tif", ancho_real)
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(verdad, rel=0.01)
    assert r["pavimento_contiguo_m2"] == pytest.approx(0, abs=50)
    assert "asfalto_toca_borde_zona" not in r["banderas"]


@pytest.mark.parametrize("ancho_real", [14.0, 20.0])
def test_calzada_mas_ancha_que_envolvente_se_recorta(tmp_path, ancho_real):
    ruta, verdad = _geotiff(tmp_path / "o.tif", ancho_real)
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(ENVOLVENTE_M2, rel=0.01)
    assert r["asfalto_m2"] + r["pavimento_contiguo_m2"] == pytest.approx(verdad, rel=0.01)
    assert "asfalto_toca_borde_zona" not in r["banderas"]


@pytest.mark.parametrize("y_max", [100, 148])
def test_plaza_contigua_no_suma_ni_amplia_zona(tmp_path, y_max):
    """Plaza al norte de la calzada: es pavimento contiguo, no calzada; no dispara ampliaciones de zona."""
    plaza = (X0 + 400, X0 + 460, Y0 + 13.5, Y0 + y_max)
    ruta, _ = _geotiff(tmp_path / "o.tif", 7.0, (plaza,))
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(14_000, rel=0.01)
    assert r["pavimento_contiguo_m2"] > 1000
    assert r["geometrias_clases"]["pavimento_contiguo"] is not None
    assert r["ampliaciones_zona"] == 0
    assert "asfalto_toca_borde_zona" not in r["banderas"]


def test_ensanche_dentro_del_margen_se_separa_como_contiguo(tmp_path):
    ensanche = (X0 + 400, X0 + 440, Y0 + 13.5, Y0 + 30)  # 16 m hacia fuera de la envolvente
    ruta, _ = _geotiff(tmp_path / "o.tif", 7.0, (ensanche,))
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(14_000, rel=0.01)
    assert "asfalto_toca_borde_zona" not in r["banderas"]

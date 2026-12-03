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


# v3: el ancho se mide en la imagen por transectos; OSM solo da la cota superior (width/2 + MARGEN_COTA_M).
@pytest.mark.parametrize("ancho_real", [4.0, 7.0, 14.0, 20.0])
def test_calzada_real_distinta_del_nominal(tmp_path, ancho_real):
    ruta, verdad = _geotiff(tmp_path / "o.tif", ancho_real)
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(verdad, rel=0.01)
    assert r["pavimento_contiguo_m2"] == pytest.approx(0, abs=50)
    assert "asfalto_toca_borde_zona" not in r["banderas"]


@pytest.mark.parametrize("y_max", [100, 148])
def test_plaza_contigua_se_limita_a_la_cota_y_va_a_contiguo(tmp_path, y_max, monkeypatch):
    """Plaza al norte: solo entra a la calzada la franja bajo la cota superior; el resto es contiguo (v4)."""
    monkeypatch.setattr("platinus.config.BORDE_MODO", "")
    plaza = (X0 + 400, X0 + 460, Y0 + 13.5, Y0 + y_max)
    ruta, _ = _geotiff(tmp_path / "o.tif", 7.0, (plaza,))
    r = _medir(ruta)
    assert 14_000 <= r["asfalto_m2"] <= 14_000 + 2_000
    assert r["pavimento_contiguo_m2"] > 500
    assert r["geometrias_clases"]["pavimento_contiguo"] is not None
    assert r["ampliaciones_zona"] == 0
    assert "asfalto_toca_borde_zona" not in r["banderas"]


def test_plaza_contigua_v6_queda_incierta_no_medida(tmp_path):
    """v6 (sat_incierto): el asfalto contiguo que satura la cota no se acota a un techo supuesto."""
    plaza = (X0 + 400, X0 + 460, Y0 + 13.5, Y0 + 148)
    ruta, _ = _geotiff(tmp_path / "o.tif", 7.0, (plaza,))
    r = _medir(ruta)
    assert r["asfalto_m2"] <= 14_000 + 2_000
    assert r["incierto_m2"] > 500 or r["pavimento_contiguo_m2"] > 500


def test_ancho_calzada_medido_en_imagen(tmp_path):
    ruta, _ = _geotiff(tmp_path / "o.tif", 14.0)
    r = _medir(ruta)
    assert all(c["mediana_m"] == pytest.approx(14.0, abs=0.5) for c in r["ancho_calzada_m"])
    assert len(r["ancho_calzada_m"]) >= 2

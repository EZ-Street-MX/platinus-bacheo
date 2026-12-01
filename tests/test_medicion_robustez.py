"""Robustez de la medición por imagen ante degradaciones sintéticas.

La verdad es el área realmente pintada en el ráster (el redondeo a píxel altera los 7 m nominales).
No sustituye la validación con ortofoto real: solo acota el error del pipeline (GSD, ruido, cobertura parcial).
"""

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


def _geotiff(ruta, gsd, *, ruido=0.0, x_corte=None, semilla=0, desfase=0.0):
    """Devuelve (ruta, m² pintados). Dos calzadas de ~1000 × 7 m; `ruido` = sigma; `x_corte` = X final (m)."""
    x_min, y_max = X0 - 100.0 + desfase, Y0 + 100.0 + desfase  # desfase: malla no alineada a múltiplos del GSD
    ancho_m = 1200.0 if x_corte is None else x_corte - x_min
    w, h = int(round(ancho_m / gsd)), int(round(200 / gsd))
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = (180, 150, 110)
    col = lambda x: int(round((x - x_min) / gsd))  # noqa: E731
    fila = lambda y: int(round((y_max - y) / gsd))  # noqa: E731
    for yc in (Y0 + 10, Y0 - 10):
        rgb[fila(yc + 3.5) : fila(yc - 3.5), col(X0) : min(w, col(X0 + 1000))] = 70
    pintado = float((rgb[..., 0] == 70).sum() * gsd * gsd)
    if ruido:
        rgb += np.random.default_rng(semilla).normal(0, ruido, rgb.shape)
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    with rasterio.open(
        ruta, "w", driver="GTiff", height=h, width=w, count=3, dtype="uint8",
        crs="EPSG:32612", transform=from_origin(x_min, y_max, gsd, gsd),
    ) as dst:  # fmt: skip
        dst.write(np.moveaxis(rgb, -1, 0))
    return ruta, pintado


def _medir(ruta):
    orto = raster.abrir(ruta, fuente="sintetico", licencia="CC0", fecha="2026-01-01")
    return medicion.medir("Bulevar Prueba", orto, SegmentadorClasico(), fetch=fetch_falso)


@pytest.mark.parametrize("gsd", [0.3, 0.5, 1.0])
def test_error_por_resolucion(tmp_path, gsd):
    ruta, verdad = _geotiff(tmp_path / "o.tif", gsd)
    assert _medir(ruta)["asfalto_m2"] == pytest.approx(verdad, rel=0.01)


def test_error_con_ruido_moderado(tmp_path):
    ruta, verdad = _geotiff(tmp_path / "o.tif", 0.5, ruido=5.0)
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(verdad, rel=0.05)
    assert r["asfalto_m2"] + r["concreto_m2"] <= verdad * 1.05  # el ruido no debe inflar el pavimento


def test_error_con_ruido_fuerte_mediana(tmp_path):
    """σ=12 sin filtro perdía ~54 % del asfalto; la mediana previa (SEG_MEDIANA_PX) lo deja en ~1 %."""
    ruta, verdad = _geotiff(tmp_path / "o.tif", 0.5, ruido=12.0)
    assert _medir(ruta)["asfalto_m2"] == pytest.approx(verdad, rel=0.05)


def test_cobertura_parcial_se_reporta(tmp_path):
    """Imagen solo hasta la mitad del tramo: no se extrapola; se reporta cobertura y área fuera de imagen."""
    ruta, verdad = _geotiff(tmp_path / "o.tif", 0.5, x_corte=X0 + 500)
    r = _medir(ruta)
    assert r["asfalto_m2"] == pytest.approx(verdad, rel=0.05)
    assert r["cobertura_imagen_pct"] < 80.0
    assert r["fuera_de_imagen_m2"] > 0
    assert any("cubre" in a for a in r["advertencias"])


@pytest.mark.parametrize("gsd,desfase", [(0.3, 0.0), (0.5, 0.2), (0.25, 0.07)])
def test_malla_no_alineada_no_difumina_bordes(tmp_path, gsd, desfase):
    """Regresión: el recorte remuestreaba a una malla absoluta y los píxeles de borde se perdían (−4 % a 0.3 m)."""
    ruta, verdad = _geotiff(tmp_path / "o.tif", gsd, desfase=desfase)
    assert _medir(ruta)["asfalto_m2"] == pytest.approx(verdad, rel=0.01)


def test_mediana_desactivada_reproduce_la_fragilidad(tmp_path, monkeypatch):
    """Documenta por qué existe el filtro: sin él, σ=12 destruye la clasificación."""
    from platinus import config

    monkeypatch.setattr(config, "SEG_MEDIANA_PX", 1)
    ruta, verdad = _geotiff(tmp_path / "o.tif", 0.5, ruido=12.0)
    assert _medir(ruta)["asfalto_m2"] < 0.6 * verdad

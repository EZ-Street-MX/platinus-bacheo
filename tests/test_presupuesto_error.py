"""Pruebas sintéticas del presupuesto teórico de error (no miden precisión)."""

import math

import pytest
from pyproj import Transformer
from shapely.geometry import box, mapping
from shapely.ops import transform

from scripts.presupuesto_error import (
    intervalo,
    perimetro_utm,
    presupuesto_via,
    resumen,
    sigma_borde,
    sigma_cuantizacion,
)

_GEO = Transformer.from_crs("EPSG:32612", "EPSG:4326", always_xy=True).transform


def _rect_4326(x0, y0, w, h):
    return transform(_GEO, box(x0, y0, x0 + w, y0 + h))


def test_sigma_borde_modelos():
    assert sigma_borde(1000, 2.0, "correlado") == 2000
    assert sigma_borde(1000, 2.0, "tramos", 40) == pytest.approx(2 * math.sqrt(40000))
    with pytest.raises(ValueError):
        sigma_borde(1, 1, "otro")


def test_cuantizacion_despreciable():
    # calzada 1000 x 20 m: P = 2040 m; σ_q ≈ 13 m² frente a 20 000 m² (< 0.1 %)
    assert sigma_cuantizacion(2040, 1.0) == pytest.approx(math.sqrt(2040 / 12))


def test_intervalo_incluye_incierto():
    lo, hi = intervalo(1000, 200, 10)
    assert lo == pytest.approx(1000 - 19.6) and hi == pytest.approx(1219.6)
    assert intervalo(10, 0, 100)[0] == 0.0


def test_perimetro_rectangulo():
    g = _rect_4326(500000, 3220000, 1000, 20)
    assert perimetro_utm([g, None]) == pytest.approx(2040, rel=1e-3)


def test_presupuesto_via_sintetica():
    med = _rect_4326(500000, 3220000, 1000, 20)
    v = {
        "nombre_consultado": "Sintética",
        "m2_por_categoria": {"medido": 20000.0, "inferido": 0.0, "incierto": 1000.0},
        "geometrias_categorias": {
            "medido": mapping(med),
            "inferido": None,
            "incierto": {"type": "FeatureCollection", "features": []},
        },
    }
    filas = presupuesto_via(v)
    assert len(filas) == 8
    f = next(f for f in filas if f["sigma_b_m"] == 1.0 and f["modelo"] == "correlado")
    assert f["sigma_area_m2"] == pytest.approx(math.hypot(2040, math.sqrt(2040 / 12)), abs=1)
    assert f["ic95_sup_m2"] > 21000 > 20000 > f["ic95_inf_m2"]
    assert all("teorico" in x["nota"] for x in filas)
    r = resumen(filas)
    assert r[(3.0, "correlado")] > r[(0.5, "correlado")] and r[(1.0, "tramos")] < r[(1.0, "correlado")]

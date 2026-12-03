"""Propiedad (auditoría panel): la etapa v5 (`firma_terreno` en `diagnostico.particionar`) solo mueve
área de «incierto» a «rechazado»; nunca crea ni aumenta medido/inferido. Mismas entradas, con y sin ella."""
import numpy as np
import pytest
from shapely.geometry import box
from shapely.ops import unary_union

from platinus import diagnostico as d

DETALLES = (
    "cota_saturada:asfalto_mas_alla_de_ext",
    "interrupcion_artificial:tramo_largo",
    "via_no_visible_en_imagen",
    "otro_detalle",
)


def _leer(color):
    def f(ruta, tr, nx, ny):
        rgb = np.zeros((3, ny, nx), np.float32)
        rgb[:] = np.array(color, np.float32)[:, None, None]
        return rgb, np.ones((ny, nx), bool)

    return f


@pytest.mark.parametrize("semilla", range(25))
def test_firma_terreno_no_aumenta_medido_ni_inferido(semilla, monkeypatch):
    rng = np.random.default_rng(semilla)
    n = int(rng.integers(1, 5))
    cajas = [
        box(float(x), 0, float(x) + float(rng.uniform(3, 12)), float(rng.uniform(4, 12)))
        for x in rng.uniform(0, 60, n)
    ]
    incierto = unary_union(cajas)
    medido = box(-15, 0, -1, 10)  # asfalto medido ya fijado antes de la etapa (no entra a particionar)
    color = tuple(int(c) for c in rng.integers(0, 255, 3))
    piezas = [("fallo_algoritmo", DETALLES[int(rng.integers(0, len(DETALLES)))], incierto)]
    kw = {"ruta": "x", "gsd_m": 0.5, "leer": _leer(color), "referencia": medido}

    con = d.particionar(piezas, incierto, **kw)
    monkeypatch.setattr(d, "firma_terreno", lambda e, e_ref: False)
    sin = d.particionar(piezas, incierto, **kw)

    def area(t, destino):
        return sum(x["area_m2"] for x in t if x["destino"] == destino)

    # conservación: la etapa no crea ni destruye área
    assert abs(area(con, "incierto") + area(con, "rechazado") - incierto.area) < 0.05  # area_m2 redondeada
    assert abs(area(sin, "incierto") + area(sin, "rechazado") - incierto.area) < 0.05  # area_m2 redondeada
    # sin la etapa nada se rechaza; con ella, el incierto solo baja
    assert area(sin, "rechazado") == 0
    assert area(con, "incierto") <= area(sin, "incierto") + 1e-6
    # lo rechazado está contenido en el incierto de entrada y no toca el asfalto medido
    rech = [x["geom"] for x in con if x["destino"] == "rechazado"]
    if rech:
        u = unary_union(rech)
        assert u.difference(incierto.buffer(1e-6)).area < 1e-6
        assert u.intersection(medido).area < 1e-6

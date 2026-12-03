"""Pruebas con datos SINTÉTICOS (no son mediciones reales) de platinus/vias_nuevas.py."""
import json

import numpy as np
from fastapi.testclient import TestClient
from shapely.geometry import LineString, box

from platinus import api, config
from platinus.vias_nuevas import AnchoS2, ancho_integral_menos_fondo, estimar, m2_intervalo, repartir


def test_repartir_conserva_area_y_asigna_tramo_cercano():
    tr = [LineString([(0, 0), (50, 0)]), LineString([(50, 0), (100, 0)])]
    g = box(0, -5, 100, 5)
    partes, resto = repartir(g, tr)
    assert {i for i, _ in partes} == {0, 1}
    assert abs(sum(p.area for _, p in partes) + resto.area - g.area) < 1e-6
    lejos = box(0, 200, 10, 210)
    p2, r2 = repartir(lejos, tr)
    assert not p2 and abs(r2.area - lejos.area) < 1e-6


def test_ancho_integral_menos_fondo_sintetico():
    offs = np.arange(-40, 41, 2.0)
    f = np.where(np.abs(offs) <= 10, 1.0, 0.3)  # calzada de ~20 m sobre fondo 0.3
    assert 10 < ancho_integral_menos_fondo(offs, f) < 20
    assert ancho_integral_menos_fondo(offs, np.full_like(offs, np.nan)) is None


def test_ancho_s2_desmezcla_raster_sintetico():
    endm = np.array([[0.1] * 5, [0.05, 0.1, 0.05, 0.4, 0.2], [0.25, 0.3, 0.35, 0.4, 0.45], [0.7, 0.6, 0.5, 0.6, 0.7]])
    cubo = np.empty((5, 20, 20), "float32")
    cubo[:] = endm[2][:, None, None]
    cubo[:, :, 8:12] = endm[0][:, None, None]  # franja de asfalto de 40 m (4 px)
    a = AnchoS2(cubo, 0.0, 200.0, endm).ancho(LineString([(100, 20), (100, 180)]))
    assert a and 30 < a["ancho_total_m"] < 50 and a["frac_eje"] > 0.9


def test_estimar_prioridad_intervalos_y_no_inventar():
    mly = {"ancho_m": 12.0, "ancho_min_m": 9.0, "ancho_max_m": 15.0, "fecha_mas_reciente": "2024-01-01"}
    e = estimar("ambos", mly, {"ancho_total_m": 30.0}, 20.0, None, "via_no_visible")
    assert e["fuente"] == "mapillary" and e["ancho_max_m"] <= 15 and e["ancho_min_m"] <= e["ancho_m"] <= e["ancho_max_m"]
    e = estimar("ambos", None, {"ancho_total_m": 30.0, "fecha": "2025"}, 24.0, None, "via_no_visible")
    assert e["fuente"] == "sentinel2_desmezcla" and e["ancho_max_m"] == 24.0 and e["ancho_m"] <= 24.0
    e = estimar("A→B", None, {"ancho_total_m": 20.0}, None, None, "via_no_visible")
    assert e["ancho_m"] == 10.0 and "mitad" in e["metodo"]
    e = estimar("ambos", None, {"ancho_total_m": 1.0}, None, None, "via_no_visible")
    assert e["ancho_min_m"] <= e["ancho_m"] <= e["ancho_max_m"]
    e = estimar("ambos", None, None, 18.0, None, "via_no_visible")
    assert e["ancho_m"] is None and e["ancho_max_m"] == 18.0 and e["metodo"].startswith("solo_cota")
    assert m2_intervalo(e, 50)["area_max_m2"] == 900.0 and m2_intervalo(e, 50)["area_m2"] is None
    assert estimar("ambos", None, {"ancho_total_m": 20.0}, 30.0, "sin_cambio", "tramo_largo") == {}
    assert estimar("ambos", None, {"ancho_total_m": 20.0}, 30.0, "posible_obra_nueva", "tramo_largo")["fuente"] == "sentinel2_desmezcla"
    assert estimar("ambos", None, None, None, None, "via_no_visible") == {}


def test_endpoint_reciente(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    c = TestClient(api.app)
    assert c.get("/api/mapa/reciente", params={"via": "Calle X"}).status_code == 404
    d = tmp_path / "resultados" / "reciente"
    d.mkdir(parents=True)
    (d / "calle-x.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": []}))
    assert c.get("/api/mapa/reciente", params={"via": "Calle X"}).json()["type"] == "FeatureCollection"


def test_ancho_insuficiente_no_se_convierte():
    cero = estimar("ambos", None, {"ancho_total_m": 0}, None, None, "via_no_visible")
    assert cero["estado"] == "sin_evidencia_calzada"
    assert m2_intervalo(cero, 50) == {"area_m2": None, "area_min_m2": None, "area_max_m2": None}
    cota = estimar("ambos", None, None, 2.9, None, "via_no_visible")
    assert cota["estado"] == "sin_evidencia_calzada"
    assert m2_intervalo(cota, 50)["area_max_m2"] is None


def test_intervalo_relativo_ancho_marca_confianza_muy_baja():
    ancho = {"ancho_m": 5, "ancho_min_m": 2, "ancho_max_m": 10}
    e = estimar("ambos", ancho, None, None, None, "via_no_visible")
    assert e["confianza"] == "muy_baja"
    assert m2_intervalo(e, 50)["area_m2"] == 250

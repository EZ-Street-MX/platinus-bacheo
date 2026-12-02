"""Pruebas con datos SINTÉTICOS (no son mediciones reales) de scripts/cambio_sentinel2.py."""

import json

import numpy as np
from fastapi.testclient import TestClient
from shapely.geometry import LineString, box

from platinus import api, config
from scripts import cambio_sentinel2 as cs


def _comp(b, n, br, nv):
    """Compuesto sintético de 20x20 px con valores constantes por banda."""
    c = {k: np.full((20, 20), br, "float32") for k in cs.BANDAS}
    c["B08"][:] = br + n
    c["B04"][:] = br - n
    c["n_validas"] = np.full((20, 20), nv, "int16")
    return c


def test_indices():
    r = {
        "B02": np.array([0.1]),
        "B03": np.array([0.1]),
        "B04": np.array([0.1]),
        "B08": np.array([0.5]),
        "B11": np.array([0.2]),
    }
    i = cs.indices(r)
    assert round(float(i["ndvi"][0]), 3) == round(0.4 / 0.6, 3)
    assert round(float(i["brillo"][0]), 3) == 0.2


def test_clases_sinteticas():
    rng = np.random.default_rng(0)
    filas = []
    for _ in range(300):  # tramos sin cambio, con desfase radiométrico global +0.02
        f = {
            "n_dentro": 20,
            "n_corona": 15,
            "n_escenas": 5,
            "brillo_corona_antes": 0.3,
            "brillo_dentro_antes": 0.1,
            "brillo_corona_ahora": 0.3,
            "brillo_dentro_ahora": 0.1,
        }
        for k in cs.CAMPOS_DELTA:
            f["d_" + k] = 0.02 + rng.normal(0, 0.005)
        filas.append(f)
    repav = dict(filas[0], d_brillo_dentro=0.2)
    ampl = dict(filas[1], d_ndvi_corona=-0.2, brillo_corona_ahora=0.12)
    obra = dict(filas[2], d_brillo_dentro=0.3, d_brillo_corona=0.3)
    poco = dict(filas[3], n_dentro=1)
    filas += [repav, ampl, obra, poco]
    cs.normalizar(filas)
    cl = [cs.clasificar(f)[0] for f in filas]
    assert cl[-4:] == ["posible_repavimentacion", "posible_ampliacion", "posible_obra_nueva", "sin_datos"]
    assert cl[:300].count("sin_cambio") >= 295
    assert cs.clasificar(filas[0])[1] == "media" and cs.clasificar(dict(filas[0], n_escenas=1))[1] == "baja"


def test_estadisticas_tramos_con_corona():
    rej = (0.0, 200.0, 20, 20)  # 200 m x 200 m
    antes, ahora = _comp(0, 0.05, 0.3, 4), _comp(0, 0.05, 0.3, 4)
    for k in (
        cs.BANDAS
    ):  # ahora la corona (y>=7 columnas...) se oscurece como asfalto: columnas 0-9 de la fila central
        ahora[k][:, :] = antes[k]
    asf = box(0, 90, 200, 110)  # franja de asfalto 2010 de 20 m
    t = {"linea": LineString([(50, 100), (100, 100)])}
    cs.estadisticas_tramos([t], asf, rej, antes, ahora)
    assert t["n_dentro"] > 0 and t["n_corona"] > 0
    assert abs(t["d_brillo_dentro"]) < 1e-6 and t["n_escenas"] == 4
    t2 = {"linea": LineString([(50, 100), (100, 100)])}
    cs.estadisticas_tramos([t2], None, rej, antes, ahora)
    assert t2["n_dentro"] == 0


def test_resumen_y_endpoint(tmp_path, monkeypatch):
    props = [
        {"clase": "sin_cambio", "longitud_m": 50},
        {"clase": "posible_ampliacion", "longitud_m": 50},
        {"clase": "sin_datos", "longitud_m": 100},
    ]
    r = cs.resumen_via(props)
    assert r["km_total"] == 0.2 and r["pct_tramos_posible_cambio"] == 50.0
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    c = TestClient(api.app)
    assert c.get("/api/mapa/sentinel2", params={"via": "Calle X"}).status_code == 404
    d = tmp_path / "resultados" / "sentinel2"
    d.mkdir(parents=True)
    (d / "calle-x.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": []}))
    assert c.get("/api/mapa/sentinel2", params={"via": "Calle X"}).json()["type"] == "FeatureCollection"

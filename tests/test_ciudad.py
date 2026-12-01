from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from shapely.geometry import box

from platinus import api, ciudad, config, geo, indice, overpass
from tests.sintetico import X0, Y0, way_geom


@pytest.fixture
def urbano(tmp_path, monkeypatch):
    vias = [
        way_geom(
            1,
            [1, 2],
            [(X0, Y0), (X0 + 100, Y0)],
            highway="primary",
            name="Bulevar Álamos",
            width="10",
            surface="asphalt",
        ),
        way_geom(
            2,
            [2, 3],
            [(X0 + 100, Y0), (X0 + 110, Y0)],
            highway="primary",
            name="Boulevard Alamos",
            width="10",
            surface="asphalt",
        ),
        way_geom(
            3,
            [4, 5],
            [(X0 + 50, Y0 - 30), (X0 + 50, Y0 + 30)],
            highway="secondary",
            name="Calle Roble",
            width="10",
            surface="concrete",
        ),
    ]
    ruta = tmp_path / "indice.sqlite"
    monkeypatch.setattr(config, "RUTA_INDICE", ruta)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.delenv("PLATINUS_OSM_PBF", raising=False)
    with monkeypatch.context() as m:
        m.setattr(overpass, "fetch", lambda _: {"elements": vias})
        indice.construir(config.BBOX_CIUDAD, ruta)
    return ruta


def test_catalogo_clase_y_poligono(urbano):
    filas, _ = ciudad.catalogo()
    assert [v["id"] for v in filas] == ["alamos", "roble"]
    assert filas[0]["longitud_ejes_m"] == 110
    zona = geo.a_geojson(box(X0 + 1, Y0 - 20, X0 + 20, Y0 + 20))
    filtradas, _ = ciudad.catalogo(["primaria"], zona)
    assert filtradas[0]["longitud_ejes_m"] == pytest.approx(19, abs=0.1)
    res = TestClient(api.app).get("/api/ciudad/catalogo?clase=secundaria&limite=1")
    assert res.status_code == 200 and res.json()["total"] == 1


def test_estimar_deduplica_entre_bloques_y_exporta(urbano):
    bloques, opciones = ciudad.preparar()
    bloques = [[v] for v in bloques[0]]
    datos = [ciudad._calcular_bloque("ciudad", b, opciones, None) for b in bloques]
    res = ciudad._finalizar("ciudad", [x[0] for x in datos], [x[1] for x in datos], opciones, None)
    total = res["totales"][-1]
    assert total["rodamiento_modelado_m2"] == pytest.approx(1600)
    assert total["pavimento_confirmado_osm_m2"] == pytest.approx(1600)
    assert total["medido_asfalto_m2"] is None
    with BytesIO(ciudad.excel(res)) as archivo:
        wb = load_workbook(archivo, read_only=True)
        try:
            assert list(wb["Secundaria"].values)[1][2] == pytest.approx(500)
        finally:
            wb.close()

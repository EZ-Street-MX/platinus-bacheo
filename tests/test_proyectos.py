from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from platinus import api, proyectos


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "PROYECTOS_DB", tmp_path / "proyectos.sqlite")
    return TestClient(api.app)


def datos(ancho=5, area=100):
    return {
        "vialidades": ["Calle Prueba"],
        "result": {"vialidades": [{
            "nombre_consultado": "Calle Prueba", "neta_asfalto_m2": area,
            "segmentos": [{"id": "s1", "ancho_m": ancho, "area_m2": area}],
        }]},
        "medicion": {"vialidades": [{"nombre_consultado": "Calle Prueba", "asfalto_m2": 80}]},
        "overrides": {"s1": ancho},
        "presupuesto": {"base": "medicion", "parametros": {"porcentaje_danado": 10}},
    }


def test_crud_historial_comparacion_y_restauracion(cliente):
    assert cliente.get("/api/proyectos").json() == []
    alta = cliente.post("/api/proyectos", json={"nombre": "Obra", "datos": datos(), "autor": "Ana"})
    assert alta.status_code == 201, alta.text
    proyecto = alta.json()
    assert UUID(proyecto["id"]).version == 4
    assert proyecto["version"] == 1
    ruta = f"/api/proyectos/{proyecto['id']}"
    assert cliente.get(ruta).json() == proyecto
    assert cliente.get("/api/proyectos").json()[0]["nombre"] == "Obra"

    cambio = {"nombre": "Obra etapa 2", "datos": datos(7, 140), "autor": "Luis", "version": 1}
    guardado = cliente.put(ruta, json=cambio)
    assert guardado.status_code == 200, guardado.text
    assert guardado.json()["version"] == 2
    assert cliente.put(ruta, json=cambio).status_code == 409

    versiones = cliente.get(f"{ruta}/historial").json()["versiones"]
    assert [(v["version"], v["autor"]) for v in versiones] == [(2, "Luis"), (1, "Ana")]
    assert versiones[0]["fecha"]
    cambios = cliente.get(f"{ruta}/historial?desde=1&hasta=2").json()
    assert cambios == versiones[0]["resumen"]
    assert cambios["correcciones_cambiaron"]
    assert cambios["segmentos"][0]["ancho_antes_m"] == 5
    assert cambios["segmentos"][0]["ancho_despues_m"] == 7
    assert cambios["segmentos"][0]["delta_m2"] == 40
    assert cambios["superficies"] == [{
        "modalidad": "result", "vialidad": "Calle Prueba", "antes_m2": 100,
        "despues_m2": 140, "delta_m2": 40,
    }]

    restaurado = cliente.post(f"{ruta}/restaurar/1", json={"version_actual": 2})
    assert restaurado.status_code == 200, restaurado.text
    assert restaurado.json()["version"] == 3
    assert restaurado.json()["datos"] == proyecto["datos"]
    assert cliente.get(f"{ruta}/historial").json()["versiones"][0]["restaurada_de"] == 1
    assert cliente.post(f"{ruta}/restaurar/1", json={"version_actual": 2}).status_code == 409
    assert cliente.post(f"{ruta}/restaurar/4", json={"version_actual": 3}).status_code == 404

    assert cliente.delete(ruta).status_code == 204
    assert cliente.get(ruta).status_code == 404
    assert cliente.get(f"{ruta}/historial").status_code == 404
    assert cliente.get("/api/proyectos").json() == []


@pytest.mark.parametrize("documento", [{"vialidades": ["X"] * 51}, {"medicion": {"vialidades": [None]}}])
def test_rechaza_estructura_invalida(cliente, documento):
    r = cliente.post("/api/proyectos", json={"nombre": "P", "datos": documento})
    assert r.status_code == 422


def test_rechaza_tamano_sin_crear_version(cliente, monkeypatch):
    monkeypatch.setattr(proyectos, "MAX_DATOS_BYTES", 200)
    r = cliente.post("/api/proyectos", json={"nombre": "P", "datos": {"history": ["X" * 201]}})
    assert r.status_code == 422
    assert cliente.get("/api/proyectos").json() == []
    assert cliente.get("/api/proyectos/no-es-uuid").status_code == 422

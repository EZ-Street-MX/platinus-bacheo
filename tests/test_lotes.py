import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box

from platinus import api, config, corridor, lotes, pipeline
from platinus.segmentacion import ASFALTO, CONCRETO
from tests.sintetico import fetch_falso


def _esperar(c, ruta, condicion):
    for _ in range(200):
        estado = c.get(ruta).json()
        if condicion(estado):
            return estado
        time.sleep(.01)
    pytest.fail(f"Lote sin progreso: {estado}")


def test_api_progreso_errores_y_orden(monkeypatch):
    lento = threading.Event()

    def calcular(tipo, nombre, opciones, ortofoto):
        if nombre == "Lenta":
            assert lento.wait(3)
        if nombre == "Falla":
            raise ValueError("prueba")
        return {"nombre_consultado": nombre, "neta_asfalto_m2": 5}, None

    cola = lotes.Cola(ThreadPoolExecutor(max_workers=3), calcular=calcular)
    monkeypatch.setattr(api, "COLA_LOTES", cola)
    c = TestClient(api.app)
    try:
        alta = c.post("/api/lotes", json={"nombres": ["Lenta", "Falla", "Rápida"]})
        assert alta.status_code == 202
        url = "/api/lotes/" + alta.json()["id"]
        estado = _esperar(c, url, lambda s: s["completadas"] == 2)
        assert estado["parciales"][0] is None
        assert estado["parciales"][1]["error"] == "prueba"
        assert estado["parciales"][2]["neta_asfalto_m2"] == 5
        lento.set()
        final = _esperar(c, url, lambda s: s["estado"] == "completo")
        nombres = [v["nombre_consultado"] for v in final["resultado"]["vialidades"]]
        assert nombres == ["Lenta", "Falla", "Rápida"]
        assert c.post("/api/lotes", json={"nombres": ["x"] * 51}).status_code == 422
        assert c.post("/api/lotes", json={"nombres": ["x"], "tipo": "medicion"}).status_code == 422
    finally:
        lento.set()
        cola.cerrar()


def test_api_cancelar_descarta_resultados(monkeypatch):
    evento = threading.Event()

    def calcular(*args):
        evento.wait(3)
        return {"nombre_consultado": "Lenta"}, None

    cola = lotes.Cola(ThreadPoolExecutor(max_workers=1), calcular=calcular)
    monkeypatch.setattr(api, "COLA_LOTES", cola)
    c = TestClient(api.app)
    try:
        alta = c.post("/api/lotes", json={"nombres": ["Lenta", "Pendiente"]})
        url = "/api/lotes/" + alta.json()["id"]
        assert c.post(url + "/cancelar").status_code == 204
        estado = c.get(url).json()
        assert estado["estado"] == "cancelado"
        assert estado["resultado"] is None
    finally:
        evento.set()
        cola.cerrar()


def test_dedupe_estimacion_equivale_a_pipeline(monkeypatch):
    original = corridor.identificar

    def identificar(nombre, **kwargs):
        return original(nombre, fetch=fetch_falso)

    monkeypatch.setattr(corridor, "identificar", identificar)
    nombres = ["Bulevar Prueba", "Bulevar Prueba"]
    secuencial = pipeline.analyze(nombres)
    opciones = {"seg_m": 100, "ancho_carril_m": config.ANCHO_CARRIL_M}
    tareas = [lotes._calcular("estimacion", n, opciones, None) for n in nombres]
    vialidades, brutos = zip(*tareas, strict=True)
    final = lotes._finalizar("estimacion", vialidades, brutos, opciones, None)
    assert final == secuencial
    assert final["vialidades"][1]["compartida_m2"] > 0


def test_dedupe_medicion_incluso_si_cambia_la_clase():
    primero = {"asfalto_m2": 100, "desconocido_m2": 0}
    segundo = {"concreto_m2": 100, "desconocido_m2": 0}
    a, b = box(500000, 3200000, 500010, 3200010), box(500005, 3200000, 500015, 3200010)
    res = lotes._deduplicar_medicion([primero, segundo], [{ASFALTO: a}, {CONCRETO: b}])
    assert res[0] == primero
    assert res[1]["concreto_m2"] == 50
    assert res[1]["compartida_m2"] == 50


def test_medicion_rechaza_recorte_antes_de_asignar_memoria():
    from types import SimpleNamespace

    from platinus import medicion

    with pytest.raises(ValueError, match="límite"):
        medicion.medir("Bulevar Prueba", SimpleNamespace(gsd_m=.02), fetch=fetch_falso, max_pixeles=500)

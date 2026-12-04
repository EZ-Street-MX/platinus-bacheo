"""Capa «Ciudad completa»: generador incremental y endpoints (datos SINTÉTICOS)."""
import json

from fastapi.testclient import TestClient

from platinus import api, capa_ciudad, config, mapa_ciudad


def _poly(x, y=29.1, w=0.0006, h=0.0002):
    return {"type": "Polygon", "coordinates": [[[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]]}


def _via(x, nombre, medido=100.0):
    return {"vialidades": [{
        "nombre_consultado": nombre, "longitud_corredor_m": 1000.0,
        "m2_por_categoria": {"medido": medido, "inferido": 0.0, "estimado": 0.0, "incierto": 50.0},
        "excluido_m2": 10.0,
        "geometrias_categorias": {
            "medido": {"type": "MultiPolygon", "coordinates": [_poly(x)["coordinates"]]},
            "incierto": {"type": "FeatureCollection", "features": [
                {"type": "Feature", "geometry": _poly(x, 29.1005), "properties": {}}]},
            "excluido": _poly(x, 29.101),
        }}]}


def _datos(tmp_path):
    r = tmp_path / "resultados"
    (r / "v7").mkdir(parents=True)
    (r / "v7_sinnombre").mkdir()
    (r / "reciente_ciudad").mkdir()
    (r / "v7" / "boulevard-prueba.json").write_text(json.dumps(_via(-110.95, "Boulevard Prueba")))
    (r / "v7" / "boulevard-prueba.meta").write_text(json.dumps({"nombre": "Boulevard Prueba"}))
    (r / "v7_sinnombre" / "123.json").write_text(json.dumps(_via(-110.96, "x")))
    fc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": _poly(-110.97),
         "properties": {"fuente": "mapillary", "area_min_m2": 5, "area_max_m2": 9}}]}
    (r / "reciente_ciudad" / "a.geojson").write_text(json.dumps(fc))
    (r / "_inventario_ciudad.json").write_text(json.dumps({"nombradas_km": 3.0, "sin_nombre_km": 1.0}))
    return r


def _cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    mapa_ciudad._cache.update(mtime=None, idx=None, nombres=[])
    return TestClient(api.app)


def _tesela_de(z, lon, lat):
    x, y = capa_ciudad.tesela(z, lon, lat)
    return capa_ciudad.dir_capa() / str(z) / str(x) / f"{y}.geojson"


def test_generar_y_servir_teselas(tmp_path, monkeypatch):
    _datos(tmp_path)
    c = _cliente(tmp_path, monkeypatch)
    res = capa_ciudad.generar(procesos=1)
    assert res["fuentes"] == 3 and res["reprocesadas"] == 3
    for z in capa_ciudad.NIVELES:
        assert _tesela_de(z, -110.95, 29.1002).exists()
    x, y = capa_ciudad.tesela(16, -110.9497, 29.1001)
    d = c.get(f"/api/mapa/ciudad/teselas/16/{x}/{y}.geojson").json()
    cats = {f["properties"]["c"] for f in d["features"]}
    assert {"medido", "incierto", "excluido"} <= cats
    assert all(f["properties"]["k"].startswith("v7/") for f in d["features"])
    # nivel bajo omite "excluido"; nivel inexistente o tesela vacía = colección vacía, no 404
    x, y = capa_ciudad.tesela(12, -110.95, 29.1)
    d12 = c.get(f"/api/mapa/ciudad/teselas/12/{x}/{y}.geojson").json()
    assert d12["features"] and "excluido" not in {f["properties"]["c"] for f in d12["features"]}
    assert c.get("/api/mapa/ciudad/teselas/7/1/1.geojson").json()["features"] == []
    assert c.get("/api/mapa/ciudad/teselas/16/0/0.geojson").json()["features"] == []


def test_incremental_solo_reprocesa_lo_nuevo_y_quita(tmp_path, monkeypatch):
    r = _datos(tmp_path)
    _cliente(tmp_path, monkeypatch)
    capa_ciudad.generar(procesos=1)
    assert capa_ciudad.generar(procesos=1)["reprocesadas"] == 0
    (r / "v7" / "otra.json").write_text(json.dumps(_via(-110.95, "Otra", medido=7.0)))
    res = capa_ciudad.generar(procesos=1)
    assert res["reprocesadas"] == 1
    ruta = _tesela_de(16, -110.95, 29.1002)
    ks = {f["properties"]["k"] for f in json.loads(ruta.read_text())["features"]}
    assert ks == {"v7/boulevard-prueba", "v7/otra"}
    (r / "v7" / "otra.json").unlink()
    assert capa_ciudad.generar(procesos=1)["quitadas"] == 1
    ks = {f["properties"]["k"] for f in json.loads(ruta.read_text())["features"]}
    assert ks == {"v7/boulevard-prueba"}


def test_resumen_busqueda(tmp_path, monkeypatch):
    r = _datos(tmp_path)
    c = _cliente(tmp_path, monkeypatch)
    capa_ciudad.generar(procesos=1)
    d = c.get("/api/mapa/ciudad/resumen").json()
    assert d["respaldo"] is True and d["vias_con_nombre"] == 1 and d["vias_sin_nombre"] == 1
    assert d["m2_por_categoria"]["medido"] == 200.0
    assert d["km_red"] == 4.0 and d["cobertura_red_pct"] == 50.0
    assert d["estimado_reciente_m2"] == [5.0, 9.0]
    (r / "_ciudad_resumen.json").write_text(json.dumps({"km_medidos": 9.5, "fuente": "externo"}))
    d = c.get("/api/mapa/ciudad/resumen").json()
    assert d["km_medidos"] == 9.5 and d["respaldo"] is False and d["vias_con_nombre"] == 1
    b = c.get("/api/mapa/ciudad/buscar", params={"q": "boulevard"}).json()
    assert b["total"] == 1 and b["resultados"][0]["abrible"] and b["resultados"][0]["bbox"]
    assert c.get("/api/mapa/ciudad/buscar", params={"q": "zzz"}).json()["total"] == 0
    # sin capa generada: no falla
    capa_ciudad.dir_capa().joinpath("_indice.json").unlink()
    assert c.get("/api/mapa/ciudad/buscar", params={"q": "x"}).json()["total"] == 0

import shapely

from platinus import corridor, sin_nombre


def _w(i, hw, nodos, x0, y0=29.0, paso=0.0005):
    pts = [(-111.0 + x0 + paso * k, y0) for k in range(len(nodos))]
    return {"id": i, "hw": hw, "tags": {"highway": hw}, "nodes": nodos, "lonlat": pts}


def _ext():
    return {
        "sin_nombre": [
            _w(1, "residential", [10, 11, 12], 0.0),
            _w(2, "residential", [12, 13], 0.001),  # conecta con 1
            _w(3, "residential", [50, 51], 0.1),  # componente aparte
            _w(4, "tertiary", [12, 99], 0.001),  # otra clase: no se mezcla
            _w(5, "service", [60, 61], 0.2),  # excluida
        ],
        "nombradas": [{"id": 9, "name": "Calle X", "hw": "residential", "nodes": [13, 14]}],
        "km": {},
    }


def test_agrupa_por_clase_y_componente_con_id_estable():
    vs = sin_nombre.agrupar(_ext())
    assert len(vs) == 3
    assert {v["clase"] for v in vs} == {"residential", "tertiary"}
    assert all(v["id"].startswith("sin-nombre-") for v in vs)
    assert not any(5 in v["way_ids"] for v in vs)  # service excluido
    assert sorted(v["way_ids"] for v in vs if v["clase"] == "residential") == [[1, 2], [3]]
    assert {v["id"] for v in vs} == {v["id"] for v in sin_nombre.agrupar(_ext())}


def test_trocea_en_componentes_conexos_maximo_2km():
    ways = [_w(i, "residential", [i, i + 1], 0.0, paso=0.0) for i in range(1, 40)]
    for k, w in enumerate(ways):  # cadena de tramos de ~500 m
        w["lonlat"] = [(-111.0 + 0.005 * k, 29.0), (-111.0 + 0.005 * (k + 1), 29.0)]
    vs = sin_nombre.agrupar({"sin_nombre": ways, "nombradas": []})
    assert len(vs) > 1
    assert all(v["longitud_m"] <= sin_nombre.TROZO_M for v in vs)
    assert sum(len(v["way_ids"]) for v in vs) == 39


def test_corredor_sintetico_y_parche_de_identificar():
    ext = _ext()
    v = next(x for x in sin_nombre.agrupar(ext) if x["clase"] == "residential" and 1 in x["way_ids"])
    c = sin_nombre.corredor_sintetico(v, ext)
    assert c.nombre_osm == v["id"] and c.longitud_corredor_m > 0
    assert [x.nombre for x in c.cruces] == ["Calle X"]
    original = corridor.identificar
    with sin_nombre.vias_sinteticas([v], ext):
        assert corridor.identificar(v["id"]).nombre_osm == v["id"]
    assert corridor.identificar is original


def test_marca_area_compartida_con_nombradas():
    a = shapely.box(0, 0, 10, 10)
    res = {"vialidades": [{"encontrada": True, "neta_asfalto_m2": 100.0, "geometria": None}]}
    assert sin_nombre.marcar_compartida(res, [a])["vialidades"][0].get("compartida_nombradas_m2") is None

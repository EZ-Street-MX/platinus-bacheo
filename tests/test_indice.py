import sqlite3
from contextlib import closing

import pytest

from platinus import config, corridor, indice, overpass, pipeline


def _via(id_, nombre, nodos, puntos, **tags):
    return {
        "type": "way",
        "id": id_,
        "nodes": nodos,
        "geometry": [{"lat": lat, "lon": lon} for lat, lon in puntos],
        "tags": {"highway": "primary", **({"name": nombre} if nombre else {}), **tags},
    }


@pytest.fixture
def respuesta_overpass():
    a, b, c, d = (29.1, -111.0), (29.1, -110.99), (29.11, -110.99), (29.12, -110.98)
    corredor = _via(
        1,
        "Boulevard José María Morelos Norte",
        [10, 11],
        [a, b],
        alt_name="Bulevar Principal;Avenida Centenário",
    )
    cruce = _via(2, "Calle Reforma", [11, 12], [b, c])
    ramal = _via(3, None, [11, 13], [b, d], highway="primary_link")
    aislada = _via(4, None, [14, 15], [c, d])
    return {
        "osm3s": {"timestamp_osm_base": "2026-11-30T12:00:00Z"},
        "elements": [corredor, cruce, ramal, aislada],
    }


@pytest.fixture
def base(tmp_path, monkeypatch, respuesta_overpass):
    monkeypatch.delenv("PLATINUS_OSM_PBF", raising=False)
    ruta = tmp_path / "indice # urbano.sqlite"
    with monkeypatch.context() as red:
        red.setattr(overpass, "fetch", lambda consulta: respuesta_overpass)
        meta = indice.construir(config.BBOX_CIUDAD, ruta)
    assert meta["n_vias"] == 3
    assert "ODbL" in meta["licencia"]
    return ruta


def test_respuesta_compatible(base, respuesta_overpass):
    corredor_osm, cruce, *_ = respuesta_overpass["elements"]
    esperado = [corredor_osm, {k: v for k, v in cruce.items() if k != "geometry"}]
    resultado = indice.buscar("Blvd. Jose Maria Morelos", ruta=base)
    assert resultado["elements"] == esperado
    assert resultado["osm3s"] == respuesta_overpass["osm3s"]
    assert indice.buscar("avenida centenario", ruta=base)["elements"] == esperado
    assert indice.buscar("Avenida inexistente", ruta=base)["elements"] == []
    with closing(sqlite3.connect(base)) as db:
        assert db.execute("SELECT id FROM ways ORDER BY id").fetchall() == [(1,), (2,), (3,)]


def test_pipeline_usa_indice_y_respeta_fetch_explicito(base, monkeypatch, respuesta_overpass):
    monkeypatch.setattr(config, "RUTA_INDICE", base)
    nombre = "José María Morelos"
    resultado = pipeline.analyze([nombre])
    assert resultado["vialidades"][0]["nombre_osm"] == "Boulevard José María Morelos Norte"
    corredor = corridor.identificar("Reforma", fetch=lambda q: {"elements": respuesta_overpass["elements"]})
    assert corredor.nombre_osm == "Calle Reforma"
    with pytest.raises(corridor.ViaNoEncontrada):
        corridor.identificar(nombre, fetch=lambda q: {"elements": []})


def test_actualizacion_fallida_conserva_indice(base, monkeypatch):
    def falla(_consulta):
        raise overpass.OverpassError("servidores no disponibles")

    monkeypatch.setattr(overpass, "fetch", falla)
    with pytest.raises(overpass.OverpassError):
        indice.construir(config.BBOX_CIUDAD, base)
    assert indice.buscar("Morelos", ruta=base)["elements"]


def test_pbf_local(tmp_path, monkeypatch):
    osmium = pytest.importorskip("osmium")
    pbf = tmp_path / "local.osm.pbf"
    header = osmium.io.Header()
    header.set("osmosis_replication_timestamp", "2026-11-30T12:00:00Z")
    with osmium.SimpleWriter(pbf, header=header) as writer:
        writer.add_node(osmium.osm.mutable.Node(id=1, location=(-111.0, 29.1)))
        writer.add_node(osmium.osm.mutable.Node(id=2, location=(-110.99, 29.1)))
        writer.add_way(
            osmium.osm.mutable.Way(
                id=1,
                nodes=[1, 2],
                tags={"highway": "primary", "name": "Calle Prueba"},
            )
        )
    monkeypatch.setenv("PLATINUS_OSM_PBF", str(pbf))
    ruta = tmp_path / "pbf.sqlite"
    meta = indice.construir(config.BBOX_CIUDAD, ruta)
    assert meta["n_vias"] == 1
    assert meta["fecha_snapshot"] == "2026-11-30T12:00:00Z"
    assert indice.buscar("Prueba", ruta=ruta)["elements"][0]["nodes"] == [1, 2]


def test_exclusiones_equivalentes_al_parser_overpass(tmp_path, monkeypatch):
    from shapely.geometry import Point

    from platinus import exclusiones, geo

    a, b, c, d = (29.1, -111.0), (29.1, -110.999), (29.101, -110.999), (29.101, -111.0)
    parque = _via(20, None, [1, 2, 3, 4, 1], [a, b, c, d, a], highway="", leisure="park")
    verde = {
        "type": "relation", "id": 20, "tags": {"type": "multipolygon", "landuse": "grass"},
        "members": [{"type": "way", "role": "outer", "geometry": parque["geometry"]}],
    }
    datos = {"elements": [parque, verde]}
    monkeypatch.delenv("PLATINUS_OSM_PBF", raising=False)
    monkeypatch.setattr(overpass, "fetch", lambda consulta: datos)
    ruta = tmp_path / "local.sqlite"
    assert indice.construir(config.BBOX_CIUDAD, ruta)["n_exclusiones"] == 2
    punto = Point(geo.a_utm([-110.9995], [29.1005])[0]).buffer(1)
    esperado = exclusiones.parsear(datos)
    encontrado = exclusiones.buscar_local(punto, ruta)
    assert all(encontrado[k].equals(esperado[k]) for k in exclusiones.TIPOS)
    lejano = Point(0, 0).buffer(1)
    assert all(g.is_empty for g in exclusiones.buscar_local(lejano, ruta).values())

"""Alias de vialidades prioritarias con un índice sintético mínimo (no depende de data/)."""

import pytest

from platinus import alias, config, corridor, indice, names, overpass
from platinus.prioritarias import PRIORITARIAS


def _via(id_, nombre, nodos, puntos, **tags):
    return {
        "type": "way",
        "id": id_,
        "nodes": nodos,
        "geometry": [{"lat": lat, "lon": lon} for lat, lon in puntos],
        "tags": {"highway": "primary", **({"name": nombre} if nombre else {}), **tags},
    }


@pytest.fixture
def ruta_indice(tmp_path, monkeypatch):
    monkeypatch.delenv("PLATINUS_OSM_PBF", raising=False)
    # Real del Arco partido en dos nombres lejanos entre sí; "Ganaderos" sin nombre en OSM.
    elementos = [
        _via(1, "Avenida Real del Arco", [10, 11], [(29.10, -111.00), (29.10, -110.99)]),
        _via(2, "Real del Arco", [20, 21], [(29.12, -111.00), (29.12, -110.99)], highway="residential"),
        _via(3, None, [30, 31], [(29.14, -111.00), (29.14, -110.99)]),
        _via(4, "Periférico Oriente", [31, 32], [(29.14, -110.99), (29.14, -110.98)]),
        _via(5, "Calle Cruce", [31, 33], [(29.14, -110.99), (29.15, -110.99)]),
    ]
    ruta = tmp_path / "indice.sqlite"
    with monkeypatch.context() as red:
        red.setattr(
            overpass,
            "fetch",
            lambda q: {"osm3s": {"timestamp_osm_base": "2026-11-30T00:00:00Z"}, "elements": elementos},
        )
        indice.construir(config.BBOX_CIUDAD, ruta)
    monkeypatch.setattr(config, "RUTA_INDICE", ruta)
    return ruta


def test_resolver_alias_normaliza_tipo_de_via():
    assert alias.resolver("Blvd. Ganaderos") is alias.resolver("Boulevard Ganaderos")
    assert alias.resolver("Calle Reforma") is None


def test_alias_cubren_prioritarias_pendientes():
    assert "Boulevard Ganaderos" in PRIORITARIAS
    assert alias.resolver("Boulevard Ganaderos").confianza == "baja"
    assert all(a.evidencia and (a.nombres_osm or a.way_ids) for a in alias.ALIAS.values())


def test_alias_fusiona_nombres_osm(ruta_indice, monkeypatch):
    monkeypatch.setitem(
        alias.ALIAS,
        names.normalize("Boulevard Real del Arco"),
        alias.Alias("Avenida Real del Arco", ("Avenida Real del Arco", "Real del Arco")),
    )
    corr = corridor.identificar("Boulevard Real del Arco")
    assert corr.nombre_osm == "Avenida Real del Arco"
    assert {v.id for v in corr.vias} == {1, 2}
    assert corr.nombres_fusionados == ["Avenida Real del Arco", "Real del Arco"]


def test_alias_por_way_id_sin_nombre(ruta_indice, monkeypatch):
    monkeypatch.setitem(
        alias.ALIAS, names.normalize("Boulevard Ganaderos"), alias.Alias("Ganaderos", way_ids=(3, 4))
    )
    corr = corridor.identificar("Boulevard Ganaderos")
    assert {v.id for v in corr.vias} == {3, 4}
    assert corr.nombre_osm == "Ganaderos"
    assert {c.nombre for c in corr.cruces} == {"Calle Cruce"}


def test_sin_alias_no_cambia_el_comportamiento(ruta_indice):
    assert corridor.identificar("Calle Cruce").nombre_osm == "Calle Cruce"
    with pytest.raises(corridor.ViaNoEncontrada):
        corridor.identificar("Boulevard Inexistente")

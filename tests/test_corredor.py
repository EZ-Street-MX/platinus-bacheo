import json
import time

import pytest

from platinus import config, corridor, overpass, pipeline
from platinus.corridor import Via
from tests import sintetico as syn


def via(xy, **tags):
    return Via(1, tags, list(range(len(xy))), xy)


EJE_EW = corridor.eje_principal([(0, 0), (500, 3), (1000, 0)])


def test_eje_orienta_oeste_a_este():
    assert EJE_EW.ux > 0.99


def test_asignacion_de_sentidos():
    este, oeste = [(0, 0), (500, 0)], [(500, 0), (0, 0)]
    caso = {
        "A→B": via(este, highway="primary", oneway="yes"),
        "B→A": via(oeste, highway="primary", oneway="yes"),
        "B→A ": via(este, highway="primary", oneway="-1"),
        "ambos": via(este, highway="primary"),
        "enlace": via(este, highway="primary_link", oneway="yes"),
        "otro": via([(0, 0), (30, 0), (30, 30), (0, 30), (0, 0)], highway="primary", junction="roundabout"),
    }
    for esperado, v in caso.items():
        assert corridor.asignar_sentido(v, EJE_EW) == esperado.strip()


def test_longitud_doble_sentido_cuenta_en_ambos_y_enlace_no():
    vias = [
        Via(1, {"highway": "primary"}, [1, 2], [(0, 0), (100, 0)]),
        Via(2, {"highway": "primary", "oneway": "yes"}, [2, 3], [(100, 0), (300, 0)]),
        Via(3, {"highway": "primary_link"}, [3, 4], [(300, 0), (400, 0)]),
    ]
    sentidos = {v.id: corridor.asignar_sentido(v, EJE_EW) for v in vias}
    largo = corridor.longitudes_por_sentido(vias, sentidos)
    assert largo == {"A→B": 300.0, "B→A": 100.0}
    assert corridor.longitud_corredor(largo) == 200.0


def test_corredor_solo_enlaces_longitud_no_es_cero():
    v = Via(7, {"highway": "primary_link"}, [1, 2], [(0, 0), (100, 0)])
    cand = corridor.Candidato("x", 100.0, 100.0, [v], [])
    c = corridor.construir("x", [cand], [], {})
    assert c.longitud_corredor_m == 100.0


def test_pipeline_sintetico_camellon_cruces_y_suma():
    res = pipeline.analyze(["Bulevar Prueba"], consultar_exclusiones=False, fetch=syn.fetch_falso)
    v = res["vialidades"][0]
    assert v["nombre_osm"] == "Bulevar Prueba"
    assert [a["nombre"] for a in v["alternativas"]] == ["Calle Otra Prueba"]
    assert (v["cruce_inicial"], v["cruce_final"]) == ("Calle Inicio", "Calle Fin")
    assert v["longitud_por_sentido_m"] == {"A→B": 1000.0, "B→A": 1000.0}
    assert v["longitud_corredor_m"] == 1000.0
    assert v["superficie_bruta_m2"] == pytest.approx(14000, rel=1e-4)  # camellón fuera
    assert v["neta_asfalto_m2"] == pytest.approx(7000, rel=1e-4)
    assert v["no_confirmado_m2"] == pytest.approx(7000, rel=1e-4)
    assert v["rango_neta_m2"][0] == v["rango_neta_m2"][1]  # width OSM: sin variación
    assert pipeline.AVISO_SIN_EXCLUSIONES in v["advertencias"]
    assert res["totales"]["neta_asfalto_m2"] == v["neta_asfalto_m2"]
    assert all(s["geometry"]["type"] == "Polygon" for s in v["segmentos"])
    json.dumps(res)  # serializable


def test_pipeline_exclusion_parque_se_resta_y_reporta():
    res = pipeline.analyze(["Bulevar Prueba"], consultar_exclusiones=True, fetch=syn.fetch_falso)
    v = res["vialidades"][0]
    assert v["excluidas_m2"]["leisure=park"] == pytest.approx(2 * 100 * 7, rel=1e-3)
    parts = v["neta_asfalto_m2"] + v["no_confirmado_m2"] + v["concreto_m2"] + v["excluidas_m2"]["total"]
    assert parts == pytest.approx(v["superficie_bruta_m2"] - v["compartida_m2"], abs=0.05)
    assert any("exclusiones OSM suman" in a for a in v["advertencias"])


def test_overrides_manuales_y_rango_por_carril():
    base = pipeline.analyze(["Bulevar Prueba"], consultar_exclusiones=False, fetch=syn.fetch_falso)
    ids = [s["id"] for s in base["vialidades"][0]["segmentos"] if s["via_osm_id"] == 1]
    res = pipeline.analyze(
        ["Bulevar Prueba"], overrides={ids[0]: 5.0}, consultar_exclusiones=False, fetch=syn.fetch_falso
    )
    seg = next(s for s in res["vialidades"][0]["segmentos"] if s["id"] == ids[0])
    assert (seg["ancho_m"], seg["fuente_ancho"], seg["confianza"]) == (5.0, "manual", "manual")
    assert res["vialidades"][0]["neta_asfalto_m2"] < 7000


def test_via_no_encontrada_no_rompe_el_lote():
    res = pipeline.analyze(["Calle Inexistente"], fetch=lambda q: {"elements": []})
    assert res["vialidades"][0]["encontrada"] is False


def test_cache_overpass(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    ruta = overpass._ruta_cache("q")
    ruta.write_text(json.dumps({"elements": [1]}))
    assert overpass.fetch("q", espejos=[]) == {"elements": [1]}
    viejo = time.time() - config.CACHE_TTL_S - 10
    import os

    os.utime(ruta, (viejo, viejo))
    with pytest.raises(overpass.OverpassError):
        overpass.fetch("q", espejos=[])


def test_pipeline_aplica_exclusiones_locales_por_defecto(tmp_path, monkeypatch):
    from platinus import exclusiones

    ruta = tmp_path / "indice.sqlite"
    ruta.touch()
    monkeypatch.setattr(config, "RUTA_INDICE", ruta)
    referencia = pipeline.analyze(["Bulevar Prueba"], fetch=syn.fetch_falso, consultar_exclusiones=True)
    monkeypatch.setattr(corridor, "identificar", lambda nombre, **kw: corridor_con_ortoways(nombre))
    monkeypatch.setattr(exclusiones, "indice_disponible", lambda r: True)
    def buscar(bruto, ruta):
        return exclusiones.obtener(bruto, syn.fetch_falso)

    monkeypatch.setattr(exclusiones, "buscar_local", buscar)
    res = pipeline.analyze(["Bulevar Prueba"])
    assert res["vialidades"][0]["excluidas_m2"] == referencia["vialidades"][0]["excluidas_m2"]
    sin = pipeline.analyze(["Bulevar Prueba"], consultar_exclusiones=False)
    assert sin["vialidades"][0]["excluidas_m2"]["total"] == 0


def corridor_con_ortoways(nombre):
    objetivos, cruces = corridor.parsear(syn.fetch_falso("way"))
    return corridor.construir(nombre, corridor.candidatos(objetivos, nombre), cruces, {})

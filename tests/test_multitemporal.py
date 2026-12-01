"""Evidencia multitemporal en la medición contextual (escenas sintéticas, sin segunda fecha real)."""

import pytest
import rasterio
from rasterio.transform import Affine

from platinus import escenas, medicion, raster
from platinus.segmentacion import SegmentadorClasico


def _orto(ruta, fecha):
    return raster.abrir(ruta, fuente="Escena sintética", licencia="Fixture", fecha=fecha)


def _trasladar(origen, destino, dx, dy):
    """Copia la imagen con el contenido desplazado (dx este, dy norte) metros en el mapa."""
    with rasterio.open(origen) as src:
        datos, perfil, t = src.read(), src.profile, src.transform
    perfil["transform"] = Affine(t.a, t.b, t.c + dx, t.d, t.e, t.f + dy)
    with rasterio.open(destino, "w", **perfil) as dst:
        dst.write(datos)
    return destino


def _medir(escena, ref, otras=(), tmp=None):
    return medicion.medir(
        escenas.NOMBRE, ref, SegmentadorClasico(), fetch=lambda _: escena.ejes_osm,
        ortos_adicionales=list(otras) or None,
    )  # fmt: skip


def _error_pct(res, escena):
    return 100 * (res["asfalto_total_m2"] - escena.area_analitica_m2) / escena.area_analitica_m2


@pytest.fixture(scope="module")
def fechas(tmp_path_factory):
    d = tmp_path_factory.mktemp("multi")
    ref = escenas.generar("follaje", d / "ref")
    otra = escenas.generar("vehiculos", d / "otra")
    return d, ref, otra


def test_recupera_oculto_con_desplazamiento_submetrico(fechas):
    d, ref, otra = fechas
    o_ref = _orto(ref.imagen, "2024-01-01")
    base = _medir(ref, o_ref)
    desplazada = _trasladar(otra.imagen, d / "otra_dx.tif", 0.4, -0.3)
    res = _medir(ref, o_ref, [_orto(desplazada, "2024-06-01")])
    assert res["fechas_multitemporal"] == ["2024-06-01"]
    assert res["recuperado_multitemporal_m2"] > 20
    assert res["asfalto_directo_m2"] == pytest.approx(
        base["asfalto_directo_m2"] + res["recuperado_multitemporal_m2"], rel=0.01
    )
    # el total no se infla: lo recuperado salía antes como inferido/incierto
    assert res["asfalto_total_m2"] <= base["asfalto_total_m2"] + 0.02 * ref.area_analitica_m2
    assert abs(_error_pct(res, ref)) <= abs(_error_pct(base, ref)) + 1
    assert res["asfalto_directo_m2"] > base["asfalto_directo_m2"]
    assert not any("no combinada" in a for a in res["advertencias"])


def test_desplazamiento_mayor_a_1m_no_se_combina(fechas):
    d, ref, otra = fechas
    o_ref = _orto(ref.imagen, "2024-01-01")
    base = _medir(ref, o_ref)
    lejana = _trasladar(otra.imagen, d / "otra_lejos.tif", 2.4, 0.0)
    res = _medir(ref, o_ref, [_orto(lejana, "2024-09-01")])
    assert res["recuperado_multitemporal_m2"] == 0
    assert res["fechas_multitemporal"] == []
    assert any("2024-09-01" in a and "no combinada" in a for a in res["advertencias"])
    assert res["asfalto_directo_m2"] == pytest.approx(base["asfalto_directo_m2"])


def test_obra_nueva_no_se_cuenta(tmp_path):
    ref = escenas.generar("tonos_concreto", tmp_path / "ref")  # concreto no vial en x 64–76
    sin = escenas.generar("recta_limpia", tmp_path / "otra")  # en otra fecha esa franja es asfalto
    o_ref = _orto(ref.imagen, "2023-01-01")
    base = _medir(ref, o_ref)
    res = _medir(ref, o_ref, [_orto(sin.imagen, "2024-01-01")])
    assert res["asfalto_directo_m2"] == pytest.approx(base["asfalto_directo_m2"], rel=0.002)
    assert res["excluido_m2"] == pytest.approx(base["excluido_m2"], rel=0.002)
    assert res["asfalto_total_m2"] <= ref.area_analitica_m2 * 1.03


def test_sin_adicionales_es_identico(fechas):
    _, ref, _ = fechas
    o_ref = _orto(ref.imagen, "2024-01-01")
    a, b = _medir(ref, o_ref), medicion.medir(
        escenas.NOMBRE, o_ref, SegmentadorClasico(), fetch=lambda _: ref.ejes_osm
    )
    assert a == b
    assert "recuperado_multitemporal_m2" not in a


def test_cobertura_otras_fechas_es_informativa(fechas, tmp_path):
    d, ref, otra = fechas
    # referencia recortada a la mitad oeste: lo no cubierto no se mide aunque otra fecha lo cubra
    with rasterio.open(ref.imagen) as src:
        datos, perfil = src.read(), src.profile
    mitad = datos.shape[2] // 2
    perfil["width"] = mitad
    parcial = tmp_path / "parcial.tif"
    with rasterio.open(parcial, "w", **perfil) as dst:
        dst.write(datos[:, :, :mitad])
    o_ref = _orto(parcial, "2024-01-01")
    base = _medir(ref, o_ref)
    res = _medir(ref, o_ref, [_orto(otra.imagen, "2024-02-01")])
    assert res["cobertura_otras_fechas_pct"] > 0
    assert res["fuera_de_imagen_m2"] == pytest.approx(base["fuera_de_imagen_m2"])
    # nunca se mide donde la referencia no tiene dato: el total no pasa de la mitad cubierta
    assert res["asfalto_total_m2"] <= ref.area_analitica_m2 / 2 * 1.01
    assert 0 < res["cobertura_otras_fechas_pct"] <= 100


def test_api_acepta_ortofoto_ids():
    from uuid import uuid4

    from platinus.api import MedirRequest

    a, b = uuid4(), uuid4()
    r = MedirRequest(nombres=["X"], ortofoto_ids=[a, b])
    assert r.ortofoto_id == a and r.adicionales() == [b]
    assert MedirRequest(nombres=["X"], ortofoto_id=a).adicionales() == []
    with pytest.raises(ValueError):
        MedirRequest(nombres=["X"])


def test_desplazamiento_comparable_al_ancho_deja_lo_recuperado_incierto(fechas, monkeypatch):
    d, ref, otra = fechas
    o_ref = _orto(ref.imagen, "2024-01-01")
    base = _medir(ref, o_ref)
    desplazada = _trasladar(otra.imagen, d / "otra_dx2.tif", 0.4, -0.3)
    monkeypatch.setattr("platinus.config.CTX_COREG_FRAC_ANCHO", 0.02)  # 0,5 m >= 2 % del ancho (~12 m)
    res = _medir(ref, o_ref, [_orto(desplazada, "2024-06-01")])
    assert res["recuperado_multitemporal_m2"] == 0
    assert res["asfalto_directo_m2"] == pytest.approx(base["asfalto_directo_m2"], rel=0.001)
    assert any("marcada incierta" in a for a in res["advertencias"])

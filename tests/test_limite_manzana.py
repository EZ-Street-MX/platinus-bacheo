"""Límite de manzana (v9): sintético. Manzana al norte del eje; el asfalto invade 12 m dentro de ella."""

from shapely.geometry import Polygon, box

from platinus import limite_manzana


def _res():
    return {
        "directo": box(0, -7, 100, 12), "inferido_sombra": Polygon(), "inferido_vehiculo": Polygon(),
        "inferido_follaje": Polygon(), "excluido": Polygon(), "incierto": Polygon(),
    }  # fmt: skip


def test_asfalto_dentro_de_manzana_se_excluye_no_se_mide():
    manzana = box(-10, 7, 110, 40)  # borde de manzana (propiedad) en y = 7
    interior = manzana.buffer(-limite_manzana.MARGEN_M)  # y >= 12: dentro de la tolerancia queda como medido
    res = _res()
    res["directo"] = box(0, -7, 100, 20)  # invade 13 m la manzana
    r = limite_manzana.aplicar(res, interior=interior)
    assert r["directo"].bounds[3] == 12.0  # lo que está a <= 5 m del borde de manzana no se toca
    assert r["excluido"].area == 100 * 8 and r["dentro_manzana_m2"] == 800.0
    assert r["incierto"].is_empty


def test_sin_invasion_no_cambia_nada():
    interior = box(-10, 7, 110, 40).buffer(-limite_manzana.MARGEN_M)
    r = limite_manzana.aplicar(_res(), interior=interior)
    assert r["directo"].area == 100 * 19 and r["excluido"].is_empty


def test_bandera_apagada_por_omision(monkeypatch):
    monkeypatch.delenv("PLATINUS_LIMITE_MANZANA", raising=False)
    assert not limite_manzana.activo()
    monkeypatch.setenv("PLATINUS_LIMITE_MANZANA", "1")
    assert limite_manzana.activo()

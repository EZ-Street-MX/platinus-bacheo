"""Capa de indicios de material (sintético; no es medición)."""
from __future__ import annotations

import numpy as np
from shapely.geometry import LineString, box

from platinus import material_indicios as mi


class _Via:
    def __init__(self, id_, xy, tags):
        self.id, self.xy, self.tags = id_, xy, tags
        self.nombre = tags.get("name", "")


class _Corr:
    def __init__(self, vias):
        self.vias = vias


class _Sup:
    """MDT sintético: z = pendiente * x."""

    def __init__(self, pend):
        self.pend = pend

    def cubre(self, x, y):
        return True

    def mdt_en(self, x, y):
        return self.pend * np.asarray(x, float)


def test_pendiente_ajuste_recta_y_ruido():
    s = np.arange(0, 200, 5.0)
    m, ee = mi.pendiente_ajuste(s, 0.003 * s)
    assert abs(m - 0.003) < 1e-9 and ee < 1e-9
    assert mi.pendiente_ajuste(s[:5], s[:5]) is None
    rng = np.random.default_rng(0)
    m2, ee2 = mi.pendiente_ajuste(s, 0.003 * s + rng.normal(0, 2.0, len(s)))
    assert ee2 > 1e-3  # ruido de metros: el MDT no resuelve 4 ‰


def test_clasificar_pendiente():
    assert mi.clasificar_pendiente(0.002, 0.0)["pendiente_lt4_resoluble"]
    c = mi.clasificar_pendiente(0.002, 0.002)
    assert c["pendiente_lt4"] and not c["pendiente_lt4_resoluble"]
    assert mi.clasificar_pendiente(0.07, 0.0)["pendiente_gt6"]


def test_resumen_no_altera_m2_y_separa_fuentes():
    vias = [_Via(1, [(0, 0), (300, 0)], {"surface": "concrete", "name": "A"}),
            _Via(2, [(0, 100), (300, 100)], {"surface": "asphalt", "name": "B"})]
    poli = box(0, -5, 300, 5).union(box(0, 95, 300, 105))
    tr = mi.tramos_via(_Corr(vias), _Sup(0.002), canales=set())
    r = mi.resumen(poli, tr)
    assert abs(r["m2_asignado"] - poli.area) < 1.0  # sin doble conteo ni pérdida
    pf = r["m2_por_fuente"]
    assert abs(pf["osm_concreto"] - 3000) < 1.0
    assert pf["pmduh_canal"] == 0.0
    assert abs(pf["pendiente_lt4"] - 6000) < 1.0
    assert abs(r["discrepancias"]["osm_asfalto_con_pendiente_de_concreto_m2"] - 3000) < 1.0
    assert abs(r["discrepancias"]["osm_concreto_sin_apoyo_pendiente_m2"]) < 1.0


def test_calle_canal_declarada(tmp_path, monkeypatch):
    from platinus import config

    (tmp_path / "pmduh").mkdir()
    (tmp_path / "pmduh" / "calles_canal.csv").write_text("via\nCalle Ejemplo\n", encoding="utf-8")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    canales = mi.calles_canal()
    assert canales
    tr = mi.tramos_via(_Corr([_Via(1, [(0, 0), (100, 0)], {"name": "Calle Ejemplo"})]), None, canales)
    assert all(t["banderas"]["pmduh_canal"] for t in tr)
    assert LineString([(0, 0), (1, 1)]).length > 0

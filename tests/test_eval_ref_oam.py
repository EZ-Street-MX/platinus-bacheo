from dataclasses import dataclass

import numpy as np

from scripts import banco_comun as banco
from scripts.eval_ref_oam import evaluar_unificada


@dataclass
class Ventana:
    id: str = "oam"
    calle: str = "Sur"
    grupo: str = "oam"
    particion: str = "evaluacion"
    shape: tuple = (9, 9)


def test_dos_motores_comparten_referencia_aunque_omitan_area(monkeypatch):
    pos = np.zeros((9, 9), bool)
    pos[2:7, 2:7] = True
    ref = banco.Referencia("geojson", "ventana", np.ones((9, 9), bool), pos, True)
    monkeypatch.setattr(banco, "ref_geojson", lambda *_: ref)
    metodo_a = lambda _: (pos.astype(np.uint8), None)  # noqa: E731
    menor = pos.copy()
    menor[:, 6:] = False
    metodo_b = lambda _: (menor.astype(np.uint8), None)  # noqa: E731
    a, = evaluar_unificada("v4", metodo_a, {"estricta": None}, [Ventana()])
    b, = evaluar_unificada("v5", metodo_b, {"estricta": None}, [Ventana()])
    assert a["pos_ref_m2"] == b["pos_ref_m2"] == 25
    assert (a["recall"], b["recall"]) == (1, 0.8)

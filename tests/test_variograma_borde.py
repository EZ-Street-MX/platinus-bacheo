import math

import numpy as np
import pytest

from scripts.presupuesto_error import presupuesto_via
from scripts.variograma_borde import agrupar, ajustar


def test_recupera_alcance_de_ar1_simulado():
    rng = np.random.default_rng(42)
    ell, sigma, ref = 150, 4, 1
    rho = math.exp(-50 / ell)
    filas = []
    for via in range(65):
        error = rng.normal(0, sigma)
        for i in range(100):
            error = rho * error + rng.normal(0, sigma * math.sqrt(1 - rho**2))
            observado = 13 + error + rng.normal(0, ref)
            filas.append({"via": str(via), "tramo": f"1:{i * 50}", "A": observado, "B": 13})
    suma, n = np.sum(list(agrupar(filas)["12–15"].values()), axis=0)
    alcance, sigma_borde = ajustar(suma, n, sigma_ref=ref)
    assert alcance == pytest.approx(ell, rel=0.30)
    assert sigma_borde == pytest.approx(sigma / math.sqrt(2), rel=0.15)


def test_ic_variograma_solo_con_parametros_validos():
    v = {"m2_por_categoria": {"medido": 100}, "geometrias_categorias": {}}
    assert not any(f["modelo"] == "variograma" for f in presupuesto_via(v))
    fila = presupuesto_via(v, parametros=(">=15", 50, 2))[-1]
    assert fila["modelo"] == "variograma"
    assert fila["ic95_inferior_m2"] == fila["ic95_superior_m2"] == 100.0

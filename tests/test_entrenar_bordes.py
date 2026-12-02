import numpy as np
import pytest

from scripts.entrenar_segmentador import perdida_con_bordes, peso_bordes
from scripts.evaluar_segmentador import borde_interno


def test_perdida_prioriza_franja_y_conserva_global_si_no_hay_borde():
    torch = pytest.importorskip("torch")
    logits = torch.zeros((1, 2, 9, 9), requires_grad=True)
    etiquetas = torch.zeros((1, 9, 9), dtype=torch.long)
    etiquetas[:, :, 4:] = 1
    peso = peso_bordes(4, 5)
    assert peso == pytest.approx(0.9)
    assert peso_bordes(0, 5) == pytest.approx(0.2)
    perdida_con_bordes(logits, etiquetas, torch.ones(2), peso, 1).backward()
    gradiente = logits.grad.abs()
    assert gradiente[0, 0, 4, 4] > gradiente[0, 0, 4, 8] > 0

    fondo = torch.zeros_like(etiquetas)
    esperado = torch.nn.functional.cross_entropy(logits, fondo)
    obtenido = perdida_con_bordes(logits, fondo, torch.ones(2), peso, 1)
    torch.testing.assert_close(obtenido, esperado)


def test_borde_excluye_limite_artificial_del_recorte():
    asfalto = np.zeros((8, 8), dtype=bool)
    asfalto[:, 4:] = True
    assert np.where(borde_interno(asfalto, 2)[0])[0].tolist() == [4, 5]

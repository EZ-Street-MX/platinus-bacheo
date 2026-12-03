"""Tramo largo no fiable: se interpola solo con firma de oclusión (sombra/follaje) tras el asfalto visible."""

import numpy as np

from platinus import config
from platinus.contexto import _borde_lado


def _caso():
    paso = 2.0
    n = 120
    w = np.full(n, 6.0)
    w[40:80] = 2.0  # 80 m (> GAP_MAX_M) con asfalto visible mucho menor: oclusión o calzada distinta
    termina = np.ones(n, bool)
    termina[40:80] = False
    return paso, w, termina


def test_tramo_largo_con_oclusion_se_interpola():
    paso, w, termina = _caso()
    assert 40 * paso > config.GAP_MAX_M
    ocl = np.zeros(len(w), bool)
    ocl[40:80] = True
    _, estado, _ = _borde_lado(w, termina, paso, ocluido=ocl)
    assert (estado[40:80] == 1).all()


def test_tramo_largo_sin_oclusion_sigue_incierto():
    paso, w, termina = _caso()
    mot = np.full(len(w), "", object)
    _, estado, _ = _borde_lado(w, termina, paso, motivo=mot, ocluido=np.zeros(len(w), bool))
    assert (estado[40:80] == 2).all() and mot[50] == "tramo_largo"


def test_tramo_ocluido_mas_alla_del_tope_incierto():
    paso, w, termina = _caso()
    w = np.concatenate([w, np.full(80, 6.0)])
    w[40:120] = 2.0
    termina = np.ones(len(w), bool)
    termina[40:120] = False
    ocl = np.zeros(len(w), bool)
    ocl[40:120] = True
    _, estado, _ = _borde_lado(w, termina, paso, ocluido=ocl)
    assert (estado[40:120] == 2).all()

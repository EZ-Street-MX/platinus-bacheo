"""Variantes de borde por escalón de imagen (sintético: prueba el código, no mide precisión real)."""
import numpy as np
from rasterio.transform import from_origin

from platinus import config, contexto


def _imagen(gsd=0.5, x_escalon=6.0, n=400):
    """Franja horizontal: oscuro (0.3) hasta y = x_escalon sobre el eje (y=0), claro (0.6) después."""
    gris = np.full((n, n), 0.3, np.float32)
    y0 = n * gsd / 2  # eje en la fila central
    filas = np.arange(n)
    y = y0 - (filas + 0.5) * gsd  # y crece hacia arriba
    gris[y > x_escalon, :] = 0.6
    return gris, from_origin(0.0, y0, gsd, gsd)


def _estaciones(n=20, gsd=0.5):
    pos = np.column_stack([np.linspace(20, 80, n), np.zeros(n)])
    nor = np.tile([0.0, 1.0], (n, 1))
    return pos, nor


def test_escalon_detectado_en_radio_conocido():
    pos, nor = _estaciones()
    esc = contexto._escalones_lado(pos, nor, 1.0, np.full(len(pos), 9.0), _imagen(), 0.5)
    assert np.allclose(esc, 6.0, atol=0.6)
    # lado opuesto: no hay escalón a 9 m
    assert np.isnan(contexto._escalones_lado(pos, nor, -1.0, np.full(len(pos), 9.0), _imagen(), 0.5)).all()


def test_sin_escalon_si_el_asfalto_termina_antes():
    pos, nor = _estaciones()
    esc = contexto._escalones_lado(pos, nor, 1.0, np.full(len(pos), 5.0), _imagen(), 0.5)
    assert np.isnan(esc).all()


def test_aplicar_escalon_recorta_y_marca_terminador(monkeypatch):
    monkeypatch.setattr(config, "BORDE_MODO", "escalon")
    pos, nor = _estaciones()
    w = np.full((2, len(pos)), 9.0)
    termina = np.zeros((2, len(pos)), bool)
    contexto._aplicar_escalon(pos, nor, w, termina, _imagen(), 0.5, 3.0, continuo=False)
    assert np.allclose(w[0], 6.0, atol=0.6) and termina[0].all()
    assert np.allclose(w[1], 9.0) and not termina[1].any()


def test_continuidad_descarta_escalon_aislado():
    pos, nor = _estaciones(n=40)
    gris, tf = _imagen()
    # un solo parche de 3 estaciones con escalón; el resto sin escalón (todo oscuro)
    oscuro = np.full_like(gris, 0.3)
    x0, x1 = 20 + 60 * 18 / 39, 20 + 60 * 21 / 39
    cols = np.arange(gris.shape[1]) * 0.5 + 0.25
    sel = (cols > x0) & (cols < x1)
    oscuro[:, sel] = gris[:, sel]
    w = np.full((2, len(pos)), 9.0)
    termina = np.zeros((2, len(pos)), bool)
    contexto._aplicar_escalon(pos, nor, w, termina, (oscuro, tf), 0.5, 1.5, continuo=True)
    assert np.allclose(w, 9.0)

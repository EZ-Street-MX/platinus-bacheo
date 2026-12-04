"""v11x: borde por discontinuidad respecto a la referencia axial (sintético; prueba el código)."""
import numpy as np
from rasterio.transform import from_origin

from platinus import config, contexto


def _imagen(gsd=0.5, x_borde=4.0, delta=0.2, n=400, gradual=False):
    """Calzada gris (0.30 ± ruido) hasta |y| = x_borde; luego más clara (+delta; rampa de 6 m si gradual)."""
    rng = np.random.default_rng(0)
    y0 = n * gsd / 2
    y = np.abs(y0 - (np.arange(n) + 0.5) * gsd)[:, None] * np.ones((1, n))
    base = 0.30 + rng.normal(0, 0.004, (n, n))
    sube = np.clip((y - x_borde) / 6.0, 0, 1) * delta if gradual else (y > x_borde) * delta
    gris = (base + sube).astype(np.float32)
    rgb = np.stack([gris, gris, gris])
    return gris, from_origin(0.0, y0, gsd, gsd), rgb


def _est(n=40):
    return np.column_stack([np.linspace(30, 170, n), np.zeros(n)]), np.tile([0.0, 1.0], (n, 1))


def test_borde_en_cambio_de_material():
    pos, nor = _est()
    w = np.full((2, len(pos)), 9.0)
    esc = contexto._bordes_ref_axial(pos, nor, w, _imagen(), 0.5, 3.5)
    assert np.allclose(esc, 4.0, atol=1.0)


def test_transicion_gradual_que_el_escalon_local_no_ve():
    """+0.2 repartido en 6 m: el escalón de ventana 2 m (umbral 0.08) no dispara; la referencia axial sí."""
    pos, nor = _est()
    img = _imagen(gradual=True)
    w = np.full(len(pos), 9.0)
    assert np.isnan(contexto._escalones_lado(pos, nor, 1.0, w, img[:2], 0.5)).all()
    esc = contexto._bordes_ref_axial(pos, nor, np.stack([w, w]), img, 0.5, 3.5)
    assert np.isfinite(esc).all() and (esc > 4.0).all() and (esc < 8.5).all()


def test_sin_cambio_de_material_no_hay_borde():
    pos, nor = _est()
    esc = contexto._bordes_ref_axial(pos, nor, np.full((2, len(pos)), 9.0), _imagen(delta=0.0), 0.5, 3.5)
    assert np.isnan(esc).all()


def test_sombra_oscura_no_es_borde():
    pos, nor = _est()
    img = _imagen(delta=-0.15)
    esc = contexto._bordes_ref_axial(pos, nor, np.full((2, len(pos)), 9.0), img, 0.5, 3.5)
    assert np.isnan(esc).all()


def test_aplicar_recorta_y_marca_terminador():
    pos, nor = _est()
    w = np.full((2, len(pos)), 9.0)
    termina = np.zeros((2, len(pos)), bool)
    contexto._aplicar_ref_axial(pos, nor, w, termina, _imagen(), 0.5, 3.5)
    assert np.allclose(w, 4.0, atol=1.0) and termina.all()
    # borde ya por debajo del recorte (dentro del margen): no cambia
    w2 = np.full((2, len(pos)), 4.2)
    contexto._aplicar_ref_axial(pos, nor, w2, termina, _imagen(), 0.5, 3.5)
    assert np.allclose(w2, 4.2)


def test_apagada_por_defecto():
    assert config.REF_AXIAL_ACTIVA is False

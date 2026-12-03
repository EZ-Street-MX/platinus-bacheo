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


def _imagen_sombra(gsd=0.5, n=400, sombra=(5.0, 8.0), bordillo=8.5, v_sombra=0.15):
    """Asfalto 0.3 hasta el bordillo; sombra proyectada (0.15) en `sombra` m del eje; banqueta clara (0.6)."""
    gris = np.full((n, n), 0.3, np.float32)
    y0 = n * gsd / 2
    y = y0 - (np.arange(n) + 0.5) * gsd
    gris[(y > sombra[0]) & (y <= sombra[1]), :] = v_sombra
    gris[y > bordillo, :] = 0.6
    return gris, from_origin(0.0, y0, gsd, gsd)


def test_sombra_junto_a_bordillo_v6_corta_carril_real(monkeypatch):
    """LIMITACIÓN DOCUMENTADA (auditoría panel, no es un criterio de aceptación de precisión).

    Asfalto real hasta 8.5 m (bordillo) con sombra de 5 a 8 m. El primer escalón del perfil es la entrada de la
    sombra (|Δ|=0.15 > umbral 0.08), no el bordillo: v6 recorta a ~5 m y pierde ~3.5 m de carril real por lado.
    Esta prueba fija el comportamiento actual; si cambia (v7) debe revisarse a propósito."""
    monkeypatch.setattr(config, "BORDE_MODO", "escalon")
    pos, nor = _estaciones()
    w = np.full((2, len(pos)), 9.0)
    termina = np.zeros((2, len(pos)), bool)
    contexto._aplicar_escalon(pos, nor, w, termina, _imagen_sombra(), 0.5, 3.0, continuo=False)
    assert np.allclose(w[0], 5.0, atol=0.6)  # corta en la sombra
    assert (9.0 - w[0]).mean() > 3.0  # carril real perdido (borde real = 8.5 m)


def test_sombra_tenue_no_corta(monkeypatch):
    """Una sombra con |Δ brillo| < umbral (0.08) no dispara el corte; solo el bordillo (si cae a >= 1 m del borde)."""
    monkeypatch.setattr(config, "BORDE_MODO", "escalon")
    pos, nor = _estaciones()
    w = np.full((2, len(pos)), 9.0)
    termina = np.zeros((2, len(pos)), bool)
    contexto._aplicar_escalon(pos, nor, w, termina, _imagen_sombra(v_sombra=0.25), 0.5, 3.0, continuo=False)
    assert np.allclose(w[0], 9.0)  # bordillo a 8.5 m: dentro del margen de 1 m, no se aplica

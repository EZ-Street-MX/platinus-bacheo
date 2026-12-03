import numpy as np
from shapely.geometry import LineString

from platinus.expansion import en_mascara, puntaje_cambio, tramos_en_zona, zona_expansion


def _cubos(n=120):
    rng = np.random.default_rng(0)
    base = np.stack([np.full((n, n), v, "float32") for v in (0.05, 0.09, 0.15, 0.21, 0.26)])
    antes = base + rng.normal(0, 0.003, base.shape).astype("float32")
    ahora = antes.copy()
    # zona urbanizada sintética 60x60 px (36 ha): más oscura, menos NIR, más SWIR
    ahora[:, 30:90, 30:90] += np.array([0.03, 0.04, 0.05, -0.06, 0.08], "float32")[:, None, None]
    return antes, ahora


def test_zona_detecta_bloque_cambiado_y_no_fondo():
    antes, ahora = _cubos()
    m = zona_expansion(antes, ahora)
    assert m[60, 60] and not m[5, 5] and not m[115, 115]
    assert 0.8 < m[30:90, 30:90].mean() <= 1.0


def test_sin_cambio_no_hay_zona():
    antes, _ = _cubos()
    assert not zona_expansion(antes, antes + 0.0).any()
    assert np.nanmax(puntaje_cambio(antes, antes)) == 0


def test_tramos_en_zona_parte_en_50m():
    antes, ahora = _cubos()
    m = zona_expansion(antes, ahora)
    x0, y1 = 1000.0, 5000.0
    ln = LineString([(x0 + 100, y1 - 600), (x0 + 1100, y1 - 600)])  # 1 km; zona en cols 30-90 (300-900 m)
    tr = tramos_en_zona(ln, m, x0, y1)
    assert len(tr) == 20
    assert abs(sum(t.length for t, _, _ in tr) - 1000) < 1
    dentro = sum(t.length for t, _, e in tr if e)
    assert 600 <= dentro <= 800
    assert not en_mascara([x0 - 50], [y1 + 50], m, x0, y1)[0]

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from platinus import coregistro

_X, _Y, _GSD, _N = 500_000, 3_220_000, 0.25, 128


def _archivo(ruta, valores):
    with rasterio.open(
        ruta,
        "w",
        driver="GTiff",
        count=3,
        dtype="float32",
        width=_N,
        height=_N,
        crs="EPSG:32612",
        transform=from_origin(_X, _Y, _GSD, _GSD),
    ) as f:
        for i in (1, 2, 3):
            f.write(valores.astype(np.float32), i)
    return ruta


@pytest.mark.parametrize(("fila", "columna", "aceptado"), [(1.4, -2.25, True), (-6.2, 4.1, False)])
def test_registro_subpixel_y_umbral(tmp_path, fila, columna, aceptado):
    rng = np.random.default_rng(69)
    f = np.fft.fftfreq(_N)
    espectro = np.fft.fft2(rng.normal(size=(_N, _N)))
    espectro *= np.exp(-10 * (f[:, None] ** 2 + f[None, :] ** 2))
    a = 120 + 30 * np.fft.ifft2(espectro).real
    b = 120 + 30 * np.fft.ifft2(espectro * np.exp(-2j * np.pi * (fila * f[:, None] + columna * f))).real
    zona = box(_X + 2, _Y - 29, _X + 29, _Y - 2)
    res = coregistro.estimar_desplazamiento(
        _archivo(tmp_path / "a.tif", a), _archivo(tmp_path / "b.tif", b), zona
    )
    assert res.dx_m == pytest.approx(-columna * _GSD, abs=0.04)
    assert res.dy_m == pytest.approx(fila * _GSD, abs=0.04)
    assert res.calidad > 6
    assert res.combinable == aceptado
    assert bool(res.advertencia) is not aceptado


def test_imagen_uniforme_no_combinable(tmp_path):
    ruta = _archivo(tmp_path / "uniforme.tif", np.full((_N, _N), 90))
    res = coregistro.estimar_desplazamiento(ruta, ruta, box(_X, _Y - 32, _X + 32, _Y))
    assert not res.combinable and res.dx_m is None
    assert "textura" in res.advertencia


def test_recupera_solo_ocultos_y_registra_fecha():
    res = coregistro.combinar_evidencia(
        [
            {"fecha": "2025-01-01", "directo": [[1, 0, 0, 0, 0]], "oculto": [[0, 1, 1, 0, 1]]},
            {"fecha": "2025-02-01", "directo": [[1, 1, 0, 1, 0]]},
            {"fecha": "2025-03-01", "directo": [[0, 1, 1, 1, 0]]},
            {"fecha": "2025-04-01", "directo": [[0, 0, 0, 0, 1]], "combinable": False},
        ]
    )
    assert res.recuperado.tolist() == [[False, True, True, False, False]]
    assert res.fecha.tolist() == [[None, "2025-02-01", "2025-03-01", None, None]]

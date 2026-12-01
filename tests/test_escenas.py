import numpy as np
import pytest
import rasterio

from platinus import escenas
from scripts.evaluar_contexto import metricas


@pytest.mark.parametrize("nombre", escenas.CASOS)
def test_georreferencia_y_verdad_independiente(nombre, tmp_path):
    escena = escenas.generar(nombre, tmp_path)
    with rasterio.open(escena.verdad) as v, rasterio.open(escena.imagen) as foto:
        assert foto.transform == v.transform
        assert foto.crs.to_epsg() == 32612
        pixeles = np.count_nonzero(v.read(1))
        medida = pixeles * escena.gsd_m**2
        assert medida == pytest.approx(escena.area_analitica_m2, abs=3 if "curva" in nombre else 1e-6)
    assert escena.ejes_osm["elements"][0]["geometry"]


def test_repetir_semilla_preserva_rgb_y_oclusiones(tmp_path):
    a = escenas.generar("vehiculos", tmp_path / "a")
    b = escenas.generar("vehiculos", tmp_path / "b")
    for x, y in ((a.imagen, b.imagen), (a.oclusiones, b.oclusiones), (a.verdad, b.verdad)):
        assert x.read_bytes() == y.read_bytes()
    with rasterio.open(a.oclusiones) as f:
        assert np.count_nonzero(f.read(1) == 2) > 0


def test_metricas_distinguen_verdad_oculta_y_falso_positivo():
    verdad = np.array([[1, 1, 1, 0]], bool)
    directo = np.array([[1, 0, 0, 0]], bool)
    inferido = np.array([[0, 1, 0, 1]], bool)
    occlusion = np.array([[0, 1, 1, 1]], np.uint8)
    m = metricas(verdad, occlusion, directo, inferido, ~inferido & ~directo, .25)
    assert m["tp_inferido_m2"] == m["fp_inferido_m2"] == m["fn_m2"] == .25
    assert m["iou"] == .5
    assert m["error_pct"] == 0

import numpy as np
from shapely.geometry import LineString

from platinus import corridor, hibrido
from scripts.poc import gps_trazas


def test_asociacion_por_rumbo_y_desplazamiento():
    calzadas = [
        hibrido.Calzada("AB1", corridor.SENT_AB, LineString([(0, 0), (100, 0)]), []),
        hibrido.Calzada("BA1", corridor.SENT_BA, LineString([(0, 10), (100, 10)]), []),
    ]
    assert gps_trazas.asociar(calzadas, np.array([25, 2]), np.array([1, 0])) == ("AB1", 25, 2)
    assert gps_trazas.asociar(calzadas, np.array([25, 8]), np.array([-1, 0])) == ("BA1", 25, -2)
    assert gps_trazas.asociar(calzadas, np.array([25, 3]), np.array([0, 1])) is None


def test_ventana_escasa_no_cumple_umbral():
    calzada = hibrido.Calzada("AB1", corridor.SENT_AB, LineString([(0, 0), (200, 0)]), [])
    resumen = gps_trazas.resumen([calzada], [np.array([(10, 1), (20, 2), (30, 2)])])
    assert resumen["puntos_publicados"] == 3
    assert resumen["asociados"] == 2
    assert resumen["ventanas_con_200"] == 0
    assert resumen["filas"][0]["histograma_2m"] == {0: 1, 2: 1}

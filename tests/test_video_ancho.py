from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from platinus import geo, hibrido, video_ancho
from tests.test_hibrido import X0, Y0, _corr, _recta


@pytest.mark.parametrize("avance", [7, 12, 18])
@pytest.mark.parametrize("cabeceo", [3, 10, 17])
def test_escena_calibrada(avance, cabeceo):
    pytest.importorskip("cv2")
    matriz = np.array([[820, 0, 640], [0, 820, 360], [0, 0, 1]], dtype=float)
    camara = video_ancho.Camara(matriz, np.zeros(5), 1.6, cabeceo)
    v, u = np.indices((720, 1280), dtype=float)
    normal = (v - 360) / 820
    angulo = np.deg2rad(cabeceo)
    vertical = np.sin(angulo) + normal * np.cos(angulo)
    x = (u - 640) / 820 * 1.6 / np.maximum(vertical, 0.0001)
    carretera = (vertical > 0) & (x > -3) & (x < 4)
    imagen = np.where(carretera, 60, 155).astype(np.uint8)
    imagen[carretera & (abs(x - 0.5) < 0.09)] = 245
    seccion = video_ancho.detectar(np.repeat(imagen[:, :, None], 3, axis=2), camara, avance)
    assert seccion is not None
    print(f"avance={avance} cabeceo={cabeceo} error={seccion.ancho_m - 7:+.3f} m")
    assert seccion.ancho_m == pytest.approx(7, abs=0.12)
    assert seccion.marcas_m == pytest.approx((0.5,), abs=0.15)


def test_georreferencia_gpx_y_asimetria(tmp_path):
    corr, _ = _corr("Calle Recta", _recta())
    hora = datetime(2026, 12, 1, tzinfo=UTC)
    a = geo.punto_a_wgs84(X0 + 50, Y0 + 1)
    b = geo.punto_a_wgs84(X0 + 60, Y0 + 1)
    archivo = tmp_path / "pista.gpx"
    archivo.write_text(
        '<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
        f'<trkpt lon="{a[0]}" lat="{a[1]}"><time>2026-12-01T00:00:00Z</time></trkpt>'
        f'<trkpt lon="{b[0]}" lat="{b[1]}"><time>2026-12-01T00:00:02Z</time></trkpt>'
        '</trkseg></trk></gpx>'
    )
    fixes = video_ancho.leer_gpx(archivo)
    seccion = video_ancho.Seccion(10, -2, 5, ())
    punto = video_ancho.a_control(seccion, corr, fixes, hora + timedelta(seconds=1))
    assert punto is not None
    assert punto.s_m == pytest.approx(65)
    assert (punto.ancho_izq_m, punto.ancho_der_m) == pytest.approx((3, 4))
    assert hibrido.PuntoControl.desde_geojson(punto.a_geojson()).fuente == "video"
    assert video_ancho.a_control(seccion, corr, fixes, hora, max_gap_s=1) is None

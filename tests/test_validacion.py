import pytest
from shapely.geometry import box

from platinus import validacion as v


def test_iou_rect_desplazado():
    r = v.comparar_poligonos(box(0, 0, 10, 10), box(5, 0, 15, 10))
    assert r["iou"] == pytest.approx(50 / 150)
    assert r["precision"] == pytest.approx(0.5)
    assert r["exhaustividad"] == pytest.approx(0.5)
    assert r["falsos_positivos_m2"] == pytest.approx(50)
    assert r["error_abs_m2"] == pytest.approx(0)


def test_referencia_contenida():
    r = v.comparar_poligonos(box(0, 0, 10, 10), box(0, 0, 5, 10))
    assert r["precision"] == pytest.approx(0.5)
    assert r["exhaustividad"] == pytest.approx(1.0)
    assert r["error_rel_pct"] == pytest.approx(100.0)
    assert r["falsos_negativos_m2"] == pytest.approx(0)


def test_disjuntos():
    r = v.comparar_poligonos(box(0, 0, 1, 1), box(10, 10, 11, 11))
    assert r["iou"] == 0 and r["precision"] == 0


def test_geojson_wgs84():
    gj = {"type": "Polygon", "coordinates": [[[-110.96, 29.05], [-110.959, 29.05], [-110.959, 29.051],
                                              [-110.96, 29.051], [-110.96, 29.05]]]}
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": gj}]}
    r = v.comparar_poligonos(fc, gj)
    assert r["iou"] == pytest.approx(1.0)
    assert 8000 < r["area_medida_m2"] < 12000


MD = """# t
| km | Punto | Carriles OSM | Ancho modelo (m) | Ancho medido (m) | Fecha imagen |
|---|---|---|---|---|---|
| 0.0 | a | 2 | 6.2 | 7.0 |  |
| 2.2 | b | 4 | 12.4 |  |  |
| 4.3 | c | 4 | 12.4 | 11.4 |  |
"""


def test_tabla_y_anchos(tmp_path):
    f = tmp_path / "v.md"
    f.write_text(MD)
    filas = v.leer_tabla_validacion(f)
    assert len(filas) == 3
    r = v.comparar_anchos(filas)
    assert r["n"] == 2
    assert r["mae_m"] == pytest.approx(0.9)
    assert r["sesgo_medio_m"] == pytest.approx(0.1)
    assert r["muestra_insuficiente"] is True


def _res(ref, med):
    return v.comparar_poligonos(box(0, 0, med, 1), box(0, 0, ref, 1))


def test_resumen_pocos():
    r = v.resumen([_res(10, 11), _res(10, 9)])
    assert r["intervalo_bootstrap_pct"] is None and r["motivo_sin_intervalo"]
    assert r["error_rel_total_pct"] == pytest.approx(10.0)


def test_resumen_bootstrap_reproducible():
    rs = [_res(10, 10 + i) for i in range(6)]
    a, b = v.resumen(rs), v.resumen(rs)
    assert a["intervalo_bootstrap_pct"] == b["intervalo_bootstrap_pct"]
    lo, hi = a["intervalo_bootstrap_pct"]
    assert lo <= a["error_rel_medio_pct"] <= hi
    assert a["error_rel_max_pct"] == pytest.approx(50.0)

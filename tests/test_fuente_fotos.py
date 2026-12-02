"""fuente_fotos sin red: teselas MVT sintéticas, cobertura y brechas."""

import mapbox_vector_tile as mvt
from shapely.geometry import LineString

from platinus import fuente_fotos as ff
from platinus import geo

T_2023 = 1_698_000_000_000  # 2023-10
T_2015 = 1_430_000_000_000


def _tesela_bytes(x, y, puntos):
    """MVT con capa image; puntos = [(lon, lat, props)] (y hacia arriba, extent 4096)."""
    n = 2**ff.Z
    feats = []
    for lon, lat, p in puntos:
        fx = (lon + 180) / 360 * n - x
        import math

        fy = 1 - ((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n - y)
        feats.append({"geometry": {"type": "Point", "coordinates": [fx * 4096, fy * 4096]}, "properties": p})
    return mvt.encode([{"name": "image", "features": feats}], default_options={"extents": 4096})


def test_decodificar_tesela_ida_y_vuelta():
    lon, lat = -110.9559, 29.0889
    x, y = ff.tesela(lon, lat)
    b = _tesela_bytes(
        x,
        y,
        [(lon, lat, {"id": 7, "captured_at": T_2023, "is_pano": True, "sequence_id": "s", "creator_id": 3})],
    )
    (r,) = ff.decodificar_tesela(b, x, y)
    assert abs(r["lon"] - lon) < 1e-4 and abs(r["lat"] - lat) < 1e-4
    assert r["pano"] and r["usuario"] == "3" and r["t"] == T_2023


def test_cache_tesela(tmp_path, monkeypatch):
    monkeypatch.setenv("MLY", "x")
    llamadas = []
    get = lambda u, p: llamadas.append(u) or b""  # noqa: E731
    assert ff.fotos_mapillary_tesela(1, 2, raiz=tmp_path, get=get) == []
    assert ff.fotos_mapillary_tesela(1, 2, raiz=tmp_path, get=get) == []
    assert len(llamadas) == 1


def _foto(x, y, t, **k):
    lon, lat = geo.punto_a_wgs84(x, y)
    return {
        "fuente": "mapillary",
        "id": f"{x}{y}{t}",
        "t": t,
        "lon": lon,
        "lat": lat,
        "rumbo": 0,
        "pano": False,
        "seq": "s",
        "usuario": "u",
        **k,
    }


def test_cobertura_y_brechas():
    ln = LineString([(500000, 3216000), (500500, 3216000)])  # 10 estaciones
    fotos = [_foto(500025 + 50 * i, 3216005, T_2023) for i in range(5)]  # cubre la mitad
    fotos += [_foto(500300, 3216000, T_2015)]  # vieja en la otra mitad
    m = ff.cobertura_calzada([ln], fotos)
    assert m["estaciones"] == 10 and m["pct_2023_25m"] == 50.0
    assert m["pct_cualquier_epoca_25m"] > 50.0 and m["n_fotos_2020"] == 5
    (b,) = ff.brechas([ln], fotos)
    assert b["desde_m"] == 250 and b["hasta_m"] == 500
    assert ff.cobertura_calzada([ln], [])["pct_2020_25m"] == 0.0

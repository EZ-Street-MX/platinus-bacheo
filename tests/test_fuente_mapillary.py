"""Pruebas de platinus.fuente_mapillary con HTTP falso (sin red)."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString

from platinus import fuente_mapillary as fm
from platinus import geo

LON, LAT = -110.95, 29.07


def _ms(anio):
    return int(datetime(anio, 6, 1, tzinfo=UTC).timestamp() * 1000)


def _img(i, dx_m=0.0, anio=2024, seq="s1"):
    ((x, y),) = geo.a_utm([LON], [LAT])
    lon, lat = geo.punto_a_wgs84(x + 100, y + dx_m)
    return {
        "id": str(i),
        "captured_at": _ms(anio),
        "computed_geometry": {"type": "Point", "coordinates": [lon, lat]},
        "computed_compass_angle": 90.0,
        "sequence": seq,
        "thumb_2048_url": f"http://x/{i}.jpg",
        "sfm_cluster": {"id": "1", "url": "http://x/sfm"},
        "camera_type": "perspective",
    }


def _corredor():
    ((x, y),) = geo.a_utm([LON], [LAT])
    return SimpleNamespace(
        nombre_osm="Calle Prueba", vias=[SimpleNamespace(linea=LineString([(x, y), (x + 200, y)]))]
    )


@pytest.fixture(autouse=True)
def _token(monkeypatch):
    monkeypatch.setenv("MLY", "MLY|falso")
    monkeypatch.delenv("MAPILLARY_TOKEN", raising=False)


def test_token_y_cabecera(monkeypatch):
    assert fm._cabeceras() == {"Authorization": "OAuth MLY|falso"}
    monkeypatch.delenv("MLY")
    with pytest.raises(RuntimeError):
        fm.token()


def test_obtener_filtra_fecha_distancia_y_cachea(tmp_path):
    llamadas = []

    def get(url, params, headers):
        llamadas.append(params)
        assert headers["Authorization"].startswith("OAuth ")
        return {"data": [_img(1), _img(2, dx_m=10), _img(3, dx_m=60), _img(4, anio=2021), _img(1)]}

    m = fm.obtener("Calle Prueba", get=get, corredor=_corredor(), raiz=tmp_path)
    assert {r["id"] for r in m["imagenes"]} == {"1", "2"}  # lejos, vieja y duplicada fuera
    assert m["imagenes"][0]["sfm_cluster_url"] == "http://x/sfm"
    assert (tmp_path / "calle_prueba" / "meta.json").is_file()
    assert all(p["start_captured_at"].startswith("2023") for p in llamadas)
    n = len(llamadas)
    fm.obtener("Calle Prueba", get=lambda *a: pytest.fail("red"), corredor=_corredor(), raiz=tmp_path)
    # otra vía con las mismas celdas reutiliza la caché por celda
    fm.obtener("Otra", get=lambda *a: pytest.fail("red"), corredor=_corredor(), raiz=tmp_path)
    assert n >= 1


def test_subdivide_si_satura(tmp_path, monkeypatch):
    monkeypatch.setattr(fm, "LIMITE_API", 3)
    anchos = []

    def get(url, params, headers):
        w, s, e, n = map(float, params["bbox"].split(","))
        anchos.append(round(e - w, 6))
        return {"data": [_img(k) for k in range(3)] if e - w > 0.003 else [_img(10 + len(anchos))]}

    fm.obtener("Sat", get=get, corredor=_corredor(), raiz=tmp_path)
    assert min(anchos) < max(anchos)


def test_reintentos_backoff(monkeypatch):
    class R:
        def __init__(self, code):
            self.status_code = code
            self.request = None

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": []}

    seq = iter([R(429), R(500), R(200)])
    monkeypatch.setattr(fm.httpx, "get", lambda *a, **k: next(seq))
    monkeypatch.setattr(fm.time, "sleep", lambda s: None)
    assert fm.get_http("u", {}, {}) == {"data": []}


def test_miniaturas_limite_y_reanudable(tmp_path):
    m = fm.obtener(
        "Calle Prueba",
        get=lambda *a: {"data": [_img(1), _img(2), _img(3, dx_m=5)]},
        corredor=_corredor(),
        raiz=tmp_path,
    )
    r1 = fm.descargar_miniaturas(m, limite=2, raiz=tmp_path, descargar=lambda u: b"jpg")
    r2 = fm.descargar_miniaturas(m, limite=2, raiz=tmp_path, descargar=lambda u: b"jpg")
    assert (r1["nuevas"], r2["omitidas"], r2["nuevas"]) == (2, 2, 1)


def test_cobertura(tmp_path):
    cor = _corredor()
    m = fm.obtener(
        "Calle Prueba", get=lambda *a: {"data": [_img(1), _img(2, seq="s2")]}, corredor=cor, raiz=tmp_path
    )
    c = fm.cobertura(m, fm._lineas(cor))
    assert c["estaciones"] == 5 and c["n_secuencias"] == 2 and c["n_fotos"] == 2
    assert 0 < c["pct_cubierto"] < 100 and c["fecha_mas_reciente"].startswith("2024")

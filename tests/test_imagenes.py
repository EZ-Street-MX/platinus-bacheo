import json
import math
from io import BytesIO

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from PIL import Image
from pyproj import Transformer
from rasterio.transform import from_origin

from platinus import api, config, imagenes

# Dos hojas sintéticas contiguas de 1 m (EPSG:32612) en el centro de Hermosillo: roja al oeste, azul al este.
X0, Y1, LADO = 500000.0, 3215000.0, 400


def _hoja(ruta, x0, color):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(ruta, "w", driver="GTiff", width=LADO, height=LADO, count=3, dtype="uint8",
                       crs="EPSG:32612", transform=from_origin(x0, Y1, 1, 1)) as t:
        t.write(np.stack([np.full((LADO, LADO), c, np.uint8) for c in color]))
    ruta.with_suffix(".json").write_text(json.dumps({"fecha": "2010-08-01"}))


def _xy(x_m, y_m, z):
    lon, lat = Transformer.from_crs(32612, 4326, always_xy=True).transform(x_m, y_m)
    n = 2**z
    return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


@pytest.fixture
def datos(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    _hoja(tmp_path / "ortofotos" / "a.tif", X0, (255, 0, 0))
    _hoja(tmp_path / "ortofotos" / "b.tif", X0 + LADO, (0, 0, 255))
    return tmp_path


def test_indice_mosaico(datos):
    idx = imagenes.indice("inegi2010")
    assert [h[0].name for h in idx.hojas] == ["a.tif", "b.tif"]
    xa, ya = _xy(X0 + 200, Y1 - 200, 18)
    xb, yb = _xy(X0 + 600, Y1 - 200, 18)
    assert [r.name for r in imagenes.hojas_que_intersectan("inegi2010", 18, xa, ya)] == ["a.tif"]
    assert [r.name for r in imagenes.hojas_que_intersectan("inegi2010", 18, xb, yb)] == ["b.tif"]
    # a z14 la tesela cubre ambas hojas
    x, y = _xy(X0 + LADO, Y1 - 200, 14)
    assert len(imagenes.hojas_que_intersectan("inegi2010", 14, x, y)) == 2
    assert imagenes.hojas_que_intersectan("inegi2010", 14, x + 3, y) == []
    assert imagenes.indice("s2_2025").hojas == []


def test_mosaico_compone_ambas_hojas(datos):
    x, y = _xy(X0 + LADO, Y1 - 200, 16)  # z16: ~2.4 m/px, la costura cae dentro de la tesela
    rgba = imagenes.componer("inegi2010", 16, x, y)
    px = rgba[..., :3].reshape(-1, 3)[rgba[..., 3].reshape(-1) > 0]
    assert (px[:, 0] > 200).any() and (px[:, 2] > 200).any()  # hay rojo y azul
    assert (rgba[..., 3] == 0).any()  # bordes transparentes fuera de las hojas


def test_endpoint_tesela_cache_y_metadatos(datos):
    c = TestClient(api.app)
    x, y = _xy(X0 + 200, Y1 - 200, 18)
    r = c.get(f"/api/mapa/imagen/inegi2010/18/{x}/{y}")
    assert r.status_code == 200
    img = Image.open(BytesIO(r.content))
    assert img.size == (256, 256)
    medio = np.asarray(img.convert("RGB"))[128, 128]
    assert medio[0] > 200 and medio[2] < 60
    assert list((datos / "teselas" / "inegi2010" / "18" / str(x)).glob(f"{y}.*"))  # caché en disco
    assert c.get(f"/api/mapa/imagen/inegi2010/18/{x}/{y}").content == r.content
    # fuera de cobertura: PNG transparente 200 (sin errores de consola en el navegador)
    vacia = c.get("/api/mapa/imagen/inegi2010/18/1/1")
    assert vacia.status_code == 200 and np.asarray(Image.open(BytesIO(vacia.content)))[..., 3].max() == 0
    assert c.get("/api/mapa/imagen/nada/1/0/0").status_code == 404
    assert c.get("/api/mapa/imagen/inegi2010/1/5/0").status_code == 404
    m = {k["id"]: k for k in c.get("/api/mapa/imagen/capas").json()["capas"]}
    assert set(m) == {"inegi2010", "s2_2025", "oam2020"}
    assert m["inegi2010"]["disponible"] and m["inegi2010"]["n_hojas"] == 2
    assert m["inegi2010"]["fecha"] == "2010-08"
    assert m["inegi2010"]["atribucion"] == "INEGI, Ortofoto 2010, Libre Uso MX"
    assert not m["s2_2025"]["disponible"]

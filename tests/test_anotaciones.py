import math
from io import BytesIO

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from PIL import Image
from rasterio.transform import from_origin

from platinus import api
from platinus.validacion import comparar_poligonos


@pytest.fixture
def foto(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "ORTOFOTOS_DIR", tmp_path / "ortos")
    monkeypatch.setattr(api, "ANOTACIONES_DB", tmp_path / "annot.sqlite")
    ruta = tmp_path / "orto.tif"
    with rasterio.open(
        ruta, "w", driver="GTiff", width=32, height=32, count=3, dtype="uint8",
        crs="EPSG:4326", transform=from_origin(-111.001, 29.001, 0.0000625, 0.0000625),
    ) as tif:
        tif.write(np.full((3, 32, 32), 170, dtype=np.uint8))
    c = TestClient(api.app)
    alta = c.post("/api/ortofotos", files={"archivo": ("foto.tif", ruta.read_bytes())}, data={
        "fuente": "Sintética", "licencia": "CC0",
    })
    assert alta.status_code == 201, alta.text
    return c, alta.json()["id"]


POLIGONO = {"type": "Polygon", "coordinates": [[
    [-111, 29], [-110.9995, 29], [-110.9995, 29.0005], [-111, 29.0005], [-111, 29],
]]}


def test_crud_geojson_wgs84_y_validacion(foto):
    c, orto = foto
    cuerpo = {"ortofoto_id": orto, "clase": 1, "autor": "Ana", "geometria": POLIGONO}
    alta = c.post("/api/anotaciones", json=cuerpo)
    assert alta.status_code == 201, alta.text
    feature = alta.json()
    assert feature["properties"]["fecha"] and feature["properties"]["autor"] == "Ana"
    assert feature["geometry"] == POLIGONO
    url = f"/api/anotaciones/{feature['id']}"
    assert c.get(url).json() == feature
    colección = c.get(f"/api/anotaciones?ortofoto_id={orto}").json()
    assert colección["features"] == [feature]
    assert comparar_poligonos(POLIGONO, colección)["iou"] == pytest.approx(1)
    res = c.put(url, json={**cuerpo, "clase": 2})
    assert res.status_code == 200, res.text
    assert res.json()["properties"]["fecha"] == feature["properties"]["fecha"]
    assert res.json()["properties"]["clase"] == 2
    assert c.delete(url).status_code == 204
    assert c.get(url).status_code == 404


def test_rechaza_anotacion_invalida(foto):
    c, orto = foto
    cuerpo = {"ortofoto_id": orto, "clase": 1, "geometria": POLIGONO}
    assert c.post("/api/anotaciones", json={**cuerpo, "clase": 7}).status_code == 422
    assert c.post("/api/anotaciones", json={
        **cuerpo, "geometria": {"type": "Point", "coordinates": [1, 2]},
    }).status_code == 422


def test_tesela_xyz_tiene_color_y_transparencia(foto):
    c, orto = foto
    url = f"/api/ortofotos/{orto}"
    assert c.get(f"{url}/extension").json()["bbox"] == pytest.approx([-111.001, 28.999, -110.999, 29.001])
    z = 16
    x = int((-111 + 180) / 360 * 2**z)
    y = int((1 - math.asinh(math.tan(math.radians(29))) / math.pi) / 2 * 2**z)
    res = c.get(f"{url}/teselas/{z}/{x}/{y}.png")
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "image/png"
    img = np.asarray(Image.open(BytesIO(res.content)))
    assert img.shape == (256, 256, 4)
    assert np.any(img[:, :, 3] == 0)
    etiqueta = img[:, :, 3] == 255
    assert np.any(etiqueta) and (img[etiqueta, :3] == 170).all()
    assert c.get(f"{url}/teselas/2/4/0.png").status_code == 422

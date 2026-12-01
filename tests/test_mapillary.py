from io import BytesIO

import httpx
import numpy as np
from PIL import Image

from platinus import config, geo, mapillary


def _losas():
    a = np.full((256, 256, 3), 165, np.uint8)
    for y in (139, 163, 187, 211, 235):
        a[y : y + 2] = 70
    return a


def test_textura_losas_y_asfalto():
    assert mapillary.clasificar(_losas())["material"] == "concreto"
    rng = np.random.default_rng(84)
    gris = rng.normal(85, 6, (256, 256)).clip(0, 255).astype(np.uint8)
    assert mapillary.clasificar(np.repeat(gris[..., None], 3, axis=2))["material"] == "asfalto"
    assert mapillary.clasificar(np.full((256, 256, 3), 210, np.uint8))["material"] == "desconocido"


def test_sin_token_no_solicita_imagen(monkeypatch):
    monkeypatch.delenv("MAPILLARY_TOKEN", raising=False)
    assert mapillary.evidencia({})["estado"] == "desactivado"


def test_api_filtra_a_15_m_y_reutiliza_clasificador(tmp_path, monkeypatch):
    monkeypatch.setenv("MAPILLARY_TOKEN", "token-sintetico")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    imagen = BytesIO()
    Image.fromarray(_losas()).save(imagen, format="PNG")
    web = "https://scontent.xx.fbcdn.net"
    llamadas = []

    def respuesta(req):
        llamadas.append(str(req.url).split("?")[0])
        if req.url.host == "graph.mapillary.com":
            assert req.headers["Authorization"] == "OAuth token-sintetico"
            assert "bbox" in req.url.params
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": str(i),
                            "computed_geometry": {
                                "type": "Point",
                                "coordinates": geo.punto_a_wgs84(500050, 3220000 + d),
                            },
                            "thumb_256_url": f"{web}/{i}.png",
                        }
                        for i, d in ((1, 20), (2, 10))
                    ]
                },
            )
        assert req.url.path == "/2.png"
        assert "Authorization" not in req.headers
        return httpx.Response(200, content=imagen.getvalue())

    segmento = {
        "type": "LineString",
        "coordinates": [geo.punto_a_wgs84(x, 3220000) for x in (500000, 500100)],
    }
    with httpx.Client(transport=httpx.MockTransport(respuesta)) as c:
        dato = mapillary.evidencia(segmento, cliente=c)
        assert dato["imagen_id"] == "2" and dato["material"] == "concreto"
        assert dato["distancia_m"] == 10
        mapillary.evidencia(segmento, cliente=c)
    assert llamadas.count(web + "/2.png") == 1

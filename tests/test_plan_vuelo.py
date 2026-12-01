import json
from xml.etree import ElementTree

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box
from shapely.ops import unary_union

from scripts.dron_a_ortofoto import generar_cog
from scripts.plan_vuelo import Camara, _guardar, planear


def test_huella_y_fotos_analiticas(tmp_path):
    zona = box(500000, 3200000, 500100, 3200020)
    cam = Camara(5, 10, 1000, 500)
    plan = planear(zona, 0, cam, gsd_cm=4, velocidad_m_s=5, bateria_min=20)
    assert plan["altura_agl_m"] == pytest.approx(20)
    assert plan["fotos"] == 17
    tramo = plan["tramos"][0]
    assert tramo["area_objetivo_m2"] == 2000
    assert tramo["tiempo_min"] == pytest.approx(16 / 60)
    cobertura = unary_union([box(x - 10, y - 20, x + 10, y + 20) for x, y in tramo["ruta"].coords])
    assert cobertura.covers(zona)
    _guardar(plan, tmp_path)
    assert len(json.loads((tmp_path / "plan.geojson").read_text())["features"]) == 2
    assert ElementTree.parse(tmp_path / "plan.kml").getroot().tag.endswith("}kml")


def test_rechaza_altura_excesiva():
    with pytest.raises(ValueError, match="122 m"):
        planear(box(0, 0, 100, 20), 0, Camara(10, 8, 6000, 3000), gsd_cm=5, velocidad_m_s=4, bateria_min=20)


def test_convertir_cog_utm_con_fuente_sintetica(tmp_path):
    fuente = tmp_path / "foto.tif"
    destino = tmp_path / "ortofoto.tif"
    with rasterio.open(
        fuente,
        "w",
        driver="GTiff",
        crs="EPSG:4326",
        transform=from_origin(-111, 29, 0.00001, 0.00001),
        width=32,
        height=32,
        count=3,
        dtype="uint8",
    ) as f:
        f.write(np.full((3, 32, 32), 111, dtype=np.uint8))
    generar_cog(fuente, destino)
    with rasterio.open(destino) as f:
        assert f.crs.to_epsg() == 32612
        assert f.tags(ns="IMAGE_STRUCTURE")["LAYOUT"] == "COG"
        assert f.read(1).max() == 111

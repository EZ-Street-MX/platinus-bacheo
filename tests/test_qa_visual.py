import importlib.util
import json
from pathlib import Path

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from rasterio.transform import from_origin
from shapely.geometry import box, mapping

_spec = importlib.util.spec_from_file_location(
    "qa_visual", Path(__file__).resolve().parent.parent / "scripts" / "qa_visual.py"
)
qa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(qa)


def _wgs(g):
    t = Transformer.from_crs(32612, 4326, always_xy=True).transform
    return mapping(shapely.transform(g, lambda a: np.column_stack(t(a[:, 0], a[:, 1]))))


def test_qa_visual_sintetico(tmp_path):
    ox, oy = 500000, 3300000
    orto = tmp_path / "orto"
    orto.mkdir()
    with rasterio.open(
        orto / "a.tif", "w", driver="GTiff", width=800, height=100, count=3, dtype="uint8",
        crs="EPSG:32612", transform=from_origin(ox, oy, 1, 1),
    ) as d:  # fmt: skip
        d.write(np.full((3, 100, 800), 90, "uint8"))
    vial = {
        "nombre_osm": "Calle Test",
        "m2_por_categoria": {"medido": 1000, "inferido": 5, "incierto": 3},
        "geometrias_categorias": {
            "medido": _wgs(box(ox + 10, oy - 60, ox + 700, oy - 40)),
            "inferido": _wgs(box(ox + 710, oy - 60, ox + 760, oy - 40)),
            "excluido": _wgs(box(ox + 10, oy - 80, ox + 700, oy - 70)),
            "incierto": None,
        },
    }
    j = tmp_path / "r.json"
    j.write_text(json.dumps({"vialidades": [vial]}))
    sal = tmp_path / "qa"
    rc = qa.main(["Calle Test", "--json", str(j), "--salida", str(sal), "--ortofotos", str(orto)])
    assert rc == 0
    pngs = sorted(sal.glob("mosaico_*.png"))
    assert len(pngs) == 1  # 800 m + márgenes a 1 m/px cabe en 1500 px
    html = (sal / "index.html").read_text(encoding="utf-8")
    assert "no forma parte del cálculo" in html and "medido" in html
    from PIL import Image

    a = np.array(Image.open(pngs[0]))
    assert ((a == [255, 0, 0]).all(-1)).any() and ((a == [128, 128, 128]).all(-1)).any()


def test_teselas_max_px():
    t = qa.teselas((0, 0, 4000, 100), 1.0)
    assert len(t) == 3 and all(w <= 1500 and h <= 1500 for _, _, w, h in t)

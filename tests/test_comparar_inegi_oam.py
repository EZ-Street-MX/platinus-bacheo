from shapely.geometry import box

from scripts.comparar_inegi_oam import comparar_geometrias, resumen


def test_comparar_en_huella_comun():
    oam = box(0, 0, 100, 10)
    inegi = box(0, 0, 100, 12)
    comun = box(0, 0, 50, 100)  # recorta a la mitad
    r = comparar_geometrias(oam, inegi, comun)
    assert r["m2_oam"] == 500 and r["m2_inegi"] == 600
    assert r["dif_pct"] == 20.0
    assert abs(r["iou"] - 500 / 600) < 1e-3
    assert r["area_comun_m2"] == 5000


def test_sin_area_oam():
    r = comparar_geometrias(box(0, 0, 1, 1), box(0, 0, 1, 1), box(50, 50, 60, 60))
    assert r["dif_pct"] == "" and r["iou"] == ""


def test_resumen():
    r = resumen([{"dif_pct": "-10"}, {"dif_pct": "20"}, {"dif_pct": ""}])
    assert r["n"] == 2 and r["media_abs_pct"] == 15.0

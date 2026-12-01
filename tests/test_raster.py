import numpy as np
import pytest
import rasterio
from rasterio.transform import Affine, from_origin
from shapely.geometry import box

from platinus import raster

X0, Y0 = 500_000.0, 3_220_000.0


def _tif(ruta, crs="EPSG:32612", transform=None, w=100, h=80, count=3, valor=120):
    transform = transform or from_origin(X0, Y0, 1.0, 1.0)
    with rasterio.open(
        ruta, "w", driver="GTiff", height=h, width=w, count=count, dtype="uint8", crs=crs, transform=transform
    ) as dst:
        dst.write(np.full((count, h, w), valor, np.uint8))
    return ruta


def test_abrir_valida(tmp_path):
    o = raster.abrir(_tif(tmp_path / "a.tif"), fuente="s", licencia="CC0")
    assert o.gsd_m == pytest.approx(1.0) and o.crs == "EPSG:32612"
    with pytest.raises(ValueError, match="georreferenciada"):
        f = _tif(tmp_path / "b.tif", crs=None, transform=Affine.identity())
        raster.abrir(f, fuente="s", licencia="x")
    with pytest.raises(ValueError, match="3 bandas"):
        raster.abrir(_tif(tmp_path / "c.tif", count=1), fuente="s", licencia="x")


def test_recortar_utm_y_mascara(tmp_path):
    o = raster.abrir(_tif(tmp_path / "a.tif"), fuente="s", licencia="x")
    zona = box(X0 + 10, Y0 - 50, X0 + 40, Y0 - 20)
    ruta = raster.recortar(o, zona, tmp_path / "r.tif")
    with rasterio.open(ruta) as r:
        assert r.crs.to_string() == "EPSG:32612" and r.nodata == 0
        assert abs(r.transform.a) == pytest.approx(1.0)
        a = r.read()
    assert (a > 0).all(axis=0).sum() == pytest.approx(900, abs=1)


def test_recortar_desde_wgs84(tmp_path):
    from platinus import geo

    lon, lat = geo.punto_a_wgs84(X0, Y0)
    d = 1e-4  # ~ 9-11 m
    o = raster.abrir(
        _tif(tmp_path / "g.tif", crs="EPSG:4326", transform=from_origin(lon, lat, d, d), w=1000, h=1000),
        fuente="s",
        licencia="x",
    )
    assert 8 < o.gsd_m < 12
    zona = box(X0 + 200, Y0 - 800, X0 + 600, Y0 - 300)
    with rasterio.open(raster.recortar(o, zona, tmp_path / "r.tif")) as r:
        assert r.crs.to_string() == "EPSG:32612"
        a = r.read()[0]
        assert abs(r.transform.a) == pytest.approx(o.gsd_m)
    assert (a > 0).sum() * o.gsd_m**2 == pytest.approx(400 * 500, rel=0.05)


def test_teselas_cubren_y_mosaico_exacto(tmp_path):
    ruta = _tif(tmp_path / "a.tif", w=300, h=170)
    cubierto = np.zeros((170, 300), int)
    lista = list(raster.teselas(ruta, tam_px=100, solape_px=20))
    for t in lista:
        v = t.ventana
        cubierto[int(v.row_off) : int(v.row_off + v.height), int(v.col_off) : int(v.col_off + v.width)] += 1
        assert t.array.shape == (int(v.height), int(v.width), 3) and t.array.dtype == np.uint8
    assert cubierto.min() >= 1 and cubierto.max() > 1
    const = np.array([0.1, 0.6, 0.3], np.float32)
    probs = ((t, np.broadcast_to(const[:, None, None], (3, *t.array.shape[:2])).copy()) for t in lista)
    with rasterio.open(raster.mosaico(probs, ruta, tmp_path / "m.tif")) as m:
        out = m.read()
        assert m.count == 3 and m.dtypes[0] == "float32"
    assert np.allclose(out, const[:, None, None], atol=1e-6)


def test_mosaico_pesos_decrecen_al_borde(tmp_path):
    ruta = _tif(tmp_path / "a.tif", w=150, h=100)
    ts = list(raster.teselas(ruta, tam_px=100, solape_px=50))
    # Dos teselas con valores distintos: en el solape domina la que está más lejos de su borde.
    p = [(t, np.full((1, *t.array.shape[:2]), float(i), np.float32)) for i, t in enumerate(ts[:2])]
    with rasterio.open(raster.mosaico(p, ruta, tmp_path / "m.tif")) as m:
        o = m.read(1)
    assert o[50, 10] == 0 and o[50, 140] == 1
    assert 0 < o[50, 60] < 0.5 < o[50, 90] < 1


def _cuadrantes(tmp_path, crs_extra=False):
    rutas = []
    for i, (dx, dy) in enumerate([(0, 0), (50, 0), (0, 40), (50, 40)]):
        tr = from_origin(X0 + dx, Y0 - dy, 1.0, 1.0)
        rutas.append(_tif(tmp_path / f"t{i}.tif", transform=tr, w=50, h=40, valor=50 + i))
    return rutas


def test_mosaico_vrt_cuatro_teselas_area_exacta(tmp_path):
    rutas = _cuadrantes(tmp_path)
    fechas = {"t0.tif": "2025-03-01", "t3.tif": "2026-01-15"}
    o = raster.abrir_conjunto(rutas, tmp_path / "m.vrt", fuente="s", licencia="x", fechas=fechas)
    assert o.fecha == "2025-03-01" and len(o.teselas) == 4 and o.gsd_m == pytest.approx(1.0)
    with rasterio.open(o.ruta) as src:
        assert (src.width, src.height) == (100, 80)
        a = src.read()
    assert a[0, 0, 0] == 50 and a[0, 0, 99] == 51 and a[0, 79, 0] == 52 and a[0, 79, 99] == 53
    zona = box(X0 + 10, Y0 - 70, X0 + 90, Y0 - 10)  # cruza las 4 teselas
    r = raster.recortar(o, zona, tmp_path / "r.tif")
    with rasterio.open(r) as src:
        assert (src.read() > 0).all(axis=0).sum() == 80 * 60


def test_mosaico_hueco_queda_sin_dato(tmp_path):
    rutas = _cuadrantes(tmp_path)[:3]  # falta la esquina inferior derecha
    o = raster.abrir_conjunto(rutas, tmp_path / "m.vrt", fuente="s", licencia="x")
    with rasterio.open(o.ruta) as src:
        assert (src.dataset_mask() > 0).sum() == 3 * 50 * 40


def test_mosaico_reproyecta_crs_distinto(tmp_path):
    from rasterio.warp import transform_bounds

    rutas = _cuadrantes(tmp_path)
    # la cuarta tesela (50-100 x 40-80) re-escrita en WGS84
    x, y = X0 + 50, Y0 - 40
    w84 = transform_bounds("EPSG:32612", "EPSG:4326", x, y - 40, x + 50, y)
    h, w = 40, 50
    tr = from_origin(w84[0], w84[3], (w84[2] - w84[0]) / w, (w84[3] - w84[1]) / h)
    rutas[3] = _tif(tmp_path / "t3.tif", crs="EPSG:4326", transform=tr, w=w, h=h, valor=53)
    o = raster.abrir_conjunto(rutas, tmp_path / "m.vrt", fuente="s", licencia="x")
    assert o.teselas[3]["reproyectada"] and o.teselas[3]["crs_origen"] == "EPSG:4326"
    zona = box(X0 + 55, Y0 - 75, X0 + 95, Y0 - 45)  # interior de la tesela reproyectada
    r = raster.recortar(o, zona, tmp_path / "r.tif")
    with rasterio.open(r) as src:
        assert (src.read() > 0).all(axis=0).sum() == 40 * 30
        assert src.read(1).max() == 53


def test_mosaico_gsd_distinto_falla(tmp_path):
    a = _tif(tmp_path / "a.tif")
    b = _tif(tmp_path / "b.tif", transform=from_origin(X0 + 100, Y0, 0.5, 0.5))
    with pytest.raises(ValueError, match="GSD"):
        raster.abrir_conjunto([a, b], tmp_path / "m.vrt", fuente="s", licencia="x")

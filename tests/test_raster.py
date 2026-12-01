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


def test_mosaico_vrt_cuatro_teselas_sin_copiar_pixeles(tmp_path):
    carpeta = tmp_path / "tes"
    carpeta.mkdir()
    fuentes = [
        _tif(carpeta / f"{i}.tif", w=16, h=16, valor=80 + i,
             transform=from_origin(X0 + x, Y0 - y, 1, 1))
        for i, (x, y) in enumerate(((0, 0), (16, 0), (0, 16), (16, 16)))
    ]
    destino = tmp_path / "mosaico.vrt"
    raster.construir_vrt(fuentes, destino, carpeta_relativa=carpeta.name)
    with rasterio.open(destino) as src:
        assert src.driver == "VRT"
        a = src.read(1)
        assert a.shape == (32, 32)
        assert np.unique(a, return_counts=True)[1].tolist() == [256] * 4
        assert src.dataset_mask().sum() == 32 * 32 * 255


def test_mosaico_vrt_reproyecta_y_deja_huecos(tmp_path):
    from platinus import geo

    carpeta = tmp_path / "tes"
    carpeta.mkdir()
    local = _tif(carpeta / "utm.tif", w=16, h=16)
    lon, lat = geo.punto_a_wgs84(X0 + 30, Y0)
    otro = _tif(carpeta / "wgs.tif", "EPSG:4326", from_origin(lon, lat, .000009, .000009),
                w=16, h=16, valor=200)
    destino = tmp_path / "mosaico.vrt"
    meta = raster.construir_vrt([local, otro], destino, carpeta_relativa=carpeta.name)
    assert meta["teselas"][1]["crs_original"] == "EPSG:4326"
    with rasterio.open(destino) as src:
        a = src.read(1)
        assert src.crs.to_epsg() == 32612
        assert set(np.unique(a)) == {0, 120, 200}
        assert (a == 120).sum() == 256

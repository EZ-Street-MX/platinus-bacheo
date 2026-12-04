import numpy as np
import pytest

from platinus import fuente_mds as f

S = np.arange(0.0, 30.0, 1.0)


def _perfil(ini, fin, alto=8.0):
    h = np.zeros_like(S)
    h[ini:fin] = alto
    return h


def test_edificio_a_12m():
    h = _perfil(12, 20)
    assert f.semiancho_libre(S, h, h > 0) == (12.0, False)


def test_arbol_no_cuenta_si_no_es_edificio():
    h = _perfil(8, 14)
    assert f.semiancho_libre(S, h, np.zeros_like(h, bool)) == (29.0, True)


def test_obstaculo_corto_se_ignora_y_se_mide_el_siguiente():
    h = _perfil(5, 7) + _perfil(18, 25)  # poste 2 m, luego edificio
    assert f.semiancho_libre(S, h, h > 0) == (18.0, False)


def test_bajo_umbral_no_es_obstaculo():
    h = _perfil(10, 20, alto=2.0)  # banqueta/vehículo bajo
    assert f.semiancho_libre(S, h, h > 0)[1] is True


def test_perfil_no_evaluable():
    h = _perfil(0, 10)  # el propio eje ya es «alto»
    assert f.semiancho_libre(S, h, h > 0) is None
    h = np.full_like(S, np.nan)
    assert f.semiancho_libre(S, h, h > 0) is None


def test_altura_con_y_sin_terreno():
    sup = np.array([100.0, 108.0])
    assert f.altura_sobre_terreno(sup, None, 100.0).tolist() == [0.0, 8.0]
    ter = np.array([99.0, np.nan])
    assert f.altura_sobre_terreno(sup, ter, 100.0).tolist() == [1.0, 8.0]


def test_producto_catalogo():
    m = {"key": 1, "titulo": "Modelo digital de elevación de tipo superficie con resolución de 1.5 metros "
         "generado a partir de datos de altimetría del relieve. H12D41d1", "edicion": 2020,
         "formatos": [{"extension": "BIL", "url": {"valor": "/a_b.zip"}},
                      {"extension": "TIF", "url": {"valor": "/a_t.zip"}}]}
    p = f._producto(m)
    assert p["tipo"] == "superficie" and p["hoja"] == "h12d41d1" and p["url"].endswith("/a_t.zip")
    assert f._producto({**m, "titulo": "Ortofoto 1.5 metros H12D41d1"}) is None


def test_superficie_sintetica_con_edificio(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    from rasterio.transform import from_origin

    z = np.full((100, 100), 200.0, "float32")
    z[:, 6:14] += 9.0  # edificio a 9 m (6 px) al este del eje x=500000+0
    ruta = tmp_path / "superficie_x.tif"
    perfil = dict(driver="GTiff", height=100, width=100, count=1, dtype="float32", crs="EPSG:32612",
                  transform=from_origin(500000, 3210000, 1.5, 1.5), nodata=-3.4e38)
    with rasterio.open(ruta, "w", **perfil) as d:
        d.write(z, 1)
    sup = f.Superficie([ruta])
    xs = 500000 + np.arange(0, 30.0, 1.0)
    zs = sup.mds_en(xs, np.full_like(xs, 3209900.0))
    h = f.altura_sobre_terreno(zs, None, float(np.median(zs[:5])))
    assert f.semiancho_libre(xs - xs[0], h, np.ones_like(h, bool))[0] == pytest.approx(9.0, abs=1.6)
    assert np.isnan(sup.mds_en([10.0], [10.0])[0]) and not sup.cubre(10.0, 10.0)

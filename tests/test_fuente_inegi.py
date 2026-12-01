import json

import numpy as np
import pytest
import rasterio

from platinus import config
from platinus import fuente_inegi as fi


@pytest.fixture(autouse=True)
def datos(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)


def _prod(key, tipofoto="Color", res="1", titulo="Ortofoto Digital H12D41d3 Escala 1:10 000"):
    return {"key": key, "titulo": titulo, "clave_carta": "H12D41d3", "resolucion": res, "tipofoto": tipofoto,
            "vuelo": "Ago-2010", "edicion": 2010,
            "formatos": [{"extension": "BIL", "url": {"valor": f"/x/{key}_b.zip"}}]}  # fmt: skip


def test_fecha_vuelo():
    assert fi.fecha_vuelo("Ago-2010") == "2010-08-01"
    assert fi.fecha_vuelo("Sep-2004") == "2004-09-01"
    assert fi.fecha_vuelo(None, 1995) == "1995-01-01"
    assert fi.fecha_vuelo("raro", None) is None


def test_candidato_color_1m_es_medicion_bn_y_20k_contexto():
    c = fi.candidato(_prod("1"), (-110.95, 29.04))
    assert c["clase"] == "medicion" and c["gsd_m"] == 1.0 and c["fecha"] == "2010-08-01"
    assert c["url"].endswith("/x/1_b.zip") and c["licencia"].startswith("INEGI")
    assert fi.candidato(_prod("2", tipofoto="Blanco y Negro"), (0, 0))["clase"] == "contexto"
    assert fi.candidato(_prod("3", res="2"), (0, 0))["clase"] == "contexto"
    assert fi.candidato(_prod("4", titulo="Carta topográfica"), (0, 0)) is None


def test_evaluar_acepta_inegi_1m():
    from platinus import vigia_imagenes as v

    c = fi.candidato(_prod("1"), (-110.95, 29.04))
    assert v._evaluar(c) is None
    assert config.gsd_max("oam") == config.VIGIA_GSD_MAX_M


def test_buscar_pagina_deduplica_y_cachea():
    llamadas = []

    class Falso:
        def json(self, url, *, params=None, cuerpo=None):
            llamadas.append(cuerpo["pag"])
            relleno = [{"key": f"t{i}", "titulo": "Carta"} for i in range(fi.TAM_PAGINA)]
            mapas = relleno if cuerpo["pag"] == 1 else [_prod("A"), _prod("B", tipofoto="Blanco y Negro")]
            return {"success": True, "list": {"mapas": mapas}}

    pts = [(-110.95, 29.04), (-110.91, 29.04)]
    r = fi.buscar_inegi(Falso(), pts)
    assert sorted(c["clave"] for c in r) == ["inegi:A", "inegi:B"]
    assert llamadas == [1, 2, 1, 2]
    fi.buscar_inegi(Falso(), pts)  # segunda vez: de caché
    assert len(llamadas) == 4
    assert len(json.loads((config.DATA_DIR / "inegi_catalogo.json").read_text())) == 2


def test_rejilla_cubre_bbox():
    pts = fi.rejilla((29.0, -111.0, 29.1, -110.9), paso=0.04)
    assert len(pts) == 9 and pts[0] == (-110.98, 29.02)


def test_bil_a_geotiff_georreferencia_y_bandas(tmp_path):
    filas, cols = 4, 5
    rgb = np.arange(filas * 3 * cols, dtype="uint8").reshape(filas, 3, cols)  # BIL: fila, banda, columna
    d = tmp_path / "zip"
    d.mkdir()
    rgb.tofile(d / "h.bil")
    (d / "h.hdr").write_text(f"BYTEORDER I\nLAYOUT BIL\nNROWS {filas}\nNCOLS {cols}\nNBANDS 3\nNBITS 8\n")
    (d / "h.blw").write_text("1.0\n0.0\n0.0\n-1.0\n500000.5\n3210000.5\n")
    out = fi.bil_a_geotiff(d, tmp_path / "o.tif")
    with rasterio.open(out) as src:
        assert src.count == 3 and src.crs.to_epsg() == 32612
        assert src.bounds.left == 500000.0 and src.bounds.top == 3210001.0
        assert src.res == (1.0, 1.0)
        assert np.array_equal(src.read(2), rgb[:, 1, :])


def test_bil_truncado_falla(tmp_path):
    (tmp_path / "h.bil").write_bytes(b"\0" * 10)
    (tmp_path / "h.hdr").write_text("NROWS 4\nNCOLS 5\nNBANDS 3\nNBITS 8\n")
    (tmp_path / "h.blw").write_text("1\n0\n0\n-1\n0.5\n0.5\n")
    with pytest.raises(ValueError):
        fi.bil_a_geotiff(tmp_path, tmp_path / "o.tif")


def _zip_hoja(destino):
    import zipfile

    filas, cols = 8, 8
    with zipfile.ZipFile(destino, "w") as z:
        z.writestr("h.bil", np.full((filas, 3, cols), 90, dtype="uint8").tobytes())
        z.writestr("h.hdr", f"LAYOUT BIL\nNROWS {filas}\nNCOLS {cols}\nNBANDS 3\nNBITS 8\n")
        z.writestr("h.blw", "1.0\n0\n0\n-1.0\n504000.5\n3212000.5\n")


def test_asegurar_vialidad_registra_una_vez(monkeypatch):
    from platinus import ciudad

    monkeypatch.setattr(fi, "puntos_vialidad", lambda nombre, **kw: [(-110.95, 29.04)])

    class Falso:
        descargas = 0

        def json(self, url, *, params=None, cuerpo=None):
            return {"success": True, "list": {"mapas": [_prod("A"), _prod("B", tipofoto="Blanco y Negro")]}}

        def descargar(self, url, destino, max_bytes):
            Falso.descargas += 1
            _zip_hoja(destino)
            return destino.stat().st_size

    r = fi.asegurar_vialidad("X", Falso())
    assert r["registradas"] == ["H12D41d3"] and not r["errores"]
    r2 = fi.asegurar_vialidad("X", Falso())
    assert r2["ya_registradas"] == ["H12D41d3"] and Falso.descargas == 1
    imgs = ciudad.imagenes()
    assert len(imgs) == 1 and imgs[0]["fuente"] == "inegi" and imgs[0]["gsd_m"] == 1.0


def test_campanas_mosaico_vs_multitemporal():
    from platinus import unificada as u

    im = lambda r, f, fe, g: {"ruta": r, "fuente": f, "fecha": fe, "gsd_m": g, "licencia": "x"}  # noqa: E731
    grupo = [im("a", "inegi", "2010-08-01", 1.0), im("b", "inegi", "2010-07-01", 1.0),
             im("c", "oam", "2020-01-01", 0.065), im("d", "inegi", "2004-09-01", 1.0)]  # fmt: skip
    c = u._campanas(grupo)
    assert [[i["ruta"] for i in x] for x in c] == [["c"], ["a", "b"], ["d"]]


def test_cache_merge_y_escritura_atomica():
    ruta = config.DATA_DIR / "inegi_catalogo.json"

    class Falso:
        def json(self, url, *, params=None, cuerpo=None):
            # otro proceso escribe su punto mientras este consulta
            ruta.write_text(json.dumps({"otro|punto": []}), encoding="utf-8")
            return {"success": True, "list": {"mapas": [_prod("A")]}}

    fi.buscar_inegi(Falso(), [(-110.95, 29.04)])
    c = json.loads(ruta.read_text())
    assert set(c) == {"otro|punto", "-110.95000|29.04000"}
    assert not list(config.DATA_DIR.glob("*.tmp"))

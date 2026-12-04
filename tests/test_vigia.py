"""Vigía de imágenes abiertas: STAC/S3 simulados, filtros, idempotencia (sin red)."""

import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from platinus import config
from platinus import vigia_imagenes as v

from .sintetico import X0, Y0

_s, _o, _n, _e = config.BBOX_CIUDAD
BB_O, BB_S, BB_E, BB_N = _o, _s, _e, _n
LIC = "CC-BY-NC-4.0"
DENTRO = [-111.0, 29.0, -110.99, 29.01]
FUERA = [-100.0, 20.0, -99.9, 20.1]


def _item(id_, bbox, gsd, lic, fecha="2024-05-01T00:00:00Z", href="https://x/img.tif"):
    return {
        "id": id_, "bbox": bbox, "properties": {"gsd": gsd, "license": lic, "datetime": fecha,
        "providers": [{"name": "Prov", "description": "a@b.c"}]},
        "assets": {"visual": {"href": href}},
    }  # fmt: skip


class Falso:
    def __init__(self, oam=(), docs=None, s3=""):
        self.oam, self.docs, self.s3 = list(oam), docs or {}, s3
        self.descargas = []

    def json(self, url, *, params=None, cuerpo=None):
        if "hotosm" in url:
            assert cuerpo["bbox"] == [BB_O, BB_S, BB_E, BB_N]
            return {"features": self.oam}
        return self.docs[url]

    def texto(self, url, *, params=None):
        return self.s3

    def descargar(self, url, destino, max_bytes):
        self.descargas.append(url)
        with rasterio.open(
            destino, "w", driver="GTiff", height=20, width=20, count=3, dtype="uint8",
            crs="EPSG:32612", transform=from_origin(X0, Y0, 0.3, 0.3),
        ) as d:  # fmt: skip
            d.write(np.full((3, 20, 20), 100, np.uint8))
        return 1


@pytest.fixture(autouse=True)
def datos(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)


def test_oam_filtra_bbox_gsd_licencia_y_registra():
    f = Falso(oam=[
        _item("ok", DENTRO, 0.1, "CC-BY-4.0"),
        _item("fuera", FUERA, 0.1, "CC-BY-4.0"),
        _item("gruesa", DENTRO, 1.0, "CC-BY-4.0"),
        _item("lic", DENTRO, 0.1, "proprietary"),
        _item("cc0", DENTRO, 0.2, "CC0-1.0"),
    ])  # fmt: skip
    r = v.vigilar(f)
    assert sorted(r["nuevas"]) == ["oam:cc0", "oam:ok"]
    assert len(r["descartadas"]) == 3
    tmp = config.DATA_DIR / "ortofotos"
    regs = [json.loads(p.read_text()) for p in tmp.glob("*.json")]
    assert len(regs) == 2 and all(p.with_suffix(".tif").is_file() for p in tmp.glob("*.json"))
    m = next(x for x in regs if x["origen_id"] == "oam:ok")
    assert m["licencia"] == "CC-BY-4.0" and m["fecha"] == "2024-05-01" and m["huella_wgs84"] == DENTRO
    assert "a@b.c" not in json.dumps(m)  # sin correos de contacto
    assert set(m) >= {"id", "fuente", "licencia", "fecha", "gsd_m", "crs", "atribucion"}


def test_idempotente():
    f = Falso(oam=[_item("ok", DENTRO, 0.1, "CC-BY-4.0")])
    assert v.vigilar(f)["nuevas"] == ["oam:ok"]
    f2 = Falso(oam=[_item("ok", DENTRO, 0.1, "CC-BY-4.0")])
    r = v.vigilar(f2)
    assert r["nuevas"] == [] and r["ya_vistas"] == 1 and f2.descargas == []
    assert len(list((config.DATA_DIR / "ortofotos").glob("*.tif"))) == 1
    assert (
        json.loads((config.DATA_DIR / "vigia.json").read_text())["vistas"]["oam:ok"]["estado"] == "registrada"
    )


def test_maxar_recorre_solo_eventos_en_bbox():
    raiz = v.URL_MAXAR
    base = "https://maxar-opendata.s3.amazonaws.com/events/"
    docs = {
        raiz: {"type": "Catalog", "links": [
            {"rel": "child", "href": "./ev_si/collection.json"},
            {"rel": "child", "href": "./ev_no/collection.json"}]},
        base + "ev_si/collection.json": {"extent": {"spatial": {"bbox": [[-112, 28, -110, 30]]}},
            "links": [{"rel": "item", "href": "./i1.json"}, {"rel": "item", "href": "./i2.json"}]},
        base + "ev_no/collection.json": {"extent": {"spatial": {"bbox": [[10, 10, 11, 11]]}},
            "links": [{"rel": "item", "href": "./nunca.json"}]},
        base + "ev_si/i1.json": {"type": "Feature", **_item("i1", DENTRO, 0.3, LIC, href="./i1.tif")},
        base + "ev_si/i2.json": {"type": "Feature", **_item("i2", FUERA, 0.3, LIC)},
    }  # fmt: skip
    c = v.buscar_maxar(Falso(docs=docs))
    assert [x["clave"] for x in c] == ["maxar:i1"]
    assert c[0]["url"] == base + "ev_si/i1.tif" and v._evaluar(c[0]) is None
    assert v.licencia_aceptada(LIC) and not v.licencia_aceptada("all-rights-reserved")


def test_satellogic_es_contexto_no_medicion():
    ox, oy = 500_000, 3_200_100
    s3 = (f"<R><Prefix>data/tif/zone=12N/region={ox}_{oy}/</Prefix>"
          "<Prefix>data/tif/zone=12N/region=100000_100000/</Prefix></R>")  # fmt: skip
    f = Falso(s3=s3)
    c = v.buscar_satellogic(f)
    assert len(c) == 1 and c[0]["clase"] == "contexto" and c[0]["gsd_m"] == 1.0
    r = v.vigilar(f)
    assert r["contexto"] and not r["nuevas"] and f.descargas == []
    assert not (config.DATA_DIR / "ortofotos").exists()


def test_fuente_caida_no_detiene_las_demas():
    class Roto(Falso):
        def json(self, url, **kw):
            if "hotosm" in url:
                raise OSError("sin red")
            return {"type": "Catalog", "links": []}

    r = v.vigilar(Roto())
    assert r["errores"] and r["nuevas"] == []


def test_registrar_local_no_duplica(tmp_path):
    f = Falso()
    tif = tmp_path / "a.tif"
    f.descargar("u", tif, 1)
    cand = {"origen_id": "oam:abc", "fuente": "OAM", "licencia": "CC-BY-4.0", "fecha": None}
    m = v.registrar_local(tif, cand)
    assert tif.is_file() and "ya_registrada" not in m
    assert v.registrar_local(tif, cand)["ya_registrada"] is True


def test_solo_buscar_excluye_conocidas():
    from platinus import vigia_imagenes as v

    todas = v.buscar_candidatos(v.cliente_simulado())
    claves = {c["clave"] for c in todas["nuevas"]}
    assert claves, "el cliente simulado debe ofrecer al menos una imagen válida"
    resto = v.buscar_candidatos(v.cliente_simulado(), conocidas=claves)
    assert resto["nuevas"] == [] and resto["conocidas"] == len(claves)


def test_inegi_solo_se_cataloga_sin_descarga(monkeypatch):
    cand = {"clave": "inegi:K", "origen_id": "inegi:K", "fuente": "inegi", "licencia": "INEGI-libre-uso",
            "atribucion": "INEGI", "fecha": "2010-08-01", "gsd_m": 1.0, "huella": [-111, 29, -110.9, 29.1],
            "url": "https://x/k.zip", "clase": "medicion", "formato": "zip-bil",
            "hoja": "H12D41d3"}  # fmt: skip
    monkeypatch.setattr(v, "_fuentes", lambda: (("inegi", lambda http: [cand]),))
    monkeypatch.setattr(config, "VIGIA_GSD_MAX_M", 1.0)
    monkeypatch.setitem(config.GSD_MAX_POR_FUENTE, "inegi", 1.0)
    f = Falso()
    r = v.vigilar(f, descargar_inegi=False)
    assert f.descargas == [] and r["nuevas"] == [] and r["catalogadas"] == ["inegi:K"]
    assert v.cargar_estado()["vistas"]["inegi:K"]["estado"] == "catalogada"

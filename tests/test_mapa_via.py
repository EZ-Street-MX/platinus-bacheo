import json

from fastapi.testclient import TestClient

from platinus import api, config, mapa, mapa_via
from platinus.prioritarias import PRIORITARIAS


def _poly(x, w=0.0004):
    return {
        "type": "Polygon",
        "coordinates": [[[x, 29.0], [x + w, 29.0], [x + w, 29.0002], [x, 29.0002], [x, 29.0]]],
    }


def _tramo(x, ancho, n, fecha, extra=None):
    g = {"type": "LineString", "coordinates": [[x, 29.0001], [x + 0.0004, 29.0001]]}
    p = {"ancho_m": ancho, "fecha_mas_reciente": fecha, "n_fotos": n, "modo": "SINTÉTICO", **(extra or {})}
    return {"type": "Feature", "geometry": g, "properties": p}


def _datos(tmp_path):
    """SINTÉTICO: una vía con resultado de motor 2010 y fotos 2023+ (3 tramos, 1 sin foto)."""
    meta = {c: {"modo": "SINTÉTICO", "fuente": "prueba", "fecha": "2010-08-01"} for c in mapa_via.CATEGORIAS}
    v = {
        "m2_por_categoria": {"medido": 100.0, "inferido": 5.0, "estimado": 0.0, "incierto": 7.5},
        "excluido_m2": 3.0,
        "categorias_meta": meta,
        "advertencias": ["aviso del motor"],
        "geometrias_categorias": {
            "medido": _poly(-111.0),
            "excluido": {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "geometry": _poly(-110.999), "properties": {"causa": "sombra"}}
                ],
            },
        },
    }
    mapa.guardar("Boulevard Prueba", {"vialidades": [v]}, "anterior")
    d = tmp_path / "resultados" / "mapillary"
    d.mkdir(parents=True)
    fs = [
        _tramo(-111.0, 8.0, 4, "2024-05-01"),
        _tramo(-110.9996, 10.0, 2, "2025-01-10"),
        _tramo(-110.9992, None, 0, None),
    ]
    (d / "bulevar-prueba.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": fs}))
    cobf = [
        dict(f, properties={k: f["properties"][k] for k in ("n_fotos", "fecha_mas_reciente")}) for f in fs
    ]
    (d / "bulevar-prueba_cobertura.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": cobf})
    )


def _cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.delenv("PLATINUS_MOTOR", raising=False)
    _datos(tmp_path)
    return TestClient(api.app)


def test_mapa_vias_incluye_prioritarias_y_cache(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    vias = c.get("/api/mapa/vias").json()["vias"]
    assert sum(v["prioritaria"] for v in vias) == len(PRIORITARIAS) == 51
    p = next(v for v in vias if v["nombre"] == "Boulevard Prueba")
    assert (
        p["motores"] == ["anterior"] and p["fotos"] == ["imagen"] and p["cobertura"] and not p["prioritaria"]
    )
    assert c.get("/api/mapa/mapillary/vias").json()["vias"] == [
        {"via": "bulevar-prueba", "metodos": ["imagen"]}
    ]


def test_mapa_variante_boulevard_y_cobertura(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    assert (
        c.get("/api/mapa/resultado", params={"nombre": "Bulevar Prueba", "motor": "anterior"}).status_code
        == 200
    )
    assert (
        len(c.get("/api/mapa/mapillary/cobertura", params={"via": "Bulevar Prueba"}).json()["features"]) == 3
    )
    assert c.get("/api/mapa/mapillary/cobertura", params={"via": "Otra"}).status_code == 404


def test_mapa_resumen_via(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    r = c.get("/api/mapa/via/resumen", params={"via": "Boulevard Prueba"}).json()
    m2 = {x["categoria"]: x["m2"] for x in r["categorias"]}
    assert m2 == {"medido": 100.0, "inferido": 5.0, "estimado": 0.0, "incierto": 7.5, "excluido": 3.0}
    assert r["fotos"]["cobertura_pct"] == 66.7 and r["fotos"]["ancho_mediano_fotos_m"] == 9.0
    assert r["fotos"]["fecha_min"] == "2024-05-01" and r["sintetico"]
    adv = " ".join(r["advertencias"])
    assert "desactualizada" in adv and "Sin validación" in adv and "aviso del motor" in adv
    vacio = c.get("/api/mapa/via/resumen", params={"via": "Nada"}).json()
    assert not vacio["hay_resultado"] and "Sin resultado" in vacio["advertencias"][0]


def test_mapa_exportar_kml_y_csv(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    k = c.get("/api/mapa/via/exportar", params={"via": "Boulevard Prueba", "formato": "kml"})
    assert (
        k.status_code == 200
        and "kml" in k.headers["content-type"]
        and "attachment" in k.headers["content-disposition"]
    )
    assert k.text.count("<Polygon>") == 2 and k.text.count("<LineString>") == 2 and "Ancho 8.0 m" in k.text
    assert "SINTÉTICOS" in k.text and "causa: sombra" in k.text
    t = c.get("/api/mapa/via/exportar", params={"via": "Boulevard Prueba", "formato": "csv"}).text
    assert "m2_medido,100.0,m2" in t and "cobertura_pct,66.7" in t
    assert c.get("/api/mapa/via/exportar", params={"via": "Nada"}).status_code == 404
    assert c.get("/api/mapa/via/exportar", params={"via": "x", "formato": "pdf"}).status_code == 422


def test_mapa_ciudad_csv_o_respaldo(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    r = c.get("/api/mapa/ciudad").json()
    assert r["columnas"] and len(r["filas"]) >= 51
    csv = tmp_path / "mapa_resumen.csv"
    csv.write_text("via,medido_m2\nCalle A,10\nCalle B,5\n", encoding="utf-8")
    monkeypatch.setattr(mapa_via, "_RESUMEN_CSV", csv)
    r = c.get("/api/mapa/ciudad").json()
    assert r["columnas"] == ["via", "medido_m2"] and [f["via"] for f in r["filas"]] == ["Calle A", "Calle B"]


def test_rango_oficial_51_vias_con_causas():
    filas = mapa_via.tabla_rango()
    assert len(filas) == 51
    f = next(x for x in filas if x["via"] == "Boulevard Solidaridad")
    assert f["inferior_m2"] < f["superior_m2"] and f["incierto_m2"] > 0
    cs = f["causas_incierto"]
    assert cs and all(a[1] >= b[1] for a, b in zip(cs, cs[1:], strict=False))
    assert mapa_via.rango_de("Boulevard Solidaridad")["inferior_m2"] == f["inferior_m2"]

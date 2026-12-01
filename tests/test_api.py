from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from platinus import api

FAKE = {
    "vialidades": [{"nombre_consultado": "X", "neta_asfalto_m2": 10.0, "segmentos": []}],
    "totales": {"neta_asfalto_m2": 10.0},
}


@pytest.fixture
def client(monkeypatch):
    calls = []

    def fake(nombres, seg_m=100, ancho_carril_m=None, overrides=None):
        calls.append((nombres, seg_m, ancho_carril_m, overrides))
        return FAKE

    monkeypatch.setattr(api, "analyze", fake)
    c = TestClient(api.app)
    c.calls = calls
    return c


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_analyze_ok(client):
    r = client.post(
        "/api/analyze", json={"nombres": [" Bulevar Solidaridad "], "seg_m": 500, "overrides": {"a-1": 8.5}}
    )
    assert r.status_code == 200 and r.json() == FAKE
    assert client.calls[0] == (["Bulevar Solidaridad"], 500, None, {"a-1": 8.5})


@pytest.mark.parametrize(
    "body",
    [
        {"nombres": []},
        {"nombres": ["a"] * 51},
        {"nombres": ["a" * 121]},
        {"nombres": ["a\x00b"]},
        {"nombres": ["  "]},
        {"nombres": ["a"], "seg_m": 250},
        {"nombres": ["a"], "ancho_carril_m": -1},
        {"nombres": ["a"], "overrides": {"s": 0}},
    ],
)
def test_validacion(client, body):
    assert client.post("/api/analyze", json=body).status_code == 422
    assert not client.calls


def test_error_motor(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("overpass caído")

    monkeypatch.setattr(api, "analyze", boom)
    r = client.post("/api/analyze", json={"nombres": ["a"]})
    assert r.status_code == 502 and "overpass" in r.json()["detail"]


def _escribe(res, ruta):
    ruta.write_text("a,b\n1,2\n")


def test_export_formatos(client, monkeypatch):
    monkeypatch.setattr(api, "_find", lambda m, n: _escribe)
    r = client.post("/api/export/csv", json={"nombres": ["x"]})
    assert r.status_code == 200 and b"a,b" in r.content
    assert "attachment" in r.headers["content-disposition"]
    r = client.post("/api/export/geojson", json={"resultado": FAKE})
    assert r.status_code == 200 and len(client.calls) == 1  # resultado dado: no recalcula


def test_export_errores(client, monkeypatch):
    assert client.post("/api/export/pdf", json={"nombres": ["x"]}).status_code == 404
    monkeypatch.setattr(api, "_find", lambda m, n: None)
    assert client.post("/api/export/kml", json={"nombres": ["x"]}).status_code == 501
    monkeypatch.setattr(api, "_find", lambda m, n: lambda r: b"")
    assert client.post("/api/export/csv", json={}).status_code == 422


def test_static_index():
    r = TestClient(api.app).get("/")
    assert r.status_code == 200 and "PLATINUS" in r.text


@pytest.fixture
def ortofoto(tmp_path, monkeypatch):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin

    monkeypatch.setattr(api, "ORTOFOTOS_DIR", tmp_path / "ortofotos")
    ruta = tmp_path / "sintetica.tif"
    with rasterio.open(
        ruta, "w", driver="GTiff", width=16, height=16, count=3, dtype="uint8",
        crs="EPSG:32612", transform=from_origin(500000, 3218000, 0.25, 0.25),
    ) as tif:
        tif.write(np.full((3, 16, 16), 60, dtype="uint8"))
    return ruta.read_bytes()


def subir(client, contenido):
    return client.post(
        "/api/ortofotos",
        files={"archivo": ("../imagen.tif", contenido, "image/tiff")},
        data={"fuente": "Sintética", "licencia": "CC0", "fecha": "2026-12-01"},
    )


def test_ortofoto_and_medicion(client, ortofoto, monkeypatch):
    from platinus import medicion
    from platinus.corridor import ViaNoEncontrada

    assert client.get("/api/ortofotos").json() == []
    r = subir(client, ortofoto)
    assert r.status_code == 201, r.text
    meta = r.json()
    assert meta["gsd_m"] == 0.25 and meta["fecha"] == "2026-12-01"
    assert client.get("/api/ortofotos").json() == [meta]
    assert (api.ORTOFOTOS_DIR / f"{meta['id']}.tif").exists()

    def medir(nombre, orto, modelo):
        assert orto.fuente == "Sintética" and orto.licencia == "CC0" and modelo.nombre == "clasico"
        if nombre == "Sin resultado":
            raise ViaNoEncontrada("Vialidad no encontrada")
        return {"nombre_osm": nombre, "asfalto_m2": 12.0, "desconocido_m2": 5.0}

    monkeypatch.setattr(medicion, "medir", medir)
    r = client.post("/api/medir", json={"nombres": [" X ", "Sin resultado"], "ortofoto_id": meta["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["tipo"] == "medicion_imagen"
    assert r.json()["vialidades"] == [
        {"nombre_consultado": "X", "nombre_osm": "X", "asfalto_m2": 12.0, "desconocido_m2": 5.0},
        {"nombre_consultado": "Sin resultado", "error": "Vialidad no encontrada"},
    ]


def test_ortofoto_invalid(client, ortofoto, monkeypatch):
    assert subir(client, b"not a tiff").status_code == 422
    assert subir(client, b"II*\0bad tiff").status_code == 422
    monkeypatch.setattr(api, "MAX_ORTOFOTO_BYTES", 100)
    assert subir(client, ortofoto).status_code == 413
    assert client.get("/api/ortofotos").json() == []


def test_medicion_errores(client, ortofoto, monkeypatch):
    body = {"nombres": ["X"], "ortofoto_id": "dbee1901-a654-4718-a2cc-5db983582d88"}
    assert client.post("/api/medir", json=body).status_code == 404
    assert client.post("/api/medir", json={**body, "ortofoto_id": "../x"}).status_code == 422
    monkeypatch.setattr(api, "_find", lambda m, n: None)
    assert client.post("/api/medir", json=body).status_code == 501
    assert subir(client, ortofoto).status_code == 501


def test_excel_medicion(client):
    from io import BytesIO

    from openpyxl import load_workbook

    estimacion = {
        "vialidades": [],
        "supuestos": {},
        "totales": dict.fromkeys(
            ("longitud_corredor_m", "superficie_bruta_m2", "compartida_m2", "concreto_m2",
             "neta_asfalto_m2", "no_confirmado_m2", "excluidas_m2"), 0,
        ) | {"rango_neta_m2": [0, 0]},
    }
    medicion = {
        "tipo": "medicion_imagen",
        "vialidades": [{
            "nombre_osm": "X", "asfalto_m2": 12, "desconocido_m2": 3,
            "excluidas_m2": {"banqueta": 2}, "fuente_imagen": "=A1", "licencia_imagen": "CC0",
            "modelo": "clasico", "version": "0.1",
        }],
    }
    r = client.post(
        "/api/export/xlsx",
        json={"resultado": {"estimacion_cartografica": estimacion, "medicion_ia": medicion}},
    )
    assert r.status_code == 200, r.text
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames == ["Estimación cartográfica", "Segmentos", "Medición IA"]
    hoja = wb["Medición IA"]
    valores = {encabezado.value: valor for encabezado, valor in zip(hoja[1], hoja[2], strict=True)}
    assert valores["Asfalto medido (m²)"].value == 12
    assert valores["Desconocido (m²)"].value == 3
    assert valores["Banqueta (m²)"].value == 2
    assert valores["Fuente"].data_type == "s"
    r = client.post("/api/export/xlsx", json={"resultado": medicion})
    assert load_workbook(BytesIO(r.content)).sheetnames == ["Medición IA"]


@pytest.fixture
def solicitud_presupuesto():
    return {
        "vialidades": [
            {"nombre": "Bulevar Prueba", "neta_asfalto_m2": 1000},
            {"nombre": "Calle Prueba", "neta_asfalto_m2": 500},
        ],
        "parametros": {
            "porcentaje_danado": 20, "espesor_cm": 5, "densidad_t_m3": 2,
            "precio_por_tonelada": 100, "precio_por_m2": 8,
            "rendimiento_m2_dia_cuadrilla": 100, "cuadrillas": 2,
        },
        "base": "Estimación cartográfica",
    }


def test_presupuesto_calcula_detalle_y_totales(client, solicitud_presupuesto):
    r = client.post("/api/presupuesto", json=solicitud_presupuesto)
    assert r.status_code == 200, r.text
    programa = r.json()
    assert programa["base"] == "Estimación cartográfica"
    assert programa["vialidades"][0]["superficie_carpeta_m2"] == 1000
    assert programa["totales"] == {
        "superficie_carpeta_m2": 1500, "bacheo_m2": 300, "mezcla_m3": 15,
        "toneladas": 30, "costo_por_tonelada": 3000, "costo_por_m2": 2400, "dias": 2,
    }


@pytest.mark.parametrize(
    "campo,valor",
    [("porcentaje_danado", 101), ("espesor_cm", 0), ("densidad_t_m3", None), ("cuadrillas", True)],
)
def test_presupuesto_invalido(client, solicitud_presupuesto, campo, valor):
    solicitud_presupuesto["parametros"][campo] = valor
    r = client.post("/api/presupuesto", json=solicitud_presupuesto)
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][-1] == campo


@pytest.fixture
def estimacion_sintetica():
    from platinus.pipeline import analyze
    from tests.sintetico import fetch_falso

    return analyze(["Bulevar Prueba"], fetch=fetch_falso)


def test_exporta_excel_con_programa(client, solicitud_presupuesto, estimacion_sintetica):
    from io import BytesIO

    from openpyxl import load_workbook

    r = client.post(
        "/api/export/xlsx",
        json={"resultado": estimacion_sintetica, "presupuesto": solicitud_presupuesto},
    )
    assert r.status_code == 200, r.text
    wb = load_workbook(BytesIO(r.content), read_only=True)
    try:
        assert {"Resumen", "Programa de bacheo"} <= set(wb.sheetnames)
        hoja = wb["Programa de bacheo"]
        assert hoja["B1"].value == "Estimación cartográfica"
        assert hoja["B2"].value == 20
        assert list(hoja.values)[-1] == ("Total", 1500, 300, 15, 30, 3000, 2400, 2)
    finally:
        wb.close()


def test_descarga_kml_valido(client, estimacion_sintetica):
    from xml.etree import ElementTree

    r = client.post("/api/export/kml", json={"resultado": estimacion_sintetica})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/vnd.google-earth.kml+xml"
    assert 'filename="platinus.kml"' in r.headers["content-disposition"]
    kml = "http://www.opengis.net/kml/2.2"
    raiz = ElementTree.fromstring(r.content)
    assert raiz.tag == f"{{{kml}}}kml"
    assert raiz.find(f".//{{{kml}}}Polygon") is not None


def _tesela_bytes(tmp_path, nombre, crs="EPSG:32612", dx=0, dy=0, valor=60):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import transform_bounds

    x, y = 500000 + dx, 3218000 - dy
    if crs == "EPSG:32612":
        tr = from_origin(x, y, 1.0, 1.0)
    else:
        b = transform_bounds("EPSG:32612", crs, x, y - 20, x + 20, y)
        tr = from_origin(b[0], b[3], (b[2] - b[0]) / 20, (b[3] - b[1]) / 20)
    ruta = tmp_path / nombre
    with rasterio.open(
        ruta, "w", driver="GTiff", width=20, height=20, count=3, dtype="uint8", crs=crs, transform=tr
    ) as tif:
        tif.write(np.full((3, 20, 20), valor, dtype="uint8"))
    return ruta.read_bytes()


def _mosaico(client, archivos, **extra):
    return client.post(
        "/api/ortofotos/mosaico",
        files=[("archivos", (n, c, "application/octet-stream")) for n, c in archivos],
        data={"fuente": "IMPLAN", "licencia": "CC0", **extra},
    )


def test_mosaico_zip_cuatro_teselas_y_crs_distinto(client, ortofoto, tmp_path, monkeypatch):
    import io
    import json
    import zipfile

    import rasterio

    cuad = [(0, 0), (20, 0), (0, 20), (20, 20)]
    datos = [
        (f"t{i}.tif", _tesela_bytes(tmp_path, f"t{i}.tif", dx=dx, dy=dy, valor=50 + i,
                                    crs="EPSG:4326" if i == 3 else "EPSG:32612"))
        for i, (dx, dy) in enumerate(cuad)
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, c in datos:
            z.writestr(f"sub/../{n}", c)
    fechas = json.dumps({"t0.tif": "2025-02-01", "t2.tif": "2026-06-30"})
    r = _mosaico(client, [("lote.zip", buf.getvalue())], fechas=fechas)
    assert r.status_code == 201, r.text
    meta = r.json()
    assert len(meta["teselas"]) == 4 and meta["gsd_m"] == 1.0
    assert (meta["fecha_min"], meta["fecha_max"]) == ("2025-02-01", "2026-06-30")
    assert [t["reproyectada"] for t in meta["teselas"]].count(True) == 1
    assert client.get("/api/ortofotos").json() == [meta]
    with rasterio.open(api.ORTOFOTOS_DIR / f"{meta['id']}.tif") as src:
        assert 40 <= src.width <= 42 and 40 <= src.height <= 42
        assert (src.dataset_mask() > 0).sum() >= 40 * 40 - 80  # borde de la tesela reproyectada


def test_mosaico_varios_archivos_y_errores(client, ortofoto, tmp_path, monkeypatch):
    a = ("a.tif", _tesela_bytes(tmp_path, "a.tif"))
    b = ("b.tif", _tesela_bytes(tmp_path, "b.tif", dx=20))
    assert _mosaico(client, [a, b]).status_code == 201
    assert _mosaico(client, [a, a]).status_code == 422  # nombre repetido
    assert _mosaico(client, [("x.tif", b"no tiff")]).status_code == 422
    assert _mosaico(client, [("x.txt", b"hola")]).status_code == 422
    assert _mosaico(client, [("x.zip", b"no zip")]).status_code == 422
    assert _mosaico(client, [a, b], fechas="[1]").status_code == 422
    monkeypatch.setattr(api, "MAX_TESELAS", 1)
    assert _mosaico(client, [a, b]).status_code == 413
    monkeypatch.setattr(api, "MAX_TESELAS", 200)
    monkeypatch.setattr(api, "MAX_MOSAICO_BYTES", 100)
    assert _mosaico(client, [a]).status_code == 413
    assert len(client.get("/api/ortofotos").json()) == 1  # los fallidos no dejan registro


def test_medir_mosaico_expone_metadatos_por_tesela(client, ortofoto, tmp_path, monkeypatch):
    from platinus import medicion

    a = ("a.tif", _tesela_bytes(tmp_path, "a.tif"))
    b = ("b.tif", _tesela_bytes(tmp_path, "b.tif", dx=20))
    mid = _mosaico(client, [a, b], fecha="2026-01-01").json()["id"]

    def medir(nombre, orto, modelo):
        assert len(orto.teselas) == 2 and orto.gsd_m == 1.0
        return {"nombre_osm": nombre, "asfalto_m2": 1.0}

    monkeypatch.setattr(medicion, "medir", medir)
    r = client.post("/api/medir", json={"nombres": ["X"], "ortofoto_id": mid})
    assert r.status_code == 200, r.text
    assert r.json()["ortofoto"]["fecha_min"] == "2026-01-01"


def test_ui_carga_multiple_apunta_al_endpoint_de_mosaico():
    """La UI debe ofrecer carga múltiple/ZIP y usar el campo `archivos` del endpoint de mosaico."""
    web = Path(__file__).resolve().parent.parent / "web"
    html, js = (web / "index.html").read_text(encoding="utf-8"), (web / "app.js").read_text(encoding="utf-8")
    assert 'id="archivoOrtofoto"' in html and "multiple" in html and ".zip" in html
    assert "/api/ortofotos/mosaico" in js and "'archivos'" in js


def test_exportar_contextual_y_presupuesto_directo(client):
    from io import BytesIO

    from openpyxl import load_workbook

    resultado = {"tipo": "medicion_imagen", "vialidades": [{
        "nombre_consultado": "Bulevar Prueba", "asfalto_m2": 70, "asfalto_directo_m2": 50,
        "asfalto_inferido_m2": 20, "asfalto_total_m2": 70, "desglose_inferido_m2": {"por_sombra": 12},
        "incierto_m2": 8, "excluido_m2": 11,
    }]}
    presupuesto = {
        "vialidades": [{"nombre": "Bulevar Prueba", "neta_asfalto_m2": 50}],
        "base": "Medición IA · Solo directo",
        "parametros": {"porcentaje_danado": 20, "espesor_cm": 5, "densidad_t_m3": 2.3},
    }
    resp = client.post("/api/export/xlsx", json={"resultado": resultado, "presupuesto": presupuesto})
    assert resp.status_code == 200, resp.text
    with BytesIO(resp.content) as f:
        wb = load_workbook(f, read_only=True)
        try:
            columnas, fila = list(wb["Medición IA"].values)
            campos = dict(zip(columnas, fila, strict=True))
            assert campos["Directo (m²)"] == 50
            assert campos["Por sombra (m²)"] == 12
            assert campos["Total contextual (m²)"] == 70
            assert wb["Programa de bacheo"]["B1"].value == presupuesto["base"]
        finally:
            wb.close()

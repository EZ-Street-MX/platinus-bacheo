from io import BytesIO

from fastapi.testclient import TestClient
from pypdf import PdfReader

from platinus import api


def test_pdf_proyecto_contiene_tablas_y_fuentes(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "PROYECTOS_DB", tmp_path / "proyectos.sqlite")
    cliente = TestClient(api.app)
    datos = {
        "vialidades": ["Calle Álamo"],
        "result": {"vialidades": [{
            "nombre_consultado": "Calle Álamo", "neta_asfalto_m2": 1900,
            "fuentes": ["OSM, datos al 2026-11-19"], "advertencias": ["Ancho modelado"],
        }], "supuestos": {"ancho_carril_m": 3.1}},
        "medicion": {"vialidades": [{
            "nombre_consultado": "Calle Álamo", "asfalto_m2": 1000,
            "fuente_imagen": "GeoTIFF sintético", "licencia_imagen": "CC0", "fecha_imagen": "2026-11-30",
        }]},
        "presupuesto": {
            "base": "medicion",
            "parametros": {"porcentaje_danado": 20, "espesor_cm": 5, "densidad_t_m3": 2, "cuadrillas": 1},
        },
    }
    alta = cliente.post("/api/proyectos", json={"nombre": "Álamo & norte", "datos": datos})
    assert alta.status_code == 201, alta.text
    ruta = f"/api/proyectos/{alta.json()['id']}"
    r = cliente.get(f"{ruta}/reporte.pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert "attachment" in r.headers["content-disposition"]
    pdf = PdfReader(BytesIO(r.content))
    assert len(pdf.pages) >= 2
    assert "PLATINUS" in pdf.pages[0].extract_text()
    texto = " ".join(page.extract_text() for page in pdf.pages)
    for valor in (
        "PLATINUS", "Álamo & norte", "Estimación cartográfica", "Medición IA", "1,900.00", "1,000.00",
        "Programa de bacheo", "200.00", "GeoTIFF sintético", "CC0", "2026-11-30", "ODbL", "Ancho modelado",
        "3.1",
    ):
        assert valor in texto
    assert cliente.delete(ruta).status_code == 204
    assert cliente.get(f"{ruta}/reporte.pdf").status_code == 404

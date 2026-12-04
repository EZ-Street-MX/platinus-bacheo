import importlib.util
from pathlib import Path

RUTA = Path(__file__).parent.parent / "scripts" / "evaluar_ge.py"
spec = importlib.util.spec_from_file_location("evaluar_ge", RUTA)
eg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eg)

PUNTOS = [{"id": "GE01", "particion": "AJUSTE", "ancho_v8_m": "10.0"},
          {"id": "GE02", "particion": "PRUEBA", "ancho_v8_m": "6.0"}]


def fila(i, a="", fecha="", dud="", nota=""):
    return {"id": i, "via": "x", "lat": "29", "lon": "-111", "ancho_medido_m": a, "fecha_imagen": fecha,
            "dudoso_si_no": dud, "nota": nota}


def test_valida_estructura_y_contenido():
    ok = [fila("GE01", "9.5", "2026-09-23", "no"), fila("GE02", nota="borde tapado")]
    assert eg.validar(eg.CAMPOS, ok, PUNTOS) == []
    malo = [fila("GE01", "abc", "23/09/2026", "x"), fila("GE02")]
    err = eg.validar(eg.CAMPOS[:-1], malo, PUNTOS)
    assert len(err) == 4


def test_ids_en_orden():
    assert eg.validar(eg.CAMPOS, [fila("GE02"), fila("GE01")], PUNTOS)


def test_completa_exige_medida_o_motivo():
    assert not eg.completa([fila("GE01", "9.5", "2026-09-23", "no"), fila("GE02")])
    assert eg.completa([fila("GE01", "9.5", "2026-09-23", "no"), fila("GE02", nota="obra")])


def test_comparar_por_particion_sin_inventar():
    filas = [fila("GE01", "8.0", "2026-09-23", "no"), fila("GE02", nota="no medible")]
    r = {(x["particion"], x["dudosos"]): x for x in eg.comparar(filas, PUNTOS)}
    assert r[("AJUSTE", "incluidos")] == {"particion": "AJUSTE", "dudosos": "incluidos", "n": 1,
                                         "sesgo_m": 2.0, "mae_m": 2.0, "error_rel_pct": 25.0}
    assert r[("PRUEBA", "incluidos")] == {"particion": "PRUEBA", "dudosos": "incluidos", "n": 0}


def test_modo_areas():
    puntos = [{"id": "GT01", "particion": "PRUEBA", "area_v8_m2": "3000"}]
    f = {"id": "GT01", "via": "x", "lat_ini": "29", "lon_ini": "-111", "lat_fin": "29", "lon_fin": "-111",
         "largo_m": "250", "area_medida_m2": "2500", "fecha_imagen": "2026-09-23",
         "dudoso_si_no": "no", "nota": ""}
    assert eg.validar(eg.CAMPOS_TRAMOS, [f], puntos, "areas") == []
    r = eg.comparar([f], puntos, "areas")[2]
    assert r["sesgo_m2"] == 500.0 and r["error_rel_pct"] == 20.0

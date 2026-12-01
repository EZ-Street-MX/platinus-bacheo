from types import SimpleNamespace

from shapely.geometry import box

from platinus import cache_medicion, config, medicion


def test_medicion_reutiliza_y_revalida_archivos_y_modelo(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    orto = SimpleNamespace(
        ruta=tmp_path / "imagen.tif", gsd_m=1, fuente="Prueba", licencia="CC0", fecha=None,
    )
    orto.ruta.write_bytes(b"una imagen")
    modelo = SimpleNamespace(nombre="simulado", version="1")
    poligono = box(0, 0, 3, 3)
    llamadas = []

    def calcular(*args, **kwargs):
        llamadas.append((args, kwargs))
        return {"asfalto_m2": 9, "_poligonos_utm": {1: poligono}}

    monkeypatch.setattr(medicion, "_medir", calcular)
    assert medicion.medir("Calle X", orto, modelo) == {"asfalto_m2": 9}
    segundo = medicion.medir("Calle X", orto, modelo, incluir_utm=True)
    assert segundo["_poligonos_utm"][1].equals(poligono)
    assert len(llamadas) == 1
    orto.ruta.write_bytes(b"otra imagen distinta")
    medicion.medir("Calle X", orto, modelo)
    modelo.version = "2"
    medicion.medir("Calle X", orto, modelo)
    medicion.medir("Calle Y", orto, modelo)
    assert len(llamadas) == 4


def test_correcciones_conservan_clave_por_orden(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    operaciones = [{"tipo": "agregar"}, {"tipo": "eliminar"}]
    assert cache_medicion.ejecutar("correccion-v1", operaciones, lambda: {"m2": 5}) == {"m2": 5}
    assert cache_medicion.ejecutar("correccion-v1", operaciones, lambda: {"m2": 7}) == {"m2": 5}
    assert cache_medicion.ejecutar("correccion-v1", operaciones[::-1], lambda: {"m2": 7}) == {"m2": 7}

import numpy as np
import pytest

from platinus import config, medicion
from platinus.segmentacion import ASFALTO, DESCONOCIDO, VEGETACION
from platinus.segmentador_onnx import SegmentadorONNX


@pytest.fixture
def crear_modelo(tmp_path):
    onnx = pytest.importorskip("onnx")
    pytest.importorskip("onnxruntime")

    def crear(esquema, clase, k):
        h = onnx.helper
        entrada = h.make_tensor_value_info("rgb", onnx.TensorProto.FLOAT, [1, 3, "h", "w"])
        salida = h.make_tensor_value_info("logits", onnx.TensorProto.FLOAT, [1, k, "h", "w"])
        peso = h.make_tensor("w", onnx.TensorProto.FLOAT, [k, 3, 1, 1], [0.0] * k * 3)
        sesgo = h.make_tensor(
            "b", onnx.TensorProto.FLOAT, [k], [10.0 if i == clase else 0.0 for i in range(k)]
        )
        nodo = h.make_node("Conv", ["rgb", "w", "b"], ["logits"])
        grafo = h.make_graph([nodo], "prueba", [entrada], [salida], [peso, sesgo])
        modelo = h.make_model(grafo, ir_version=9, opset_imports=[h.make_opsetid("", 17)])
        h.set_model_props(modelo, {"platinus.clases": esquema, "platinus.version": "prueba-1"})
        ruta = tmp_path / f"{esquema}.onnx"
        onnx.save(modelo, ruta)
        return ruta

    return crear


def test_modelo_cpu_probabilidades_y_config(crear_modelo, monkeypatch):
    ruta = crear_modelo("platinus", ASFALTO, 7)
    monkeypatch.setattr(config, "SEGMENTADOR", "onnx")
    monkeypatch.setattr(config, "RUTA_MODELO_ONNX", ruta)
    seg = medicion.crear_segmentador()
    rgb = np.full((11, 17, 3), 100, dtype=np.uint8)
    rgb[0, 0] = 0
    probs = seg.predecir(rgb, None)
    assert probs.shape == (7, 11, 17)
    assert seg.version == "prueba-1"
    assert probs.argmax(axis=0)[0, 0] == DESCONOCIDO
    assert (probs.argmax(axis=0)[1:] == ASFALTO).all()
    np.testing.assert_allclose(probs.sum(axis=0), 1, atol=1e-6)


@pytest.mark.parametrize(("origen", "contrato"), [(2, VEGETACION), (3, DESCONOCIDO), (4, DESCONOCIDO)])
def test_oem_conserva_ambiguedad(crear_modelo, origen, contrato):
    seg = SegmentadorONNX(crear_modelo("openearthmap", origen, 9))
    rgb = np.full((12, 9, 3), 100, dtype=np.uint8)
    probs, diag = seg.predecir_con_diagnostico(rgb, np.ones(rgb.shape[:2], np.uint8))
    assert (probs.argmax(axis=0) == contrato).all()
    assert "material_pavimento_heuristico" in diag["banderas"]


def test_rasteriza_geojson_wgs84_sobre_ortofoto(tmp_path):
    import json

    import rasterio
    from rasterio.transform import from_origin

    from scripts.entrenar_segmentador import leer

    ruta = tmp_path / "foto.tif"
    with rasterio.open(
        ruta,
        "w",
        driver="GTiff",
        width=8,
        height=8,
        count=3,
        dtype="uint8",
        crs="EPSG:4326",
        transform=from_origin(-111.0, 29.0, 0.001, 0.001),
    ) as tif:
        tif.write(np.full((3, 8, 8), 100, dtype=np.uint8))
    etiquetas = tmp_path / "etiquetas.geojson"
    caja = [[-111, 29], [-110.996, 29], [-110.996, 28.996], [-111, 28.996], [-111, 29]]
    etiquetas.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"clase": ASFALTO},
                        "geometry": {"type": "Polygon", "coordinates": [caja]},
                    }
                ],
            }
        )
    )
    rgb, mascara = leer({"rgb": ruta, "geojson": etiquetas}, "platinus")
    assert rgb.shape == (8, 8, 3)
    assert np.count_nonzero(mascara == ASFALTO) == 16


def test_evaluacion_registra_matriz_iou_y_latencia(tmp_path):
    import json
    from types import SimpleNamespace

    from PIL import Image

    from scripts.evaluar_segmentador import evaluar

    Image.fromarray(np.full((512, 512, 3), 80, dtype=np.uint8)).save(tmp_path / "rgb.png")
    Image.fromarray(np.full((512, 512), 4, dtype=np.uint8)).save(tmp_path / "mask.png")
    manifiesto = tmp_path / "val.jsonl"
    manifiesto.write_text(json.dumps({"rgb": "rgb.png", "mascara": "mask.png"}) + "\n")

    def predecir(imagen):
        probs = np.zeros((9, *imagen.shape[:2]), dtype=np.float32)
        probs[4] = 1
        return probs

    modelo = SimpleNamespace(esquema="openearthmap", version="simulada", probabilidades_origen=predecir)
    met = evaluar(modelo, manifiesto)
    assert met["confusion_filas_reales_columnas_predichas"][4][4] == 512**2
    assert met["iou_por_clase"]["vialidad"] == 1
    assert met["iou_por_clase"]["pavimento"] is None
    assert met["latencia_cpu_512_ms"]["teselas"] == 1

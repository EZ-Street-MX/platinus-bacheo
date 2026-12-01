import json

import numpy as np
import pytest

from platinus import segmentador_onnx
from scripts import entrenar_segmentador as ent
from scripts import evaluar_segmentador as ev


def _imagen():
    r = np.random.default_rng(1)
    base = np.linspace(40, 200, 64, dtype=np.float32)[None, :, None] * np.ones((64, 64, 3), np.float32)
    return np.clip(base + r.normal(0, 3, base.shape), 0, 255).astype(np.uint8)


@pytest.mark.parametrize(
    "fn", [lambda a: ent.ruido_gaussiano(a, 8), lambda a: ent.desenfoque(a, 1.5), lambda a: ent.jpeg(a, 30),
           lambda a: ent.cambio_gsd(a, 2)]
)
def test_degradaciones_conservan_forma_y_cambian_pixeles(fn):
    img = _imagen()
    out = fn(img)
    assert out.shape == img.shape and out.dtype == np.uint8
    assert np.abs(out.astype(int) - img).mean() > 0.1


def test_jpeg_menor_calidad_degrada_mas():
    img = _imagen()
    e = lambda q: np.abs(ent.jpeg(img, q).astype(int) - img).mean()  # noqa: E731
    assert e(30) > e(70)


def test_aumentar_fotometria_determinista_y_mascara_intacta():
    img, m = _imagen(), np.arange(64 * 64).reshape(64, 64) % 7
    a1, m1 = ent.aumentar(img, m, np.random.default_rng(5))
    a2, m2 = ent.aumentar(img, m, np.random.default_rng(5))
    assert a1.shape == img.shape and a1.dtype == np.uint8
    assert (a1 == a2).all() and (m1 == m2).all()
    assert sorted(m1.ravel()) == sorted(m.ravel())
    f = np.random.default_rng(0)
    assert ent.fotometria(img.astype(np.float32), f).dtype == np.float32  # no uint8: sin cambios


def test_proveedores_cpu_por_defecto_y_env(monkeypatch):
    disp = ["CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider"]
    monkeypatch.delenv("PLATINUS_ONNX_PROVIDERS", raising=False)
    assert segmentador_onnx.proveedores(disp) == ["CPUExecutionProvider"]
    monkeypatch.setenv("PLATINUS_ONNX_PROVIDERS", "dml,cuda")
    esperado = ["DmlExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"]
    assert segmentador_onnx.proveedores(disp) == esperado
    assert segmentador_onnx.proveedores(["CPUExecutionProvider"]) == ["CPUExecutionProvider"]


def test_evaluar_acepta_degradacion(tmp_path, monkeypatch):
    rasterio = pytest.importorskip("rasterio")
    kw = {"driver": "GTiff", "height": 64, "width": 64, "dtype": "uint8"}
    img = _imagen()
    with rasterio.open(tmp_path / "a.tif", "w", **kw, count=3) as d:
        d.write(img.transpose(2, 0, 1))
    with rasterio.open(tmp_path / "m.tif", "w", **kw, count=1) as d:
        d.write(np.full((1, 64, 64), 4, np.uint8))
    man = tmp_path / "m.jsonl"
    man.write_text(json.dumps({"rgb": "a.tif", "mascara": "m.tif"}) + "\n")
    vistos = []

    class Falso:
        esquema, version = "platinus", "f"

        def probabilidades_origen(self, rgb):
            vistos.append(rgb.mean())
            p = np.zeros((7, *rgb.shape[:2]), np.float32)
            p[4] = 1
            return p

    ev.evaluar(Falso(), man)
    ev.evaluar(Falso(), man, degradar=lambda a: np.zeros_like(a))
    assert vistos[-1] == 0 and vistos[0] > 0
    assert set(ev.robustez(Falso(), man)) == set(ev.DEGRADACIONES)


def test_dml_device_fijable(monkeypatch):
    disp = ["DmlExecutionProvider", "CPUExecutionProvider"]
    monkeypatch.setenv("PLATINUS_ONNX_PROVIDERS", "dml")
    assert segmentador_onnx.proveedores_ort(disp) == ["DmlExecutionProvider", "CPUExecutionProvider"]
    monkeypatch.setenv("PLATINUS_DML_DEVICE", "1")
    esperado = [("DmlExecutionProvider", {"device_id": 1}), "CPUExecutionProvider"]
    assert segmentador_onnx.proveedores_ort(disp) == esperado
    monkeypatch.setenv("PLATINUS_DML_DEVICE", "x")
    with pytest.raises(ValueError):
        segmentador_onnx.proveedores_ort(disp)
    monkeypatch.setenv("PLATINUS_DML_DEVICE", "1")
    # sin DML: se ignora
    assert segmentador_onnx.proveedores_ort(["CPUExecutionProvider"]) == ["CPUExecutionProvider"]

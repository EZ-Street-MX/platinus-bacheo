from types import SimpleNamespace

import numpy as np

from scripts import autoetiquetar_1m as auto


def test_consenso_ignora_discrepancias_borde_y_nodata():
    c = np.array([[1, 1, 6, 6, 1, 0]], dtype=np.uint8)
    s = np.array([[1, 6, 6, 6, 1, 6]], dtype=np.uint8)
    corredor = np.array([[1, 1, 1, 0, 1, 0]], dtype=bool)
    datos = np.array([[1, 1, 1, 1, 0, 1]], dtype=bool)
    assert auto.autoetiquetas(c, s, corredor, datos).tolist() == [[1, -1, -1, 0, -1, -1]]


def test_entrena_solo_ajuste_y_evalua_solo_evaluacion(tmp_path, monkeypatch):
    ventanas = [
        SimpleNamespace(hoja="aje", particion="ajuste"),
        SimpleNamespace(hoja="eva", particion="evaluacion"),
    ]
    ortos = tmp_path / "ortofotos"
    ortos.mkdir()
    for v in ventanas:
        (ortos / f"{v.hoja}.tif").touch()
    oem = tmp_path / "externos.jsonl"
    oem.write_text('{"rgb":"imagen.tif","mascara":"mascara.tif"}\n')
    monkeypatch.setattr(auto.config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(auto.banco_comun, "cargar_particion", lambda: ventanas)
    vistos = []

    def ajustar(vs, *_):
        vistos.append([v.particion for v in vs])
        return np.array([1.0]), 0.0

    def evaluar(_, vs, __):
        vistos.append([v.particion for v in vs])
        return [{"ventana": "eva"}]

    monkeypatch.setattr(auto, "_entrenar", ajustar)
    monkeypatch.setattr(auto.banco_comun, "evaluar_metodo", evaluar)
    salida = tmp_path / "salida.csv"
    assert auto.main(["--oem", str(oem), "--oem-gsd", "0.5", "--salida", str(salida)]) == 0
    assert vistos == [["ajuste"], ["evaluacion"]]
    assert salida.read_text().splitlines()[1].startswith("eva,")

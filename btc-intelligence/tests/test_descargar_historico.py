import importlib.util
import io
import zipfile
from datetime import date
from pathlib import Path

RUTA = Path(__file__).resolve().parents[1] / "scripts" / "descargar_historico.py"
spec = importlib.util.spec_from_file_location("dh", RUTA)
dh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dh)


def test_parseo_zip_con_y_sin_cabecera():
    csv_txt = ("open_time,open,high,low,close,volume\n"
               "1700000000000,1,2,0.5,1.5,10\n1700000060000,1.5,2,1,1.8,7\n")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("x.csv", csv_txt)
    rows = dh.parsear_zip(b.getvalue())
    assert rows == [(1700000000000, 1.0, 2.0, 0.5, 1.5, 10.0), (1700000060000, 1.5, 2.0, 1.0, 1.8, 7.0)]


def test_ultimos_meses_cruza_anio():
    assert dh.ultimos_meses(3, date(2026, 2, 10)) == ["2025-11", "2025-12", "2026-01"]

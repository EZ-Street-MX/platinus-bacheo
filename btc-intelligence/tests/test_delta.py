import importlib.util
import zipfile
from pathlib import Path

import numpy as np
from btcintel.bars import Bar
from btcintel.research import delta as dl

RUTA = Path(__file__).resolve().parents[1] / "scripts" / "descargar_aggtrades.py"
spec = importlib.util.spec_from_file_location("da", RUTA)
da = importlib.util.module_from_spec(spec)
spec.loader.exec_module(da)

T0 = 1_700_000_000_000 // 86_400_000 * 86_400_000
CSV = ("agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker\n"
       f"1,100,2,1,1,{T0 + 1000},false\n"
       f"2,102,1,2,2,{T0 + 2000},true\n"
       f"3,110,4,3,3,{T0 + 60000 + 5},true\n")


def _zip(tmp_path):
    p = tmp_path / "x.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("x.csv", CSV)
    return p


def test_agregado_por_minuto(tmp_path):
    r = da.procesar_zip(_zip(tmp_path), T0)
    assert r["buy_vol"][0] == 2 and r["sell_vol"][0] == 1 and r["delta"][0] == 1
    assert r["sell_vol"][1] == 4 and r["delta"][1] == -4 and r["n_trades"][:2].tolist() == [2, 1]
    assert abs(r["vwap"][0] - (200 + 102) / 3) < 1e-9 and np.isnan(r["vwap"][2])
    assert len(r["t"]) == 1440 and r["t"][1] - r["t"][0] == 60000


def test_checksum(tmp_path):
    import hashlib
    p = _zip(tmp_path)
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    assert da.verificar_checksum(p, f"{h}  x.zip") and not da.verificar_checksum(p, "0" * 64 + " x.zip")


def test_load_align_comparar(tmp_path):
    r = da.procesar_zip(_zip(tmp_path), T0)
    np.savez_compressed(tmp_path / "2023-11.npz", **{c: r[c] for c in da.COLS})
    d = dl.load_delta(["2023-11"], dir=tmp_path)
    datos = [(3, 2), (4, 0), (0, 0), (5, 1)]
    bars = [Bar(T0 + k * 60000, 1, 1, 1, 1, v, bv) for k, (v, bv) in enumerate(datos)]
    a = dl.align(bars, d)
    assert a["delta_real"][:2].tolist() == [1, -4] and a["delta_aprox"][:2].tolist() == [1, -4]
    c = dl.comparar(a)
    assert c["n"] == 4
    assert c["acuerdo_signo"] >= 0.5

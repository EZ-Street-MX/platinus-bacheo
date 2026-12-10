"""Marca de versión del ajuste (modelos.py), primer_paso en el autotrain semanal y estado en snapshot["automejora"]. Sin red."""
from __future__ import annotations

import json
import time

import numpy as np
import pytest
from btcintel import autotrain as at
from btcintel import modelos as md
from btcintel import primer_paso as pp
from btcintel import rangecast as rc

from test_autotrain import _synth


def _w(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj))


def _rc(generado, fit=None):
    o = {"usar": True, "generado": generado, "simbolos": {"BTCUSDT": {}}}
    if fit is not None:
        o["fit_version"] = fit
    return o


def test_validados_llevan_la_marca_actual():
    for modelo, nombre in md.ARCHIVO.items():
        assert md.fit_version(md.leer(md.VALIDADOS / nombre)) >= md.FIT_VERSION[modelo], modelo
    assert md.FIT_VERSION["rango"] == rc.FIT_VERSION == 2


def test_local_sin_version_o_mas_viejo_se_ignora_y_pide_reentreno(tmp_path):
    val = tmp_path / "val"
    _w(val / "rangecast.json", _rc(2000, 2))
    _w(tmp_path / "data" / "rangecast.json", _rc(3000))                    # ajuste viejo (smear inflado) aunque sea más nuevo
    m, fuente, why = md.elegir("rango", tmp_path, val)
    assert fuente == "validado" and m["generado"] == 2000 and "obsoleto" in why
    st = json.loads((tmp_path / "data" / "automejora.json").read_text())
    assert "rango" in st["reentreno"] and st["proximo_ts"] <= time.time()
    _w(tmp_path / "data" / "rangecast.json", _rc(1000, 2))                 # versión actual pero anterior al validado
    assert md.elegir("rango", tmp_path, val)[1] == "validado"
    _w(tmp_path / "data" / "rangecast.json", _rc(2500, 2))                 # versión actual y más nuevo: manda data/
    m, fuente, _ = md.elegir("rango", tmp_path, val)
    assert fuente == "data" and m["generado"] == 2500


def test_semaforo_y_primer_paso_sin_marca_valen_como_v1(tmp_path):
    val = tmp_path / "val"
    for n in ("semaforo", "primer_paso"):
        _w(val / f"{n}.json", {"fecha": "2026-12-09", "simbolos": {"BTCUSDT": {}}})
        _w(tmp_path / "data" / f"{n}.json", {"fecha": "2026-12-10", "simbolos": {"BTCUSDT": {}, "X": {}}})
        assert md.elegir(n, tmp_path, val)[1] == ("data" if md.FIT_VERSION[n] == 1 else "validado")   # primer_paso v2: sin marca = obsoleto
        _w(tmp_path / "data" / f"{n}.json", {"fecha": "2026-12-01", "simbolos": {"BTCUSDT": {}, "X": {}}})
        assert md.elegir(n, tmp_path, val)[1] == "validado"


def test_primer_paso_cargar_prioriza_data_solo_si_valido(tmp_path, monkeypatch):
    monkeypatch.setattr(md, "ROOT", tmp_path)
    pp._CACHE.clear()
    assert pp.cargar()["fecha"] == md.leer(md.VALIDADOS / "primer_paso.json")["fecha"]       # sin local: validado
    loc = md.leer(md.VALIDADOS / "primer_paso.json") | {"fecha": "2999-01-01", "marca": "local"}
    _w(tmp_path / "data" / "primer_paso.json", loc)
    pp._CACHE.clear()
    assert pp.cargar()["marca"] == "local"
    _w(tmp_path / "data" / "primer_paso.json", loc | {"fit_version": 0})
    pp._CACHE.clear()
    assert "marca" not in pp.cargar()
    pp._CACHE.clear()


def test_decidir_primer_paso():
    c = {"brier": 0.200, "err_pp": 1.0, "n_dias": 28}
    v = {"brier": 0.200, "err_pp": 1.0, "n_dias": 28}
    assert at.decidir_primer_paso(c, v, {"d_brier": (-0.002, 0.001)})[0]
    assert not at.decidir_primer_paso(c, v, {"d_brier": (0.0005, 0.002)})[0]              # significativamente peor
    assert not at.decidir_primer_paso(c | {"err_pp": 3.5}, v, {"d_brier": (-0.002, 0.001)})[0]
    assert not at.decidir_primer_paso(c | {"n_dias": 5}, v, None)[0]
    assert not at.decidir_primer_paso(c, v, None, (c | {"brier": 0.21}, {"brier": 0.200}))[0]   # ancla
    assert at.decidir_primer_paso(c, None, None, (c, {"brier": 0.200}))[0]                  # vigente vio el holdout: decide el ancla


@pytest.fixture(scope="module")
def serie():
    return _synth(60 * 24 * 130, seed=3)


def test_primer_paso_instala_lo_evaluado_y_vigila(tmp_path, serie):
    a = serie
    d = at.Dirs(tmp_path, tmp_path / "val")
    d.data.mkdir()
    hold = int(a["t"][-1]) - 21 * 86_400_000
    r = at._entrenar_primer_paso(d, {"BTCUSDT": a}, hold, 1_800_000_000.0, inicio_dias=30)
    assert r["reemplazado"], r["motivo"]
    inst = json.loads(d.archivo["primer_paso"].read_text())
    assert inst["fit_version"] == md.FIT_VERSION["primer_paso"] and inst["autotrain"]["vigilar"] and inst["autotrain"]["entrenado_hasta_ms"] < hold
    h = inst["simbolos"]["BTCUSDT"]["H"]["60"]
    assert h["fiab_holdout"]["max_err_pp"] < 3.0 and "tercil_sigma_0" in h["err_estratos_holdout_pp"] and inst["simbolos"]["BTCUSDT"]["har"]["60"]["h"] == 12
    # lo instalado es lo evaluado: el mismo brier del holdout guardado se reproduce evaluando la tabla instalada
    from btcintel.research import primer_paso_bt as ppb
    _, org = ppb.origenes(a, hold)
    ms = ppb.muestras_tabla(a, org, inst["simbolos"]["BTCUSDT"], 60)
    assert abs(float(ms["bo"].mean()) - h["brier_holdout"]) < 1e-4
    # carga con la regla común: data/ válido manda
    assert at.vigente(d, "primer_paso")["autotrain"]["version"] == r["version"]
    # 2.º ciclo con holdout más nuevo: ahora hay vigente que no lo vio => IC
    r2 = at._entrenar_primer_paso(d, {"BTCUSDT": a}, hold + 3 * 86_400_000, 1_800_100_000.0, inicio_dias=30)
    assert r2["detalle"]["BTCUSDT 60"]["vigente_vio_holdout"] is False and r2["detalle"]["BTCUSDT 60"]["ic95"]
    # vigilancia en vivo: pocos días => pendiente; peor que el anterior => rollback automático
    inst = json.loads(d.archivo["primer_paso"].read_text())
    if not at.versiones(d, "primer_paso"):
        pytest.skip("segundo ciclo no reemplazó")
    inst["autotrain"]["datos_hasta_ms"] = int(a["t"][-1]) - 2 * 86_400_000
    d.archivo["primer_paso"].write_text(json.dumps(inst))
    assert at.vigilar_en_vivo(d, {"BTCUSDT": a}, {}, B=40)["primer_paso"]["estado"] == "pendiente"


def test_rollback_automatico_primer_paso(tmp_path, serie):
    a = serie
    d = at.Dirs(tmp_path, tmp_path / "val")
    d.data.mkdir()
    hold = int(a["t"][-1]) - 21 * 86_400_000
    assert at._entrenar_primer_paso(d, {"BTCUSDT": a}, hold, 1_800_000_000.0, inicio_dias=30)["reemplazado"]
    bueno = json.loads(d.archivo["primer_paso"].read_text())
    at.archivar(d, "primer_paso", 1_800_000_001)                                           # anterior = bueno
    malo = json.loads(json.dumps(bueno))
    for ent in malo["simbolos"]["BTCUSDT"]["H"].values():                                  # instalado: probabilidades degradadas
        ent["p"] = (1 - np.asarray(ent["p"])).tolist()
    malo["autotrain"] = {"vigilar": True, "datos_hasta_ms": int(a["t"][-1]) - 20 * 86_400_000, "actualizados": ["BTCUSDT 15", "BTCUSDT 60", "BTCUSDT 240"]}
    d.archivo["primer_paso"].write_text(json.dumps(malo))
    st: dict = {}
    out = at.vigilar_en_vivo(d, {"BTCUSDT": a}, st, B=60)
    assert out["primer_paso"]["estado"] == "rollback"
    assert json.loads(d.archivo["primer_paso"].read_text())["simbolos"]["BTCUSDT"]["H"]["60"]["p"] == bueno["simbolos"]["BTCUSDT"]["H"]["60"]["p"]


def test_vista_expone_los_tres_modelos(tmp_path):
    d = at.Dirs(tmp_path, md.VALIDADOS)
    _w(d.archivo["rango"], _rc(1, None))                                                   # local obsoleto
    v = at.vista(d)
    assert set(v["modelos"]) == {"semaforo", "rango", "primer_paso"}
    r = v["modelos"]["rango"]
    assert r["fuente"] == "validado" and r["fit_version"] == 2 and r["local_ignorado"] and "ultima_decision" in r and r["fecha"]
    assert v["modelos"]["primer_paso"]["fuente"] == "validado"


def test_reentreno_pedido_por_calibracion_en_vivo_con_limite_24h(tmp_path):
    apr = {"reentreno": {"pedir": True, "modelos": ["primer_paso", "semaforo"]}}
    assert md.pedir_desde_aprendizaje({"reentreno": {"pedir": False, "modelos": ["semaforo"]}}, tmp_path) == []
    assert md.pedir_desde_aprendizaje(apr, tmp_path) == ["primer_paso", "semaforo"]
    p = tmp_path / "data" / "automejora.json"
    st = json.loads(p.read_text())
    assert set(st["reentreno"]) == {"primer_paso", "semaforo"} and st["proximo_ts"] <= time.time()
    assert md.pedir_desde_aprendizaje(apr, tmp_path) == []                       # ya pedido
    st.pop("reentreno")                                                          # ciclo cumplido
    p.write_text(json.dumps(st))
    assert md.pedir_desde_aprendizaje(apr, tmp_path) == []                       # < 24 h: sin bucle
    assert md.pedir_reentreno("semaforo", "x", tmp_path, ahora=time.time() + 25 * 3600)

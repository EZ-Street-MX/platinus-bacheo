"""Auto-mejora segura: offline, datos sintéticos. Nada de red."""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import date

import numpy as np
import pytest
from btcintel import autotrain as at


def _zip(rows: list[str], name="x.csv") -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, "\n".join(rows))
    return b.getvalue()


def _fila(t, c):
    return f"{t},{c},{c + 1},{c - 1},{c},1.0,{t + 59999},1.0,1,0.5,0.5,0"


class FakeNet:
    def __init__(self, existentes: set[str], caido=False, mal_checksum=False):
        self.existentes, self.caido, self.mal, self.pedidos = existentes, caido, mal_checksum, []

    def __call__(self, url):
        self.pedidos.append(url)
        if self.caido:
            raise at.SinRed("sin red")
        base = url.removesuffix(".CHECKSUM")
        if base.rsplit("/", 1)[1] not in self.existentes:
            return None
        data = _zip([_fila(1_700_000_000_000, 100)])
        if url.endswith(".CHECKSUM"):
            h = "0" * 64 if self.mal else hashlib.sha256(data).hexdigest()
            return f"{h}  {base.rsplit('/', 1)[1]}\n".encode()
        return data


def _synth(n_min: int, seed=0, t0=1_700_000_000_000 // 60_000 * 60_000) -> dict:
    rng = np.random.default_rng(seed)
    vol = np.exp(np.cumsum(rng.normal(0, 0.02, n_min)) * 0.1 + 0.5 * np.sin(np.arange(n_min) / 1440 * 2 * np.pi))
    r = rng.normal(0, 0.0004, n_min) * vol / vol.mean()
    c = 30000 * np.exp(np.cumsum(r))
    o = np.r_[c[0], c[:-1]]
    sp = np.abs(rng.normal(0, 0.0003, n_min)) * c * vol / vol.mean()
    return {"t": t0 + np.arange(n_min, dtype="int64") * 60_000, "o": o, "h": np.maximum(o, c) + sp, "l": np.minimum(o, c) - sp,
            "c": c, "v": rng.uniform(1, 10, n_min) * vol, "bv": rng.uniform(0.5, 5, n_min) * vol}


def test_sincronizar_descarga_verifica_y_es_reanudable(tmp_path):
    d = at.Dirs(tmp_path, tmp_path / "val")
    d.mensual.mkdir(parents=True)
    (d.mensual / "BTCUSDT-1m-2026-09.zip").write_bytes(b"x")
    net = FakeNet({"BTCUSDT-1m-2026-10.zip", "BTCUSDT-1m-2026-11.zip", "BTCUSDT-1m-2026-12-01.zip", "BTCUSDT-1m-2026-12-02.zip"})
    rep = at.sincronizar(d, ("BTCUSDT",), date(2026, 12, 5), net)
    assert not rep["sin_red"] and not rep["fallos"]
    assert (d.mensual / "BTCUSDT-1m-2026-11.zip").exists() and (d.diario / "BTCUSDT-1m-2026-12-02.zip").exists()
    assert not (d.diario / "BTCUSDT-1m-2026-12-03.zip").exists()          # aún no publicado: para
    n = len(net.pedidos)
    at.sincronizar(d, ("BTCUSDT",), date(2026, 12, 5), net)               # segunda vez: no vuelve a bajar lo que ya está
    assert not any(u.endswith("2026-11.zip") for u in net.pedidos[n:])
    assert not list(d.mensual.glob("*.part"))


def test_checksum_malo_no_se_guarda(tmp_path):
    d = at.Dirs(tmp_path, tmp_path / "val")
    rep = at.sincronizar(d, ("BTCUSDT",), date(2026, 12, 5), FakeNet({"BTCUSDT-1m-2026-11.zip"}, mal_checksum=True))
    assert rep["fallos"] and not (d.mensual / "BTCUSDT-1m-2026-11.zip").exists()


def test_sin_red_no_rompe_nada(tmp_path):
    d = at.Dirs(tmp_path, tmp_path / "val")
    d.data.mkdir()
    d.archivo["semaforo"].write_text(json.dumps({"simbolos": {"BTCUSDT": {}}, "fecha": "2026-01-01"}))
    antes = d.archivo["semaforo"].read_text()
    st = at.ciclo(d, ("BTCUSDT",), fetch=FakeNet(set(), caido=True), ahora=1_800_000_000.0)
    assert st["estado"] in ("sin red", "error")
    assert st["proximo_ts"] == pytest.approx(1_800_000_000.0 + at.REINTENTO_S)    # reintenta luego
    assert d.archivo["semaforo"].read_text() == antes and not d.hist.exists()
    assert at.vista(d)["estado"] in ("sin red", "error")


def test_decidir_semaforo_reemplaza_si_igual_o_mejora_y_conserva_si_empeora():
    vig = {"n": 5000, "auc": 0.85, "brier": 0.12}
    assert at.decidir_semaforo({"n": 5000, "auc": 0.85, "brier": 0.12}, vig)[0]                  # igual
    assert at.decidir_semaforo({"n": 5000, "auc": 0.86, "brier": 0.11}, vig)[0]                  # mejor
    assert at.decidir_semaforo({"n": 5000, "auc": 0.847, "brier": 0.123}, vig)[0]                # dentro de tolerancia
    assert not at.decidir_semaforo({"n": 5000, "auc": 0.84, "brier": 0.12}, vig)[0]              # AUC peor
    assert not at.decidir_semaforo({"n": 5000, "auc": 0.86, "brier": 0.13}, vig)[0]              # Brier peor
    assert not at.decidir_semaforo({"n": 100, "auc": 0.9, "brier": 0.1}, vig)[0]                 # holdout chico
    assert not at.decidir_semaforo(None, vig)[0]


def test_decidir_rango():
    vig = {"n": 600, "pinball": 0.001, "pinball_cierre": 0.002, "cob_max": 0.79, "cob_min": 0.80}
    ok = {**vig}
    assert at.decidir_rango(ok, vig, True)[0]
    assert not at.decidir_rango(ok, vig, False)[0]                                               # no valida walk-forward
    assert not at.decidir_rango({**vig, "pinball": 0.0012}, vig, True)[0]
    assert not at.decidir_rango({**vig, "cob_min": 0.62}, vig, True)[0]
    assert at.decidir_rango(ok, None, True)[0]


def test_historial_maximo_y_rollback(tmp_path):
    d = at.Dirs(tmp_path, tmp_path / "val")
    d.data.mkdir()
    for i in range(9):
        d.archivo["rango"].write_text(json.dumps({"simbolos": {"X": {}}, "i": i}))
        at.archivar(d, "rango", 1_800_000_000 + i)
    assert len(at.versiones(d, "rango")) == at.MAX_HIST
    d.archivo["rango"].write_text(json.dumps({"simbolos": {"X": {}}, "i": 99}))
    at.rollback(d, "rango")
    assert json.loads(d.archivo["rango"].read_text())["i"] == 8                                   # la última archivada
    assert len(at.versiones(d, "rango")) == at.MAX_HIST - 1
    for _ in range(at.MAX_HIST):
        at.rollback(d, "rango")
    at.rollback(d, "rango")                                                                       # sin historial: vuelve al versionado
    assert not d.archivo["rango"].exists()


def test_semaforo_sintetico_reemplaza_y_conserva(tmp_path, monkeypatch):
    from btcintel.ml import corto
    d = at.Dirs(tmp_path, tmp_path / "val")
    d.data.mkdir()
    a = _synth(60 * 24 * 130)
    monkeypatch.setattr(at, "MESES_SEM", 3)
    monkeypatch.setattr(at, "MIN_N_SEM", 500)
    orig = corto.semaforo
    monkeypatch.setattr(corto, "semaforo", lambda syms, months=12, **kw: orig(syms, months=3, cal_months=1, **kw))
    hold = int(a["t"][-1]) - 21 * 86_400_000
    # 1) sin vigente (ni repo): el candidato queda
    r1 = at._entrenar_semaforo(d, {"BTCUSDT": a}, hold, 1_800_000_000.0)
    assert r1["reemplazado"] and d.archivo["semaforo"].exists() and r1["auc_holdout"] > 0.5
    # 2) vigente = el mismo tipo de modelo: igual => reemplaza (archiva el anterior)
    r2 = at._entrenar_semaforo(d, {"BTCUSDT": a}, hold, 1_800_000_100.0)
    assert r2["reemplazado"] and len(at.versiones(d, "semaforo")) == 1
    # 3) candidato peor que el vigente => se conserva el vigente sin tocar el archivo
    antes = d.archivo["semaforo"].read_text()

    def peor(syms, months=3, **kw):
        res = orig(syms, months=3, cal_months=1, **kw)
        for m in res["simbolos"].values():
            m["logit"]["w"] = [0.0] * len(m["logit"]["w"])
            m["iso"] = {"x": [0.0, 1.0], "y": [0.5, 0.5]}
        return res
    monkeypatch.setattr(corto, "semaforo", peor)
    r3 = at._entrenar_semaforo(d, {"BTCUSDT": a}, hold, 1_800_000_200.0)
    assert not r3["reemplazado"] and d.archivo["semaforo"].read_text() == antes
    # 4) rollback restaura la versión archivada
    at.rollback(d, "semaforo")
    assert d.archivo["semaforo"].exists() and not at.versiones(d, "semaforo")


def test_vista_y_activacion(tmp_path, monkeypatch):
    d = at.Dirs(tmp_path, tmp_path / "val")
    v = at.vista(d)
    assert set(v) >= {"ultimo", "proximo", "modelos", "estado"} and set(v["modelos"]) == {"semaforo", "rango"}
    assert at.vista(d, activo=False)["estado"] == "apagado" and at.vista(d, entrenando=True)["estado"] == "entrenando"
    monkeypatch.setenv("BTCI_AUTOTRAIN", "0")
    assert not at.activo("real")
    monkeypatch.setenv("BTCI_AUTOTRAIN", "1")
    assert at.activo("real") and not at.activo("sim")
    t = at.AutoTrainer(d, mode="real")
    assert t.toca()                                    # nunca corrió: toca al arrancar
    st = {"proximo_ts": 2_000_000_000.0}
    at._escribir(d.estado, st)
    assert not t.toca(1_900_000_000.0) and t.toca(2_000_000_001.0)


def test_api_automejora_sim_apagado_y_solo_localhost(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "s.sqlite"))
    from fastapi.testclient import TestClient

    from btcintel.config import Settings
    from btcintel.server import create_app
    with TestClient(create_app(Settings()), base_url="http://localhost", client=("127.0.0.1", 5000)) as c:
        assert c.get("/api/automejora").json()["estado"] == "apagado"
        assert c.get("/api/snapshot").json()["automejora"]["estado"] == "apagado"
        r = c.post("/api/automejora/ahora")
        assert r.status_code == 200 and r.json()["ok"] is False                 # sim: desactivado
        assert TestClient(c.app, base_url="http://example.com").post("/api/automejora/ahora").status_code in (401, 403)

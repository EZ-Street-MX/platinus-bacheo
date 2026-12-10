"""Auto-mejora segura (docs/research/automejora.md): cada ~semana descarga klines 1m nuevos de data.binance.vision, reentrena
semáforo y rangecast con ventana móvil y SOLO reemplaza data/semaforo.json / data/rangecast.json si el candidato no empeora
en un holdout reciente (últimas 4 semanas) que el candidato no vio. Nunca toca btcintel/validated/ (modelo versionado).
Se instala EXACTAMENTE el candidato evaluado (ajustado con datos < holdout); vigente y candidato se comparan con IC por bootstrap
de bloques (día), anclados al modelo validado; rollback automático si el instalado empeora en vivo (docs/research/automejora.md).
Historial en data/models_hist/<modelo>/ (máx 6) y rollback. Sin red o error: registra y reintenta. BTCI_AUTOTRAIN=0 lo apaga.

CLI: python -m btcintel.autotrain [--ciclo] [--forzar] [--rollback semaforo|rangecast]
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .config import ROOT
from .modelos import FIT_VERSION, fit_version, local_valido, ts_modelo

log = logging.getLogger("btcintel.autotrain")

VISION = "https://data.binance.vision/data/futures/um"
SYMBOLS = ("BTCUSDT", "ETHUSDT")
MODELOS = ("semaforo", "rango", "primer_paso")
SEMANA_S = 7 * 86400
REINTENTO_S = 6 * 3600
EDAD_MAX_DIAS = 35               # modelo más viejo => entrenar al arrancar
HOLDOUT_DIAS = 28
MESES_SEM = 12                   # ventana del semáforo (igual que corto.semaforo)
MESES_RANGO = 36                 # ventana del rangecast (≥ START_MONTHS=18 de range_bt + holdout)
MAX_HIST = 6
MIN_LIBRE_B = 1_500_000_000      # no descarga con < 1,5 GB libres
# Tolerancias de aceptación (el candidato "no empeora" si todo se cumple en el holdout):
TOL_AUC = 0.005                  # semáforo: AUC_cand >= AUC_vig - 0.005
TOL_BRIER = 0.005                # semáforo: Brier calibrado cand <= vig + 0.005 (absoluto)
MIN_N_SEM = 2000                 # orígenes mínimos del holdout (semáforo)
TOL_PIN = 0.01                   # rango: pinball (extremos y cierre) cand <= vig * 1.01
TOL_COB = 0.02                   # rango: |cobertura-0.80| cand <= vig + 0.02 ...
COB_MAX = 0.08                   # ... y nunca > 0.08
MIN_N_RANGO = 300
# Gate con IC (bootstrap de bloques por día): reemplaza solo si el candidato NO es peor con significancia
BOOT_B = 300                     # remuestreos
MIN_DIAS_RANGO = 14              # días distintos mínimos del holdout para que el IC valga (a 24h hay ~27 muestras independientes)
TOL_ANCLA_AUC = 0.01             # ancla: AUC_cand >= AUC_validado - 0.01 (tolerancia TOTAL, no por semana: sin trinquete)
TOL_ANCLA_BRIER = 0.01
TOL_ANCLA_PIN = 0.03             # rango: pinball_cand <= validado x 1.03
TOL_ANCLA_COB = 0.05             # rango: |cob-0.8| cand <= validado + 0.05
ANCLA_MIN_DIAS = 7               # ventana ciega mínima para el ancla (el validado pudo ver parte del holdout)
VIVO_MIN_DIAS = 7                # datos posteriores a la instalación para vigilar en vivo
VIVO_CONFIRMA_DIAS = 21          # tras estos días sin empeorar significativamente se deja de vigilar


class SinRed(Exception):
    pass


class Dirs:
    """Rutas; `root` configurable para tests."""

    def __init__(self, root: Path | None = None, validated: Path | None = None):
        self.root = Path(root or ROOT)
        self.data = self.root / "data"
        self.mensual = self.data / "hist" / "klines" / "1m"
        self.diario = self.data / "hist" / "klines" / "1m_daily"
        self.hist = self.data / "models_hist"
        self.estado = self.data / "automejora.json"
        self.validated = Path(validated or Path(__file__).parent / "validated")
        self.archivo = {"semaforo": self.data / "semaforo.json", "rango": self.data / "rangecast.json", "primer_paso": self.data / "primer_paso.json"}
        self.repo = {"semaforo": self.validated / "semaforo.json", "rango": self.validated / "rangecast.json",
                     "primer_paso": self.validated / "primer_paso.json"}


# ------------------------------------------------------------------ descarga
def fetch_http(url: str) -> bytes | None:
    """GET con timeout; None si 404; SinRed ante cualquier otro fallo."""
    try:
        with urllib.request.urlopen(url, timeout=90) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise SinRed(f"HTTP {e.code} {url}") from e
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise SinRed(f"{type(e).__name__}: {e}") from e


def _bajar(url: str, dest: Path, fetch) -> bool | None:
    """True=ok (o ya existía), None=no existe (404). Verifica CHECKSUM sha256 y que el zip abra; escritura atómica (reanudable)."""
    if dest.exists():
        return True
    data = fetch(url)
    if data is None:
        return None
    chk = fetch(url + ".CHECKSUM")
    if chk is None:
        raise ValueError(f"sin CHECKSUM para {dest.name}")
    esperado = chk.decode("ascii", "ignore").split()[0].lower()
    if hashlib.sha256(data).hexdigest() != esperado:
        raise ValueError(f"CHECKSUM no coincide: {dest.name}")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if z.testzip() is not None:
            raise ValueError(f"zip dañado: {dest.name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(dest)
    return True


def _mes_sig(y: int, m: int) -> tuple[int, int]:
    return (y + 1, 1) if m == 12 else (y, m + 1)


def sincronizar(d: Dirs, symbols=SYMBOLS, hoy: date | None = None, fetch=fetch_http, meses_ini: int = MESES_RANGO) -> dict:
    """Baja meses completos que falten tras el último presente y los días del mes en curso. Nunca lanza: devuelve el resumen."""
    hoy = hoy or datetime.now(timezone.utc).date()
    rep = {"descargados": [], "fallos": [], "sin_red": False}
    try:
        d.data.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(d.data).free < MIN_LIBRE_B:
            rep["fallos"].append("poco espacio en disco; descarga omitida")
            return rep
    except OSError:
        pass
    for sym in symbols:
        try:
            _sync_sym(d, sym, hoy, fetch, meses_ini, rep)
        except SinRed as e:
            rep["sin_red"] = True
            rep["fallos"].append(str(e))
            break
        except Exception as e:  # noqa: BLE001 — un archivo malo no frena el resto
            rep["fallos"].append(f"{sym}: {e}")
    return rep


def _sync_sym(d: Dirs, sym: str, hoy: date, fetch, meses_ini: int, rep: dict) -> None:
    pres = sorted(f.stem.split("-1m-")[1] for f in d.mensual.glob(f"{sym}-1m-????-??.zip"))
    if pres:
        y, m = map(int, pres[-1].split("-"))
        y, m = _mes_sig(y, m)
    else:
        y, m = hoy.year - meses_ini // 12, hoy.month
        y, m = y, m
    while (y, m) < (hoy.year, hoy.month):
        mes = f"{y:04d}-{m:02d}"
        f = f"{sym}-1m-{mes}.zip"
        try:
            ok = _bajar(f"{VISION}/monthly/klines/{sym}/1m/{f}", d.mensual / f, fetch)
        except ValueError as e:
            rep["fallos"].append(str(e))
            ok = True                     # archivo malo: no insistir con días de ese mes en este ciclo
        if ok:
            rep["descargados"].append(f)
        else:                             # mensual aún no publicado: usar diarios de ese mes
            _sync_dias(d, sym, y, m, hoy, fetch, rep)
        y, m = _mes_sig(y, m)
    _sync_dias(d, sym, hoy.year, hoy.month, hoy, fetch, rep)
    # limpieza: diarios de meses que ya tienen mensual
    for f in d.diario.glob(f"{sym}-1m-????-??-??.zip"):
        if (d.mensual / f"{sym}-1m-{f.stem.split('-1m-')[1][:7]}.zip").exists():
            f.unlink(missing_ok=True)


def _sync_dias(d: Dirs, sym: str, y: int, m: int, hoy: date, fetch, rep: dict) -> None:
    dia = date(y, m, 1)
    while dia < hoy and dia.month == m:
        f = f"{sym}-1m-{dia.isoformat()}.zip"
        try:
            ok = _bajar(f"{VISION}/daily/klines/{sym}/1m/{f}", d.diario / f, fetch)
        except ValueError as e:
            rep["fallos"].append(str(e))
            ok = True
        if ok is None:
            return                        # aún no publicado: parar
        if ok and not (d.mensual / f"{sym}-1m-{y:04d}-{m:02d}.zip").exists():
            rep["descargados"].append(f)
        dia += timedelta(days=1)


# ------------------------------------------------------------------ datos
def _leer_zip(path: Path) -> np.ndarray:
    import pandas as pd
    with zipfile.ZipFile(path) as zf:
        raw = zf.read(zf.namelist()[0])
    skip = 0 if raw[:1].isdigit() else 1
    df = pd.read_csv(io.BytesIO(raw), header=None, usecols=[0, 1, 2, 3, 4, 5, 9], dtype="float64", skiprows=skip)
    return df.to_numpy()


def cargar_barras(d: Dirs, sym: str, meses: int) -> dict | None:
    """Arrays 1m (t,o,h,l,c,v,bv) de los últimos `meses` meses (mensuales + diarios), ordenados, sin duplicados y truncados
    al último hueco > 1 día (tramo contiguo)."""
    files = sorted(d.mensual.glob(f"{sym}-1m-????-??.zip")) + sorted(d.diario.glob(f"{sym}-1m-????-??-??.zip"))
    if not files:
        return None
    meses_pres = sorted({f.stem.split("-1m-")[1][:7] for f in files})
    corte = meses_pres[-meses:][0]
    parts = [_leer_zip(f) for f in files if f.stem.split("-1m-")[1][:7] >= corte]
    m = np.vstack(parts)
    m = m[np.argsort(m[:, 0], kind="stable")]
    m = m[np.r_[True, np.diff(m[:, 0]) > 0]]
    if m[0, 0] > 1e14:                    # microsegundos
        m[:, 0] //= 1000
    gaps = np.nonzero(np.diff(m[:, 0]) > 86_400_000)[0]
    if len(gaps):
        m = m[gaps[-1] + 1:]
    a = {k: m[:, i] for i, k in enumerate(("t", "o", "h", "l", "c", "v", "bv"))}
    a["t"] = a["t"].astype("int64")
    return a


def _recorte(a: dict, hasta_ms: int) -> dict:
    n = int(np.searchsorted(a["t"], hasta_ms, side="left"))
    return {k: v[:n] for k, v in a.items()}


# ------------------------------------------------------------------ métricas del holdout
DIA_MS = 86_400_000


def ic_bloques(t_ms, fn, B: int = BOOT_B, seed: int = 0) -> tuple[float, float] | None:
    """IC95 (percentiles 2,5-97,5) por bootstrap de bloques de 1 día: remuestrea días enteros con reemplazo y evalúa
    `fn(idx)` (float | None) sobre los índices resultantes. None si hay < 3 días o fn casi nunca es calculable."""
    inv = np.unique(np.asarray(t_ms, np.int64) // DIA_MS, return_inverse=True)[1]
    nd = int(inv.max()) + 1 if len(inv) else 0
    if nd < 3:
        return None
    orden = np.argsort(inv, kind="stable")
    fin = np.cumsum(np.bincount(inv))
    ini = fin - np.bincount(inv)
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(B):
        pick = rng.integers(0, nd, nd)
        v = fn(np.concatenate([orden[ini[k]:fin[k]] for k in pick]))
        if v is not None and np.isfinite(v):
            vals.append(v)
    if len(vals) < B // 2:
        return None
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def _pred_semaforo(m: dict, a: dict, X: np.ndarray, desde_ms: int, h: int = 15, thr: float = 0.0025):
    """(t_ms, p calibrada, y) de los orígenes con t >= desde_ms; None si < 50."""
    from .ml.corto import build_targets, origins
    from .ml.train import apply_isotonic, predict_logistic
    t = a["t"]
    rng = build_targets(a, h)["range"]
    idx = origins(t)
    idx = idx[(t[idx] >= desde_ms) & np.isfinite(X[idx]).all(1) & np.isfinite(rng[idx])]
    if len(idx) < 50:
        return None
    lg = {k: np.asarray(v) for k, v in m["logit"].items()}
    p = apply_isotonic(m["iso"], predict_logistic(lg, X[idx]))
    return t[idx], p, (rng[idx] >= thr).astype(int)


def _met_sem(p: np.ndarray, y: np.ndarray) -> dict:
    from .ml.train import auc
    return {"n": int(len(p)), "auc": auc(p, y), "brier": float(np.mean((p - y) ** 2)), "base_rate": float(y.mean())}


def metricas_semaforo(m: dict, a: dict, X: np.ndarray, desde_ms: int, h: int = 15, thr: float = 0.0025) -> dict | None:
    r = _pred_semaforo(m, a, X, desde_ms, h, thr)
    return None if r is None else _met_sem(r[1], r[2])


def ic_semaforo(t, pc, pv, y, B: int = BOOT_B) -> dict | None:
    """IC95 por bloques-día de (cand - vig): AUC y Brier, sobre los mismos orígenes."""
    from .ml.train import auc

    def dauc(i):
        ac, av = auc(pc[i], y[i]), auc(pv[i], y[i])
        return None if ac is None or av is None else ac - av
    r1 = ic_bloques(t, dauc, B)
    r2 = ic_bloques(t, lambda i: float(np.mean((pc[i] - y[i]) ** 2) - np.mean((pv[i] - y[i]) ** 2)), B)
    if r1 is None or r2 is None:
        return None
    return {"d_auc": r1, "d_brier": r2, "dias": int(len(np.unique(np.asarray(t) // DIA_MS)))}


def decidir_semaforo(cand: dict | None, vig: dict | None, ic: dict | None = None, ancla: tuple | None = None) -> tuple[bool, str]:
    """Reemplaza solo si (1) el candidato no es PEOR con significancia que el vigente (IC95 por bloques-día de AUC y Brier; sin IC,
    tolerancia puntual TOL_AUC/TOL_BRIER) y (2) no cae por debajo del modelo validado versionado más una tolerancia TOTAL
    (`ancla`=(cand, validado) medidos en la misma ventana ciega): evita el trinquete a la baja."""
    if cand is None or cand.get("auc") is None:
        return False, "holdout insuficiente para el candidato"
    if cand["n"] < MIN_N_SEM:
        return False, f"holdout con {cand['n']} < {MIN_N_SEM} orígenes"
    why = []
    if ancla and ancla[0] and ancla[1] and ancla[0].get("auc") is not None and ancla[1].get("auc") is not None:
        c, v = ancla
        if c["auc"] < v["auc"] - TOL_ANCLA_AUC:
            why.append(f"ancla: AUC {c['auc']:.4f} < validado {v['auc']:.4f} - {TOL_ANCLA_AUC}")
        if c["brier"] > v["brier"] + TOL_ANCLA_BRIER:
            why.append(f"ancla: Brier {c['brier']:.4f} > validado {v['brier']:.4f} + {TOL_ANCLA_BRIER}")
    if vig is None or vig.get("auc") is None:
        return (not why), "; ".join(why) or "sin modelo vigente evaluable; el candidato queda"
    if ic:
        if ic["d_auc"][1] < 0:
            why.append(f"AUC peor con significancia (dAUC IC95 [{ic['d_auc'][0]:+.4f},{ic['d_auc'][1]:+.4f}])")
        if ic["d_brier"][0] > 0:
            why.append(f"Brier peor con significancia (dBrier IC95 [{ic['d_brier'][0]:+.4f},{ic['d_brier'][1]:+.4f}])")
        det = f"dAUC {cand['auc'] - vig['auc']:+.4f} IC[{ic['d_auc'][0]:+.4f},{ic['d_auc'][1]:+.4f}], {ic['dias']} días"
    else:
        if cand["auc"] < vig["auc"] - TOL_AUC:
            why.append(f"AUC {cand['auc']:.4f} < vigente {vig['auc']:.4f} - {TOL_AUC}")
        if cand["brier"] > vig["brier"] + TOL_BRIER:
            why.append(f"Brier {cand['brier']:.4f} > vigente {vig['brier']:.4f} + {TOL_BRIER}")
        det = f"AUC {cand['auc']:.4f} vs {vig['auc']:.4f}, Brier {cand['brier']:.4f} vs {vig['brier']:.4f} (sin IC)"
    return (not why), "; ".join(why) or f"no peor con significancia: {det}"


def _rango_muestras(m: dict, ds: dict, sel: np.ndarray, h: int) -> dict | None:
    """Pérdidas y aciertos de cobertura POR origen (para medias y bootstrap por día)."""
    from . import rangecast as rc
    from . import volmodel as vm
    from .research.range_bt import pinball
    if m is None or len(sel) < 20:
        return None
    X = ds["X"][sel]
    ok = np.isfinite(X).all(1)
    sel, X = sel[ok], X[ok]
    sig = np.sqrt(vm.har_pred(X, m) * h)
    U, D, R = ds["U"][sel], ds["D"][sel], ds["R"][sel]
    qU, qD = np.outer(sig, m["q"]["U"]), np.outer(sig, m["q"]["D"])
    qC = np.outer(sig, m["qc"])
    pin = np.mean([pinball(U, qU[:, j], q) + pinball(D, qD[:, j], q) for j, q in enumerate(rc.QS)], axis=0)
    pinc = np.mean([pinball(R, qC[:, j], q) for j, q in enumerate(rc.QC)], axis=0)
    return {"sel": sel, "pin": pin, "pinc": pinc, "cu": ((U >= qU[:, 0]) & (U <= qU[:, 2])).astype(float),
            "cd": ((D >= qD[:, 0]) & (D <= qD[:, 2])).astype(float)}


def _met_rango(s: dict | None) -> dict | None:
    if s is None:
        return None
    return {"n": int(len(s["pin"])), "pinball": float(s["pin"].mean()), "pinball_cierre": float(s["pinc"].mean()),
            "cob_max": float(s["cu"].mean()), "cob_min": float(s["cd"].mean())}


def metricas_rango(m: dict, ds: dict, sel: np.ndarray, h: int) -> dict | None:
    return _met_rango(_rango_muestras(m, ds, sel, h))


def ic_rango(t, sc: dict, sv: dict | None, B: int = BOOT_B) -> dict:
    """IC95 por bloques-día: pinball cand - vig (extremos y cierre) y cobertura del candidato (max y min)."""
    ic = {"dias": int(len(np.unique(np.asarray(t) // DIA_MS)))}
    if sv is not None:
        for k, n in (("pin", "pinball"), ("pinc", "pinball_cierre")):
            ic[n] = ic_bloques(t, lambda i, k=k: float(sc[k][i].mean() - sv[k][i].mean()), B)
    for k, n in (("cu", "cob_max"), ("cd", "cob_min")):
        ic[n] = ic_bloques(t, lambda i, k=k: float(sc[k][i].mean()), B)
    return ic


def decidir_rango(cand: dict | None, vig: dict | None, usar_cand: bool, ic: dict | None = None, ancla: tuple | None = None) -> tuple[bool, str]:
    """Con `ic` (ic_rango): reemplaza solo si el candidato no es peor con significancia (IC95 de la diferencia de pinball no
    queda por encima de 0) y la cobertura contiene 0.80 en su IC95 (o no está más lejos de 0.80 que la del vigente);
    exige >= MIN_DIAS_RANGO días. `ancla`=(cand, validado) en ventana ciega: pinball <= validado x1.03 y cobertura <= +0.05.
    Sin `ic`: tolerancias puntuales antiguas (TOL_PIN/TOL_COB/COB_MAX)."""
    if not usar_cand:
        return False, "candidato no pasa su validación walk-forward (usar=false)"
    if cand is None or cand["n"] < MIN_N_RANGO:
        return False, "holdout insuficiente para el candidato"
    why = []
    if ancla and ancla[0] and ancla[1]:
        c, v = ancla
        for k in ("pinball", "pinball_cierre"):
            if c[k] > v[k] * (1 + TOL_ANCLA_PIN):
                why.append(f"ancla: {k} {c[k]:.6f} > validado {v[k]:.6f} x{1 + TOL_ANCLA_PIN}")
        for k in ("cob_max", "cob_min"):
            if abs(c[k] - 0.8) > abs(v[k] - 0.8) + TOL_ANCLA_COB:
                why.append(f"ancla: {k} {c[k]:.3f} más lejos de 0.80 que el validado ({v[k]:.3f})")
    if vig is None:
        return (not why), "; ".join(why) or "sin modelo vigente evaluable; el candidato queda"
    if ic:
        if ic["dias"] < MIN_DIAS_RANGO:
            why.append(f"holdout con {ic['dias']} < {MIN_DIAS_RANGO} días: sin evidencia para reemplazar")
        for k in ("pinball", "pinball_cierre"):
            r = ic.get(k)
            if r is not None and r[0] > 0:
                why.append(f"{k} peor con significancia (IC95 de la diferencia [{r[0]:+.6f},{r[1]:+.6f}])")
        for k in ("cob_max", "cob_min"):
            r = ic.get(k)
            if r is not None and not (r[0] <= 0.8 <= r[1]) and abs(cand[k] - 0.8) > abs(vig[k] - 0.8):
                why.append(f"{k} {cand[k]:.3f} IC95 [{r[0]:.3f},{r[1]:.3f}] no contiene 0.80 y es peor que el vigente ({vig[k]:.3f})")
        return (not why), "; ".join(why) or "no peor con significancia (pinball) y cobertura compatible con 0.80"
    for k in ("pinball", "pinball_cierre"):
        if cand[k] > vig[k] * (1 + TOL_PIN):
            why.append(f"{k} {cand[k]:.6f} > vigente {vig[k]:.6f} x{1 + TOL_PIN}")
    for k in ("cob_max", "cob_min"):
        ec, ev = abs(cand[k] - 0.8), abs(vig[k] - 0.8)
        if ec > ev + TOL_COB or ec > COB_MAX:
            why.append(f"{k} {cand[k]:.3f} se aleja de 0.80 (vigente {vig[k]:.3f})")
    return (not why), "; ".join(why) or "pinball y cobertura no empeoran (sin IC)"


# ------------------------------------------------------------------ versiones / rollback
def _leer(p: Path) -> dict | None:
    try:
        v = json.loads(Path(p).read_text())
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def _escribir(p: Path, obj: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=float))
    tmp.replace(p)


def vigente(d: Dirs, modelo: str) -> dict | None:
    """Lo que usa el motor: data/ si existe, es de la versión de ajuste actual y no es más viejo que el validado (modelos.local_valido);
    si no, el versionado en el repo (solo lectura)."""
    rep_ = _leer(d.repo[modelo])
    rep_ = rep_ if rep_ and rep_.get("simbolos") else None
    loc = _leer(d.archivo[modelo])
    if loc and loc.get("simbolos") and local_valido(modelo, loc, rep_)[0]:
        return loc
    return rep_


def archivar(d: Dirs, modelo: str, ts: float | None = None) -> Path | None:
    """Copia data/<modelo>.json a models_hist/<modelo>/ antes de reemplazarlo; conserva MAX_HIST."""
    src = d.archivo[modelo]
    if not src.exists():
        return None
    dst_dir = d.hist / modelo
    dst_dir.mkdir(parents=True, exist_ok=True)
    nombre = time.strftime("%Y%m%d-%H%M%S", time.gmtime(ts or time.time()))
    dst = dst_dir / f"{nombre}.json"
    n = 1
    while dst.exists():
        dst = dst_dir / f"{nombre}-{n}.json"
        n += 1
    shutil.copy2(src, dst)
    for old in sorted(dst_dir.glob("*.json"))[:-MAX_HIST]:
        old.unlink(missing_ok=True)
    return dst


def versiones(d: Dirs, modelo: str) -> list[str]:
    return [p.name for p in sorted((d.hist / modelo).glob("*.json"))]


def rollback(d: Dirs, modelo: str, motivo: str = "rollback manual", st: dict | None = None) -> str:
    """Restaura la versión archivada más reciente (y la consume). Sin historial: borra data/<modelo>.json => el motor vuelve al versionado.
    Si se pasa `st` solo lo modifica (el llamador lo guarda); el modelo restaurado deja de vigilarse."""
    hs = sorted((d.hist / modelo).glob("*.json"))
    dst = d.archivo[modelo]
    if hs:
        shutil.copy2(hs[-1], dst)
        hs[-1].unlink()
        msg = f"restaurada {hs[-1].name}"
        _marcar(d, modelo, vigilar=False)
    else:
        dst.unlink(missing_ok=True)
        msg = "sin historial: se usa el modelo versionado del repo"
    propio = st is None
    st = leer_estado(d) if propio else st
    st.setdefault("modelos", {}).setdefault(modelo, {}).update({"reemplazado": False, "motivo": f"{motivo}: {msg}"})
    _log(st, f"rollback {modelo} ({motivo}): {msg}")
    if propio:
        _escribir(d.estado, st)
    return msg


def _marcar(d: Dirs, modelo: str, **kw) -> None:
    """Actualiza campos de data/<modelo>.json['autotrain'] (p. ej. vigilar=False)."""
    m = _leer(d.archivo[modelo])
    if m is not None:
        m.setdefault("autotrain", {}).update(kw)
        _escribir(d.archivo[modelo], m)


# ------------------------------------------------------------------ estado
def _iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def leer_estado(d: Dirs) -> dict:
    return _leer(d.estado) or {"modelos": {}, "log": [], "estado": "al día"}


def _log(st: dict, msg: str) -> None:
    log.info(msg)
    st.setdefault("log", []).append(f"{_iso(time.time())} {msg}")
    st["log"] = st["log"][-30:]


def _version_modelo(modelo: str, m: dict | None) -> tuple[str | None, str | None]:
    if not m:
        return None, None
    at = m.get("autotrain") or {}
    f = m.get("fecha") if modelo != "rango" else (_iso(m["generado"])[:10] if m.get("generado") else None)
    return at.get("version") or f, f


def edad_dias(d: Dirs, ahora: float | None = None) -> float | None:
    """Edad del modelo vigente más viejo (semáforo/rangecast) en días; None si no hay."""
    ahora = ahora or time.time()
    out = []
    for mod in MODELOS:
        v = vigente(d, mod)
        if not v:
            continue
        ts = ts_modelo(v)
        if ts:
            out.append((ahora - ts) / 86400)
    return max(out) if out else None


# ------------------------------------------------------------------ ciclo
def _ult_ms(m: dict | None, modelo: str) -> int:
    """Hasta cuándo vio datos el modelo (ms): campo del autotrain si existe; si no ult_vela_ms (semáforo) o `generado` (rango)."""
    if not m:
        return 0
    at = m.get("autotrain") or {}
    if at.get("entrenado_hasta_ms"):
        return int(at["entrenado_hasta_ms"])
    if modelo == "semaforo":
        return max([v.get("ult_vela_ms", 0) for v in (m.get("simbolos") or {}).values()] or [0])
    if modelo == "primer_paso":
        try:
            return int(datetime.strptime(m["entrenado_hasta"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)
        except (KeyError, TypeError, ValueError):
            return 0
    return int((m.get("generado") or 0) * 1000)


def _entrenar_semaforo(d: Dirs, datos: dict, hold_ms: int, ahora: float) -> dict:
    """Instala EXACTAMENTE el candidato evaluado (ajustado con datos < holdout - 1 h). Vigente (si ya vio el holdout se re-ajusta con su
    configuración y el mismo corte) y candidato se comparan con IC por bloques-día; ancla: modelo validado del repo en ventana ciega."""
    from .ml import corto
    vig = vigente(d, "semaforo")
    fin = {"reemplazado": False, "motivo": "", "auc_holdout": None}
    syms = [s for s in datos if len(datos[s]["t"]) > 1500 * 20]
    if not syms:
        fin["motivo"] = "datos insuficientes"
        return fin
    corte = hold_ms - 3_600_000
    rec = {s: _recorte(datos[s], corte) for s in syms}
    limpio = corto.semaforo(tuple(syms), months=MESES_SEM, data=rec, escribir=False, verbose=False)
    ancla_m = _leer(d.repo["semaforo"])
    nuevo = json.loads(json.dumps(vig)) if vig else {k: v for k, v in limpio.items() if k != "simbolos"} | {"simbolos": {}}
    det, acept = {}, []
    fin_ms = min(int(datos[s]["t"][-1]) for s in syms)
    for s in syms:
        from .ml.corto import feats_B
        a = datos[s]
        X, _ = feats_B(a)
        pc = _pred_semaforo(limpio["simbolos"][s], a, X, hold_ms)
        mc = None if pc is None else _met_sem(pc[1], pc[2])
        mv_ent = ((vig or {}).get("simbolos") or {}).get(s)
        vio = bool(mv_ent and mv_ent.get("ult_vela_ms", 0) > hold_ms)
        refit = False
        if mv_ent and vio:                # el vigente ya vio parte del holdout: se re-ajusta con su regla y el mismo corte
            mv_ent = corto.semaforo((s,), months=int(vig.get("ventana_meses", MESES_SEM)), thr=float(vig.get("umbral_rango_pct", 0.25)) / 100,
                                    data={s: rec[s]}, escribir=False, verbose=False)["simbolos"][s]
            refit = True
        pv = _pred_semaforo(mv_ent, a, X, hold_ms) if mv_ent else None
        mv = None if pv is None else _met_sem(pv[1], pv[2])
        ic = ic_semaforo(pc[0], pc[1], pv[1], pc[2]) if (pc is not None and pv is not None) else None
        anc = None
        am = (ancla_m or {}).get("simbolos", {}).get(s)
        if am and pc is not None:         # ventana ciega para el validado: desde max(holdout, lo último que vio)
            desde = max(hold_ms, int(am.get("ult_vela_ms", 0)))
            if fin_ms - desde >= ANCLA_MIN_DIAS * DIA_MS:
                r_c, r_a = _pred_semaforo(limpio["simbolos"][s], a, X, desde), _pred_semaforo(am, a, X, desde)
                if r_c is not None and r_a is not None:
                    anc = (_met_sem(r_c[1], r_c[2]), _met_sem(r_a[1], r_a[2]))
        ok, why = decidir_semaforo(mc, mv, ic, anc)
        det[s] = {"candidato": mc, "vigente": mv, "ok": ok, "motivo": why, "vigente_vio_holdout": vio, "vigente_reajustado": refit,
                  "ic95": ic, "ancla": {"candidato": anc[0], "validado": anc[1]} if anc else None}
        if ok:
            nuevo["simbolos"][s] = limpio["simbolos"][s]
            acept.append(s)
    ref = det.get("BTCUSDT") or next(iter(det.values()))
    fin["auc_holdout"] = (ref["candidato"] or {}).get("auc")
    fin["auc_holdout_vigente"] = (ref["vigente"] or {}).get("auc")
    fin["detalle"] = det
    if acept:
        for k in ("fecha", "h_min", "umbral_rango_pct", "ventana_meses", "features", "cortes", "version"):
            if k in limpio:
                nuevo[k] = limpio[k]
        ver = time.strftime("%Y%m%d", time.gmtime(ahora))
        nuevo["fit_version"] = FIT_VERSION["semaforo"]
        nuevo["autotrain"] = {"version": ver, "holdout_desde": _iso(hold_ms / 1000), "simbolos_actualizados": acept, "instalado": "candidato evaluado (sin reajuste final)",
                              "entrenado_hasta_ms": corte, "datos_hasta_ms": fin_ms, "vigilar": True}
        archivar(d, "semaforo", ahora)
        _escribir(d.archivo["semaforo"], nuevo)
        fin.update(reemplazado=True, version=ver, motivo="; ".join(f"{s}: {det[s]['motivo']}" for s in syms))
    else:
        fin["motivo"] = "; ".join(f"{s}: {det[s]['motivo']}" for s in syms) or "sin candidatos"
    return fin


def _entrenar_rango(d: Dirs, datos: dict, hold_ms: int, ahora: float) -> dict:
    """Instala EXACTAMENTE lo evaluado: `range_bt.evaluate` sobre barras < holdout - 1 h (su modelo y su `usar`). Mismo corte para el vigente
    si ya vio el holdout (rc.fit no tiene hiperparámetros: el re-ajuste coincide con el candidato y el ancla decide)."""
    from . import rangecast as rc
    from .research import range_bt
    vig = vigente(d, "rango")
    fin = {"reemplazado": False, "motivo": "", "auc_holdout": None}
    bars = {s: {k: a[k] for k in ("t", "h", "l", "c")} for s, a in datos.items() if len(a["t"]) > 60 * 24 * 600}
    if not bars:
        fin["motivo"] = "datos insuficientes"
        return fin
    corte = hold_ms - 3_600_000
    pre_bars = {s: _recorte(b, corte) for s, b in bars.items()}
    cand = range_bt.evaluate(pre_bars, real=True)
    ancla_m = _leer(d.repo["rango"])
    vio_vig = _ult_ms(vig, "rango") > hold_ms
    fin_ms = min(int(b["t"][-1]) for b in bars.values())
    nuevo = json.loads(json.dumps(vig)) if vig else {"simbolos": {}}
    det, acept, rech = {}, [], []
    for s, b in bars.items():
        blk = rc.blocks(b)
        pre = rc.blocks(pre_bars[s])
        for name, h in rc.HORIZONS.items():
            ce = cand["simbolos"][s][name]
            ds = rc.dataset(blk, h)
            tt = blk["t"][ds["o"]]
            sel = np.nonzero(tt >= hold_ms)[0]
            sc = _rango_muestras(ce["modelo"], ds, sel, h) if ce.get("modelo") else None
            mc = _met_rango(sc)
            ve = ((vig or {}).get("simbolos") or {}).get(s, {}).get(name)
            vmod = ve["modelo"] if ve and ve.get("usar") and ve.get("modelo") else None
            if vmod is not None and vio_vig:
                vmod = rc.fit(rc.dataset(pre, h))
            sv = _rango_muestras(vmod, ds, sel, h) if vmod else None
            mv = _met_rango(sv)
            ic = ic_rango(tt[sc["sel"]], sc, sv if (sv is not None and len(sv["sel"]) == len(sc["sel"])) else None) if sc is not None else None
            anc = None
            am = ((ancla_m or {}).get("simbolos") or {}).get(s, {}).get(name)
            if am and am.get("usar") and am.get("modelo") and sc is not None:
                desde = max(hold_ms, int((ancla_m.get("generado") or 0) * 1000))
                if fin_ms - desde >= ANCLA_MIN_DIAS * DIA_MS:
                    sel_a = np.nonzero(tt >= desde)[0]
                    c2, a2 = _rango_muestras(ce["modelo"], ds, sel_a, h), _rango_muestras(am["modelo"], ds, sel_a, h)
                    if c2 is not None and a2 is not None:
                        anc = (_met_rango(c2), _met_rango(a2))
            ok, why = decidir_rango(mc, mv, bool(ce["usar"]), ic, anc)
            det[f"{s} {name}"] = {"candidato": mc, "vigente": mv, "ok": ok, "motivo": why, "ic95": ic, "vigente_reajustado": bool(vmod is not None and vio_vig),
                                  "ancla": {"candidato": anc[0], "validado": anc[1]} if anc else None}
            if ok:
                nuevo.setdefault("simbolos", {}).setdefault(s, {})[name] = ce
                acept.append(f"{s} {name}")
            else:
                rech.append(f"{s} {name}: {why}")
    if "BTCUSDT 1h" in det:
        fin["pinball_holdout"] = (det["BTCUSDT 1h"]["candidato"] or {}).get("pinball")
        fin["pinball_holdout_vigente"] = (det["BTCUSDT 1h"]["vigente"] or {}).get("pinball")
        fin["cobertura_holdout"] = {k: (det["BTCUSDT 1h"]["candidato"] or {}).get(k) for k in ("cob_max", "cob_min")}
    fin["detalle"] = det
    if acept:
        ver = time.strftime("%Y%m%d", time.gmtime(ahora))
        nuevo.update(usar=any(v.get("usar") for dd in nuevo["simbolos"].values() for v in dd.values()), datos_reales=True,
                     generado=int(ahora), motivo="validado (autotrain)", fit_version=FIT_VERSION["rango"])
        nuevo["autotrain"] = {"version": ver, "holdout_desde": _iso(hold_ms / 1000), "actualizados": acept, "instalado": "candidato evaluado (sin reajuste final)",
                              "entrenado_hasta_ms": corte, "datos_hasta_ms": fin_ms, "vigilar": True}
        archivar(d, "rango", ahora)
        _escribir(d.archivo["rango"], nuevo)
        fin.update(reemplazado=True, version=ver, motivo=f"{len(acept)} de {len(det)} horizontes actualizados" + (f"; rechazados: {rech[0]} (+{len(rech) - 1})" if rech else ""))
    else:
        fin["motivo"] = f"ninguno de {len(det)} horizontes pasa el gate: {rech[0] if rech else 'sin candidatos'}"
    return fin


MIN_DIAS_PP = 14                 # primer_paso: días distintos mínimos del holdout para que el IC valga
TOL_BRIER_PP = 0.003             # primer_paso: sin IC, Brier cand <= vig + tolerancia
TOL_ANCLA_BRIER_PP = 0.005       # primer_paso: ancla (tolerancia TOTAL) contra validated/primer_paso.json
MAX_ERR_PP = 3.0                 # = primer_paso.MAX_ERR_PP: si la fiabilidad del holdout >= 3 pp la tabla daría prob=None


def decidir_primer_paso(cand: dict | None, vig: dict | None, ic: dict | None = None, ancla: tuple | None = None) -> tuple[bool, str]:
    """Una celda (símbolo, horizonte) de primer_paso. cand/vig: {brier, err_pp, n_dias}. Reemplaza solo si el candidato: tiene evidencia
    (>= MIN_DIAS_PP días), calibra < MAX_ERR_PP en el holdout, NO es peor con significancia (IC95 por días de dBrier no queda > 0) y no se
    aleja del ancla (validado) en su ventana ciega. vig=None (vigente vio el holdout o no existe) => decide el ancla."""
    if not cand:
        return False, "sin candidato"
    if cand["n_dias"] < MIN_DIAS_PP:
        return False, f"solo {cand['n_dias']} días de holdout (< {MIN_DIAS_PP}): sin evidencia, se conserva"
    why = []
    if cand["err_pp"] >= MAX_ERR_PP:
        why.append(f"calibración holdout {cand['err_pp']} pp >= {MAX_ERR_PP}")
    if vig is not None:
        if ic and ic.get("d_brier"):
            if ic["d_brier"][0] > 0:
                why.append(f"Brier significativamente peor (dBrier IC95 [{ic['d_brier'][0]:+.4f}, {ic['d_brier'][1]:+.4f}])")
        elif cand["brier"] > vig["brier"] + TOL_BRIER_PP:
            why.append(f"Brier {cand['brier']:.4f} > vigente {vig['brier']:.4f} + {TOL_BRIER_PP}")
    if ancla:
        c, a = ancla
        if c["brier"] > a["brier"] + TOL_ANCLA_BRIER_PP:
            why.append(f"Brier {c['brier']:.4f} se aleja del validado {a['brier']:.4f} (ancla +{TOL_ANCLA_BRIER_PP})")
    return (not why), "; ".join(why) or ("Brier no peor con significancia y calibrado" if vig is not None else "decide el ancla: calibrado y dentro de tolerancia")


def _mes_ms(fecha: str | None) -> int:
    try:
        return int(datetime.strptime(fecha, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)
    except (TypeError, ValueError):
        return 0


def _entrenar_primer_paso(d: Dirs, datos: dict, hold_ms: int, ahora: float, inicio_dias: int | None = None) -> dict:
    """Recalibra la tabla de primer paso (research/primer_paso_bt.py; HAR sin filas RV=0) con barras < holdout - 1 h y la evalúa en el
    holdout. Mismo gate que rango por celda (símbolo, horizonte): IC por bloques-día de dBrier vs vigente, ancla en la ventana ciega del
    validado, calibración < 3 pp. Se instala EXACTAMENTE la celda evaluada (tabla + HAR). Si el vigente ya vio el holdout, decide el ancla."""
    from .research import primer_paso_bt as ppb
    kw = {} if inicio_dias is None else {"inicio_dias": inicio_dias}
    vig = vigente(d, "primer_paso")
    fin = {"reemplazado": False, "motivo": "", "brier_holdout": None}
    syms = [s for s in datos if len(datos[s]["t"]) > 60 * 24 * 100]
    if not syms:
        fin["motivo"] = "datos insuficientes"
        return fin
    corte = hold_ms - 3_600_000
    ancla_m = _leer(d.repo["primer_paso"])
    vio = _ult_ms(vig, "primer_paso") > hold_ms
    fin_ms = min(int(datos[s]["t"][-1]) for s in syms)
    # rejilla distinta (p.ej. vigente v1 0.5-3 vs K_GRID v2 0.2-4): no se mezclan celdas de rejillas distintas
    nuevo = json.loads(json.dumps(vig)) if vig and list(vig.get("k_grid") or []) == list(ppb.K_GRID) else None
    det, acept, rech = {}, [], []
    for s in syms:
        a = datos[s]
        cand = ppb.tabla_candidata(_recorte(a, corte), corte, **kw)
        if not cand:
            rech.append(f"{s}: datos insuficientes para la tabla")
            continue
        _, org = ppb.origenes(a, hold_ms)
        if not len(org["t"]):
            continue
        vs = ((vig or {}).get("simbolos") or {}).get(s)
        am = ((ancla_m or {}).get("simbolos") or {}).get(s)
        desde_a = max(hold_ms, _mes_ms(((ancla_m or {}).get("holdout") or [None, None])[1]))
        for H in cand["H"]:
            msc = ppb.muestras_tabla(a, org, cand, int(H))
            if msc is None:
                continue
            mc = ppb.metricas_muestras(msc)
            msv = ppb.muestras_tabla(a, org, vs, int(H)) if (vs and not vio) else None
            mv = ppb.metricas_muestras(msv) if msv is not None else None
            ic = None
            if msv is not None and len(msv["t"]) == len(msc["t"]):
                ic = ic_bloques(msc["t"], lambda i, c=msc["bo"], v=msv["bo"]: float(c[i].mean() - v[i].mean()))
                ic = {"d_brier": ic} if ic else None
            anc = None
            msa = ppb.muestras_tabla(a, org, am, int(H)) if am else None
            if msa is not None and fin_ms - desde_a >= ANCLA_MIN_DIAS * DIA_MS:
                mk = msc["t"] >= desde_a
                if len(msa["t"]) == len(msc["t"]) and mk.any():
                    anc = (ppb.metricas_muestras(msc, mk), ppb.metricas_muestras(msa, mk))
            ok, why = decidir_primer_paso(mc, mv, ic, anc)
            det[f"{s} {H}"] = {"candidato": mc, "vigente": mv, "ok": ok, "motivo": why, "ic95": ic, "vigente_vio_holdout": vio,
                               "ancla": {"candidato": anc[0], "validado": anc[1]} if anc else None}
            if ok:
                ent = cand["H"][H]
                ppb.calibrar_holdout(ent, msc)
                if nuevo is None:
                    nuevo = {"version": 1, "k_grid": list(ppb.K_GRID), "horizontes_min": list(ppb.HS), "simbolos": {}}
                sd = nuevo.setdefault("simbolos", {}).setdefault(s, {"H": {}, "har": {}})
                sd["H"][H], sd.setdefault("har", {})[H] = ent, cand["har"][H]
                acept.append(f"{s} {H}")
            else:
                rech.append(f"{s} {H}: {why}")
    ref = det.get("BTCUSDT 60") or next(iter(det.values()), None)
    if ref:
        fin["brier_holdout"] = (ref["candidato"] or {}).get("brier")
        fin["brier_holdout_vigente"] = (ref["vigente"] or {}).get("brier")
    fin["detalle"] = det
    if acept:
        ver = time.strftime("%Y%m%d", time.gmtime(ahora))
        nuevo.update(fecha=time.strftime("%Y-%m-%d", time.gmtime(ahora)), entrenado_hasta=time.strftime("%Y-%m-%d", time.gmtime(corte / 1000)),
                     holdout=[time.strftime("%Y-%m-%d", time.gmtime(hold_ms / 1000)), time.strftime("%Y-%m-%d", time.gmtime(fin_ms / 1000))],
                     fit_version=FIT_VERSION["primer_paso"], criterio_calibracion_ok=True)
        nuevo["autotrain"] = {"version": ver, "holdout_desde": _iso(hold_ms / 1000), "actualizados": acept, "instalado": "candidato evaluado (sin reajuste final)",
                              "entrenado_hasta_ms": corte, "datos_hasta_ms": fin_ms, "vigilar": True,
                              "nota": "celdas no actualizadas conservan su entrenamiento anterior; fiab_holdout de las actualizadas = holdout de ~4 semanas"}
        archivar(d, "primer_paso", ahora)
        _escribir(d.archivo["primer_paso"], nuevo)
        fin.update(reemplazado=True, version=ver, motivo=f"{len(acept)} de {len(det)} celdas actualizadas" + (f"; rechazadas: {rech[0]} (+{len(rech) - 1})" if rech else ""))
    else:
        fin["motivo"] = f"ninguna de {len(det)} celdas pasa el gate: {rech[0] if rech else 'sin candidatos'}"
    return fin


def _veredicto(peor: int, mejor: int, n: int) -> bool:
    """Rollback si hay más celdas significativamente peores que mejores y al menos min(2, n)."""
    return peor > mejor and peor >= min(2, n)


def vigilar_en_vivo(d: Dirs, datos: dict, st: dict | None = None, B: int = BOOT_B) -> dict:
    """Rollback AUTOMÁTICO: si el modelo instalado por autotrain (autotrain.vigilar) rinde significativamente peor que el anterior
    archivado en los datos POSTERIORES a su instalación (>= VIVO_MIN_DIAS), se restaura el anterior. Tras VIVO_CONFIRMA_DIAS sin
    empeorar significativamente se deja de vigilar. Devuelve {modelo: {...}} con lo hecho."""
    out = {}
    fin_ms = min(int(a["t"][-1]) for a in datos.values()) if datos else 0
    for modelo in MODELOS:
        inst = _leer(d.archivo[modelo])
        at = (inst or {}).get("autotrain") or {}
        hs = sorted((d.hist / modelo).glob("*.json"))
        if not at.get("vigilar") or not at.get("datos_hasta_ms") or not hs:
            continue
        prev = _leer(hs[-1])
        desde = int(at["datos_hasta_ms"])
        dias = (fin_ms - desde) / DIA_MS
        if dias < VIVO_MIN_DIAS or not prev:
            out[modelo] = {"estado": "pendiente", "dias": round(dias, 1)}
            continue
        peor = mejor = n = 0
        try:
            if modelo == "semaforo":
                from .ml.corto import feats_B
                for s in at.get("simbolos_actualizados") or []:
                    mp = (prev.get("simbolos") or {}).get(s)
                    if not mp or s not in datos:
                        continue
                    X, _ = feats_B(datos[s])
                    pn, pp = _pred_semaforo(inst["simbolos"][s], datos[s], X, desde), _pred_semaforo(mp, datos[s], X, desde)
                    ic = ic_semaforo(pn[0], pn[1], pp[1], pn[2], B) if pn is not None and pp is not None else None
                    if ic:
                        n += 1
                        peor += ic["d_auc"][1] < 0
                        mejor += ic["d_auc"][0] > 0
            elif modelo == "primer_paso":
                from .research import primer_paso_bt as ppb
                for celda in at.get("actualizados") or []:
                    sym, H = celda.split()
                    vn, vp = (inst.get("simbolos") or {}).get(sym), (prev.get("simbolos") or {}).get(sym)
                    if not vn or not vp or sym not in datos:
                        continue
                    _, org = ppb.origenes(datos[sym], desde)
                    sn, sp = ppb.muestras_tabla(datos[sym], org, vn, int(H)), ppb.muestras_tabla(datos[sym], org, vp, int(H))
                    if sn is None or sp is None or len(sn["t"]) != len(sp["t"]):
                        continue
                    r = ic_bloques(sn["t"], lambda i, sn=sn, sp=sp: float(sn["bo"][i].mean() - sp["bo"][i].mean()), B)
                    if r:
                        n += 1
                        peor += r[0] > 0
                        mejor += r[1] < 0
            else:
                from . import rangecast as rc
                blks = {s: rc.blocks({k: datos[s][k] for k in ("t", "h", "l", "c")}) for s in datos}
                for celda in at.get("actualizados") or []:
                    s, name = celda.split()
                    mp = ((prev.get("simbolos") or {}).get(s) or {}).get(name)
                    if not mp or not mp.get("usar") or not mp.get("modelo") or s not in blks:
                        continue
                    h = rc.HORIZONS[name]
                    ds = rc.dataset(blks[s], h)
                    tt = blks[s]["t"][ds["o"]]
                    sel = np.nonzero(tt >= desde)[0]
                    sn, sp = _rango_muestras(inst["simbolos"][s][name]["modelo"], ds, sel, h), _rango_muestras(mp["modelo"], ds, sel, h)
                    if sn is None or sp is None:
                        continue
                    r = ic_bloques(tt[sn["sel"]], lambda i, sn=sn, sp=sp: float(sn["pinc"][i].mean() - sp["pinc"][i].mean()), B)
                    if r:
                        n += 1
                        peor += r[0] > 0
                        mejor += r[1] < 0
        except Exception as e:  # noqa: BLE001 — vigilar nunca rompe el ciclo
            out[modelo] = {"estado": "error", "error": f"{type(e).__name__}: {e}"}
            continue
        if n and _veredicto(peor, mejor, n):
            msg = rollback(d, modelo, f"rollback automático: {peor}/{n} celdas significativamente peores que el anterior tras {dias:.0f} días en vivo", st)
            out[modelo] = {"estado": "rollback", "peor": peor, "mejor": mejor, "n": n, "dias": round(dias, 1), "msg": msg}
        else:
            if dias >= VIVO_CONFIRMA_DIAS:
                _marcar(d, modelo, vigilar=False)
            out[modelo] = {"estado": "ok" if dias >= VIVO_CONFIRMA_DIAS else "vigilando", "peor": peor, "mejor": mejor, "n": n, "dias": round(dias, 1)}
    return out


def ciclo(d: Dirs | None = None, symbols=SYMBOLS, fetch=fetch_http, ahora: float | None = None, hoy: date | None = None,
          holdout_dias: int = HOLDOUT_DIAS, entrenar: bool = True) -> dict:
    """Un ciclo completo. Nunca lanza; devuelve el estado guardado en data/automejora.json."""
    d = d or Dirs()
    ahora = ahora or time.time()
    st = leer_estado(d)
    prev = {k: dict(v) for k, v in (st.get("modelos") or {}).items()}
    st.update(estado="entrenando", inicio=_iso(ahora))
    _escribir(d.estado, st)
    try:
        rep = sincronizar(d, symbols, hoy or datetime.fromtimestamp(ahora, timezone.utc).date(), fetch)
        _log(st, f"descarga: {len(rep['descargados'])} archivos nuevos; fallos={rep['fallos'][:3]}")
        datos = {}
        for s in symbols:
            a = cargar_barras(d, s, MESES_RANGO)
            if a is not None and len(a["t"]) > 100_000:
                datos[s] = a
        if not datos or not entrenar:
            raise RuntimeError("sin datos locales suficientes")
        fin_ms = min(int(a["t"][-1]) for a in datos.values())
        datos = {s: _recorte(a, fin_ms + 60_000) for s, a in datos.items()}        # mismo final para todos
        hold_ms = fin_ms - holdout_dias * 86_400_000
        viv = vigilar_en_vivo(d, datos, st)
        if viv:
            st["vigilancia"] = viv
            _log(st, "vigilancia en vivo: " + "; ".join(f"{k}={v.get('estado')}" for k, v in viv.items()))
        vs = vigente(d, "semaforo")
        ult = max([v.get("ult_vela_ms", 0) for v in ((vs or {}).get("simbolos") or {}).values()] + [int(((vs or {}).get("autotrain") or {}).get("datos_hasta_ms", 0))] or [0])
        mods = {}
        if vs and fin_ms - ult < 2 * 86_400_000:
            mods["semaforo"] = {**prev.get("semaforo", {}), "reemplazado": False, "motivo": "sin datos nuevos desde el último modelo"}
        else:
            mods["semaforo"] = _entrenar_semaforo(d, datos, hold_ms, ahora)
        mods["rango"] = _entrenar_rango(d, datos, hold_ms, ahora)
        try:
            mods["primer_paso"] = _entrenar_primer_paso(d, datos, hold_ms, ahora)
        except Exception as e:  # noqa: BLE001 — un fallo de primer_paso no pierde lo ya instalado de rango/semáforo
            mods["primer_paso"] = {"reemplazado": False, "motivo": f"error: {type(e).__name__}: {e}"}
        for k, v in mods.items():
            ver, fecha = _version_modelo(k, vigente(d, k))
            if not v.get("reemplazado"):
                v["version"] = ver
            v["fecha"] = fecha
            v["evaluado"] = _iso(ahora)
            _log(st, f"{k}: {'REEMPLAZADO' if v.get('reemplazado') else 'conservado'}: {v.get('motivo', '')[:200]}")
        st["modelos"] = mods
        st.pop("reentreno", None)                     # pedido por el motor (modelos.pedir_reentreno): cumplido en este ciclo
        st.update(estado="sin red" if rep["sin_red"] else "al día", ultimo=_iso(ahora), ultimo_ts=ahora,
                  proximo_ts=ahora + (REINTENTO_S if rep["sin_red"] else SEMANA_S), datos_hasta=_iso(fin_ms / 1000))
    except Exception as e:  # noqa: BLE001 — no rompe nada: registra y reintenta
        _log(st, f"ciclo falló: {type(e).__name__}: {e}")
        st.update(estado="sin red" if isinstance(e, SinRed) else "error", ultimo_error=_iso(ahora), ultimo_error_ts=ahora, proximo_ts=ahora + REINTENTO_S)
    st["proximo"] = _iso(st.get("proximo_ts"))
    st.pop("inicio", None)
    _escribir(d.estado, st)
    return st


def fuente_modelo(d: Dirs, modelo: str) -> tuple[dict | None, str | None, str]:
    """(modelo en uso, 'data'|'validado'|None, motivo) con la misma regla que el motor (modelos.local_valido)."""
    val = _leer(d.repo[modelo])
    val = val if val and val.get("simbolos") else None
    loc = _leer(d.archivo[modelo])
    if loc and loc.get("simbolos"):
        ok, why = local_valido(modelo, loc, val)
        if ok:
            return loc, "data", why
    else:
        why = "sin archivo local"
    return val, ("validado" if val else None), why


def vista(d: Dirs, activo: bool = True, entrenando: bool = False) -> dict:
    """snapshot["automejora"] (compacto, sin detalle por horizonte): por modelo qué versión se usa (fuente data/validado, fit_version,
    fecha) y la última decisión del autotrain."""
    st = leer_estado(d)
    mods = {}
    for k in MODELOS:
        v = dict(st.get("modelos", {}).get(k) or {})
        v.pop("detalle", None)
        m, fuente, why = fuente_modelo(d, k)
        ver, fecha = _version_modelo(k, m)
        if not v:
            v = {"reemplazado": False, "motivo": "aún sin evaluar"}
        v.update(version=ver, fecha=fecha, fuente=fuente, fit_version=fit_version(m) if m else None)
        v["fit_version_requerida"] = FIT_VERSION[k]
        v["local_ignorado"] = None if fuente == "data" or why == "sin archivo local" else why
        v["ultima_decision"] = {"decision": "reemplazado" if v.get("reemplazado") else "conservado", "motivo": v.get("motivo"), "evaluado": v.get("evaluado")}
        v["reentreno_pedido"] = (st.get("reentreno") or {}).get(k)
        v["versiones_guardadas"] = len(versiones(d, k))
        mods[k] = v
    estado = "entrenando" if entrenando else ("apagado" if not activo else ("al día" if st.get("estado") == "entrenando" else st.get("estado", "al día")))
    return {"ultimo": st.get("ultimo"), "proximo": st.get("proximo"), "estado": estado, "modelos": mods, "datos_hasta": st.get("datos_hasta"),
            "log": (st.get("log") or [])[-5:]}


# ------------------------------------------------------------------ segundo plano
def activo(mode: str | None = None) -> bool:
    return os.environ.get("BTCI_AUTOTRAIN", "1") != "0" and mode != "sim"


class AutoTrainer:
    """Tarea asyncio: lanza `python -m btcintel.autotrain --ciclo` como subproceso de baja prioridad cuando toca."""

    def __init__(self, d: Dirs | None = None, on_cambio=None, mode: str | None = None):
        self.d = d or Dirs()
        self.on_cambio = on_cambio
        self.activo = activo(mode)
        self.entrenando = False
        self._forzar = False
        st = leer_estado(self.d)
        if st.get("estado") == "entrenando":          # el proceso anterior murió a medias
            st["estado"] = "error"
            _escribir(self.d.estado, st)

    def vista(self) -> dict:
        return vista(self.d, self.activo, self.entrenando)

    def forzar(self) -> bool:
        if not self.activo or self.entrenando:
            return False
        self._forzar = True
        return True

    def toca(self, ahora: float | None = None) -> bool:
        ahora = ahora or time.time()
        if self._forzar:
            return True
        st = leer_estado(self.d)
        if not st.get("proximo_ts"):
            return True                               # nunca corrió: al arrancar
        edad = edad_dias(self.d, ahora)
        return ahora >= st["proximo_ts"] or (edad is not None and edad > EDAD_MAX_DIAS and ahora >= st.get("ultimo_error_ts", 0) + REINTENTO_S)

    def _subproceso(self) -> int:
        kw: dict = {}
        if os.name == "nt":
            kw["creationflags"] = 0x00004000 | 0x08000000            # BELOW_NORMAL_PRIORITY_CLASS | CREATE_NO_WINDOW
        else:
            kw["preexec_fn"] = lambda: os.nice(10)
        env = {**os.environ, "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"}
        try:
            return subprocess.run([sys.executable, "-m", "btcintel.autotrain", "--ciclo"], cwd=str(self.d.root), env=env,
                                  timeout=4 * 3600, capture_output=True, **kw).returncode
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("autotrain: no se pudo lanzar: %s", e)
            return 1

    async def run(self, espera_inicial: float = 120.0) -> None:
        if not self.activo:
            return
        await asyncio.sleep(espera_inicial)
        while True:
            try:
                if self.toca():
                    self._forzar = False
                    self.entrenando = True
                    rc = await asyncio.to_thread(self._subproceso)
                    self.entrenando = False
                    if rc != 0:
                        st = leer_estado(self.d)
                        st.update(estado="error", proximo_ts=time.time() + REINTENTO_S, ultimo_error_ts=time.time())
                        st["proximo"] = _iso(st["proximo_ts"])
                        _log(st, f"subproceso terminó con código {rc}")
                        _escribir(self.d.estado, st)
                    elif self.on_cambio:
                        self.on_cambio()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                self.entrenando = False
                log.exception("autotrain: error en el bucle")
            await asyncio.sleep(5)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="btcintel.autotrain")
    ap.add_argument("--ciclo", action="store_true")
    ap.add_argument("--rollback", choices=list(MODELOS))
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if a.rollback:
        print(rollback(Dirs(), a.rollback))
        return 0
    st = ciclo()
    print(json.dumps(vista(Dirs()), indent=1, default=float, ensure_ascii=False))
    return 0 if st.get("estado") in ("al día", "sin red") else 1


if __name__ == "__main__":
    raise SystemExit(main())

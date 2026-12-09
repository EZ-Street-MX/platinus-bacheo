"""Auto-mejora segura (docs/research/automejora.md): cada ~semana descarga klines 1m nuevos de data.binance.vision, reentrena
semáforo y rangecast con ventana móvil y SOLO reemplaza data/semaforo.json / data/rangecast.json si el candidato no empeora
en un holdout reciente (últimas 4 semanas) que el candidato no vio. Nunca toca btcintel/validated/ (modelo versionado).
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

log = logging.getLogger("btcintel.autotrain")

VISION = "https://data.binance.vision/data/futures/um"
SYMBOLS = ("BTCUSDT", "ETHUSDT")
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
        self.archivo = {"semaforo": self.data / "semaforo.json", "rango": self.data / "rangecast.json"}
        self.repo = {"semaforo": self.validated / "semaforo.json", "rango": self.validated / "rangecast.json"}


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
def metricas_semaforo(m: dict, a: dict, X: np.ndarray, desde_ms: int, h: int = 15, thr: float = 0.0025) -> dict | None:
    from .ml.corto import build_targets, origins
    from .ml.train import apply_isotonic, auc, predict_logistic
    t = a["t"]
    rng = build_targets(a, h)["range"]
    idx = origins(t)
    idx = idx[(t[idx] >= desde_ms) & np.isfinite(X[idx]).all(1) & np.isfinite(rng[idx])]
    if len(idx) < 50:
        return None
    lg = {k: np.asarray(v) for k, v in m["logit"].items()}
    p = apply_isotonic(m["iso"], predict_logistic(lg, X[idx]))
    y = (rng[idx] >= thr).astype(int)
    return {"n": int(len(idx)), "auc": auc(p, y), "brier": float(np.mean((p - y) ** 2)), "base_rate": float(y.mean())}


def decidir_semaforo(cand: dict | None, vig: dict | None) -> tuple[bool, str]:
    if cand is None or cand.get("auc") is None:
        return False, "holdout insuficiente para el candidato"
    if cand["n"] < MIN_N_SEM:
        return False, f"holdout con {cand['n']} < {MIN_N_SEM} orígenes"
    if vig is None or vig.get("auc") is None:
        return True, "sin modelo vigente evaluable; el candidato queda"
    why = []
    if cand["auc"] < vig["auc"] - TOL_AUC:
        why.append(f"AUC {cand['auc']:.4f} < vigente {vig['auc']:.4f} - {TOL_AUC}")
    if cand["brier"] > vig["brier"] + TOL_BRIER:
        why.append(f"Brier {cand['brier']:.4f} > vigente {vig['brier']:.4f} + {TOL_BRIER}")
    return (not why), "; ".join(why) or f"AUC {cand['auc']:.4f} vs {vig['auc']:.4f}, Brier {cand['brier']:.4f} vs {vig['brier']:.4f}: no empeora"


def metricas_rango(m: dict, ds: dict, sel: np.ndarray, h: int) -> dict | None:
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
    pin = float(np.mean([pinball(U, qU[:, j], q).mean() + pinball(D, qD[:, j], q).mean() for j, q in enumerate(rc.QS)]))
    pinc = float(np.mean([pinball(R, qC[:, j], q).mean() for j, q in enumerate(rc.QC)]))
    return {"n": int(len(sel)), "pinball": pin, "pinball_cierre": pinc,
            "cob_max": float(np.mean((U >= qU[:, 0]) & (U <= qU[:, 2]))), "cob_min": float(np.mean((D >= qD[:, 0]) & (D <= qD[:, 2])))}


def decidir_rango(cand: dict | None, vig: dict | None, usar_cand: bool) -> tuple[bool, str]:
    if not usar_cand:
        return False, "candidato no pasa su validación walk-forward (usar=false)"
    if cand is None or cand["n"] < MIN_N_RANGO:
        return False, "holdout insuficiente para el candidato"
    if vig is None:
        return True, "sin modelo vigente evaluable; el candidato queda"
    why = []
    for k in ("pinball", "pinball_cierre"):
        if cand[k] > vig[k] * (1 + TOL_PIN):
            why.append(f"{k} {cand[k]:.6f} > vigente {vig[k]:.6f} x{1 + TOL_PIN}")
    for k in ("cob_max", "cob_min"):
        ec, ev = abs(cand[k] - 0.8), abs(vig[k] - 0.8)
        if ec > ev + TOL_COB or ec > COB_MAX:
            why.append(f"{k} {cand[k]:.3f} se aleja de 0.80 (vigente {vig[k]:.3f})")
    return (not why), "; ".join(why) or "pinball y cobertura no empeoran"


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
    """Lo que usa el motor: data/ si existe y es válido, si no el versionado en el repo (solo lectura)."""
    for p in (d.archivo[modelo], d.repo[modelo]):
        v = _leer(p)
        if v and v.get("simbolos"):
            return v
    return None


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


def rollback(d: Dirs, modelo: str) -> str:
    """Restaura la versión archivada más reciente (y la consume). Sin historial: borra data/<modelo>.json => el motor vuelve al versionado."""
    hs = sorted((d.hist / modelo).glob("*.json"))
    dst = d.archivo[modelo]
    if hs:
        shutil.copy2(hs[-1], dst)
        hs[-1].unlink()
        msg = f"restaurada {hs[-1].name}"
    else:
        dst.unlink(missing_ok=True)
        msg = "sin historial: se usa el modelo versionado del repo"
    st = leer_estado(d)
    st.setdefault("modelos", {}).setdefault(modelo, {}).update({"reemplazado": False, "motivo": f"rollback manual: {msg}"})
    _log(st, f"rollback {modelo}: {msg}")
    _escribir(d.estado, st)
    return msg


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
    f = m.get("fecha") if modelo == "semaforo" else (_iso(m["generado"])[:10] if m.get("generado") else None)
    return at.get("version") or f, f


def edad_dias(d: Dirs, ahora: float | None = None) -> float | None:
    """Edad del modelo vigente más viejo (semáforo/rangecast) en días; None si no hay."""
    ahora = ahora or time.time()
    out = []
    for mod in ("semaforo", "rango"):
        v = vigente(d, mod)
        if not v:
            continue
        ts = v.get("generado") if mod == "rango" else None
        if ts is None and v.get("fecha"):
            try:
                ts = datetime.strptime(v["fecha"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                ts = None
        if ts:
            out.append((ahora - ts) / 86400)
    return max(out) if out else None


# ------------------------------------------------------------------ ciclo
def _entrenar_semaforo(d: Dirs, datos: dict, hold_ms: int, ahora: float) -> dict:
    from .ml import corto
    from .ml.train import apply_isotonic  # noqa: F401
    vig = vigente(d, "semaforo")
    fin = {"reemplazado": False, "motivo": "", "auc_holdout": None}
    syms = [s for s in datos if len(datos[s]["t"]) > 1500 * 20]
    if not syms:
        fin["motivo"] = "datos insuficientes"
        return fin
    limpio = corto.semaforo(tuple(syms), months=MESES_SEM, data={s: _recorte(datos[s], hold_ms - 3_600_000) for s in syms},
                            escribir=False, verbose=False)
    final = corto.semaforo(tuple(syms), months=MESES_SEM, data=datos, escribir=False, verbose=False)
    nuevo = json.loads(json.dumps(vig)) if vig else {k: v for k, v in final.items() if k != "simbolos"} | {"simbolos": {}}
    det, acept = {}, []
    for s in syms:
        a = datos[s]
        from .ml.corto import feats_B
        X, _ = feats_B(a)
        mc = metricas_semaforo(limpio["simbolos"][s], a, X, hold_ms)
        mv_ent = ((vig or {}).get("simbolos") or {}).get(s)
        mv = metricas_semaforo(mv_ent, a, X, hold_ms) if mv_ent else None
        ok, why = decidir_semaforo(mc, mv)
        vio = bool(mv_ent and mv_ent.get("ult_vela_ms", 0) > hold_ms)
        det[s] = {"candidato": mc, "vigente": mv, "ok": ok, "motivo": why, "vigente_vio_holdout": vio}
        if ok:
            nuevo["simbolos"][s] = final["simbolos"][s]
            acept.append(s)
    ref = det.get("BTCUSDT") or next(iter(det.values()))
    fin["auc_holdout"] = (ref["candidato"] or {}).get("auc")
    fin["auc_holdout_vigente"] = (ref["vigente"] or {}).get("auc")
    fin["detalle"] = det
    if acept:
        for k in ("fecha", "h_min", "umbral_rango_pct", "ventana_meses", "features", "cortes", "version"):
            if k in final:
                nuevo[k] = final[k]
        ver = time.strftime("%Y%m%d", time.gmtime(ahora))
        nuevo["autotrain"] = {"version": ver, "holdout_desde": _iso(hold_ms / 1000), "simbolos_actualizados": acept}
        archivar(d, "semaforo", ahora)
        _escribir(d.archivo["semaforo"], nuevo)
        fin.update(reemplazado=True, version=ver, motivo="; ".join(f"{s}: {det[s]['motivo']}" for s in syms))
    else:
        fin["motivo"] = "; ".join(f"{s}: {det[s]['motivo']}" for s in syms) or "sin candidatos"
    return fin


def _entrenar_rango(d: Dirs, datos: dict, hold_ms: int, ahora: float) -> dict:
    from . import rangecast as rc
    from .research import range_bt
    vig = vigente(d, "rango")
    fin = {"reemplazado": False, "motivo": "", "auc_holdout": None}
    bars = {s: {k: a[k] for k in ("t", "h", "l", "c")} for s, a in datos.items() if len(a["t"]) > 60 * 24 * 600}
    if not bars:
        fin["motivo"] = "datos insuficientes"
        return fin
    cand = range_bt.evaluate(bars, real=True)
    nuevo = json.loads(json.dumps(vig)) if vig else {"simbolos": {}}
    det, acept, rech = {}, [], []
    for s, b in bars.items():
        blk = rc.blocks(b)
        pre = rc.blocks(_recorte(b, hold_ms - 3_600_000))
        for name, h in rc.HORIZONS.items():
            ce = cand["simbolos"][s][name]
            ds = rc.dataset(blk, h)
            sel = np.nonzero(blk["t"][ds["o"]] >= hold_ms)[0]
            mc_model = rc.fit(rc.dataset(pre, h))
            mc = metricas_rango(mc_model, ds, sel, h)
            ve = ((vig or {}).get("simbolos") or {}).get(s, {}).get(name)
            mv = metricas_rango(ve["modelo"], ds, sel, h) if ve and ve.get("usar") and ve.get("modelo") else None
            ok, why = decidir_rango(mc, mv, bool(ce["usar"]))
            det[f"{s} {name}"] = {"candidato": mc, "vigente": mv, "ok": ok, "motivo": why}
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
                     generado=int(ahora), motivo="validado (autotrain)")
        nuevo["autotrain"] = {"version": ver, "holdout_desde": _iso(hold_ms / 1000), "actualizados": acept}
        archivar(d, "rango", ahora)
        _escribir(d.archivo["rango"], nuevo)
        fin.update(reemplazado=True, version=ver, motivo=f"{len(acept)} de {len(det)} horizontes actualizados" + (f"; rechazados: {rech[0]} (+{len(rech) - 1})" if rech else ""))
    else:
        fin["motivo"] = f"ninguno de {len(det)} horizontes mejora/iguala: {rech[0] if rech else 'sin candidatos'}"
    return fin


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
        vs = vigente(d, "semaforo")
        ult = max([v.get("ult_vela_ms", 0) for v in ((vs or {}).get("simbolos") or {}).values()] or [0])
        mods = {}
        if vs and fin_ms - ult < 2 * 86_400_000:
            mods["semaforo"] = {**prev.get("semaforo", {}), "reemplazado": False, "motivo": "sin datos nuevos desde el último modelo"}
        else:
            mods["semaforo"] = _entrenar_semaforo(d, datos, hold_ms, ahora)
        mods["rango"] = _entrenar_rango(d, datos, hold_ms, ahora)
        for k, v in mods.items():
            ver, fecha = _version_modelo(k, vigente(d, k))
            if not v.get("reemplazado"):
                v["version"] = ver
            v["fecha"] = fecha
            v["evaluado"] = _iso(ahora)
            _log(st, f"{k}: {'REEMPLAZADO' if v.get('reemplazado') else 'conservado'}: {v.get('motivo', '')[:200]}")
        st["modelos"] = mods
        st.update(estado="sin red" if rep["sin_red"] else "al día", ultimo=_iso(ahora), ultimo_ts=ahora,
                  proximo_ts=ahora + (REINTENTO_S if rep["sin_red"] else SEMANA_S), datos_hasta=_iso(fin_ms / 1000))
    except Exception as e:  # noqa: BLE001 — no rompe nada: registra y reintenta
        _log(st, f"ciclo falló: {type(e).__name__}: {e}")
        st.update(estado="sin red" if isinstance(e, SinRed) else "error", ultimo_error=_iso(ahora), ultimo_error_ts=ahora, proximo_ts=ahora + REINTENTO_S)
    st["proximo"] = _iso(st.get("proximo_ts"))
    st.pop("inicio", None)
    _escribir(d.estado, st)
    return st


def vista(d: Dirs, activo: bool = True, entrenando: bool = False) -> dict:
    """snapshot["automejora"] (compacto, sin detalle por horizonte)."""
    st = leer_estado(d)
    mods = {}
    for k in ("semaforo", "rango"):
        v = dict(st.get("modelos", {}).get(k) or {})
        v.pop("detalle", None)
        if not v:
            ver, fecha = _version_modelo(k, vigente(d, k))
            v = {"version": ver, "fecha": fecha, "reemplazado": False, "motivo": "aún sin evaluar"}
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
    ap.add_argument("--rollback", choices=["semaforo", "rango"])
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

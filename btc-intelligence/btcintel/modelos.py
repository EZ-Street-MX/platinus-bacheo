"""Qué modelo local (data/) puede mandar sobre el validado del repo (btcintel/validated/).

Regla única para engine, semaforo, primer_paso y autotrain: el archivo local solo se usa si su `fit_version` es la actual Y no es más
antiguo que el validado. Un local con ajuste viejo (p. ej. rangecast con smear inflado por bloques RV=0, docs/research/rango_v3_rv0.md)
se ignora y se pide al autotrain un reentreno pronto (`reentreno` en data/automejora.json). Sin `fit_version` se asume 1.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import ROOT

# Subir el número de un modelo invalida los locales hechos con un ajuste anterior (y el validado se regenera con la marca nueva).
FIT_VERSION = {"rango": 2, "semaforo": 1, "primer_paso": 3}   # primer_paso 3: + error marginal por celda (respaldo sin hora); 2: tabla v2 (rejilla 0.2-4, celdas)
ARCHIVO = {"rango": "rangecast.json", "semaforo": "semaforo.json", "primer_paso": "primer_paso.json"}
VALIDADOS = Path(__file__).parent / "validated"


def leer(p: Path) -> dict | None:
    try:
        v = json.loads(Path(p).read_text())
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def fit_version(m: dict | None) -> int:
    try:
        v = (m or {}).get("fit_version")
        return 1 if v is None else int(v)
    except (TypeError, ValueError):
        return 1


def ts_modelo(m: dict | None) -> float | None:
    """Fecha de generación (s epoch): `generado` (rangecast) o `fecha` AAAA-MM-DD (semáforo, primer_paso)."""
    if not m:
        return None
    if m.get("generado"):
        return float(m["generado"])
    try:
        return datetime.strptime(m["fecha"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def local_valido(modelo: str, local: dict | None, validado: dict | None) -> tuple[bool, str]:
    if not local:
        return False, "sin archivo local"
    if fit_version(local) < FIT_VERSION[modelo]:
        return False, f"ajuste v{fit_version(local)} < v{FIT_VERSION[modelo]} (obsoleto)"
    tl, tv = ts_modelo(local), ts_modelo(validado)
    if tv is not None and (tl is None or tl < tv):
        return False, "más antiguo que el validado"
    return True, "ok"


def elegir(modelo: str, root: Path | None = None, validated: Path | None = None) -> tuple[dict | None, str, str]:
    """(modelo, fuente 'data'|'validado'|None, motivo). Si el local existe pero no es válido, pide reentreno al autotrain."""
    root = Path(root or ROOT)
    nombre = ARCHIVO[modelo]
    val = leer(Path(validated or VALIDADOS) / nombre)
    val = val if val and (val.get("simbolos")) else None
    loc = leer(root / "data" / nombre)
    ok, why = local_valido(modelo, loc if loc and loc.get("simbolos") else None, val)
    if ok:
        return loc, "data", why
    if loc and loc.get("simbolos") and val:
        pedir_reentreno(modelo, why, root)
    return val, ("validado" if val else None), why


MIN_ENTRE_FORZADOS_S = 24 * 3600     # mínimo entre reentrenos forzados del mismo modelo (evita bucles)


def pedir_reentreno(modelo: str, motivo: str, root: Path | None = None, ahora: float | None = None) -> bool:
    """Marca en data/automejora.json que `modelo` necesita reentreno y adelanta el próximo ciclo a ya. El ciclo pasa por el MISMO gate
    (nada se instala sin evaluar). Máx. 1 pedido por modelo cada 24 h (`reentreno_ts`); un pedido vigente no se repite. Nunca lanza.
    Devuelve True si escribió un pedido nuevo."""
    try:
        ahora = ahora or time.time()
        p = Path(root or ROOT) / "data" / "automejora.json"
        st = leer(p) or {"modelos": {}, "log": [], "estado": "al día"}
        re = st.setdefault("reentreno", {})
        if modelo in re or ahora - float((st.get("reentreno_ts") or {}).get(modelo, 0)) < MIN_ENTRE_FORZADOS_S:
            return False
        re[modelo] = motivo
        st.setdefault("reentreno_ts", {})[modelo] = ahora
        st["proximo_ts"] = min(float(st.get("proximo_ts") or 0) or ahora, ahora)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(st, indent=1, default=float))
        tmp.replace(p)
        return True
    except Exception:  # noqa: BLE001 — pedir reentreno nunca tumba la carga
        return False


def pedir_desde_aprendizaje(apr: dict | None, root: Path | None = None) -> list[str]:
    """snapshot["aprendizaje"]["reentreno"] = {pedir, modelos} (feedback.reentreno_pedido): pide a autotrain esos modelos."""
    r = (apr or {}).get("reentreno") or {}
    if not r.get("pedir"):
        return []
    return [m for m in r.get("modelos") or [] if m in FIT_VERSION and pedir_reentreno(m, "calibración en vivo rota (feedback)", root)]

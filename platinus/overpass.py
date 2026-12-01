"""Cliente Overpass con caché en disco y espejos en orden de preferencia."""

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx

from . import config


class OverpassError(RuntimeError):
    """Ningún espejo respondió correctamente."""


def _ruta_cache(query: str) -> Path:
    return config.CACHE_DIR / f"{hashlib.sha256(query.encode()).hexdigest()}.json"


def _leer_cache(ruta: Path) -> dict | None:
    try:
        if time.time() - ruta.stat().st_mtime > config.CACHE_TTL_S:
            return None
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _escribir_cache(ruta: Path, data: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(f".{uuid4().hex}.tmp")  # único: evita carreras entre hilos/procesos
    try:
        tmp.write_text(json.dumps(data), encoding="utf-8")
        for intento in range(8):  # Windows: replace falla si otro hilo acaba de reemplazar el destino
            try:
                tmp.replace(ruta)
                break
            except PermissionError:
                if intento == 7:
                    raise
                time.sleep(0.01 * (intento + 1))
    finally:
        tmp.unlink(missing_ok=True)


def _respuesta_valida(resp: httpx.Response) -> dict:
    resp.raise_for_status()
    data = resp.json()
    remark = str(data.get("remark", ""))
    if "error" in remark.lower() or "timed out" in remark.lower():
        raise ValueError(f"Overpass remark: {remark[:120]}")
    return data


def fetch(
    query: str,
    *,
    usar_cache: bool = True,
    espejos: list[str] | None = None,
    timeout_s: float | None = None,
    limite_total_s: float | None = None,
) -> dict:
    """Ejecuta `query` (Overpass QL, salida JSON). Agrega `_platinus` {espejo, obtenido_utc}.
    `limite_total_s` corta los reintentos al agotarse (evita esperas de decenas de minutos)."""
    ruta = _ruta_cache(query)
    if usar_cache and (cacheado := _leer_cache(ruta)) is not None:
        return cacheado
    errores: list[str] = []
    headers = {"User-Agent": config.USER_AGENT}
    fin = time.monotonic() + (limite_total_s or config.LIMITE_TOTAL_S)
    with httpx.Client(timeout=timeout_s or config.TIMEOUT_S, headers=headers) as cliente:
        for espejo in (config.ESPEJOS_OVERPASS if espejos is None else espejos) * config.RONDAS_ESPEJOS:
            for intento in range(config.INTENTOS_POR_ESPEJO):
                if time.monotonic() > fin:
                    raise OverpassError("tiempo límite agotado: " + " | ".join(errores[-4:]))
                try:
                    data = _respuesta_valida(cliente.post(espejo, data={"data": query}))
                except (httpx.HTTPError, ValueError) as exc:
                    errores.append(f"{espejo} intento {intento + 1}: {type(exc).__name__} {str(exc)[:80]}")
                    if intento < config.INTENTOS_POR_ESPEJO - 1:
                        time.sleep(config.BACKOFF_S * (intento + 1))
                    continue
                data["_platinus"] = {
                    "espejo": espejo,
                    "obtenido_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                }
                _escribir_cache(ruta, data)
                return data
    raise OverpassError("Overpass no disponible: " + " | ".join(errores[-4:]))

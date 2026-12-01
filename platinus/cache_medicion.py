"""Caché en disco para mediciones y correcciones, con escritura atómica."""

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from . import config

_MAX_ENTRADAS = 128
_MAX_BYTES = 32 * 1024**2
_MAX_DISCO = 256 * 1024**2
_TTL_S = 7 * 86400


def firma(ruta: Path):
    ruta = Path(ruta)
    try:
        st = ruta.stat()
    except OSError:
        return str(ruta.absolute()), None
    return str(ruta.resolve()), st.st_size, st.st_mtime_ns, st.st_ctime_ns


def firma_ortofoto(ruta):
    ruta = Path(ruta)
    mosaico = ruta.with_name(ruta.stem + "-teselas")
    return firma(ruta), [firma(p) for p in sorted(mosaico.glob("*")) if p.is_file()]


def ejecutar(espacio, clave, calcular):
    """Falla de forma abierta si el almacenamiento no está disponible."""
    llave = json.dumps(clave, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(llave.encode()).hexdigest()
    carpeta = config.DATA_DIR / "cache-mediciones" / espacio
    ruta = carpeta / f"{digest}.json"
    try:
        st = ruta.stat()
        if st.st_size <= _MAX_BYTES and time.time() - st.st_mtime <= _TTL_S:
            return json.loads(ruta.read_bytes())
    except (OSError, ValueError):
        pass
    resultado = calcular()
    try:
        datos = json.dumps(resultado, ensure_ascii=False, allow_nan=False).encode()
        if len(datos) <= _MAX_BYTES:
            _guardar(carpeta, ruta, datos)
    except (OSError, ValueError, TypeError):
        pass
    return resultado


def _guardar(carpeta, ruta, datos):
    carpeta.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with tempfile.NamedTemporaryFile(dir=carpeta, delete=False) as f:
            temporal = Path(f.name)
            f.write(datos)
        os.replace(temporal, ruta)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)
    antiguas = []
    for p in carpeta.glob("*.json"):
        try:
            st = p.stat()
            antiguas.append((st.st_mtime, p, st.st_size))
        except FileNotFoundError:
            continue
    acumulado = 0
    for i, (_, p, cantidad) in enumerate(sorted(antiguas, reverse=True)):
        acumulado += cantidad
        if i >= _MAX_ENTRADAS or acumulado > _MAX_DISCO:
            p.unlink(missing_ok=True)

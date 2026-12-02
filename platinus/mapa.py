"""Mapa de diagnóstico: resultados unificados guardados por vialidad y versión de motor (sin recalcular)."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unicodedata
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from . import __version__, cache_medicion, config

router = APIRouter(prefix="/api/mapa")
_ETIQUETA = re.compile(r"[^a-z0-9._-]+")


def version_motor() -> str:
    """Versión del motor: PLATINUS_MOTOR o `<paquete>+c<CACHE_VERSION>-<hash de config>` (cambia sola)."""
    env = os.getenv("PLATINUS_MOTOR")
    if env:
        return _etiqueta(env)
    return f"{__version__}+c{cache_medicion.CACHE_VERSION}-{cache_medicion.firma_config()[:8]}"


def _etiqueta(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()
    return _ETIQUETA.sub("-", s).strip("-.")[:60] or "x"


def _raiz() -> Path:
    return config.DATA_DIR / "resultados"


def _ruta(nombre: str, motor: str) -> Path:
    return _raiz() / _etiqueta(motor) / f"{_etiqueta(nombre)}.json"


def guardar(nombre: str, resultado: dict, motor: str | None = None) -> Path:
    ruta = _ruta(nombre, motor or version_motor())
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, ruta)  # escritura atómica
    _meta(ruta, nombre)
    return ruta


def _meta(ruta: Path, nombre: str) -> None:
    ruta.with_suffix(".meta").write_text(json.dumps({"nombre": nombre}, ensure_ascii=False), encoding="utf-8")


def cargar(nombre: str, motor: str | None = None) -> dict | None:
    ruta = _ruta(nombre, motor or version_motor())
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def listar() -> dict:
    """{vialidad_etiqueta: {"nombre": str, "motores": [...]}} y motor vigente."""
    vias: dict[str, dict] = {}
    for carpeta in sorted(p for p in _raiz().glob("*") if p.is_dir()):
        for f in carpeta.glob("*.json"):
            d = vias.setdefault(f.stem, {"nombre": f.stem, "motores": []})
            d["motores"].append(carpeta.name)
            try:  # nombre legible, sin cargar el JSON entero: se guarda en el sidecar
                d["nombre"] = json.loads(f.with_suffix(".meta").read_text(encoding="utf-8"))["nombre"]
            except (OSError, ValueError, KeyError):
                pass
    return {"motor_vigente": version_motor(), "vialidades": list(vias.values())}


@router.get("/vialidades")
def api_vialidades() -> dict:
    return listar()


@router.get("/resultado")
def api_resultado(
    nombre: Annotated[str, Query(min_length=1, max_length=120)],
    motor: Annotated[str | None, Query(max_length=60)] = None,
    calcular: bool = False,
) -> dict:
    """Resultado guardado; solo recalcula con `calcular=true` y sobre el motor vigente."""
    res = cargar(nombre, motor)
    if res is not None:
        return res
    if not calcular or (motor and _etiqueta(motor) != _etiqueta(version_motor())):
        raise HTTPException(404, "Sin resultado guardado para esa vialidad y versión de motor")
    from . import unificada

    try:
        res = unificada.medir_auto([nombre])
    except Exception as e:
        raise HTTPException(502, "No se pudo completar la medición unificada") from e
    guardar(nombre, res)
    return res


def importar(nombre: str, ruta_json: Path, motor: str | None = None) -> Path:
    """Registra un JSON unificado ya calculado como versión `motor` (p. ej. el motor anterior)."""
    res = json.loads(Path(ruta_json).read_text(encoding="utf-8"))
    return guardar(nombre, res, motor)


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python -m platinus.mapa", description=importar.__doc__)
    ap.add_argument("nombre")
    ap.add_argument("json", type=Path)
    ap.add_argument("--motor", help="etiqueta de versión (por omisión, la vigente)")
    a = ap.parse_args(argv)
    print(importar(a.nombre, a.json, a.motor))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

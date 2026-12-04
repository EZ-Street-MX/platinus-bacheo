"""Endpoints de la capa «Ciudad completa»: teselas, resumen de ciudad y búsqueda entre todas las vías."""
from __future__ import annotations

import json
import unicodedata
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import Response

from . import capa_ciudad

router = APIRouter(prefix="/api/mapa/ciudad")
_VACIA = b'{"type":"FeatureCollection","features":[]}'
_cache: dict = {"mtime": None, "idx": None, "nombres": []}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
    return s.replace("boulevard", "bulevar").strip()


def _indice() -> dict:
    """Índice de la capa con caché por mtime (puede pesar varios MB con miles de vías)."""
    ruta = capa_ciudad.dir_capa() / "_indice.json"
    try:
        mt = ruta.stat().st_mtime_ns
    except OSError:
        _cache.update(mtime=None, idx=None, nombres=[])
        return {"version": capa_ciudad.VERSION, "fuentes": {}}
    if _cache["mtime"] != mt:
        idx = capa_ciudad.leer_indice()
        _cache.update(mtime=mt, idx=idx,
                      nombres=[(_norm(f["nombre"]), k) for k, f in idx["fuentes"].items()])
    return _cache["idx"]


@router.get("/niveles")
def api_niveles() -> dict:
    return {"niveles": sorted(capa_ciudad.NIVELES), "generado": _indice().get("generado")}


@router.get("/teselas/{z}/{x}/{y}.geojson")
def api_tesela(z: int, x: int, y: int) -> Response:
    """Tesela precomputada; sin contenido = colección vacía (no 404: el cliente no genera errores)."""
    cab = {"Cache-Control": "public, max-age=300"}
    if z not in capa_ciudad.NIVELES or not (0 <= x < 2**z and 0 <= y < 2**z):
        return Response(_VACIA, media_type="application/geo+json", headers=cab)
    ruta = capa_ciudad.dir_capa() / str(z) / str(x) / f"{y}.geojson"
    try:
        cuerpo = ruta.read_bytes()
    except OSError:
        cuerpo = _VACIA
    return Response(cuerpo, media_type="application/geo+json", headers=cab)


@router.get("/resumen")
def api_resumen() -> dict:
    """`_ciudad_resumen.json` (scripts/resumen_ciudad.py) si existe; si no, agregado del índice de la capa.

    Esquema mínimo que espera el mapa (claves ausentes se completan con el respaldo):
    m2_por_categoria{medido,inferido,estimado,incierto,excluido}, km_medidos, km_red, cobertura_red_pct,
    vias_con_nombre, vias_sin_nombre, estimado_reciente_m2[min,max], generado, fuente.
    """
    resp = capa_ciudad.resumen_respaldo(_indice())
    try:
        d = json.loads((capa_ciudad.raiz() / "_ciudad_resumen.json").read_text(encoding="utf-8"))
        if isinstance(d, dict):
            resp = {**resp, **{k: v for k, v in d.items() if v is not None}, "respaldo": False}
            resp.setdefault("fuente", "_ciudad_resumen.json")
            return resp
    except (OSError, ValueError):
        pass
    resp["respaldo"] = True
    return resp


@router.get("/buscar")
def api_buscar(q: Annotated[str, Query(min_length=1, max_length=80)],
               limite: Annotated[int, Query(ge=1, le=50)] = 15) -> dict:
    """Búsqueda por nombre entre todas las vías de la capa (con y sin nombre, estimado reciente)."""
    idx = _indice()
    n = _norm(q)
    pares = [(k, nom) for nom, k in _cache["nombres"] if n in nom]
    pares.sort(key=lambda p: (not p[1].startswith(n), len(p[1]), p[1]))
    out = []
    for k, _ in pares[:limite]:
        f = idx["fuentes"][k]
        out.append({"k": k, "nombre": f["nombre"], "tipo": f["tipo"], "bbox": f.get("bbox"),
                    "m2": f.get("m2"), "abrible": f["tipo"] == "v7"})
    return {"total": len(pares), "resultados": out}


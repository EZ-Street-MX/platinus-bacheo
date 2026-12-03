"""Endpoints de imágenes base del mapa web (teselas XYZ de mosaico). Solo visualización."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response

from . import imagenes

router = APIRouter(prefix="/api/mapa/imagen")


@router.get("/capas")
def api_capas() -> dict:
    return imagenes.metadatos()


@router.get("/{capa}/{z}/{x}/{y}")
def api_tesela(capa: str, z: int, x: int, y: int) -> Response:
    if capa not in imagenes.CAPAS:
        raise HTTPException(404, "Capa de imagen desconocida")
    try:
        datos, tipo = imagenes.tesela(capa, z, x, y)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    return Response(datos, media_type=tipo, headers={"Cache-Control": "public, max-age=86400"})

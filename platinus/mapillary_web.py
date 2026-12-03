"""Config del visor Mapillary para el navegador (client token desde la variable de entorno MLY)."""
from __future__ import annotations

import os

from fastapi import APIRouter

router = APIRouter(prefix="/api/mapa/mapillary")


@router.get("/config")
def api_mly_config() -> dict:
    """Client token de Mapillary (pensado para el navegador); nunca se guarda en el repositorio."""
    token = os.environ.get("MLY", "").strip()
    return {"disponible": bool(token), "token": token or None}

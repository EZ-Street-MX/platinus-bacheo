"""Evidencia opcional de superficie vial desde miniaturas autorizadas de Mapillary."""

import io
import os
from urllib.parse import quote, urlsplit

import httpx
import numpy as np
from PIL import Image, UnidentifiedImageError
from shapely.geometry import Point

from . import cache_medicion, correcciones, geo

_URL = "https://graph.mapillary.com/images"
_VERSION = "textura-juntas-v1"
_MAX_BYTES = 768 * 1024


def _periodicas(gris):
    saltos = abs(np.diff(gris, axis=0))
    filas = np.flatnonzero(np.mean(saltos >= 0.09, axis=1) >= 0.55)
    if not len(filas):
        return False
    bordes = filas[np.r_[True, np.diff(filas) > 4]]
    pasos = np.diff(bordes)
    if len(pasos) < 2:
        return False
    centro = np.median(pasos)
    return bool(centro >= 5 and np.all(abs(pasos - centro) <= 0.35 * centro))


def clasificar(rgb: np.ndarray) -> dict:
    """Heurística local. Usa solo la parte central inferior y se abstiene con señal ambigua."""
    if rgb.ndim != 3 or rgb.shape[2] < 3 or min(rgb.shape[:2]) < 48:
        return {
            "material": "desconocido",
            "confianza_heuristica": "baja",
            "indicios": ["recorte insuficiente"],
        }
    h, w = rgb.shape[:2]
    recorte = rgb[int(0.52 * h) : int(0.94 * h), int(0.2 * w) : int(0.8 * w), :3].astype(np.float32) / 255
    gris = recorte.mean(axis=2)
    luminosidad = float(np.median(gris))
    neutral = float(np.mean(np.ptp(recorte, axis=2) < 0.16))
    juntas = _periodicas(gris)
    if neutral >= 0.8 and juntas and luminosidad >= 0.48:
        return {
            "material": "concreto",
            "confianza_heuristica": "media",
            "indicios": ["juntas transversales periódicas"],
        }
    if neutral >= 0.85 and not juntas and 0.17 <= luminosidad <= 0.48 and 0.008 <= gris.std() <= 0.13:
        return {
            "material": "asfalto",
            "confianza_heuristica": "baja",
            "indicios": ["tono oscuro y textura sin juntas"],
        }
    return {"material": "desconocido", "confianza_heuristica": "baja", "indicios": ["señal insuficiente"]}


def _cdn(url):
    p = urlsplit(url)
    host = p.hostname or ""
    return (
        p.scheme == "https"
        and not p.username
        and not p.password
        and p.port in (None, 443)
        and any(host == dominio or host.endswith("." + dominio) for dominio in ("fbcdn.net", "mapillary.com"))
    )


def _leer_miniatura(cliente, url):
    if not _cdn(url):
        raise ValueError("Miniatura fuera del CDN autorizado")
    with cliente.stream("GET", url, follow_redirects=False) as r:
        r.raise_for_status()
        buffer = bytearray()
        for bloque in r.iter_bytes():
            buffer.extend(bloque)
            if len(buffer) > _MAX_BYTES:
                raise ValueError("Miniatura demasiado grande")
    with Image.open(io.BytesIO(buffer)) as img:
        if img.width * img.height > 512**2:
            raise ValueError("Se esperaba una miniatura de hasta 512 px")
        return np.asarray(img.convert("RGB"))


def _buscar(segmento, cliente, token):
    region = segmento.buffer(15)
    oeste, sur, este, norte = region.bounds
    w, s = geo.punto_a_wgs84(oeste, sur)
    e, n = geo.punto_a_wgs84(este, norte)
    r = cliente.get(
        _URL,
        params={
            "bbox": f"{w},{s},{e},{n}",
            "limit": 100,
            "fields": "id,computed_geometry,captured_at,thumb_256_url",
        },
        headers={"Authorization": f"OAuth {token}"},
    )
    r.raise_for_status()
    candidatos = []
    for item in r.json().get("data", []):
        g = item.get("computed_geometry")
        url = item.get("thumb_256_url")
        if not g or not url or not item.get("id"):
            continue
        try:
            punto = correcciones._utm(g, {"Point"})
        except (ValueError, KeyError, TypeError):
            continue
        if not isinstance(punto, Point):
            continue
        distancia = segmento.distance(punto)
        if distancia <= 15:
            candidatos.append((distancia, item))
    return sorted(candidatos, key=lambda t: (t[0], str(t[1]["id"])))


def evidencia(geometria_wgs84: dict, *, cliente=None) -> dict:
    """Busca evidencia complementaria para un segmento LineString. No modifica la medición."""
    token = os.getenv("MAPILLARY_TOKEN")
    if not token:
        return {"estado": "desactivado", "material": "desconocido"}
    tramo = correcciones._utm(geometria_wgs84, {"LineString"})
    if tramo.length > 1000:
        raise ValueError("Divide la consulta en segmentos de hasta 1000 m")
    if cliente is None:
        with httpx.Client(timeout=12, follow_redirects=False) as sesion:
            return _evidencia(tramo, sesion, token)
    return _evidencia(tramo, cliente, token)


def _evidencia(tramo, cliente, token):
    try:
        candidatos = _buscar(tramo, cliente, token)
    except (httpx.HTTPError, ValueError):
        return {"estado": "fuente_no_disponible", "material": "desconocido"}
    for distancia, foto in candidatos[:3]:
        try:
            resultado = cache_medicion.ejecutar(
                "mapillary-evidencia-v1",
                (str(foto["id"]), _VERSION),
                lambda url=foto["thumb_256_url"]: clasificar(_leer_miniatura(cliente, url)),
            )
        except (httpx.HTTPError, ValueError, UnidentifiedImageError):
            continue
        if resultado["material"] != "desconocido":
            return {
                "estado": "evidencia",
                **resultado,
                "distancia_m": round(distancia, 2),
                "imagen_id": str(foto["id"]),
                "captured_at": foto.get("captured_at"),
                "referencia": "https://www.mapillary.com/app/?pKey=" + quote(str(foto["id"]), safe=""),
                "fuente": "Mapillary",
                "licencia": "CC BY-SA 4.0",
                "metodo": _VERSION,
            }
    return {"estado": "sin_evidencia", "material": "desconocido"}

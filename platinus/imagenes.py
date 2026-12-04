"""Teselas XYZ de MOSAICO para el mapa web: ortofotos INEGI 2010, Sentinel-2 2025 y OAM 2020.
Índice de extensiones de hojas -> compone las que intersectan la tesela -> caché en disco
data/teselas/<capa>/{z}/{x}/{y}.(jpg|png). Solo visualización; no interviene en mediciones.
Pregenerar: python -m platinus.imagenes <capa> <zmin> <zmax>"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from rasterio import open as abrir
from rasterio.enums import Resampling
from rasterio.warp import transform_bounds

from . import config
from .anotaciones import limites_tesela, tesela_rgba

CAPAS: dict[str, dict] = {
    "inegi2010": {
        "nombre": "Ortofoto INEGI 2010 (1 m)", "resolucion_m": 1.0, "native_zoom": 17,
        "fuente": "INEGI, ortofoto digital 1:10 000, 41 hojas, vuelo ago-2010",
        "atribucion": "INEGI, Ortofoto 2010, Libre Uso MX", "patron": "ortofotos/*.tif",
    },
    "s2_2025": {
        "nombre": "Sentinel-2 2025 (10 m)", "resolucion_m": 10.0, "native_zoom": 14,
        "fuente": "Sentinel-2 L2A (earth-search/sentinel-cogs), compuesto mediano true-color mar-jun 2025",
        "atribucion": "Copernicus Sentinel-2 2025", "patron": "imagenes/s2_2025.tif",
    },
    "oam2020": {
        "nombre": "OAM 2020 (6.5 cm)", "resolucion_m": 0.0746, "native_zoom": 20,
        "fuente": "OpenAerialMap (tirogue), escenas sueltas, cobertura parcial",
        "atribucion": "OpenAerialMap CC-BY", "patron": "recientes/oam*/*.tif",
    },
}
_TRANSPARENTE = BytesIO()
Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(_TRANSPARENTE, format="PNG")
TRANSPARENTE = _TRANSPARENTE.getvalue()


@dataclass
class Indice:
    # (ruta, bounds EPSG:3857)
    hojas: list[tuple[Path, tuple[float, float, float, float]]] = field(default_factory=list)
    firma: tuple = ()


_indices: dict[tuple[str, str], Indice] = {}


def _rutas(capa: str) -> list[Path]:
    return sorted(config.DATA_DIR.glob(CAPAS[capa]["patron"]))


def indice(capa: str) -> Indice:
    """Extensiones (EPSG:3857) de todas las hojas de la capa; se recalcula si cambian archivos."""
    if capa not in CAPAS:
        raise KeyError(capa)
    rutas = _rutas(capa)
    firma = tuple((r.name, r.stat().st_mtime_ns) for r in rutas)
    clave = (capa, str(config.DATA_DIR))
    previo = _indices.get(clave)
    if previo and previo.firma == firma:
        return previo
    hojas = []
    for r in rutas:
        with abrir(r) as src:
            hojas.append((r, tuple(transform_bounds(src.crs, "EPSG:3857", *src.bounds))))
    _indices[clave] = nuevo = Indice(hojas, firma)
    return nuevo


def hojas_que_intersectan(capa: str, z: int, x: int, y: int) -> list[Path]:
    o, s, e, n = limites_tesela(z, x, y)
    return [r for r, (a, b, c, d) in indice(capa).hojas if a < e and c > o and b < n and d > s]


def componer(capa: str, z: int, x: int, y: int) -> np.ndarray | None:
    """Mosaico RGBA 256x256 de las hojas que intersectan; None si no hay ninguna."""
    rutas = hojas_que_intersectan(capa, z, x, y)
    if not rutas:
        return None
    lienzo = np.zeros((256, 256, 4), np.uint8)
    for r in rutas:
        t = tesela_rgba(r, z, x, y, Resampling.bilinear)
        libre = lienzo[..., 3] == 0
        lienzo[libre] = t[libre]
        if lienzo[..., 3].min() == 255:
            break
    return lienzo if lienzo[..., 3].any() else None


def _codificar(rgba: np.ndarray) -> tuple[bytes, str]:
    buf = BytesIO()
    if rgba[..., 3].min() == 255:  # sin bordes: JPEG (mucho más liviano)
        Image.fromarray(rgba[..., :3]).save(buf, format="JPEG", quality=85)
        return buf.getvalue(), "image/jpeg"
    Image.fromarray(rgba).save(buf, format="PNG")
    return buf.getvalue(), "image/png"


def dir_cache(capa: str) -> Path:
    return config.DATA_DIR / "teselas" / capa


def tesela(capa: str, z: int, x: int, y: int) -> tuple[bytes, str]:
    """(bytes, media_type); lee la caché en disco o compone y guarda. Sin cobertura: PNG transparente."""
    if capa not in CAPAS:
        raise KeyError(capa)
    limites_tesela(z, x, y)  # valida el índice
    base = dir_cache(capa) / str(z) / str(x)
    for ext, mt in (("jpg", "image/jpeg"), ("png", "image/png")):
        f = base / f"{y}.{ext}"
        if f.exists():
            return f.read_bytes(), mt
    rgba = componer(capa, z, x, y)
    if rgba is None:
        return TRANSPARENTE, "image/png"
    datos, mt = _codificar(rgba)
    base.mkdir(parents=True, exist_ok=True)
    f = base / f"{y}.{'jpg' if mt == 'image/jpeg' else 'png'}"
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(datos)
    tmp.replace(f)  # atómico: nunca se sirve una tesela a medio escribir
    return datos, mt


def _meta_fecha(capa: str) -> dict:
    d = config.DATA_DIR
    if capa == "s2_2025":
        f = d / "imagenes" / "s2_2025.json"
        if f.exists():
            m = json.loads(f.read_text())
            return {"fecha": f"{m['fecha_ini']} a {m['fecha_fin']}", "n_escenas": m["n_escenas"]}
        return {"fecha": "2025"}
    if capa == "inegi2010":
        fechas = set()
        for r in _rutas(capa):
            j = r.with_suffix(".json")
            if j.exists():
                fechas.add(json.loads(j.read_text()).get("fecha", "")[:7])
        return {"fecha": ", ".join(sorted(f for f in fechas if f)) or "2010"}
    fechas = set()
    for r in _rutas(capa):
        for j in (r.with_suffix(".json"), r.parent / "meta.json"):
            if j.exists():
                m = json.loads(j.read_text())
                fechas.add(str(m.get("fecha") or m.get("acquisition_start", ""))[:10])
    return {"fecha": ", ".join(sorted(f for f in fechas if f)) or "2020"}


def metadatos() -> dict:
    capas = []
    for k, c in CAPAS.items():
        idx = indice(k)
        ext = None
        if idx.hojas:
            b = np.array([h[1] for h in idx.hojas])
            ext = list(transform_bounds("EPSG:3857", "EPSG:4326",
                                        b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()))
        capas.append({"id": k, **{q: c[q] for q in ("nombre", "resolucion_m", "fuente", "atribucion")},
                      "native_zoom": c["native_zoom"], "disponible": bool(idx.hojas),
                      "n_hojas": len(idx.hojas),
                      "extension_wgs84": ext, **_meta_fecha(k)})
    return {"capas": capas, "url": "/api/mapa/imagen/{capa}/{z}/{x}/{y}"}


def pregenerar(capa: str, zmin: int, zmax: int) -> dict:
    """Pregenera la caché de teselas z=zmin..zmax dentro de la extensión de la capa. Devuelve tiempos."""
    from math import floor, pi

    idx = indice(capa)
    if not idx.hojas:
        return {}
    b = np.array([h[1] for h in idx.hojas])
    o, s, e, n = b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()
    mitad = pi * 6378137
    out = {}
    for z in range(zmin, zmax + 1):
        lado = 2 * mitad / 2**z
        t0 = time.time()
        cnt = 0
        for x in range(floor((o + mitad) / lado), floor((e + mitad) / lado) + 1):
            for y in range(floor((mitad - n) / lado), floor((mitad - s) / lado) + 1):
                if hojas_que_intersectan(capa, z, x, y):
                    tesela(capa, z, x, y)
                    cnt += 1
        out[z] = {"teselas": cnt, "s": round(time.time() - t0, 1)}
        print(capa, z, out[z], flush=True)
    return out


if __name__ == "__main__":
    pregenerar(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))

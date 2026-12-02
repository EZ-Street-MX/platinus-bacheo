"""Fuente de datos Mapillary por vía: metadatos de imágenes cercanas al eje OSM, con caché local.

Solo datos (sin medición). Token: variable de entorno MAPILLARY_TOKEN o MLY (nunca en archivos).
Caché: data/mapillary/<slug>/meta.json (+ img/ miniaturas) y
data/mapillary/_celdas/ (respuestas por celda, compartidas).
Imágenes CC BY-SA 4.0 (atribución a Mapillary y sus contribuyentes).
"""

import hashlib
import json
import math
import os
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
from shapely.geometry import MultiPoint, Point
from shapely.ops import unary_union

from . import config, geo, names

URL = "https://graph.mapillary.com/images"
CAMPOS = (
    "id,captured_at,computed_geometry,computed_compass_angle,computed_altitude,"
    "camera_type,camera_parameters,sequence,sfm_cluster,thumb_2048_url"
)
LIMITE_API = 2000
CELDA_GRADOS = 0.004  # ~400 m: pocas celdas saturadas
MIN_CELDA_GRADOS = 0.0005  # ~50 m: no subdividir más
DIST_MAX_M = 25.0
ANIO_MIN = 2023
RAIZ = Path(os.getenv("PLATINUS_MAPILLARY_DIR") or config.DATA_DIR / "mapillary")

Get = Callable[[str, dict, dict], dict]


def token() -> str:
    t = os.environ.get("MAPILLARY_TOKEN") or os.environ.get("MLY")
    if not t:
        raise RuntimeError("falta MAPILLARY_TOKEN (o MLY) en el entorno")
    return t


def slug(nombre: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", names.quitar_acentos(nombre).lower()).strip("_")


def get_http(url: str, params: dict, headers: dict, *, reintentos: int = 4, pausa: float = 1.0) -> dict:
    """GET JSON con backoff exponencial ante 429/5xx/errores de red."""
    ultimo: Exception | None = None
    for i in range(reintentos):
        try:
            r = httpx.get(url, params=params, headers=headers, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            ultimo = e
            if (
                isinstance(e, httpx.HTTPStatusError)
                and e.response.status_code < 429
                and e.response.status_code != 408
            ):
                break  # 4xx definitivo (token, parámetros)
            time.sleep(pausa * 2**i)
    raise RuntimeError(f"Mapillary: fallo tras {reintentos} intentos: {type(ultimo).__name__}") from ultimo


def _cabeceras() -> dict:
    return {"Authorization": f"OAuth {token()}"}


def _inicio_iso(anio_min: int) -> str:
    return f"{anio_min:04d}-01-01T00:00:00Z"


def _celdas_cubren(lineas_utm: list, margen_m: float, tam: float) -> list[tuple[float, float, float, float]]:
    """Celdas (w,s,e,n) WGS84 de lado `tam` que intersectan el buffer de las líneas."""
    zona = unary_union(lineas_utm).buffer(margen_m)
    if zona.is_empty:
        return []
    lon0, lat0, lon1, lat1 = _bbox_wgs(zona)
    celdas = []
    i0, i1 = math.floor(lon0 / tam), math.floor(lon1 / tam)
    j0, j1 = math.floor(lat0 / tam), math.floor(lat1 / tam)
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            c = (i * tam, j * tam, (i + 1) * tam, (j + 1) * tam)
            if _poligono_utm(c).intersects(zona):
                celdas.append(c)
    return celdas


def _bbox_wgs(geom_utm) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = geom_utm.bounds
    esq = [geo.punto_a_wgs84(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
    lons, lats = [p[0] for p in esq], [p[1] for p in esq]
    return min(lons), min(lats), max(lons), max(lats)


def _poligono_utm(c: tuple[float, float, float, float]):
    w, s, e, n = c
    return MultiPoint(geo.a_utm([w, e, w, e], [s, s, n, n])).convex_hull


def _clave_celda(c: tuple, anio_min: int) -> str:
    return hashlib.sha1(f"{c}|{anio_min}|{CAMPOS}".encode()).hexdigest()[:16]


def consultar_celda(
    c: tuple[float, float, float, float], anio_min: int, get: Get, dir_celdas: Path, estado: dict
) -> list[dict]:
    """Imágenes de una celda; si llega al límite de la API, subdivide en 4. Caché por celda."""
    f = dir_celdas / f"{_clave_celda(c, anio_min)}.json"
    if f.is_file():
        estado["cache"] = estado.get("cache", 0) + 1
        return json.loads(f.read_text())
    params = {
        "bbox": ",".join(f"{v:.6f}" for v in c),
        "fields": CAMPOS,
        "limit": LIMITE_API,
        "start_captured_at": _inicio_iso(anio_min),
    }
    datos = get(URL, params, _cabeceras()).get("data", [])
    estado["consultas"] = estado.get("consultas", 0) + 1
    w, s, e, n = c
    if len(datos) >= LIMITE_API and (e - w) / 2 >= MIN_CELDA_GRADOS:
        mw, mn = (w + e) / 2, (s + n) / 2
        datos = []
        for sub in ((w, s, mw, mn), (mw, s, e, mn), (w, mn, mw, n), (mw, mn, e, n)):
            datos += consultar_celda(sub, anio_min, get, dir_celdas, estado)
    elif len(datos) >= LIMITE_API:
        estado["saturadas"] = estado.get("saturadas", 0) + 1
    dir_celdas.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(datos))
    return datos


def _registro(d: dict) -> dict | None:
    g = (d.get("computed_geometry") or {}).get("coordinates")
    if not g or d.get("captured_at") is None:
        return None
    sfm = d.get("sfm_cluster") or {}
    return {
        "id": str(d["id"]),
        "captured_at": int(d["captured_at"]),
        "computed_geometry": {"type": "Point", "coordinates": g},
        "computed_compass_angle": d.get("computed_compass_angle"),
        "computed_altitude": d.get("computed_altitude"),
        "camera_type": d.get("camera_type"),
        "camera_parameters": d.get("camera_parameters"),
        "sequence": d.get("sequence"),
        "sfm_cluster_url": sfm.get("url") if isinstance(sfm, dict) else None,
        "thumb_2048_url": d.get("thumb_2048_url"),
    }


def filtrar(
    datos: list[dict], lineas_utm: list, *, anio_min: int = ANIO_MIN, dist_max_m: float = DIST_MAX_M
) -> list[dict]:
    """Deduplica por id; conserva fecha >= anio_min y distancia al eje <= dist_max_m (añade dist_eje_m)."""
    corte = datetime(anio_min, 1, 1, tzinfo=UTC).timestamp() * 1000
    eje = unary_union(lineas_utm)
    vistos: dict[str, dict] = {}
    for d in datos:
        r = _registro(d)
        if not r or r["id"] in vistos or r["captured_at"] < corte:
            continue
        lon, lat = r["computed_geometry"]["coordinates"][:2]
        ((x, y),) = geo.a_utm([lon], [lat])
        dist = eje.distance(Point(x, y))
        if dist <= dist_max_m:
            r["dist_eje_m"] = round(dist, 1)
            vistos[r["id"]] = r
    return sorted(vistos.values(), key=lambda r: (str(r["sequence"]), r["captured_at"]))


def _lineas(corredor) -> list:
    return [v.linea for v in corredor.vias if v.linea is not None]


def obtener(
    nombre: str,
    *,
    anio_min: int = ANIO_MIN,
    dist_max_m: float = DIST_MAX_M,
    get: Get = get_http,
    corredor=None,
    raiz: Path | None = None,
    forzar: bool = False,
) -> dict:
    """Metadatos Mapillary cerca del eje de `nombre`; usa data/mapillary/<slug>/meta.json si existe
    con los mismos parámetros."""
    raiz = Path(raiz or RAIZ)
    destino = raiz / slug(nombre)
    meta_f = destino / "meta.json"
    if meta_f.is_file() and not forzar:
        meta = json.loads(meta_f.read_text())
        p = meta.get("parametros", {})
        if p.get("anio_min") == anio_min and p.get("dist_max_m") == dist_max_m:
            return meta
    if corredor is None:
        from . import corridor

        corredor = corridor.identificar(nombre)
    lineas = _lineas(corredor)
    estado: dict = {}
    crudos: list[dict] = []
    for c in _celdas_cubren(lineas, dist_max_m + 5, CELDA_GRADOS):
        crudos += consultar_celda(c, anio_min, get, raiz / "_celdas", estado)
    imgs = filtrar(crudos, lineas, anio_min=anio_min, dist_max_m=dist_max_m)
    meta = {
        "via": nombre,
        "nombre_osm": corredor.nombre_osm,
        "slug": slug(nombre),
        "generado": datetime.now(UTC).isoformat(timespec="seconds"),
        "parametros": {"anio_min": anio_min, "dist_max_m": dist_max_m, "celda_grados": CELDA_GRADOS},
        "consultas_http": estado.get("consultas", 0),
        "celdas_saturadas": estado.get("saturadas", 0),
        "licencia": "CC BY-SA 4.0, Mapillary y contribuyentes",
        "n_imagenes": len(imgs),
        "imagenes": imgs,
    }
    destino.mkdir(parents=True, exist_ok=True)
    meta_f.write_text(json.dumps(meta, ensure_ascii=False))
    return meta


def descargar_miniaturas(
    meta: dict,
    *,
    limite: int = 50,
    raiz: Path | None = None,
    descargar: Callable[[str], bytes] | None = None,
) -> dict:
    """Descarga thumb_2048 a data/mapillary/<slug>/img/<id>.jpg; reanudable (omite existentes),
    máx. `limite` nuevas.

    Las URL de miniatura caducan: si fallan, se re-consulta meta con forzar=True.
    """
    raiz = Path(raiz or RAIZ)
    img = raiz / meta["slug"] / "img"
    img.mkdir(parents=True, exist_ok=True)
    descargar = descargar or (lambda u: _bytes_http(u))
    nuevas = omitidas = fallidas = 0
    for r in meta["imagenes"]:
        f = img / f"{r['id']}.jpg"
        if f.is_file() and f.stat().st_size > 0:
            omitidas += 1
            continue
        if nuevas >= limite:
            break
        if not r.get("thumb_2048_url"):
            fallidas += 1
            continue
        try:
            f.write_bytes(descargar(r["thumb_2048_url"]))
            nuevas += 1
        except (httpx.HTTPError, RuntimeError):
            fallidas += 1
    return {"nuevas": nuevas, "omitidas": omitidas, "fallidas": fallidas}


def _bytes_http(url: str) -> bytes:
    for i in range(3):
        try:
            r = httpx.get(url, timeout=60)
            r.raise_for_status()
            return r.content
        except httpx.HTTPError:
            time.sleep(2**i)
    raise RuntimeError("descarga de miniatura fallida")


def estaciones(lineas_utm: list, paso_m: float = 50.0) -> list[Point]:
    """Puntos cada `paso_m` a lo largo de las líneas (incluye ambos extremos de cada tramo)."""
    pts = []
    for ln in lineas_utm:
        n = max(1, round(ln.length / paso_m))
        pts += [ln.interpolate(ln.length * k / n) for k in range(n + 1)]
    return pts


def cobertura(meta: dict, lineas_utm: list, *, paso_m: float = 50.0, dist_max_m: float = DIST_MAX_M) -> dict:
    """% de estaciones con alguna imagen (de meta) a <= dist_max_m, más conteos."""
    est = estaciones(lineas_utm, paso_m)
    imgs = meta["imagenes"]
    if imgs:
        coords = [r["computed_geometry"]["coordinates"][:2] for r in imgs]
        xy = geo.a_utm([c[0] for c in coords], [c[1] for c in coords])
        mp = MultiPoint(xy)
        con = sum(1 for p in est if p.distance(mp) <= dist_max_m)
    else:
        con = 0
    ult = max((r["captured_at"] for r in imgs), default=None)
    return {
        "estaciones": len(est),
        "pct_cubierto": round(100 * con / len(est), 1) if est else 0.0,
        "n_fotos": len(imgs),
        "fecha_mas_reciente": datetime.fromtimestamp(ult / 1000, UTC).date().isoformat() if ult else "",
        "n_secuencias": len({r["sequence"] for r in imgs}),
        "celdas_saturadas": meta.get("celdas_saturadas", 0),
    }

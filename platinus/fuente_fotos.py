"""Cobertura de imágenes a nivel calle por vía y calzada: Mapillary (teselas vectoriales, todos los años),
Panoramax. Solo metadatos (fecha, posición, rumbo, panorámica, autor); sin medición.

Interfaz común: `Foto` (dict) → `fotos_cerca(...)`, `cobertura_calzadas(...)`.
Token Mapillary: variable de entorno MAPILLARY_TOKEN o MLY (nunca en archivos). Caché en data/fotos/.
Licencias: Mapillary CC BY-SA 4.0; Panoramax CC BY-SA/ODbL según autor (atribuir).
"""

import json
import math
import os
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np
from shapely.geometry import MultiPoint, Point
from shapely.ops import unary_union

from . import config, geo
from .fuente_mapillary import slug, token

Z = 14  # nivel de teselas Mapillary con la capa `image`
RAIZ = Path(os.getenv("PLATINUS_FOTOS_DIR") or config.DATA_DIR / "fotos")
URL_MLY = "https://tiles.mapillary.com/maps/vtp/mly1_public/2/{z}/{x}/{y}"
URL_PANORAMAX = (
    "https://api.panoramax.xyz/api/search",
    "https://panoramax.openstreetmap.fr/api/search",
    "https://panoramax.ign.fr/api/search",
)
UA = "PlatinusEscolar/0.1 (proyecto educativo no comercial)"
GetBytes = Callable[[str, dict], bytes]
GetJson = Callable[[str, dict], dict]


def _http_bytes(url: str, params: dict) -> bytes:
    for i in range(5):
        try:
            r = httpx.get(url, params=params, headers={"User-Agent": UA}, timeout=60)
            if r.status_code == 204:
                return b""
            r.raise_for_status()
            return r.content
        except httpx.HTTPError:
            if i == 4:
                raise
            time.sleep(30 * (i + 1))
    return b""


def _http_json(url: str, params: dict) -> dict:
    b = _http_bytes(url, params)
    return json.loads(b) if b else {}


def tesela(lon: float, lat: float, z: int = Z) -> tuple[int, int]:
    n = 2**z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def teselas_bbox(w: float, s: float, e: float, n: float, z: int = Z) -> list[tuple[int, int]]:
    x0, y1 = tesela(w, s, z)
    x1, y0 = tesela(e, n, z)
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def _px_a_lonlat(x: int, y: int, px: float, py: float, ext: int, z: int = Z) -> tuple[float, float]:
    n = 2**z
    fx, fy = px / ext, 1 - py / ext  # mapbox_vector_tile devuelve y hacia arriba
    lon = (x + fx) / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + fy) / n))))
    return lon, lat


def decodificar_tesela(datos: bytes, x: int, y: int, z: int = Z) -> list[dict]:
    """Capa `image` de una tesela MVT de Mapillary → lista de Foto."""
    if not datos:
        return []
    import mapbox_vector_tile as mvt

    capa = mvt.decode(datos).get("image")
    if not capa:
        return []
    ext = capa.get("extent", 4096)
    out = []
    for f in capa["features"]:
        p, g = f["properties"], f["geometry"]
        if g.get("type") != "Point" or p.get("captured_at") is None:
            continue
        px, py = g["coordinates"][:2]
        lon, lat = _px_a_lonlat(x, y, px, py, ext, z)
        out.append(
            {
                "fuente": "mapillary",
                "id": str(p["id"]),
                "t": int(p["captured_at"]),
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "rumbo": p.get("compass_angle"),
                "pano": bool(p.get("is_pano")),
                "seq": p.get("sequence_id"),
                "usuario": str(p.get("creator_id", "")),
            }
        )
    return out


def fotos_mapillary_tesela(
    x: int, y: int, *, raiz: Path | None = None, get: GetBytes = _http_bytes
) -> list[dict]:
    """Fotos Mapillary (todas las fechas) de una tesela z14; caché JSON en data/fotos/mly/."""
    d = Path(raiz or RAIZ) / "mly"
    f = d / f"{Z}_{x}_{y}.json"
    if f.is_file():
        return json.loads(f.read_text())
    datos = get(URL_MLY.format(z=Z, x=x, y=y), {"access_token": token()})
    fotos = decodificar_tesela(datos, x, y)
    d.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(fotos))
    return fotos


def fotos_mapillary(
    bbox: tuple[float, float, float, float], *, raiz: Path | None = None, get: GetBytes = _http_bytes
) -> list[dict]:
    out: dict[str, dict] = {}
    for x, y in teselas_bbox(*bbox):
        for r in fotos_mapillary_tesela(x, y, raiz=raiz, get=get):
            out[r["id"]] = r
    return list(out.values())


def fotos_panoramax(
    bbox: tuple[float, float, float, float], *, raiz: Path | None = None, get: GetJson = _http_json
) -> list[dict]:
    """Fotos Panoramax (STAC /api/search) en bbox, instancias de URL_PANORAMAX; caché por bbox."""
    d = Path(raiz or RAIZ) / "panoramax"
    f = d / ("pnx_" + "_".join(f"{v:.4f}" for v in bbox) + ".json")
    if f.is_file():
        return json.loads(f.read_text())
    out: dict[str, dict] = {}
    for url in URL_PANORAMAX:
        params = {"bbox": ",".join(f"{v:.6f}" for v in bbox), "limit": 1000}
        for _ in range(50):  # paginación por enlace `next`
            j = get(url, params)
            for ft in j.get("features", []):
                p = ft.get("properties", {})
                t = p.get("datetime") or p.get("created")
                c = ft.get("geometry", {}).get("coordinates")
                if not t or not c:
                    continue
                ms = int(datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() * 1000)
                out[ft["id"]] = {
                    "fuente": "panoramax",
                    "id": ft["id"],
                    "t": ms,
                    "lon": c[0],
                    "lat": c[1],
                    "rumbo": p.get("view:azimuth"),
                    "pano": p.get("pers:interior_orientation", {}).get("field_of_view") == 360,
                    "seq": ft.get("collection"),
                    "usuario": str(p.get("geovisio:producer", "")),
                }
            nxt = next((lk for lk in j.get("links", []) if lk.get("rel") == "next"), None)
            if not nxt:
                break
            url, params = nxt["href"], {}
    d.mkdir(parents=True, exist_ok=True)
    fotos = list(out.values())
    f.write_text(json.dumps(fotos))
    return fotos


# ---------- calzadas y cobertura ----------


def calzadas(nombre: str, corredor=None) -> dict[str, list]:
    """{sentido: [LineString UTM]} de las calzadas del corredor (A→B, B→A, ambos); sin enlaces."""
    if corredor is None:
        from . import corridor

        corredor = corridor.identificar(nombre)
    out: dict[str, list] = {}
    for v in corredor.vias:
        sen = corredor.sentidos.get(v.id)
        if v.linea is not None and sen in ("A→B", "B→A", "ambos"):
            out.setdefault(sen, []).append(v.linea)
    return out


def estaciones(lineas: list, paso_m: float = 50.0) -> list[Point]:
    """Puntos centrados cada `paso_m` a lo largo de cada línea."""
    pts = []
    for ln in lineas:
        pts += [ln.interpolate(d) for d in np.arange(paso_m / 2, ln.length, paso_m)] or [
            ln.interpolate(0.5, True)
        ]
    return pts


def _xy(fotos: list[dict]) -> list[tuple[float, float]]:
    if not fotos:
        return []
    return geo.a_utm([r["lon"] for r in fotos], [r["lat"] for r in fotos])


def _dist(est: list[Point], fotos: list[dict]) -> np.ndarray:
    """Distancia de cada estación a la foto más cercana (inf si no hay)."""
    if not fotos:
        return np.full(len(est), np.inf)
    mp = MultiPoint(_xy(fotos))
    return np.array([p.distance(mp) for p in est])


def _anio(ms: int) -> int:
    return datetime.fromtimestamp(ms / 1000, UTC).year


def cobertura_calzada(lineas: list, fotos: list[dict], *, paso_m: float = 50.0) -> dict:
    """Métricas de una calzada: % de estaciones con foto ≤25 m (≥2023, ≥2020, cualquier época), ≤10 m (≥2020),
    panorámica ≥2020 ≤25 m, fecha más reciente ≤25 m y nº de fotos/usuarios ≤25 m ≥2020."""
    est = estaciones(lineas, paso_m)
    cerca = unary_union(lineas).buffer(30)
    fx = [r for r, (x, y) in zip(fotos, _xy(fotos), strict=True) if cerca.contains(Point(x, y))]
    f23 = [r for r in fx if _anio(r["t"]) >= 2023]
    f20 = [r for r in fx if _anio(r["t"]) >= 2020]
    d25 = lambda fs: float(np.mean(_dist(est, fs) <= 25)) * 100 if est else 0.0  # noqa: E731
    d10 = float(np.mean(_dist(est, f20) <= 10)) * 100 if est else 0.0
    ult = max((r["t"] for r in f20), default=None)
    return {
        "estaciones": len(est),
        "pct_2023_25m": round(d25(f23), 1),
        "pct_2020_25m": round(d25(f20), 1),
        "pct_2020_10m": round(d10, 1),
        "pct_pano_2020_25m": round(d25([r for r in f20 if r["pano"]]), 1),
        "pct_cualquier_epoca_25m": round(d25(fx), 1),
        "fecha_mas_reciente": datetime.fromtimestamp(ult / 1000, UTC).date().isoformat() if ult else "",
        "n_fotos_2020": len(f20),
        "n_secuencias_2020": len({r["seq"] for r in f20}),
        "n_usuarios_2020": len({r["usuario"] for r in f20}),
    }


def brechas(
    lineas: list, fotos: list[dict], *, anio_min: int = 2020, paso_m: float = 50.0, dist_m: float = 25.0
) -> list[dict]:
    """Tramos de estaciones sin foto ≥anio_min a ≤dist_m, con razón (metros desde el inicio de cada línea)."""
    out = []
    rec = [r for r in fotos if _anio(r["t"]) >= anio_min]
    for ln in lineas:
        est = estaciones([ln], paso_m)
        d_rec = _dist(est, rec)
        d_any = _dist(est, fotos)
        sin = d_rec > dist_m
        i = 0
        while i < len(est):
            if not sin[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(est) and sin[j + 1]:
                j += 1
            m0, m1 = ln.project(est[i]) - paso_m / 2, ln.project(est[j]) + paso_m / 2
            if d_any[i : j + 1].min() <= dist_m:
                razon = f"solo fotos anteriores a {anio_min}"
            elif d_rec[i : j + 1].min() <= 2 * dist_m:
                razon = f"foto {anio_min}+ a {dist_m:.0f}-{2 * dist_m:.0f} m (fuera de umbral)"
            else:
                razon = "ninguna foto a menos de 50 m"
            lon, lat = geo.punto_a_wgs84(est[i].x, est[i].y)
            out.append(
                {
                    "desde_m": round(max(m0, 0)),
                    "hasta_m": round(min(m1, ln.length)),
                    "razon": razon,
                    "lon": round(lon, 5),
                    "lat": round(lat, 5),
                }
            )
            i = j + 1
    return out


def bbox_calzadas(cals: dict[str, list], margen_m: float = 60.0) -> tuple[float, float, float, float]:
    z = unary_union([ln for ls in cals.values() for ln in ls]).buffer(margen_m)
    x0, y0, x1, y1 = z.bounds
    esq = [geo.punto_a_wgs84(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
    return (min(c[0] for c in esq), min(c[1] for c in esq), max(c[0] for c in esq), max(c[1] for c in esq))


def fotos_cerca(
    nombre: str, fuentes: tuple[str, ...] = ("mapillary",), **kw
) -> tuple[dict[str, list], list[dict]]:
    """(calzadas, fotos) de la vía `nombre` en las fuentes pedidas (misma interfaz para todas)."""
    cals = calzadas(nombre, kw.pop("corredor", None))
    bb = bbox_calzadas(cals)
    fotos: list[dict] = []
    if "mapillary" in fuentes:
        fotos += fotos_mapillary(bb, **kw)
    if "panoramax" in fuentes:
        fotos += fotos_panoramax(bb, **kw)
    return cals, fotos


__all__ = ["slug", "fotos_cerca", "cobertura_calzada", "brechas"]


def fotos_commons(
    bbox: tuple[float, float, float, float],
    *,
    raiz: Path | None = None,
    get: GetJson = _http_json,
    paso: float = 0.06,
) -> list[dict]:
    """Fotos de Wikimedia Commons con coordenadas (geosearch + imageinfo). Fecha: DateTimeOriginal o subida.
    Celdas de `paso` grados (API ~10 km); caché por celda y bbox. Licencias CC en `licencia`."""
    d = Path(raiz or RAIZ) / "commons"
    f = d / ("cm_" + "_".join(f"{v:.4f}" for v in bbox) + ".json")
    if f.is_file():
        return json.loads(f.read_text())
    w, s, e, n = bbox
    out: dict[str, dict] = {}
    for i in range(int((e - w) / paso) + 1):
        for j in range(int((n - s) / paso) + 1):
            c = (w + i * paso, s + j * paso, min(w + (i + 1) * paso, e), min(s + (j + 1) * paso, n))
            params = {
                "action": "query", "format": "json", "generator": "geosearch", "ggsnamespace": 6,
                "ggslimit": 500, "ggsbbox": f"{c[3]}|{c[0]}|{c[1]}|{c[2]}", "prop": "imageinfo|coordinates",
                "iiprop": "timestamp|extmetadata", "iiextmetadatafilter": "DateTimeOriginal|LicenseShortName",
                "colimit": 500,
            }  # fmt: skip
            fc = d / f"celda_{c[0]:.4f}_{c[1]:.4f}_{paso}.json"
            if fc.is_file():
                paginas = json.loads(fc.read_text())
            else:
                paginas = (
                    get("https://commons.wikimedia.org/w/api.php", params).get("query", {}).get("pages", {})
                )
                d.mkdir(parents=True, exist_ok=True)
                fc.write_text(json.dumps(paginas))
                time.sleep(3.0)
            for p in paginas.values():
                co, ii = (p.get("coordinates") or [None])[0], (p.get("imageinfo") or [None])[0]
                if not co or not ii:
                    continue
                md = ii.get("extmetadata", {})
                txt = md.get("DateTimeOriginal", {}).get("value", "") or ii["timestamp"]
                m = re.search(r"(19|20)\d\d(-\d\d)?(-\d\d)?", txt)
                fecha = (
                    (m.group(0) + "-01-01")[:10]
                    if m and len(m.group(0)) == 4
                    else (m.group(0) if m else ii["timestamp"][:10])
                )
                try:
                    ms = int(datetime.fromisoformat(fecha[:10]).replace(tzinfo=UTC).timestamp() * 1000)
                except ValueError:
                    ms = int(
                        datetime.fromisoformat(ii["timestamp"].replace("Z", "+00:00")).timestamp() * 1000
                    )
                out[str(p["pageid"])] = {
                    "fuente": "commons", "id": str(p["pageid"]), "t": ms, "lon": co["lon"], "lat": co["lat"],
                    "rumbo": None, "pano": False, "seq": None, "usuario": p["title"],
                    "licencia": md.get("LicenseShortName", {}).get("value", ""),
                }  # fmt: skip
    d.mkdir(parents=True, exist_ok=True)
    fotos = list(out.values())
    f.write_text(json.dumps(fotos))
    return fotos


def mapilio_bytes_teselas(
    bbox: tuple[float, float, float, float], *, z: int = 12, get: GetBytes = _http_bytes
) -> int:
    """Bytes totales de las teselas vectoriales de Mapilio (`geo.mapilio.com/{map,features}/{x}/{y}/{z}`) sobre bbox.
    0 = sin cobertura Mapilio (Hermosillo, 2026-12-02). Sin fotos individuales ni fecha en esas capas."""
    total = 0
    for capa in ("map", "features"):
        for x, y in teselas_bbox(*bbox, z=z):
            total += len(get(f"https://geo.mapilio.com/{capa}/{x}/{y}/{z}", {}))
    return total

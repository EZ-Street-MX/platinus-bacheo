"""Ortofotos INEGI 1:10 000 (1 m, color, vuelo ≈2010) como fuente de medición automática.

Método (docs/research/inegi-ortofotos.md): catálogo espacial por punto (API interna de /app/mapas/),
descarga del ZIP público (sin cuenta), lectura del `.bil` con numpy (rasterio lo abre mal por el `.aux`)
y georreferencia por `.blw` (centro del píxel sup. izq.) → GeoTIFF EPSG:32612 → registro en `data/ortofotos/`.
Datum ITRF92 ≈ WGS84 (< 1 m). Licencia: términos de libre uso INEGI con atribución.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from . import config

URL_BASE = "https://www.inegi.org.mx"
URL_CATALOGO = URL_BASE + "/app/api/productos/interna_v2/mapas/lista/resultados"
LICENCIA = "INEGI-libre-uso"
ATRIBUCION = "Fuente: INEGI, Ortofoto digital 1:10 000"
PASO_GRADOS = 0.04  # hoja 1:10 000 ≈ 0.056° × 0.0625°: un punto por hoja como mínimo
TAM_PAGINA = 50
MAX_PAGINAS = 6
MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
         "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}  # fmt: skip


def _cuerpo(lon: float, lat: float, pag: int) -> dict:
    vacios = ("enti", "muni", "loca", "tema", "titg", "esca", "edic", "form", "prog", "busc",
              "rango", "sens", "uedo", "reso", "malla", "poligono")  # fmt: skip
    return {**dict.fromkeys(vacios, ""), "tipoB": 2, "adv": False, "point": f"{lon:.5f}|{lat:.5f}",
            "buscAG": None, "orden": 1, "desc": False, "pag": pag, "tam": TAM_PAGINA}  # fmt: skip


def rejilla(bbox=None, paso: float = PASO_GRADOS) -> list[tuple[float, float]]:
    s, o, n, e = bbox or config.BBOX_CIUDAD
    nx, ny = (max(1, int(np.ceil((b - a) / paso - 1e-9))) for a, b in ((o, e), (s, n)))
    lons = o + paso * (np.arange(nx) + 0.5)
    lats = s + paso * (np.arange(ny) + 0.5)
    return [(round(float(x), 5), round(float(y), 5)) for y in lats for x in lons]


def fecha_vuelo(vuelo: str | None, edicion=None) -> str | None:
    """'Ago-2010' -> '2010-08-01'; si no, año de edición."""
    m = re.match(r"([A-Za-z]{3})\w*-(\d{4})", vuelo or "")
    if m and m.group(1).lower() in MESES:
        return f"{m.group(2)}-{MESES[m.group(1).lower()]:02d}-01"
    return f"{int(edicion)}-01-01" if edicion else None


def _url_bil(m: dict) -> str | None:
    for f in m.get("formatos") or []:
        if str(f.get("extension", "")).upper() == "BIL" and (f.get("url") or {}).get("valor"):
            return URL_BASE + f["url"]["valor"]
    return None


def candidato(m: dict, punto: tuple[float, float]) -> dict | None:
    """Producto del catálogo -> candidato. Solo color 1 m es «medicion»; B/N y 1:20 000 son contexto."""
    if "rtofoto" not in m.get("titulo", ""):
        return None
    url = _url_bil(m)
    if not url:
        return None
    try:
        gsd = float(m.get("resolucion") or "nan")
    except ValueError:
        gsd = float("nan")
    color = "color" in str(m.get("tipofoto", "")).lower()
    medible = color and gsd <= config.gsd_max("inegi")
    lon, lat = punto
    return {
        "clave": f"inegi:{m['key']}",
        "origen_id": f"inegi:{m['key']}",
        "fuente": "inegi",
        "licencia": LICENCIA,
        "atribucion": f"{ATRIBUCION} {m.get('clave_carta', '')} ({m.get('vuelo', 's/f')})".strip(),
        "fecha": fecha_vuelo(m.get("vuelo"), m.get("edicion")),
        "gsd_m": gsd if gsd == gsd else None,
        # punto de consulta; la huella real sale del raster al registrar
        "huella": [lon - 0.001, lat - 0.001, lon + 0.001, lat + 0.001],
        "url": url,
        "clase": "medicion" if medible else "contexto",
        "formato": "zip-bil",
        "hoja": m.get("clave_carta"),
    }


def _ruta_cache() -> Path:
    return config.DATA_DIR / "inegi_catalogo.json"


def _guardar_cache(ruta: Path, cache: dict) -> None:
    """Merge con lo que haya en disco (otro proceso pudo escribir) y reemplazo atómico."""
    try:
        en_disco = json.loads(ruta.read_text(encoding="utf-8"))
        if not isinstance(en_disco, dict):
            en_disco = {}
    except (OSError, ValueError):
        en_disco = {}
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(f"{ruta.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps({**en_disco, **cache}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, ruta)
    finally:
        tmp.unlink(missing_ok=True)


def buscar_inegi(http, puntos=None, *, usar_cache: bool = True) -> list[dict]:
    """Barre la rejilla de puntos sobre el catálogo INEGI. Caché por punto en data/inegi_catalogo.json."""
    cache_p = _ruta_cache()
    try:
        cache = json.loads(cache_p.read_text(encoding="utf-8")) if usar_cache else {}
    except (OSError, ValueError):
        cache = {}
    vistos: dict[str, dict] = {}
    for lon, lat in puntos or rejilla():
        k = f"{lon:.5f}|{lat:.5f}"
        if k not in cache:
            prods = []
            for pag in range(1, MAX_PAGINAS + 1):
                d = http.json(URL_CATALOGO, cuerpo=_cuerpo(lon, lat, pag))
                mapas = (d.get("list") or {}).get("mapas") or [] if d.get("success") else []
                prods += [m for m in mapas if "rtofoto" in m.get("titulo", "")]
                if len(mapas) < TAM_PAGINA:
                    break
            cache[k] = prods
        for m in cache[k]:
            c = candidato(m, (lon, lat))
            if c and c["clave"] not in vistos:
                vistos[c["clave"]] = c
    if usar_cache:
        _guardar_cache(cache_p, cache)
    return list(vistos.values())


def _hdr(ruta: Path) -> dict:
    d = {}
    for linea in ruta.read_text(encoding="latin-1").splitlines():
        partes = linea.split()
        if len(partes) >= 2:
            d[partes[0].upper()] = partes[1]
    return d


def bil_a_geotiff(carpeta: Path, destino: Path) -> Path:
    """Convierte el `.bil` (+ `.hdr`, `.blw`) de una hoja INEGI a GeoTIFF RGB EPSG:32612."""
    import rasterio
    from rasterio.transform import Affine

    bils = sorted(Path(carpeta).rglob("*.bil")) + sorted(Path(carpeta).rglob("*.BIL"))
    if not bils:
        raise ValueError("ZIP INEGI sin .bil")
    bil = bils[0]
    hdr = next((p for p in bil.parent.iterdir() if p.stem == bil.stem and p.suffix.lower() == ".hdr"), None)
    blw = next((p for p in bil.parent.iterdir() if p.stem == bil.stem and p.suffix.lower() == ".blw"), None)
    if not hdr or not blw:
        raise ValueError("faltan .hdr o .blw")
    h = _hdr(hdr)
    filas, cols, bandas = int(h["NROWS"]), int(h["NCOLS"]), int(h.get("NBANDS", 1))
    if int(h.get("NBITS", 8)) != 8 or h.get("LAYOUT", "BIL").upper() != "BIL":
        raise ValueError(f"formato BIL no soportado: {h}")
    if bil.stat().st_size < filas * cols * bandas:
        raise ValueError("BIL truncado")
    a, d, b, e, c, f = (float(x) for x in blw.read_text().split()[:6])
    # world file: (c, f) = centro del píxel superior izquierdo -> esquina
    transform = Affine(a, b, c - a / 2 - b / 2, d, e, f - d / 2 - e / 2)
    datos = np.memmap(bil, dtype="uint8", mode="r", shape=(filas, bandas, cols))
    perfil = dict(driver="GTiff", height=filas, width=cols, count=min(bandas, 3), dtype="uint8",
                  crs=config.CRS_CALCULO, transform=transform, tiled=True, compress="deflate",
                  photometric="RGB" if bandas >= 3 else "MINISBLACK", nodata=None)  # fmt: skip
    destino = Path(destino)
    with rasterio.open(destino, "w", **perfil) as dst:
        paso = 512
        for i in range(0, filas, paso):
            bloque = np.asarray(datos[i : i + paso]).transpose(1, 0, 2)  # (banda, fila, col)
            win = rasterio.windows.Window(0, i, cols, bloque.shape[1])
            dst.write(bloque[: perfil["count"]], window=win)
    return destino


def preparar(http, cand: dict, tif: Path) -> Path:
    """Descarga el ZIP del candidato y deja un GeoTIFF en `tif` (para el vigía)."""
    with tempfile.TemporaryDirectory(dir=tif.parent) as tmp:
        z = Path(tmp) / "hoja.zip"
        http.descargar(cand["url"], z, config.VIGIA_MAX_BYTES)
        try:
            with zipfile.ZipFile(z) as zf:
                zf.extractall(Path(tmp) / "x")
        except zipfile.BadZipFile as exc:
            raise ValueError(f"ZIP inválido: {exc}") from exc
        return bil_a_geotiff(Path(tmp) / "x", tif)


def puntos_vialidad(nombre: str, paso_m: float = 1000.0, **kw) -> list[tuple[float, float]]:
    """Puntos (lon, lat) cada `paso_m` sobre los ejes OSM de la vialidad (índice local)."""
    from pyproj import Transformer
    from shapely.geometry import LineString

    from . import corridor

    corr = corridor.identificar(nombre, **kw)
    a_geo = Transformer.from_crs(config.CRS_CALCULO, "EPSG:4326", always_xy=True)
    pts = []
    for via in corr.vias:
        if len(via.xy) < 2:
            continue
        ln = LineString(via.xy)
        pts += [ln.interpolate(d) for d in np.arange(0.0, ln.length + paso_m, paso_m)]
    salida = {(round(x, 3), round(y, 3)) for x, y in (a_geo.transform(p.x, p.y) for p in pts)}
    return sorted(salida)


def asegurar_vialidad(nombre: str, http=None, **kw) -> dict:
    """Busca las hojas INEGI color 1 m que tocan la vialidad y registra las que falten."""
    from . import vigia_imagenes as v

    http = http or v.Http()
    res = {"registradas": [], "ya_registradas": [], "errores": []}
    for c in buscar_inegi(http, puntos_vialidad(nombre, **kw)):
        if c["clase"] != "medicion" or v._evaluar(c):
            continue
        previo = v.registrada(c["origen_id"])
        if previo:
            res["ya_registradas"].append(c["hoja"])
            continue
        destino = v._dir_ortos()
        destino.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=destino) as tmp:
                v.registrar(preparar(http, c, Path(tmp) / "imagen.tif"), c)
            res["registradas"].append(c["hoja"])
        except Exception as exc:  # noqa: BLE001 - una hoja fallida no detiene las demás
            res["errores"].append(f"{c['hoja']}: {str(exc)[:200]}")
    return res


def main(argv=None) -> int:
    import argparse

    p = argparse.ArgumentParser(description="Descarga y registra ortofotos INEGI 1 m para una vialidad.")
    p.add_argument("vialidad")
    a = p.parse_args(argv)
    print(json.dumps(asegurar_vialidad(a.vialidad), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""MDS/MDT INEGI 1.5 m (superficie/terreno, edición 2020, WorldView-2 2017–19, libre uso).

Uso: PRUEBA DE REFUTACIÓN de sobreestimación (docs/research/mds-refutacion.md), nunca para medir
asfalto: el MDS no distingue asfalto de banqueta. Reutiliza catálogo/Http de `fuente_inegi`/`vigia_imagenes`.
Altura sobre terreno = MDS − MDT si hay hoja de terreno; si no, MDS − mediana local del MDS sobre el eje.
"""

from __future__ import annotations

import json
import re
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from . import config, fuente_inegi

ATRIBUCION = "Fuente: INEGI, Modelo digital de elevación 1.5 m (superficie/terreno), edición 2020"
UMBRAL_EDIFICIO_M = 2.5  # altura sobre eje/terreno que cuenta como obstáculo
LONG_MIN_OBSTACULO_M = 3.0  # el obstáculo debe persistir ≥ 3 m a lo largo del perfil
RANGO_PERFIL_M = 30.0
PASO_PERFIL_M = 1.0
_RE_HOJA = re.compile(r"\bH\d{2}[A-Z]\d{2}[A-Za-z]?\d?\b")


def carpeta() -> Path:
    return config.DATA_DIR / "mds"


def _producto(m: dict) -> dict | None:
    t = m.get("titulo", "")
    if "1.5 metros" not in t or "levaci" not in t:
        return None
    tipo = "superficie" if "tipo superficie" in t else "terreno" if "tipo terreno" in t else None
    url = next((f["url"]["valor"] for f in m.get("formatos") or []
                if str(f.get("extension", "")).upper() == "TIF" and (f.get("url") or {}).get("valor")),
               None)  # fmt: skip
    h = _RE_HOJA.findall(t)
    if not (tipo and url and h):
        return None
    return {"clave": str(m["key"]), "tipo": tipo, "hoja": h[-1].lower(), "edicion": m.get("edicion"),
            "url": fuente_inegi.URL_BASE + url, "licencia": fuente_inegi.LICENCIA}  # fmt: skip


def buscar_mds(http, puntos, *, usar_cache: bool = True) -> list[dict]:
    """Hojas MDS/MDT 1.5 m que el catálogo INEGI devuelve para los puntos (lon, lat). Caché por punto."""
    ruta = carpeta() / "catalogo.json"
    try:
        cache = json.loads(ruta.read_text(encoding="utf-8")) if usar_cache else {}
    except (OSError, ValueError):
        cache = {}
    vistos: dict[str, dict] = {}
    for lon, lat in puntos:
        k = f"{lon:.5f}|{lat:.5f}"
        if k not in cache:
            prods = []
            for pag in range(1, fuente_inegi.MAX_PAGINAS + 1):
                d = http.json(fuente_inegi.URL_CATALOGO, cuerpo=fuente_inegi._cuerpo(lon, lat, pag))
                mapas = (d.get("list") or {}).get("mapas") or [] if d.get("success") else []
                prods += [p for p in map(_producto, mapas) if p]
                if len(mapas) < fuente_inegi.TAM_PAGINA:
                    break
            cache[k] = prods
        for p in cache[k]:
            vistos.setdefault(p["clave"], p)
    if usar_cache:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return list(vistos.values())


def ruta_hoja(c: dict) -> Path:
    return carpeta() / f"{c['tipo']}_{c['hoja']}.tif"


def descargar(http, c: dict) -> Path:
    """Descarga el ZIP (GeoTIFF float32) y deja `data/mds/<tipo>_<hoja>.tif`; no repite si ya existe."""
    destino = ruta_hoja(c)
    if destino.exists():
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destino.parent) as tmp:
        z = Path(tmp) / "h.zip"
        http.descargar(c["url"], z, config.VIGIA_MAX_BYTES)
        with zipfile.ZipFile(z) as zf:
            # INEGI zipea con «\» en los nombres: se compara por nombre base
            tifs = [n for n in zf.namelist() if re.split(r"[\\/]", n)[-1].lower().endswith(".tif")]
            if not tifs:
                raise ValueError("ZIP MDS sin .tif")
            tmp_tif = Path(tmp) / "h.tif"
            with zf.open(tifs[0]) as src, tmp_tif.open("wb") as dst:
                while bloque := src.read(1 << 20):
                    dst.write(bloque)
        tmp_tif.replace(destino)
    return destino


class Superficie:
    """Conjunto de hojas locales MDS (y MDT) consultables por coordenadas UTM 12N."""

    def __init__(self, rutas_mds: list[Path], rutas_mdt: list[Path] | None = None):
        import rasterio

        self._cache: dict[str, np.ndarray] = {}
        self.mds = [rasterio.open(p) for p in rutas_mds]
        self.mdt = [rasterio.open(p) for p in rutas_mdt or []]
        self._meta: dict[str, tuple] = {}  # name -> (bounds, transform, nodata)

    @classmethod
    def local(cls) -> Superficie:
        d = carpeta()
        return cls(sorted(d.glob("superficie_*.tif")), sorted(d.glob("terreno_*.tif")))

    def _arr(self, ds) -> np.ndarray:
        if ds.name not in self._cache:
            self._cache[ds.name] = ds.read(1, masked=False)
        return self._cache[ds.name]

    def _m(self, ds) -> tuple:
        if ds.name not in self._meta:
            self._meta[ds.name] = (ds.bounds, ds.transform, ds.nodata)
        return self._meta[ds.name]

    def _leer(self, ds_list, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        z = np.full(x.shape, np.nan)
        for ds in ds_list:
            b, t, nodata = self._m(ds)
            dentro = (x >= b.left) & (x < b.right) & (y > b.bottom) & (y <= b.top) & np.isnan(z)
            if not dentro.any():
                continue
            cols = np.floor((x[dentro] - t.c) / t.a).astype(int)
            filas = np.floor((y[dentro] - t.f) / t.e).astype(int)
            a = self._arr(ds)[filas, cols].astype(float)
            a[(a <= -1e30) | (nodata is not None) & (a == nodata)] = np.nan
            z[dentro] = a
        return z

    def mds_en(self, x, y) -> np.ndarray:
        return self._leer(self.mds, np.asarray(x, float), np.asarray(y, float))

    def mdt_en(self, x, y) -> np.ndarray:
        if not self.mdt:
            return np.full(np.shape(x), np.nan)
        return self._leer(self.mdt, np.asarray(x, float), np.asarray(y, float))

    def cubre(self, x: float, y: float) -> bool:
        return any((b := self._m(d)[0]).left <= x < b.right and b.bottom < y <= b.top for d in self.mds)


def altura_sobre_terreno(z_sup: np.ndarray, z_ter: np.ndarray | None, z_ref_eje: float) -> np.ndarray:
    """MDS − MDT donde hay terreno; si no, MDS − referencia local sobre el eje."""
    if z_ter is None:
        return z_sup - z_ref_eje
    return np.where(np.isnan(z_ter), z_sup - z_ref_eje, z_sup - z_ter)


def semiancho_libre(s: np.ndarray, h: np.ndarray, edificio: np.ndarray, *,
                    umbral_m: float = UMBRAL_EDIFICIO_M, long_min_m: float = LONG_MIN_OBSTACULO_M,
                    ) -> tuple[float, bool] | None:
    """Distancia (m) del eje al primer obstáculo de EDIFICIO en un perfil de un lado.

    `s` distancias crecientes desde el eje; `h` altura (m); `edificio` bool = cuenta como edificio
    (huella OSM/MS, no árbol). Obstáculo = h > umbral durante ≥ long_min_m. Devuelve (libre_m, censurado):
    censurado=True si no hay obstáculo en el perfil (libre ≥ s.max()). None si el perfil no es evaluable
    (nodata en el tramo inicial o el eje mismo ya es obstáculo).
    """
    s, h = np.asarray(s, float), np.asarray(h, float)
    if len(s) < 3 or np.isnan(h[: min(len(h), 3)]).any() or h[0] > umbral_m:
        return None
    alto = (h > umbral_m) & np.asarray(edificio, bool)  # NaN > x es False
    paso = float(np.median(np.diff(s)))
    n_min = max(1, int(round(long_min_m / paso)))
    i = 0
    while i < len(alto):
        if alto[i]:
            j = i
            while j < len(alto) and alto[j]:
                j += 1
            if j - i >= n_min:
                return float(s[i]), False
            i = j
        else:
            i += 1
    return float(s[-1]), True

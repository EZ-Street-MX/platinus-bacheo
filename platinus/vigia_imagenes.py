"""Vigía de imágenes ABIERTAS submétricas sobre Hermosillo (sin intervención del usuario).

Fuentes (solo catálogos públicos con licencia abierta; nunca Google/Bing/Mapbox/Esri):
  a) OpenAerialMap (STAC de HOT)   b) Maxar Open Data (STAC estático, CC BY-NC: uso no comercial)
  c) Satellogic EarthView (S3, CC BY 4.0, GSD ~1 m -> solo «contexto», no medición, salvo config).
Las imágenes válidas se descargan a `data/ortofotos/` con el mismo registro JSON que la API
(`{id}.tif` + `{id}.json`). Lo ya visto se guarda en `data/vigia.json` (idempotente).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx

from . import config

URL_OAM = "https://api.imagery.hotosm.org/stac/search"
URL_MAXAR = "https://maxar-opendata.s3.amazonaws.com/events/catalog.json"
URL_SATELLOGIC = "https://satellogic-earthview.s3.us-west-2.amazonaws.com/"
LICENCIA_MAXAR = "CC-BY-NC-4.0"
LICENCIA_SATELLOGIC = "CC-BY-4.0"
PROF_MAX_STAC = 6
MAX_NODOS_STAC = 400
CELDA_SATELLOGIC_M = 384.0  # paso observado entre regiones `region=E_N` (m UTM 12N, esquina inf. izq.)
MAX_PAGINAS_S3 = 60


def _bbox_wgs84() -> tuple[float, float, float, float]:
    s, o, n, e = config.BBOX_CIUDAD
    return o, s, e, n  # (oeste, sur, este, norte)


def _interseca(a, b) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def licencia_aceptada(licencia: str | None) -> bool:
    if not licencia:
        return False
    norm = licencia.strip().upper().replace("_", "-").replace(" ", "-")
    return any(
        norm.startswith(p.upper().replace(" ", "-")) for p in config.VIGIA_LICENCIAS_OK
    ) or norm.startswith("CC-BY-NC")


class Http:
    """Cliente HTTP con reintentos; sustituible en pruebas (mismos métodos)."""

    def __init__(self):
        self.c = httpx.Client(
            timeout=config.VIGIA_TIMEOUT_S, follow_redirects=True, headers={"User-Agent": config.USER_AGENT}
        )

    def _pedir(self, metodo, url, **kw):
        ultimo = None
        for i in range(config.VIGIA_REINTENTOS):
            try:
                r = self.c.request(metodo, url, **kw)
                r.raise_for_status()
                return r
            except (httpx.HTTPError, OSError) as exc:
                ultimo = exc
                time.sleep(min(2.0**i, 8.0))
        raise ultimo  # type: ignore[misc]

    def json(self, url, *, params=None, cuerpo=None):
        r = self._pedir("POST" if cuerpo is not None else "GET", url, params=params, json=cuerpo)
        return r.json()

    def texto(self, url, *, params=None):
        return self._pedir("GET", url, params=params).text

    def descargar(self, url, destino: Path, max_bytes: int) -> int:
        ultimo = None
        for i in range(config.VIGIA_REINTENTOS):
            try:
                total = 0
                with self.c.stream("GET", url) as r:
                    r.raise_for_status()
                    declarado = int(r.headers.get("content-length") or 0)
                    if declarado > max_bytes:
                        raise ValueError(f"demasiado grande ({declarado} bytes)")
                    with destino.open("wb") as f:
                        for bloque in r.iter_bytes(1024 * 1024):
                            total += len(bloque)
                            if total > max_bytes:
                                raise ValueError("demasiado grande")
                            f.write(bloque)
                return total
            except ValueError:
                raise
            except (httpx.HTTPError, OSError) as exc:
                ultimo = exc
                time.sleep(min(2.0**i, 8.0))
        raise ultimo  # type: ignore[misc]


def _fecha(p: dict) -> str | None:
    for k in ("datetime", "start_datetime", "acquisition_start", "created"):
        v = p.get(k)
        if v:
            return str(v)[:10]
    return None


def _candidato(fuente, item, licencia, atribucion, url, gsd, clase="medicion", huella=None) -> dict:
    return {
        "clave": f"{fuente}:{item['id']}",
        "origen_id": f"{fuente}:{item['id']}",
        "fuente": fuente,
        "licencia": licencia,
        "atribucion": atribucion,
        "fecha": _fecha(item.get("properties", {})),
        "gsd_m": gsd,
        "huella": huella or item.get("bbox"),
        "url": url,
        "clase": clase,
    }


def _evaluar(c: dict) -> str | None:
    """Motivo de descarte o None si es válida para medir."""
    if not c.get("huella") or not _interseca(c["huella"], _bbox_wgs84()):
        return "fuera del bbox"
    if not licencia_aceptada(c.get("licencia")):
        return f"licencia no aceptada ({c.get('licencia')})"
    if c.get("gsd_m") is None:
        return "sin GSD"
    lim = config.gsd_max(c.get("fuente"))
    if c["gsd_m"] > lim and not config.VIGIA_PERMITE_CONTEXTO_COMO_MEDICION:
        return f"gsd {c['gsd_m']:.2f} m > {lim} m"
    return None


# --- (a) OpenAerialMap ---
def buscar_oam(http) -> list[dict]:
    cuerpo = {"bbox": list(_bbox_wgs84()), "collections": ["openaerialmap"], "limit": 100}
    out = []
    for it in http.json(URL_OAM, cuerpo=cuerpo).get("features", []):
        p = it.get("properties", {})
        url = (it.get("assets", {}).get("visual") or {}).get("href")
        if not url:
            continue
        prov = ", ".join(sorted({x.get("name", "") for x in p.get("providers") or [] if x.get("name")}))
        atrib = f"OpenAerialMap / {prov or p.get('title') or it['id']}"  # sin correos de contacto
        out.append(_candidato("oam", it, p.get("license"), atrib, url, p.get("gsd")))
    return out


# --- (b) Maxar Open Data (STAC estático) ---
def _rel(base: str, href: str) -> str:
    return httpx.URL(base).join(href).__str__()


def buscar_maxar(http, raiz: str = URL_MAXAR) -> list[dict]:
    caja = _bbox_wgs84()
    out, vistos = [], [0]

    def visitar(url, prof):
        if prof > PROF_MAX_STAC or vistos[0] >= MAX_NODOS_STAC:
            return
        vistos[0] += 1
        try:
            doc = http.json(url)
        except (httpx.HTTPError, OSError, ValueError):
            return
        if doc.get("type") == "Feature":
            p = doc.get("properties", {})
            url_img = (doc.get("assets", {}).get("visual") or {}).get("href")
            if url_img and doc.get("bbox") and _interseca(doc["bbox"], caja):
                out.append(
                    _candidato(
                        "maxar", doc, p.get("license") or LICENCIA_MAXAR,
                        "Maxar Open Data (CC BY-NC 4.0)", _rel(url, url_img), p.get("gsd"),
                    )
                )  # fmt: skip
            return
        ext = (doc.get("extent") or {}).get("spatial", {}).get("bbox")
        if ext and not any(_interseca(b, caja) for b in ext if len(b) == 4):
            return  # evento/colección fuera de la ciudad: no se recorre
        for ln in doc.get("links", []):
            if ln.get("rel") in ("child", "item"):
                visitar(_rel(url, ln["href"]), prof + 1)

    visitar(raiz, 0)
    return out


# --- (c) Satellogic EarthView ---
def _utm_bbox() -> tuple[float, float, float, float]:
    from . import geo

    o, s, e, n = _bbox_wgs84()
    pts = geo.a_utm([o, e, o, e], [s, s, n, n])
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def buscar_satellogic(http) -> list[dict]:
    """Regiones `region=E_N` de la zona 12N dentro del bbox (UTM). Siempre «contexto» (GSD ~1 m)."""
    x0, y0, x1, y1 = _utm_bbox()
    textos, token = [], None
    for _ in range(MAX_PAGINAS_S3):  # el listado S3 trae 1000 claves por página
        params = {"list-type": "2", "prefix": "data/tif/zone=12N/", "delimiter": "/"}
        if token:
            params["continuation-token"] = token
        t = http.texto(URL_SATELLOGIC, params=params)
        textos.append(t)
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", t)
        if not m:
            break
        token = m.group(1)
    texto = "\n".join(textos)
    out = []
    for prefijo in re.findall(r"<Prefix>([^<]*region=[^<]*)</Prefix>", texto):
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", prefijo.split("region=")[-1])]
        if len(nums) < 2:
            continue
        e, n = nums[:2]
        if not (e <= x1 and e + CELDA_SATELLOGIC_M >= x0 and n <= y1 and n + CELDA_SATELLOGIC_M >= y0):
            continue
        out.append(
            {
                "clave": f"satellogic:{prefijo}", "origen_id": f"satellogic:{prefijo}",
                "fuente": "satellogic", "licencia": LICENCIA_SATELLOGIC,
                "atribucion": "Satellogic EarthView (CC BY 4.0)", "fecha": None, "gsd_m": 1.0,
                "huella": list(_bbox_wgs84()), "url": URL_SATELLOGIC + prefijo, "clase": "contexto",
            }
        )  # fmt: skip
    return out


# --- estado y registro ---
def _ruta_estado() -> Path:
    return config.DATA_DIR / "vigia.json"


def cargar_estado() -> dict:
    try:
        return json.loads(_ruta_estado().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"vistas": {}}


def guardar_estado(estado: dict) -> None:
    ruta = _ruta_estado()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)


def _dir_ortos() -> Path:
    return config.DATA_DIR / "ortofotos"


def registrada(origen_id: str) -> str | None:
    for j in _dir_ortos().glob("*.json"):
        try:
            if json.loads(j.read_text(encoding="utf-8")).get("origen_id") == origen_id:
                return j.stem
        except (OSError, ValueError):
            continue
    return None


def registrar(tif: Path, cand: dict, *, mover: bool = True) -> dict:
    """Valida con raster.abrir y escribe `{id}.tif/.json` (formato de la API + metadatos de origen)."""
    from . import raster

    orto = raster.abrir(tif, fuente=cand["fuente"], licencia=cand["licencia"], fecha=cand.get("fecha"))
    oid = str(uuid4())
    destino = _dir_ortos()
    destino.mkdir(parents=True, exist_ok=True)
    meta = {
        "id": oid, "fuente": cand["fuente"], "licencia": cand["licencia"], "fecha": cand.get("fecha"),
        "gsd_m": orto.gsd_m, "crs": orto.crs, "atribucion": cand.get("atribucion"),
        "huella_wgs84": cand.get("huella"), "origen_id": cand["origen_id"], "url": cand.get("url"),
        "registrada_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }  # fmt: skip
    (mover and shutil.move or shutil.copy)(str(tif), str(destino / f"{oid}.tif"))
    (destino / f"{oid}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


def registrar_local(ruta: Path, cand: dict) -> dict:
    """Registra un GeoTIFF local conocido (p. ej. data/oam/akiwik.tif) si su origen aún no está registrado."""
    previo = registrada(cand["origen_id"])
    if previo:
        return {"id": previo, "ya_registrada": True}
    return registrar(Path(ruta), cand, mover=False)


def _fuentes():
    from .fuente_inegi import buscar_inegi

    return (
        ("oam", buscar_oam),
        ("maxar", buscar_maxar),
        ("satellogic", buscar_satellogic),
        ("inegi", buscar_inegi),
    )


def vigilar(http=None, *, simular: bool = False, descargar_inegi: bool | None = None) -> dict:
    """Una pasada del vigía. Devuelve {nuevas, contexto, descartadas, errores, vistas_previas}."""
    http = http or (cliente_simulado() if simular else Http())
    if descargar_inegi is None:
        descargar_inegi = config.VIGIA_DESCARGA_INEGI
    estado = cargar_estado()
    vistas = estado.setdefault("vistas", {})
    res = {"nuevas": [], "contexto": [], "descartadas": [], "errores": [], "ya_vistas": 0}
    candidatos = []
    for nombre, buscar in _fuentes():
        try:
            candidatos += buscar(http)
        except Exception as exc:  # noqa: BLE001 - una fuente caída no detiene a las demás
            res["errores"].append(f"{nombre}: {str(exc)[:200]}")
    for c in candidatos:
        clave = c["clave"]
        previa = vistas.get(clave, {})
        if previa.get("estado") in ("registrada", "contexto", "invalida"):
            res["ya_vistas"] += 1
            continue
        if c["clase"] == "contexto":
            vistas[clave] = {
                "estado": "contexto",
                "gsd_m": c["gsd_m"],
                "licencia": c["licencia"],
                "url": c["url"],
            }
            res["contexto"].append(clave)
            continue
        motivo = _evaluar(c)
        if motivo:
            vistas[clave] = {"estado": "descartada", "motivo": motivo}
            res["descartadas"].append(f"{clave}: {motivo}")
            continue
        existente = registrada(c["origen_id"])
        if existente:
            vistas[clave] = {"estado": "registrada", "ortofoto_id": existente}
            res["ya_vistas"] += 1
            continue
        if simular:
            res["nuevas"].append(f"{clave} (simulado, sin descargar)")
            continue
        if c.get("fuente") == "inegi" and not descargar_inegi:
            vistas[clave] = {"estado": "catalogada", "gsd_m": c["gsd_m"], "hoja": c.get("hoja"),
                             "url": c["url"]}  # fmt: skip
            res.setdefault("catalogadas", []).append(clave)
            continue
        with tempfile.TemporaryDirectory(dir=_dir_ortos() if _dir_ortos().is_dir() else None) as tmp:
            tif = Path(tmp) / "imagen.tif"
            try:
                if c.get("formato") == "zip-bil":
                    from .fuente_inegi import preparar

                    preparar(http, c, tif)
                else:
                    http.descargar(c["url"], tif, config.VIGIA_MAX_BYTES)
                meta = registrar(tif, c)
            except ValueError as exc:  # inválida o demasiado grande: no reintentar
                vistas[clave] = {"estado": "invalida", "motivo": str(exc)[:200]}
                res["errores"].append(f"{clave}: {exc}")
                continue
            except Exception as exc:  # noqa: BLE001 - red: reintentar en la próxima pasada
                vistas[clave] = {"estado": "error", "motivo": str(exc)[:200]}
                res["errores"].append(f"{clave}: {exc}")
                continue
        vistas[clave] = {"estado": "registrada", "ortofoto_id": meta["id"], "gsd_m": meta["gsd_m"]}
        res["nuevas"].append(clave)
    estado["ultima_pasada_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
    if not simular:
        guardar_estado(estado)
    return res


def cliente_simulado():
    """Respuestas fijas para `--simular` (sin red): una válida, una de GSD alto, una de otra licencia."""
    o, s, e, n = _bbox_wgs84()
    cx, cy = (o + e) / 2, (s + n) / 2
    caja = [cx - 0.01, cy - 0.01, cx + 0.01, cy + 0.01]

    class Falso:
        def json(self, url, *, params=None, cuerpo=None):
            if "hotosm" in url:
                return {"features": [
                    {"id": "sim-ok", "bbox": caja, "properties": {"gsd": 0.1, "license": "CC-BY-4.0",
                     "datetime": "2026-01-01T00:00:00Z", "providers": [{"name": "simulado"}]},
                     "assets": {"visual": {"href": "https://example.invalid/ok.tif"}}},
                    {"id": "sim-gsd", "bbox": caja, "properties": {"gsd": 2.0, "license": "CC-BY-4.0"},
                     "assets": {"visual": {"href": "https://example.invalid/gsd.tif"}}},
                    {"id": "sim-lic", "bbox": caja, "properties": {"gsd": 0.1, "license": "proprietary"},
                     "assets": {"visual": {"href": "https://example.invalid/lic.tif"}}},
                ]}  # fmt: skip
            return {"type": "Catalog", "links": []}

        def texto(self, url, *, params=None):
            return "<ListBucketResult></ListBucketResult>"

    return Falso()


def buscar_candidatos(http=None, *, conocidas: set[str] | None = None) -> dict:
    """Solo busca (sin descargar ni registrar): imágenes de medición válidas no incluidas en `conocidas`."""
    http = http or Http()
    conocidas = conocidas or set()
    res = {"nuevas": [], "conocidas": 0, "errores": []}
    for nombre, buscar in _fuentes():
        try:
            for c in buscar(http):
                if c["clase"] != "medicion" or _evaluar(c):
                    continue
                if c["clave"] in conocidas:
                    res["conocidas"] += 1
                    continue
                campos = ("clave", "fuente", "licencia", "gsd_m", "fecha", "url")
                res["nuevas"].append({k: c.get(k) for k in campos})
        except Exception as exc:  # noqa: BLE001 - una fuente caída no detiene a las demás
            res["errores"].append(f"{nombre}: {str(exc)[:200]}")
    return res


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="platinus.vigia_imagenes", description="Busca imágenes abiertas submétricas"
    )
    p.add_argument("--simular", action="store_true", help="respuestas simuladas, sin red ni descargas")
    p.add_argument("--solo-buscar", action="store_true", help="listar imágenes nuevas sin descargar")
    p.add_argument("--conocidas", type=Path, help="JSON con claves ya conocidas (para --solo-buscar)")
    p.add_argument("--sin-descarga-inegi", action="store_true",
                   help="INEGI solo se cataloga; descargar con platinus.fuente_inegi")
    a = p.parse_args(argv)
    if a.solo_buscar:
        hay = a.conocidas and a.conocidas.exists()
        conocidas = set(json.loads(a.conocidas.read_text())) if hay else set()
        http = cliente_simulado() if a.simular else None
        print(json.dumps(buscar_candidatos(http, conocidas=conocidas), ensure_ascii=False, indent=1))
        return 0
    r = vigilar(simular=a.simular, descargar_inegi=False if a.sin_descarga_inegi else None)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

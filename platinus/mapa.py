"""Mapa de diagnóstico: resultados unificados guardados por vialidad y versión de motor (sin recalcular)."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unicodedata
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from . import __version__, cache_medicion, config

router = APIRouter(prefix="/api/mapa")
_ETIQUETA = re.compile(r"[^a-z0-9._-]+")


def version_motor() -> str:
    """Versión del motor: PLATINUS_MOTOR o `<paquete>+c<CACHE_VERSION>-<hash de config>` (cambia sola)."""
    env = os.getenv("PLATINUS_MOTOR")
    if env:
        return _etiqueta(env)
    return f"{__version__}+c{cache_medicion.CACHE_VERSION}-{cache_medicion.firma_config()[:8]}"


def _etiqueta(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()
    return _ETIQUETA.sub("-", s).strip("-.")[:60] or "x"


def _raiz() -> Path:
    return config.DATA_DIR / "resultados"


def _ruta(nombre: str, motor: str) -> Path:
    return _raiz() / _etiqueta(motor) / f"{_etiqueta(nombre)}.json"


def guardar(nombre: str, resultado: dict, motor: str | None = None) -> Path:
    ruta = _ruta(nombre, motor or version_motor())
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, ruta)  # escritura atómica
    _meta(ruta, nombre)
    return ruta


def _meta(ruta: Path, nombre: str) -> None:
    ruta.with_suffix(".meta").write_text(json.dumps({"nombre": nombre}, ensure_ascii=False), encoding="utf-8")


def variantes(nombre: str) -> list[str]:
    """El nombre y su variante Boulevard/Bulevar (OSM e INEGI escriben distinto la misma vía)."""
    alt = re.sub(r"(?i)\bboulevard\b", "Bulevar", nombre)
    if alt == nombre:
        alt = re.sub(r"(?i)\bbulevar\b", "Boulevard", nombre)
    return [nombre] if alt == nombre else [nombre, alt]


def cargar(nombre: str, motor: str | None = None) -> dict | None:
    for n in variantes(nombre):
        try:
            return json.loads(_ruta(n, motor or version_motor()).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


# Carpetas de data/resultados que son motores (no capas auxiliares ni experimentos: mapillary, sentinel2,
# fusion, reciente, *_reciente, x_*, y_*).
_MOTOR_RE = re.compile(r"^(anterior|nuevo|v\d+[a-z]*)$")


def es_motor(nombre: str) -> bool:
    return bool(_MOTOR_RE.match(nombre)) or nombre == os.getenv("PLATINUS_MAPA_MOTOR", "")


def listar() -> dict:
    """{vialidad_etiqueta: {"nombre": str, "motores": [...]}} y motor vigente."""
    vias: dict[str, dict] = {}
    for carpeta in sorted(p for p in _raiz().glob("*") if p.is_dir() and es_motor(p.name)):
        for f in carpeta.glob("*.json"):
            d = vias.setdefault(f.stem, {"nombre": f.stem, "motores": []})
            d["motores"].append(carpeta.name)
            try:  # nombre legible, sin cargar el JSON entero: se guarda en el sidecar
                d["nombre"] = json.loads(f.with_suffix(".meta").read_text(encoding="utf-8"))["nombre"]
            except (OSError, ValueError, KeyError):
                pass
    return {"motor_vigente": version_motor(), "vialidades": list(vias.values())}


@router.get("/vialidades")
def api_vialidades() -> dict:
    return listar()


@router.get("/resultado")
def api_resultado(
    nombre: Annotated[str, Query(min_length=1, max_length=120)],
    motor: Annotated[str | None, Query(max_length=60)] = None,
    calcular: bool = False,
) -> dict:
    """Resultado guardado; solo recalcula con `calcular=true` y sobre el motor vigente."""
    res = cargar(nombre, motor)
    if res is not None:
        return res
    if not calcular or (motor and _etiqueta(motor) != _etiqueta(version_motor())):
        raise HTTPException(404, "Sin resultado guardado para esa vialidad y versión de motor")
    from . import unificada

    try:
        res = unificada.medir_auto([nombre])
    except Exception as e:
        raise HTTPException(502, "No se pudo completar la medición unificada") from e
    guardar(nombre, res)
    return res


# --- Ancho actual por fotos de calle Mapillary 2023+ (contrato: docs/contrato-diagnostico.md) ---
_METODOS = {"imagen": "{slug}.geojson", "sfm": "{slug}_3d.geojson"}
_RADIO_COMPARA_M = 30.0  # medio ancho de la ventana (barra de extremos planos) que mide el ancho del motor


def _dir_mly() -> Path:
    return _raiz() / "mapillary"


def dir_evaluacion() -> Path:
    """`docs/evaluacion` del repo (en Docker: PLATINUS_EVAL_DIR; el paquete vive en site-packages)."""
    raiz = Path(__file__).resolve().parent.parent
    return Path(os.getenv("PLATINUS_EVAL_DIR") or raiz / "docs" / "evaluacion")


def _cobertura_csv() -> list[dict]:
    import csv

    try:
        ruta = dir_evaluacion() / "mapillary_cobertura.csv"
        with ruta.open(encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def listar_mapillary() -> dict:
    vias: dict[str, dict] = {}
    for m, patron in _METODOS.items():
        sufijo = patron.format(slug="")
        for f in sorted(_dir_mly().glob("*" + sufijo)):
            if (m == "sfm") != f.name.endswith("_3d.geojson") or f.name.endswith("_cobertura.geojson"):
                continue
            slug = f.name[: -len(sufijo)]
            vias.setdefault(slug, {"via": slug, "metodos": []})["metodos"].append(m)
    return {"vias": list(vias.values()), "cobertura": _cobertura_csv()}


def _ancho_motor(tramo: dict, asfalto, f_utm) -> dict:
    """Ancho 2010 del motor en el tramo = área de asfalto en una ventana de extremos planos / longitud."""
    from shapely.geometry import shape
    from shapely.ops import transform

    g = transform(f_utm, shape(tramo["geometry"]))
    if g.geom_type != "LineString" or g.length < 1:
        return {}
    a = asfalto.intersection(g.buffer(_RADIO_COMPARA_M, cap_style="flat")).area
    return {"ancho_motor_2010_m": round(a / g.length, 2)} if a > 0 else {}


def _asfalto_motor(nombre: str):
    """Unión (UTM 32612) de medido+inferido del motor guardado, 'anterior' primero; None si no hay."""
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform, unary_union

    for motor in ("anterior", None):
        res = cargar(nombre, motor)
        if not res:
            continue
        gc = (res.get("vialidades") or [{}])[0].get("geometrias_categorias") or {}
        t = Transformer.from_crs(4326, 32612, always_xy=True).transform
        partes = []
        for cat in ("medido", "inferido"):
            g = gc.get(cat)
            if not g:
                continue
            geoms = [x["geometry"] for x in g["features"]] if g.get("type") == "FeatureCollection" else [g]
            partes += [transform(t, shape(x)) for x in geoms if x]
        if partes:
            return unary_union(partes), t, motor or version_motor()
    return None


def _leer_mly(via: str, patron: str) -> dict | None:
    for n in variantes(via):
        try:
            return json.loads((_dir_mly() / patron.format(slug=_etiqueta(n))).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


def cargar_cobertura(via: str) -> dict | None:
    """`<slug>_cobertura.geojson`: tramos con `n_fotos` y `fecha_mas_reciente` (0/nulo: sin foto)."""
    return _leer_mly(via, "{slug}_cobertura.geojson")


def cargar_mapillary(via: str, metodo: str = "imagen", comparar: bool = True) -> dict | None:
    slug = _etiqueta(via)
    fc = _leer_mly(via, _METODOS[metodo])
    if fc is None:
        return None
    fc["metodo_capa"] = metodo
    if comparar:
        try:
            ref = _asfalto_motor(via) or _asfalto_motor(slug.replace("-", " "))
            if ref:
                asf, t, motor = ref
                for f in fc.get("features", []):
                    p = f.setdefault("properties", {})
                    try:
                        m = _ancho_motor(f, asf, t)
                    except Exception:  # noqa: BLE001 - un tramo malo no tumba la capa
                        continue
                    if m and p.get("ancho_m") is not None:
                        d = p["ancho_m"] - m["ancho_motor_2010_m"]
                        pct = round(100 * d / m["ancho_motor_2010_m"], 1)
                        m.update(motor_comparado=motor, dif_m=round(d, 2), dif_pct=pct)
                    p.update(m)
        except Exception:  # noqa: BLE001 - comparación opcional
            pass
    return fc


@router.get("/mapillary/vias")
def api_mly_vias() -> dict:
    return listar_mapillary()


@router.get("/mapillary")
def api_mly(
    via: Annotated[str, Query(min_length=1, max_length=120)],
    metodo: Annotated[str, Query(pattern="^(imagen|sfm)$")] = "imagen",
    comparar: bool = True,
) -> dict:
    fc = cargar_mapillary(via, metodo, comparar)
    if fc is None:  # vía sin datos: colección vacía, no 404
        return {"type": "FeatureCollection", "features": [], "metodo_capa": metodo}
    return fc


@router.get("/mapillary/cobertura")
def api_mly_cobertura(via: Annotated[str, Query(min_length=1, max_length=120)]) -> dict:
    fc = cargar_cobertura(via)
    if fc is None:
        raise HTTPException(404, "Sin capa de cobertura para esa vialidad")
    return fc


_cache_mly_ciudad: dict = {"firma": None, "fc": None}


def cargar_mapillary_ciudad() -> dict:
    """Capa «Ancho actual (fotos 2023+)» de la ciudad: une `mapillary_ciudad/*.geojson` (una por grupo de vía;
    método v2, excluye las 51). Referencia relativa, sesgo conocido +21 % vs 2010 (n=12), no un m² medido."""
    archivos = sorted((_raiz() / "mapillary_ciudad").glob("*.geojson"))
    firma = tuple((f.name, f.stat().st_mtime_ns) for f in archivos)
    if _cache_mly_ciudad["firma"] == firma and firma:
        return _cache_mly_ciudad["fc"]
    feats: list = []
    for f in archivos:
        try:
            feats += json.loads(f.read_text(encoding="utf-8")).get("features", [])
        except (OSError, ValueError):
            continue
    fc = {"type": "FeatureCollection", "features": feats, "metodo_capa": "imagen", "ambito": "ciudad",
          "grupos": len(archivos)}
    _cache_mly_ciudad.update(firma=firma, fc=fc)
    return fc


@router.get("/mapillary/ciudad")
def api_mly_ciudad() -> dict:
    return cargar_mapillary_ciudad()


# --- Indicio de cambio Sentinel-2 (10 m; heurística, no medición; scripts/cambio_sentinel2.py) ---
def cargar_sentinel2(via: str) -> dict | None:
    for n in variantes(via):
        try:
            return json.loads((_raiz() / "sentinel2" / f"{_etiqueta(n)}.geojson").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


@router.get("/sentinel2")
def api_sentinel2(via: Annotated[str, Query(min_length=1, max_length=120)]) -> dict:
    fc = cargar_sentinel2(via)
    if fc is None:
        raise HTTPException(404, "Sin capa de cambio Sentinel-2 para esa vialidad")
    return fc


# --- Estimado reciente de tramos no visibles en 2010 (no medición; scripts/vias_nuevas.py) ---
@router.get("/reciente")
def api_reciente(via: Annotated[str, Query(min_length=1, max_length=120)]) -> dict:
    for n in variantes(via):
        try:
            return json.loads((_raiz() / "reciente" / f"{_etiqueta(n)}.geojson").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    raise HTTPException(404, "Sin estimado reciente para esa vialidad")


def importar(nombre: str, ruta_json: Path, motor: str | None = None) -> Path:
    """Registra un JSON unificado ya calculado como versión `motor` (p. ej. el motor anterior)."""
    res = json.loads(Path(ruta_json).read_text(encoding="utf-8"))
    return guardar(nombre, res, motor)


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python -m platinus.mapa", description=importar.__doc__)
    ap.add_argument("nombre")
    ap.add_argument("json", type=Path)
    ap.add_argument("--motor", help="etiqueta de versión (por omisión, la vigente)")
    a = ap.parse_args(argv)
    print(importar(a.nombre, a.json, a.motor))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

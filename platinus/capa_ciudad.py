"""Capa «Ciudad completa»: teselas GeoJSON simplificadas por zoom de TODAS las vías con resultado guardado.

Fuentes (bajo `DATA_DIR/resultados`): `v7/*.json` (vías con nombre), `v7_sinnombre/*.json` (sin nombre),
`reciente_ciudad/*.geojson` (estimado post-2010, no es medición). Salida en `_ciudad/{z}/{x}/{y}.geojson`
(z en NIVELES; el cliente elige el nivel según su zoom) y `_ciudad/_indice.json` (totales por fuente, base del
resumen de respaldo, de la búsqueda y de la regeneración incremental: solo fuentes nuevas/cambiadas).
Cada feature: {k: fuente, n: nombre, c: categoría | 'reciente', f?: fuente del estimado}. Solo shapely.
"""
from __future__ import annotations

import json
import math
import multiprocessing
import os
import tempfile
import time
from pathlib import Path

import numpy as np
import shapely
from shapely import STRtree
from shapely.geometry import mapping, shape

from . import config

CATEGORIAS = ("medido", "inferido", "estimado", "incierto", "excluido")
# nivel de tesela -> (tolerancia de simplificación m, decimales, área mínima m², categorías omitidas)
NIVELES = {
    12: (15.0, 4, 400.0, {"excluido"}),
    14: (1.5, 5, 10.0, set()),
    16: (0.25, 5, 1.0, set()),
}
_M_POR_GRADO = 111_320.0
_M2_POR_GRADO2 = _M_POR_GRADO**2 * math.cos(math.radians(29.1))
VERSION = 1


def raiz() -> Path:
    return config.DATA_DIR / "resultados"


def dir_capa() -> Path:
    return raiz() / "_ciudad"


def tesela(z: int, lon: float, lat: float) -> tuple[int, int]:
    n = 2**z
    lat = max(min(lat, 85.0511), -85.0511)
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def bbox_tesela(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    n = 2**z

    def lon(i: int) -> float:
        return i / n * 360.0 - 180.0

    def lat(j: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * j / n))))

    return lon(x), lat(y + 1), lon(x + 1), lat(y)


def _fuentes() -> dict[str, tuple[str, Path]]:
    """clave -> (tipo, ruta). Claves: `v7/<slug>`, `sn/<id>`, `rec/<nombre>`."""
    r, out = raiz(), {}
    for tipo, sub, pat in (("v7", "v7", "*.json"), ("sn", "v7_sinnombre", "*.json"),
                           ("rec", "reciente_ciudad", "*.geojson"),
                           ("rec", "reciente_ciudad_2010_2017", "*.geojson")):
        pref = f"{tipo}/" + ("10_" if sub.endswith("2017") else "")
        for p in sorted((r / sub).glob(pat)) if (r / sub).is_dir() else []:
            if tipo == "v7" and (r / "v8" / p.name).exists():  # vías prioritarias: motor vigente v8
                p = r / "v8" / p.name
            out[f"{pref}{p.stem}"] = (tipo, p)
    return out


def _geom(g) -> shapely.Geometry | None:
    """Geometría GeoJSON, Feature o FeatureCollection -> geometría shapely (o None)."""
    if not g:
        return None
    if g.get("type") == "FeatureCollection":
        partes = [_geom(f) for f in g.get("features", [])]
        partes = [p for p in partes if p is not None]
        # sin disolver: unary_union es lo más caro
        return shapely.GeometryCollection(partes) if partes else None
    if g.get("type") == "Feature":
        return _geom(g.get("geometry"))
    try:
        s = shape(g)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if s.is_empty:
        return None
    return s if s.is_valid else shapely.make_valid(s)


def _nombre(tipo: str, ruta: Path, d: dict | None) -> str:
    if tipo == "v7":
        try:
            return json.loads(ruta.with_suffix(".meta").read_text(encoding="utf-8"))["nombre"]
        except (OSError, ValueError, KeyError):
            pass
    if tipo in ("v7", "sn"):
        v = ((d or {}).get("vialidades") or [{}])[0]
        n = v.get("nombre_osm") or v.get("nombre_consultado")
        if n:
            return str(n)
    return f"(sin nombre) {ruta.stem}" if tipo == "sn" else ruta.stem.replace("-", " ")


def _leer(tipo: str, ruta: Path) -> tuple[dict, list[tuple[str, dict, shapely.Geometry]]]:
    """(info de totales, [(categoría, props extra, geometría)])."""
    d = json.loads(ruta.read_text(encoding="utf-8"))
    info: dict = {"tipo": tipo, "nombre": _nombre(tipo, ruta, d)}
    capas: list[tuple[str, dict, shapely.Geometry]] = []
    if tipo == "rec":
        por_f: dict[str, list] = {}
        amin = amax = 0.0
        for f in d.get("features", []):
            p = f.get("properties") or {}
            g = _geom(f)
            amin += float(p.get("area_min_m2") or 0)
            amax += float(p.get("area_max_m2") or 0)
            if g is not None:
                por_f.setdefault(str(p.get("fuente") or ""), []).append(g)
        info["area_min_m2"], info["area_max_m2"] = round(amin, 1), round(amax, 1)
        for fu, gs in por_f.items():
            capas.append(("reciente", {"f": fu} if fu else {}, shapely.GeometryCollection(gs)))
    else:
        v = (d.get("vialidades") or [{}])[0]
        m2 = {c: float((v.get("m2_por_categoria") or {}).get(c) or 0) for c in CATEGORIAS[:4]}
        m2["excluido"] = float(v.get("excluido_m2") or 0)
        info["m2"] = {c: round(x, 1) for c, x in m2.items()}
        info["longitud_m"] = round(float(v.get("longitud_corredor_m") or 0), 1)
        for c in CATEGORIAS:
            g = _geom((v.get("geometrias_categorias") or {}).get(c))
            if g is not None:
                capas.append((c, {}, g))
    if capas:
        b = shapely.total_bounds([g for _, _, g in capas])
        info["bbox"] = [round(float(x), 5) for x in b]
    return info, capas


def _partes(g: shapely.Geometry) -> list:
    if hasattr(g, "geoms"):
        return [q for p in g.geoms for q in _partes(p)]
    return [g] if g.geom_type in ("Polygon", "LineString") else []


def _features_nivel(z: int, clave: str, nombre: str, capas) -> dict[tuple[int, int], list[dict]]:
    tol_m, dec, area_min, omitir = NIVELES[z]
    tol = tol_m / _M_POR_GRADO
    out: dict[tuple[int, int], list[dict]] = {}
    for cat, extra, g in capas:
        if cat in omitir:
            continue
        partes = []
        for p in _partes(g):  # se simplifica cada parte y se descartan las de área despreciable
            if p.geom_type == "Polygon" and p.area * _M2_POR_GRADO2 < area_min:
                continue
            s = p.simplify(tol, preserve_topology=True)
            if not s.is_empty:
                partes.append(s)
        if not partes:
            continue
        partes_a = np.array(partes, dtype=object)
        arbol = STRtree(partes)
        x0, y0, x1, y1 = (float(v) for v in shapely.total_bounds(partes))
        ax, ay = tesela(z, x0, y1)
        bx, by = tesela(z, x1, y0)
        for tx in range(ax, bx + 1):
            for ty in range(ay, by + 1):
                w, s_, e, n = bbox_tesela(z, tx, ty)
                idx = arbol.query(shapely.box(w, s_, e, n))
                if not len(idx):
                    continue
                trozos = shapely.clip_by_rect(shapely.get_parts(partes_a[idx]), w, s_, e, n)
                trozos = [q for q in _partes(shapely.GeometryCollection(list(trozos))) if not q.is_empty]
                polis = [q for q in trozos if q.geom_type == "Polygon"]
                if not polis:
                    continue
                # solo se redondean coordenadas (no se disuelve): puede haber solapes, es solo para dibujar
                rec = shapely.transform(shapely.MultiPolygon(polis), lambda a, d=dec: np.round(a, d))
                props = {"k": clave, "n": nombre, "c": cat, **extra}
                out.setdefault((tx, ty), []).append(
                    {"type": "Feature", "geometry": mapping(rec), "properties": props})
    return out


def _escribir(ruta: Path, texto: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    os.replace(tmp, ruta)


def _dump(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def _t(s: str) -> tuple[int, int, int]:
    z, x, y = (int(v) for v in s.split("/"))
    return z, x, y


def leer_indice() -> dict:
    try:
        d = json.loads((dir_capa() / "_indice.json").read_text(encoding="utf-8"))
        if d.get("version") == VERSION:
            return d
    except (OSError, ValueError):
        pass
    return {"version": VERSION, "fuentes": {}}


def _procesar(tarea):
    """Trabajo por fuente (en proceso hijo): (clave, info, {(z,x,y): [features]}, error)."""
    k, tipo, ruta = tarea
    try:
        info, capas = _leer(tipo, ruta)
    except (OSError, ValueError) as e:
        return k, None, {}, str(e)
    por_tesela = {}
    for z in NIVELES:
        for (x, y), fs in _features_nivel(z, k, info["nombre"], capas).items():
            por_tesela[(z, x, y)] = fs
    return k, info, por_tesela, None


def _progreso(it, total, log):
    for i, r in enumerate(it, 1):
        if i % 200 == 0:
            log(f"{i}/{total} fuentes")
        yield r


def generar(completo: bool = False, log=None, procesos: int | None = None) -> dict:
    """Genera/actualiza la capa. Incremental: solo fuentes nuevas, modificadas o eliminadas."""
    t0 = time.time()
    log = log or (lambda *_: None)
    idx = {"version": VERSION, "fuentes": {}} if completo else leer_indice()
    if completo:
        for z in NIVELES:
            for f in (dir_capa() / str(z)).glob("*/*.geojson"):
                f.unlink()
    fuentes, viejas = _fuentes(), idx["fuentes"]
    firma = {k: [p.stat().st_mtime_ns, p.stat().st_size] for k, (_, p) in fuentes.items()}
    cambiadas = [k for k in fuentes if viejas.get(k, {}).get("firma") != firma[k]]
    quitadas = [k for k in viejas if k not in fuentes]
    nuevos: dict[tuple[int, int, int], list[dict]] = {}
    tocadas: set[tuple[int, int, int]] = set()
    for k in cambiadas:
        tocadas.update(_t(t) for t in viejas.get(k, {}).get("teselas", []))
    tareas = [(k, *fuentes[k]) for k in cambiadas]
    nproc = min(procesos or os.cpu_count() or 1, len(tareas)) or 1
    if nproc > 1:
        with multiprocessing.Pool(nproc) as pool:
            salidas = pool.imap_unordered(_procesar, tareas, chunksize=4)
            resultados = list(_progreso(salidas, len(tareas), log))
    else:
        resultados = list(_progreso(map(_procesar, tareas), len(tareas), log))
    for k, info, por_tesela, err in resultados:
        if err:
            log(f"omitida {k}: {err}")
            viejas.pop(k, None)
            continue
        for t, fs in por_tesela.items():
            nuevos.setdefault(t, []).extend(fs)
        info.update(firma=firma[k], teselas=[f"{z}/{x}/{y}" for z, x, y in por_tesela])
        viejas[k] = info
    for k in quitadas:
        tocadas.update(_t(t) for t in viejas.pop(k).get("teselas", []))
    tocadas.update(nuevos)
    cambian = set(cambiadas) | set(quitadas)
    for z, x, y in tocadas:
        ruta = dir_capa() / str(z) / str(x) / f"{y}.geojson"
        previas: list[dict] = []
        if ruta.exists():
            try:
                previas = [f for f in json.loads(ruta.read_text(encoding="utf-8"))["features"]
                           if f["properties"]["k"] not in cambian]
            except (OSError, ValueError, KeyError):
                previas = []
        fs = previas + nuevos.get((z, x, y), [])
        if fs:
            _escribir(ruta, _dump({"type": "FeatureCollection", "features": fs}))
        elif ruta.exists():
            ruta.unlink()
    idx["generado"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _escribir(dir_capa() / "_indice.json", _dump(idx))
    res = {"fuentes": len(fuentes), "reprocesadas": len(cambiadas), "quitadas": len(quitadas),
           "teselas_escritas": len(tocadas), "segundos": round(time.time() - t0, 1)}
    log(_dump(res))
    return res


def resumen_respaldo(idx: dict | None = None) -> dict:
    """Totales de ciudad agregados desde el índice (esquema mínimo; ver mapa_ciudad.resumen)."""
    idx = idx or leer_indice()
    m2 = dict.fromkeys(CATEGORIAS, 0.0)
    n = {"v7": 0, "sn": 0, "rec": 0}
    km_med = km_tot = amin = amax = 0.0
    km_t = {"v7": 0.0, "sn": 0.0}
    km_m = {"v7": 0.0, "sn": 0.0}
    for f in idx["fuentes"].values():
        n[f["tipo"]] = n.get(f["tipo"], 0) + 1
        if f["tipo"] == "rec":
            amin += f.get("area_min_m2", 0)
            amax += f.get("area_max_m2", 0)
            continue
        fm = f.get("m2", {})
        for c in CATEGORIAS:
            m2[c] += fm.get(c, 0)
        asf = sum(fm.get(c, 0) for c in CATEGORIAS[:4])
        km = f.get("longitud_m", 0) / 1000
        km_tot += km
        frac = fm.get("medido", 0) / asf if asf else 0
        km_med += km * frac
        km_t[f["tipo"]] = km_t.get(f["tipo"], 0) + km
        km_m[f["tipo"]] = km_m.get(f["tipo"], 0) + km * frac
    red = None
    try:
        inv = json.loads((raiz() / "_inventario_ciudad.json").read_text(encoding="utf-8"))
        red = (inv.get("nombradas_km") or 0) + (inv.get("sin_nombre_km") or 0) or None
    except (OSError, ValueError):
        pass
    return {
        "fuente": "agregado de _ciudad/_indice.json (respaldo; no hay _ciudad_resumen.json)",
        "generado": idx.get("generado"),
        "vias_con_nombre": n["v7"], "vias_sin_nombre": n["sn"], "trozos_reciente": n["rec"],
        "m2_por_categoria": {c: round(v, 1) for c, v in m2.items()},
        "km_por_fuente": {"con_nombre": round(km_t["v7"], 1), "sin_nombre": round(km_t["sn"], 1)},
        "km_medidos_por_fuente": {"con_nombre": round(km_m["v7"], 1), "sin_nombre": round(km_m["sn"], 1)},
        "km_medidos": round(km_med, 1), "km_con_resultado": round(km_tot, 1), "km_red": red,
        "cobertura_red_pct": round(100 * km_tot / red, 1) if red else None,
        "estimado_reciente_m2": [round(amin, 1), round(amax, 1)],
        "nota": "km_medidos = longitud de corredor ponderada por fracción medida; reciente = estimado",
    }

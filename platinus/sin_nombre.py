"""Vías vehiculares OSM SIN nombre (ni name ni alt_name) como «vías sintéticas» medibles con el motor v3–v7.

El motor por nombre no las alcanza. Aquí se extraen del PBF local, se agrupan en componentes conexos por clase
(troceados ≤ TROZO_M) con id estable `sin-nombre-<clase>-<hash>` y se miden con la MISMA cadena
(`unificada.medir_vialidad`): durante la medición `corridor.identificar` devuelve el corredor sintético.
Excluidas por no ser vía pública: service, track, road (y todo lo no vehicular); se documentan sus km.
Datos © OpenStreetMap contributors (ODbL)."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from pathlib import Path

import shapely
from pyproj import Transformer
from shapely.geometry import LineString
from shapely.ops import unary_union

from . import config, corridor, geo
from .corridor import Candidato, Via

TROZO_M = 2000.0
PREFIJO = "sin-nombre-"
_CLASES_TODAS = config.CLASES_INCLUIDAS | {"service", "track", "road"}
EXCLUIDAS = ("service", "track", "road")  # no son vía pública vehicular: se cuantifican, no se miden


def _dir() -> Path:
    return config.DATA_DIR / "sin_nombre"


def extraer(pbf: Path, bbox=config.BBOX_CIUDAD) -> dict:
    """Una pasada al PBF: ways sin nombre (con geometría) y nombres de ways nombrados (para cruces)."""
    import osmium

    s, o, n, e = bbox
    a_utm = Transformer.from_crs(config.CRS_GEO, config.CRS_CALCULO, always_xy=True).transform
    fp = osmium.FileProcessor(str(pbf)).with_locations("sparse_file_array")
    fp.with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter("highway"))
    sin, nombradas = [], []
    km: dict[str, Counter] = {"sin_nombre": Counter(), "con_nombre": Counter()}
    for w in fp:
        hw = w.tags.get("highway")
        if hw not in _CLASES_TODAS or len(w.nodes) < 2 or not all(x.location.valid() for x in w.nodes):
            continue
        pts = [(x.lon, x.lat) for x in w.nodes]
        if max(p[0] for p in pts) < o or min(p[0] for p in pts) > e or max(p[1] for p in pts) < s:
            continue
        if min(p[1] for p in pts) > n:
            continue
        xs, ys = a_utm([p[0] for p in pts], [p[1] for p in pts])
        largo = LineString(list(zip(xs, ys, strict=True))).length
        con = bool(w.tags.get("name") or w.tags.get("alt_name"))
        km["con_nombre" if con else "sin_nombre"][hw] += largo / 1000
        nodos = [x.ref for x in w.nodes]
        if con:
            nombradas.append(
                {"id": w.id, "name": w.tags.get("name") or w.tags["alt_name"], "hw": hw, "nodes": nodos}
            )
        else:
            sin.append({"id": w.id, "hw": hw, "tags": dict(w.tags), "nodes": nodos, "lonlat": pts})
    return {
        "sin_nombre": sin,
        "nombradas": nombradas,
        "km": {k: {c: round(v, 2) for c, v in sorted(cn.items())} for k, cn in km.items()},
        "bbox": list(bbox),
    }


def cargar_o_extraer(pbf: Path | None = None) -> dict:
    ruta = _dir() / "extraccion.json"
    if ruta.is_file():
        return json.loads(ruta.read_text(encoding="utf-8"))
    pbf = pbf or config.DATA_DIR / "sonora.osm.pbf"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    d = extraer(pbf)
    ruta.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    return d


def _vehiculares(ext: dict) -> list[dict]:
    """Ways vehiculares sin nombre; los > TROZO_M se parten por vértices (id = way*100+k, comparten nodo)."""
    if "_vias" in ext:
        return ext["_vias"]
    a_utm = Transformer.from_crs(config.CRS_GEO, config.CRS_CALCULO, always_xy=True).transform
    salida = []
    for w in ext["sin_nombre"]:
        if w["hw"] not in config.CLASES_INCLUIDAS:
            continue
        if _largo(w, a_utm) <= TROZO_M:
            salida.append(w)
            continue
        xs, ys = a_utm([p[0] for p in w["lonlat"]], [p[1] for p in w["lonlat"]])
        ini, acum, k = 0, 0.0, 0
        n = len(xs)
        for i in range(1, n):
            acum += ((xs[i] - xs[i - 1]) ** 2 + (ys[i] - ys[i - 1]) ** 2) ** 0.5
            if acum >= TROZO_M * 0.9 or i == n - 1:
                salida.append({**w, "id": w["id"] * 100 + k, "parte_de": w["id"],
                               "nodes": w["nodes"][ini : i + 1],
                               "lonlat": w["lonlat"][ini : i + 1]})  # fmt: skip
                ini, acum, k = i, 0.0, k + 1
    ext["_vias"] = salida
    return salida


def _largo(w: dict, a_utm) -> float:
    xs, ys = a_utm([p[0] for p in w["lonlat"]], [p[1] for p in w["lonlat"]])
    return LineString(list(zip(xs, ys, strict=True))).length


def agrupar(ext: dict) -> list[dict]:
    """Vías sintéticas: [{id, clase, way_ids, longitud_m}], componentes conexos por clase, ≤ TROZO_M."""
    a_utm = Transformer.from_crs(config.CRS_GEO, config.CRS_CALCULO, always_xy=True).transform
    por_clase: dict[str, list[dict]] = defaultdict(list)
    for w in _vehiculares(ext):
        por_clase[w["hw"]].append(w)
    salida = []
    for clase, ways in sorted(por_clase.items()):
        largo = {w["id"]: _largo(w, a_utm) for w in ways}
        por_nodo: dict[int, list[int]] = defaultdict(list)
        for w in ways:
            for n in set(w["nodes"]):
                por_nodo[n].append(w["id"])
        vecinos = {
            w["id"]: sorted({v for n in set(w["nodes"]) for v in por_nodo[n]} - {w["id"]}) for w in ways
        }
        libres = {w["id"] for w in ways}
        for semilla in sorted(libres):
            if semilla not in libres:
                continue
            # componente completo, luego trozos conexos por crecimiento BFS desde un extremo
            comp, cola = {semilla}, deque([semilla])
            while cola:
                for v in vecinos[cola.popleft()]:
                    if v not in comp:
                        comp.add(v)
                        cola.append(v)
            pend = set(comp)
            while pend:
                ini = min(pend)
                trozo, acum, cola = [], 0.0, deque([ini])
                visto = {ini}
                while cola and (acum < TROZO_M or not trozo):
                    w = cola.popleft()
                    if trozo and acum + largo[w] > TROZO_M:
                        continue
                    trozo.append(w)
                    acum += largo[w]
                    for v in vecinos[w]:
                        if v in pend and v not in visto:
                            visto.add(v)
                            cola.append(v)
                pend -= set(trozo)
                ids = sorted(trozo)
                h = hashlib.sha1(",".join(map(str, ids)).encode()).hexdigest()[:8]
                salida.append(
                    {
                        "id": f"{PREFIJO}{clase}-{h}",
                        "clase": clase,
                        "way_ids": ids,
                        "longitud_m": round(acum, 1),
                    }
                )
            libres -= comp
    return salida


def corredor_sintetico(via: dict, ext: dict) -> corridor.Corredor:
    """Corredor (misma estructura que `corridor.identificar`) para una vía sintética."""
    ids = set(via["way_ids"])
    ways = [w for w in _vehiculares(ext) if w["id"] in ids]
    vias = []
    for w in ways:
        xy = geo.a_utm([p[0] for p in w["lonlat"]], [p[1] for p in w["lonlat"]])
        vias.append(Via(w["id"], {**w["tags"], "name": via["id"]}, w["nodes"], xy))
    nodos = {n for w in ways for n in w["nodes"]}
    otras = [Via(o["id"], {"name": o["name"], "highway": o["hw"]}, o["nodes"], []) for o in ext["nombradas"]
             if nodos & set(o["nodes"])]  # fmt: skip
    cand = Candidato(via["id"], 100.0, sum(v.longitud_m for v in vias), vias, [via["id"]])
    meta = {"fuente": "OSM PBF local; vía sintética sin name/alt_name", "sintetica": True,
            "way_ids": via["way_ids"], "atribucion": "© OpenStreetMap contributors"}  # fmt: skip
    c = corridor.construir(via["id"], [cand], otras, meta)
    c.advertencias.append("vía sintética sin nombre en OSM (componente conexo troceado ≤ 2 km)")
    return c


@contextmanager
def vias_sinteticas(vias: list[dict], ext: dict):
    """Mientras dura, `corridor.identificar(id)` resuelve las vías sintéticas; el resto sigue igual."""
    por_id = {v["id"]: v for v in vias}
    original = corridor.identificar

    def identificar(nombre, *a, **kw):
        if nombre in por_id:
            return corredor_sintetico(por_id[nombre], ext)
        return original(nombre, *a, **kw)

    corridor.identificar = identificar
    try:
        yield
    finally:
        corridor.identificar = original


def medir(via: dict, ext: dict, **kw) -> dict:
    """Mide una vía sintética con la cadena unificada (v3–v7). kw → unificada.medir_vialidad."""
    from . import unificada

    with vias_sinteticas([via], ext):
        return unificada.medir_auto([via["id"]], **kw)


def marcar_compartida(res: dict, geoms_nombradas: list) -> dict:
    """Añade `compartida_nombradas_m2` (área ya contada por vías nombradas) y `neta_exclusiva_m2`."""
    from .unificada import _a_utm

    for v in res.get("vialidades", []):
        if not v.get("encontrada") or not v.get("geometria"):
            continue
        neta = _a_utm(v["geometria"])
        otras = unary_union(geoms_nombradas) if geoms_nombradas else shapely.Polygon()
        comp = neta.intersection(otras).area if not neta.is_empty else 0.0
        v["compartida_nombradas_m2"] = round(comp, 2)
        v["neta_exclusiva_m2"] = round(max(v.get("neta_asfalto_m2", 0.0) - comp, 0.0), 2)
    return res

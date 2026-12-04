"""Índice local de vialidades OSM para trabajar sin Overpass por búsqueda."""

import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, box, shape

from . import alias, config, exclusiones, names, overpass

_CLASES = sorted(config.CLASES_INCLUIDAS | {"service", "road", "track"})
_FILTRO = "|".join(_CLASES)
_ATRIBUCION = "© OpenStreetMap contributors"
_LICENCIA = "ODbL 1.0 — https://www.openstreetmap.org/copyright"

_ESQUEMA = """
CREATE TABLE ways (
    id INTEGER PRIMARY KEY, name TEXT, alt_name TEXT, tags_json TEXT NOT NULL,
    nodes_json TEXT NOT NULL, geom_json TEXT NOT NULL
);
CREATE TABLE node_ways (
    node_id INTEGER NOT NULL, way_id INTEGER NOT NULL, PRIMARY KEY (node_id, way_id)
) WITHOUT ROWID;
CREATE INDEX node_ways_way_id ON node_ways (way_id);
CREATE TABLE nombres (
    normalizado TEXT NOT NULL, way_id INTEGER NOT NULL, PRIMARY KEY (normalizado, way_id)
) WITHOUT ROWID;
CREATE TABLE metadatos (json TEXT NOT NULL);
CREATE TABLE exclusiones (id INTEGER PRIMARY KEY, tipo TEXT NOT NULL, wkb BLOB NOT NULL);
CREATE VIRTUAL TABLE exclusiones_rtree USING rtree(id, minx, maxx, miny, maxy);
"""


def _teselas(bbox):
    sur, oeste, norte, este = bbox
    latitudes = [sur + (norte - sur) * i / 4 for i in range(4)] + [norte]
    longitudes = [oeste + (este - oeste) * i / 4 for i in range(4)] + [este]
    for fila in range(4):
        for columna in range(4):
            yield latitudes[fila], longitudes[columna], latitudes[fila + 1], longitudes[columna + 1]


def _descargar(bbox):
    vias, poligonos = {}, {}
    fechas = []
    for tesela in _teselas(bbox):
        caja = ",".join(map(str, tesela))
        consulta = (
            "[out:json][timeout:90];("
            f'way["highway"~"^({_FILTRO})$"]({caja});'
            f'nwr["area:highway"]({caja});'
            f'nwr["landuse"="grass"]({caja});'
            f'nwr["leisure"="park"]({caja});'
            f'way["area"="yes"]["highway"~"^(pedestrian|footway)$"]({caja});'
            ");out body geom;"
        )
        data = overpass.fetch(consulta)
        if fecha := data.get("osm3s", {}).get("timestamp_osm_base"):
            fechas.append(fecha)
        for via in data["elements"]:
            tags = via.get("tags", {})
            if via["type"] == "way" and via.get("geometry") and tags.get("highway") in _CLASES:
                vias[via["id"]] = via
            if exclusiones.es_exclusion(tags) and (g := exclusiones.poligono_osm(via)) is not None:
                if not g.is_empty:
                    poligonos[(via["type"], via["id"])] = exclusiones.tipo_de(tags), g
    return vias, poligonos, min(fechas, default=None), "OpenStreetMap vía Overpass"


def _leer_pbf(ruta, bbox):
    try:
        import osmium
    except ImportError as exc:
        raise RuntimeError("Para leer un PBF local, instala osmium en el entorno del constructor") from exc

    sur, oeste, norte, este = bbox
    zona = box(oeste, sur, este, norte)
    vias, poligonos = {}, {}
    transformar = Transformer.from_crs(config.CRS_GEO, config.CRS_CALCULO, always_xy=True).transform
    fabrica = osmium.geom.GeoJSONFactory()
    lector = osmium.FileProcessor(ruta).with_locations("sparse_file_array")
    claves = ("highway", "area:highway", "landuse", "leisure")
    lector.with_areas(osmium.filter.KeyFilter(*claves))
    lector.with_filter(osmium.filter.EntityFilter(osmium.osm.WAY | osmium.osm.AREA))
    lector.with_filter(osmium.filter.KeyFilter(*claves))
    for via in lector:
        if via.is_area():
            if exclusiones.es_exclusion(via.tags):
                try:
                    g = shape(json.loads(fabrica.create_multipolygon(via)))
                except (RuntimeError, osmium.InvalidLocationError):
                    continue
                if g.intersects(zona):
                    g = shapely.transform(g, lambda a: np.column_stack(transformar(*a.T))).buffer(0)
                    if not g.is_empty:
                        poligonos[via.id] = exclusiones.tipo_de(via.tags), g
            continue
        if via.tags.get("highway") not in _CLASES:
            continue
        if len(via.nodes) < 2 or not all(n.location.valid() for n in via.nodes):
            continue
        puntos = [(n.lon, n.lat) for n in via.nodes]
        xs, ys = zip(*puntos, strict=True)
        if max(xs) < oeste or min(xs) > este or max(ys) < sur or min(ys) > norte:
            continue
        if LineString(puntos).intersects(zona):
            vias[via.id] = {
                "id": via.id,
                "tags": dict(via.tags),
                "nodes": [n.ref for n in via.nodes],
                "geometry": [{"lon": lon, "lat": lat} for lon, lat in puntos],
            }
    with osmium.io.Reader(ruta) as lector:
        fecha = lector.header().get("osmosis_replication_timestamp") or None
    return vias, poligonos, fecha, f"OpenStreetMap PBF local ({Path(ruta).name})"


def construir(bbox: tuple[float, float, float, float], destino: Path) -> dict:
    """Actualiza el índice desde un PBF local (PLATINUS_OSM_PBF) u Overpass por teselas."""
    sur, oeste, norte, este = bbox
    if not (-90 <= sur < norte <= 90 and -180 <= oeste < este <= 180):
        raise ValueError("bbox inválido: usa (sur, oeste, norte, este)")
    pbf = os.getenv("PLATINUS_OSM_PBF")
    vias, poligonos, fecha, fuente = _leer_pbf(pbf, bbox) if pbf else _descargar(bbox)
    nodos_nom = {n for v in vias.values() if v["tags"].get("name") for n in v["nodes"]}
    metadatos = {
        "fecha_snapshot": fecha,
        "obtenido_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "fuente": fuente,
        "atribucion": _ATRIBUCION,
        "licencia": _LICENCIA,
        "bbox": list(bbox),
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destino.parent, suffix=".tmp", delete=False) as temporal:
        ruta = Path(temporal.name)
    try:
        with closing(sqlite3.connect(ruta)) as db, db:
            db.executescript(_ESQUEMA)
            for via in vias.values():
                tags, nodos = via["tags"], via["nodes"]
                nombre, alterno = tags.get("name"), tags.get("alt_name")
                if not nombre and nodos_nom.isdisjoint(nodos):
                    continue
                way_id = via["id"]
                db.execute(
                    "INSERT INTO ways VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        way_id,
                        nombre,
                        alterno,
                        json.dumps(tags),
                        json.dumps(nodos),
                        json.dumps(via["geometry"]),
                    ),
                )
                db.executemany("INSERT INTO node_ways VALUES (?, ?)", ((n, way_id) for n in set(nodos)))
                if nombre:
                    variantes = {names.normalize(n) for n in [nombre, *(alterno or "").split(";")]}
                    db.executemany("INSERT INTO nombres VALUES (?, ?)", ((n, way_id) for n in variantes if n))
            metadatos["n_vias"] = db.execute("SELECT count(*) FROM ways").fetchone()[0]
            for i, (tipo, g) in enumerate(poligonos.values(), start=1):
                xmin, ymin, xmax, ymax = g.bounds
                db.execute("INSERT INTO exclusiones VALUES (?, ?, ?)", (i, tipo, g.wkb))
                db.execute(
                    "INSERT INTO exclusiones_rtree VALUES (?, ?, ?, ?, ?)", (i, xmin, xmax, ymin, ymax)
                )
            metadatos["n_exclusiones"] = len(poligonos)
            db.execute("INSERT INTO metadatos VALUES (?)", (json.dumps(metadatos),))
        ruta.replace(destino)
    finally:
        ruta.unlink(missing_ok=True)
    return metadatos


def _elementos(filas, *, geometria):
    for way_id, tags, nodos, geom in filas:
        via = {"type": "way", "id": way_id, "tags": json.loads(tags), "nodes": json.loads(nodos)}
        if geometria:
            via["geometry"] = json.loads(geom)
        yield via


def buscar(nombre: str, *, ruta: Path | None = None) -> dict:
    """Equivalente local de la respuesta Overpass del corredor."""
    ruta = config.RUTA_INDICE if ruta is None else ruta
    token = names.token_distintivo(nombre)
    patron = re.compile(names.regex_tolerante(token)) if token else None
    with closing(sqlite3.connect(ruta.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.create_function("coincide", 1, lambda n: bool(patron and patron.search(n)), deterministic=True)
        db.execute("CREATE TEMP TABLE objetivos (id INTEGER PRIMARY KEY)")
        db.execute("INSERT OR IGNORE INTO objetivos SELECT way_id FROM nombres WHERE coincide(normalizado)")
        if (a := alias.resolver(nombre)) is not None:
            normalizados = [names.normalize(n) for n in a.nombres_osm]
            db.executemany(
                "INSERT OR IGNORE INTO objetivos SELECT way_id FROM nombres WHERE normalizado = ?",
                ((n,) for n in normalizados),
            )
            db.executemany(
                "INSERT OR IGNORE INTO objetivos SELECT id FROM ways WHERE id = ?", ((i,) for i in a.way_ids)
            )
        objetivos = db.execute("""
            SELECT id, tags_json, nodes_json, geom_json
            FROM objetivos JOIN ways USING (id) ORDER BY id
        """)
        elements = list(_elementos(objetivos, geometria=True))
        # Anclar el recorrido a los objetivos evita escanear toda la red de nodos.
        cruces = db.execute("""
            SELECT id, tags_json, nodes_json, NULL FROM ways
            WHERE name IS NOT NULL AND id IN (
                SELECT vecina.way_id
                FROM objetivos
                CROSS JOIN node_ways propia ON propia.way_id = objetivos.id
                CROSS JOIN node_ways vecina ON vecina.node_id = propia.node_id
                EXCEPT SELECT id FROM objetivos
            )
            ORDER BY id
        """)
        elements.extend(_elementos(cruces, geometria=False))
        meta = json.loads(db.execute("SELECT json FROM metadatos").fetchone()[0])
    return {"elements": elements, "osm3s": {"timestamp_osm_base": meta["fecha_snapshot"]}, "_platinus": meta}


@lru_cache(maxsize=2)
def _red_utm(ruta: str) -> tuple[list[dict], tuple]:
    """Todos los ways del índice en UTM + STRtree (se carga una vez por proceso)."""
    a_utm = Transformer.from_crs(config.CRS_GEO, config.CRS_CALCULO, always_xy=True).transform
    filas, lineas = [], []
    with closing(sqlite3.connect(Path(ruta).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for way_id, tags, geom in db.execute("SELECT id, tags_json, geom_json FROM ways"):
            g = json.loads(geom)
            if len(g) < 2:
                continue
            xs, ys = a_utm([p["lon"] for p in g], [p["lat"] for p in g])
            lineas.append(LineString(list(zip(xs, ys, strict=True))))
            filas.append({"id": way_id, "tags": json.loads(tags)})
    return filas, (shapely.STRtree(lineas), lineas)


def lineas_cercanas(geom, radio_m: float, *, ruta: Path | None = None) -> list[tuple[int, dict, LineString]]:
    """Ways del índice (id, tags, línea UTM) a <= radio_m de `geom` (UTM). Lectura local, sin red."""
    filas, (arbol, lineas) = _red_utm(str(config.RUTA_INDICE if ruta is None else ruta))
    idx = arbol.query(geom.buffer(radio_m), predicate="intersects")
    return [(filas[i]["id"], filas[i]["tags"], lineas[i]) for i in idx]

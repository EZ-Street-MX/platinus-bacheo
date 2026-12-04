"""Polígonos de referencia y vista XYZ de las ortofotos almacenadas."""

import json
import math
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import ColorInterp, Resampling
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds
from shapely import get_coordinates
from shapely.geometry import mapping, shape


def geometria_wgs84(datos: dict) -> dict:
    if datos.get("type") not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Se requiere Polygon o MultiPolygon")
    if len(json.dumps(datos)) > 600_000:
        raise ValueError("Geometría demasiado grande")
    try:
        geom = shape(datos)
        xy = get_coordinates(geom)
    except (TypeError, ValueError, KeyError, IndexError) as exc:
        raise ValueError("Coordenadas GeoJSON inválidas") from exc
    if not len(xy) or len(xy) > 10_000 or geom.has_z or getattr(geom, "has_m", False):
        raise ValueError("El polígono debe tener hasta 10 000 vértices en 2D")
    if not np.isfinite(xy).all() or (abs(xy[:, 0]) > 180).any() or (abs(xy[:, 1]) > 90).any():
        raise ValueError("Coordenadas fuera del rango WGS84")
    if not geom.is_valid or geom.area <= 0:
        raise ValueError("El polígono debe ser válido y tener superficie")
    return mapping(geom)


def extension(ruta: Path) -> tuple[float, float, float, float]:
    with rasterio.open(ruta) as src:
        return transform_bounds(src.crs, "EPSG:4326", *src.bounds)


def limites_tesela(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """Límites (oeste, sur, este, norte) de la tesela XYZ en EPSG:3857."""
    if not 0 <= z <= 24 or not 0 <= x < 2**z or not 0 <= y < 2**z:
        raise ValueError("Índice de tesela XYZ fuera de rango")
    mitad = math.pi * 6378137
    lado = 2 * mitad / 2**z
    oeste, norte = -mitad + x * lado, mitad - y * lado
    return oeste, norte - lado, oeste + lado, norte


def tesela_rgba(ruta: Path, z: int, x: int, y: int,
                resampling: Resampling = Resampling.bilinear) -> np.ndarray:
    """Tesela 256x256x4 uint8 (alfa 0 fuera de la hoja) de un ráster RGB, vía WarpedVRT."""
    oeste, sur, este, norte = limites_tesela(z, x, y)
    transform = from_bounds(oeste, sur, este, norte, 256, 256)
    with rasterio.open(ruta) as src:
        tiene_alfa = ColorInterp.alpha in src.colorinterp
        with WarpedVRT(
            src,
            crs="EPSG:3857",
            transform=transform,
            width=256,
            height=256,
            add_alpha=not tiene_alfa,
            resampling=resampling,
        ) as vrt:
            datos = vrt.read([1, 2, 3])
            alfa = vrt.read(vrt.colorinterp.index(ColorInterp.alpha) + 1)
    if datos.dtype == np.uint16:
        datos = datos // 257
    alfa = np.where(alfa > 0, 255, 0)
    return np.concatenate((datos, alfa[None])).transpose(1, 2, 0).clip(0, 255).astype(np.uint8)


def tesela_png(ruta: Path, z: int, x: int, y: int) -> bytes:
    imagen = tesela_rgba(ruta, z, x, y)
    archivo = BytesIO()
    Image.fromarray(imagen).save(archivo, format="PNG")
    return archivo.getvalue()


class Almacen:
    def __init__(self, ruta):
        self.ruta = ruta

    @contextmanager
    def conexion(self):
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.ruta, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS anotaciones (
                id TEXT PRIMARY KEY, ortofoto_id TEXT NOT NULL, clase INTEGER NOT NULL, autor TEXT,
                fecha TEXT NOT NULL, actualizado TEXT NOT NULL, geometria TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS anotaciones_orto ON anotaciones (ortofoto_id, fecha, id)")
            yield db

    @staticmethod
    def feature(fila):
        if fila is None:
            raise LookupError("Anotación no encontrada")
        propiedades = dict(fila)
        geometria = json.loads(propiedades.pop("geometria"))
        identificador = propiedades.pop("id")
        return {"type": "Feature", "id": identificador, "geometry": geometria, "properties": propiedades}

    def listar(self, ortofoto_id):
        with self.conexion() as db:
            filas = db.execute(
                "SELECT * FROM anotaciones WHERE ortofoto_id=? ORDER BY fecha, id",
                (ortofoto_id,),
            )
            return {"type": "FeatureCollection", "features": [self.feature(f) for f in filas]}

    def obtener(self, identificador):
        with self.conexion() as db:
            return self.feature(
                db.execute("SELECT * FROM anotaciones WHERE id=?", (identificador,)).fetchone()
            )

    def guardar(self, ortofoto_id, clase, autor, geometria, identificador=None):
        geometria = json.dumps(geometria_wgs84(geometria))
        ahora = datetime.now(UTC).isoformat(timespec="milliseconds")
        with self.conexion() as db:
            if identificador is None:
                identificador = str(uuid4())
                fila = db.execute(
                    "INSERT INTO anotaciones VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *",
                    (identificador, ortofoto_id, clase, autor, ahora, ahora, geometria),
                ).fetchone()
            else:
                fila = db.execute(
                    """UPDATE anotaciones SET clase=?, autor=?, actualizado=?, geometria=?
                       WHERE id=? AND ortofoto_id=? RETURNING *""",
                    (clase, autor, ahora, geometria, identificador, ortofoto_id),
                ).fetchone()
            return self.feature(fila)

    def eliminar(self, identificador):
        with self.conexion() as db:
            if not db.execute("DELETE FROM anotaciones WHERE id=?", (identificador,)).rowcount:
                raise LookupError("Anotación no encontrada")

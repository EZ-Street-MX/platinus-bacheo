"""Instantáneas de proyectos PLATINUS en SQLite."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from math import isfinite
from pathlib import Path
from uuid import uuid4

MAX_DATOS_BYTES = 12 * 1024 * 1024

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS proyectos (
    id TEXT PRIMARY KEY, nombre TEXT NOT NULL, version INTEGER NOT NULL, actualizado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS versiones (
    proyecto_id TEXT NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
    version INTEGER NOT NULL, fecha TEXT NOT NULL, autor TEXT, nombre TEXT NOT NULL,
    datos TEXT NOT NULL, resumen TEXT NOT NULL, restaurada_de INTEGER,
    PRIMARY KEY (proyecto_id, version)
);
"""


class NoEncontrado(LookupError):
    """El proyecto o la versión no existen."""


class VersionAnterior(ValueError):
    """El proyecto cambió después de abrirse."""


class DatosInvalidos(ValueError):
    """Los datos no caben en una instantánea JSON válida."""


def _serializar(datos: dict) -> str:
    try:
        texto = json.dumps(datos, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        if len(texto.encode("utf-8")) <= MAX_DATOS_BYTES:
            return texto
    except (ValueError, TypeError, RecursionError) as e:
        raise DatosInvalidos("Los datos deben ser JSON válido") from e
    raise DatosInvalidos("Los datos del proyecto exceden 12 MiB")


def _delta(antes, despues):
    if type(antes) not in (int, float) or type(despues) not in (int, float):
        return None
    try:
        diferencia = despues - antes
        return round(diferencia, 6) if isfinite(diferencia) else None
    except OverflowError:
        return None


def _cambios(antes: dict, despues: dict, antes_nombre: str, despues_nombre: str) -> dict:
    def superficies(datos, modalidad, campo):
        return {
            v["nombre_consultado"]: v[campo]
            for v in (datos.get(modalidad) or {}).get("vialidades", [])
            if isinstance(v.get("nombre_consultado"), str)
            and type(v.get(campo)) in (float, int)
            and v.get("encontrada") is not False
            and not v.get("error")
        }

    areas = []
    for modalidad, campo in (("result", "neta_asfalto_m2"), ("medicion", "asfalto_m2")):
        previas = superficies(antes, modalidad, campo)
        nuevas = superficies(despues, modalidad, campo)
        for nombre in sorted(previas.keys() | nuevas.keys()):
            a, b = previas.get(nombre), nuevas.get(nombre)
            if a != b:
                areas.append(
                    {
                        "modalidad": modalidad,
                        "vialidad": nombre,
                        "antes_m2": a,
                        "despues_m2": b,
                        "delta_m2": _delta(a, b),
                    }
                )

    def segmentos(datos):
        return {
            (v["nombre_consultado"], str(s["id"])): (s.get("ancho_m"), s.get("area_m2"))
            for v in (datos.get("result") or {}).get("vialidades", [])
            if isinstance(v.get("nombre_consultado"), str) and isinstance(v.get("segmentos"), list)
            for s in v["segmentos"]
            if isinstance(s, dict) and "id" in s
        }

    previos, nuevos = segmentos(antes), segmentos(despues)
    cambios = []
    for vialidad, identificador in sorted(previos.keys() | nuevos.keys()):
        a = previos.get((vialidad, identificador), (None, None))
        b = nuevos.get((vialidad, identificador), (None, None))
        if a != b:
            cambios.append(
                {
                    "vialidad": vialidad,
                    "segmento": identificador,
                    "ancho_antes_m": a[0],
                    "ancho_despues_m": b[0],
                    "area_antes_m2": a[1],
                    "area_despues_m2": b[1],
                    "delta_m2": _delta(a[1], b[1]),
                }
            )
    return {
        "nombre_cambio": antes_nombre != despues_nombre,
        "vialidades_cambiaron": antes.get("vialidades", []) != despues.get("vialidades", []),
        "correcciones_cambiaron": antes.get("overrides", {}) != despues.get("overrides", {}),
        "superficie_editada": any(
            ((antes.get("correcciones_superficie") or {}).get(modo) or {}).get("operaciones", [])
            != ((despues.get("correcciones_superficie") or {}).get(modo) or {}).get("operaciones", [])
            for modo in ("estimacion", "medicion")
        ),
        "presupuesto_cambio": antes.get("presupuesto") != despues.get("presupuesto"),
        "superficies": areas,
        "segmentos": cambios[:100],
        "total_segmentos": len(cambios),
    }


class Almacen:
    def __init__(self, ruta: Path):
        self.ruta = ruta

    @contextmanager
    def _conexion(self, *, escritura=False):
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.ruta, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(_ESQUEMA)
            db.execute("BEGIN IMMEDIATE" if escritura else "BEGIN")
            yield db

    @staticmethod
    def _version(db, proyecto_id, version=None):
        fila = db.execute(
            """SELECT v.* FROM proyectos p JOIN versiones v ON v.proyecto_id = p.id
               AND v.version = coalesce(?, p.version) WHERE p.id = ?""",
            (version, proyecto_id),
        ).fetchone()
        if fila is None:
            raise NoEncontrado("Proyecto o versión no encontrados")
        return fila

    @staticmethod
    def _documento(fila):
        return {
            "id": fila["proyecto_id"],
            "nombre": fila["nombre"],
            "version": fila["version"],
            "actualizado": fila["fecha"],
            "datos": json.loads(fila["datos"]),
        }

    @staticmethod
    def _guardar_version(db, proyecto_id, version, nombre, datos, autor, anterior, restaurada_de=None):
        fecha = datetime.now(UTC).isoformat(timespec="milliseconds")
        texto = _serializar(datos)
        resumen = (
            _cambios(anterior["datos"], datos, anterior["nombre"], nombre)
            if anterior
            else _cambios({}, datos, "", nombre)
        )
        db.execute(
            "INSERT INTO versiones VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (proyecto_id, version, fecha, autor, nombre, texto, json.dumps(resumen), restaurada_de),
        )
        db.execute(
            "UPDATE proyectos SET nombre = ?, version = ?, actualizado = ? WHERE id = ?",
            (nombre, version, fecha, proyecto_id),
        )
        return {"id": proyecto_id, "nombre": nombre, "version": version, "actualizado": fecha, "datos": datos}

    def crear(self, nombre: str, datos: dict, autor: str | None = None):
        proyecto_id = str(uuid4())
        with self._conexion(escritura=True) as db:
            db.execute("INSERT INTO proyectos VALUES (?, ?, 0, '')", (proyecto_id, nombre))
            return self._guardar_version(db, proyecto_id, 1, nombre, datos, autor, None)

    def listar(self):
        with self._conexion() as db:
            return [dict(f) for f in db.execute("SELECT * FROM proyectos ORDER BY actualizado DESC, id")]

    def abrir(self, proyecto_id: str):
        with self._conexion() as db:
            return self._documento(self._version(db, proyecto_id))

    def guardar(self, proyecto_id: str, nombre: str, datos: dict, autor: str | None, version: int):
        with self._conexion(escritura=True) as db:
            anterior = self._documento(self._version(db, proyecto_id))
            if anterior["version"] != version:
                raise VersionAnterior("El proyecto cambió en el servidor. Vuelve a abrirlo antes de guardar.")
            return self._guardar_version(db, proyecto_id, version + 1, nombre, datos, autor, anterior)

    def eliminar(self, proyecto_id: str):
        with self._conexion(escritura=True) as db:
            if not db.execute("DELETE FROM proyectos WHERE id = ?", (proyecto_id,)).rowcount:
                raise NoEncontrado("Proyecto no encontrado")

    def historial(self, proyecto_id: str, desde: int | None = None, hasta: int | None = None):
        with self._conexion() as db:
            actual = self._version(db, proyecto_id)
            if desde is not None and hasta is not None:
                a = self._documento(self._version(db, proyecto_id, desde))
                b = self._documento(self._version(db, proyecto_id, hasta))
                return _cambios(a["datos"], b["datos"], a["nombre"], b["nombre"])
            filas = db.execute(
                """SELECT version, fecha, autor, nombre, resumen, restaurada_de FROM versiones
                   WHERE proyecto_id = ? ORDER BY version DESC""",
                (proyecto_id,),
            )
            return {
                "version_actual": actual["version"],
                "versiones": [{**dict(f), "resumen": json.loads(f["resumen"])} for f in filas],
            }

    def restaurar(self, proyecto_id: str, version: int, autor: str | None, version_actual: int):
        with self._conexion(escritura=True) as db:
            anterior = self._documento(self._version(db, proyecto_id))
            if anterior["version"] != version_actual:
                raise VersionAnterior(
                    "El proyecto cambió en el servidor. Vuelve a abrirlo antes de restaurar."
                )
            elegida = self._documento(self._version(db, proyecto_id, version))
            return self._guardar_version(
                db,
                proyecto_id,
                version_actual + 1,
                elegida["nombre"],
                elegida["datos"],
                autor,
                anterior,
                version,
            )

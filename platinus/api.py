"""API FastAPI de PLATINUS. Ejecutar: ``uvicorn platinus.api:app``."""

from __future__ import annotations

import importlib
import inspect
import json
import os
import re
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from . import anotaciones, auth, cache_medicion, ciudad, config, correcciones, lotes, proyectos
from .budget import ParametrosBacheo, calcular_programa

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
_CTRL = re.compile(r"[\x00-\x1f\x7f]")

MEDIA = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "geojson": "application/geo+json",
    "kml": "application/vnd.google-earth.kml+xml",
}
# Nombres candidatos de funciones en platinus.export / platinus.kml
_EXPORT_NAMES = {
    "csv": ("a_csv", "to_csv"),
    "xlsx": ("a_xlsx", "to_xlsx"),
    "geojson": ("a_geojson", "to_geojson"),
}


def analyze(*args: Any, **kwargs: Any) -> dict:
    """Delegado perezoso al motor (permite monkeypatch en pruebas)."""
    from platinus import pipeline

    return pipeline.analyze(*args, **kwargs)


class AnalyzeRequest(BaseModel):
    nombres: list[str] = Field(min_length=1, max_length=50)
    seg_m: int = 100
    ancho_carril_m: float | None = Field(default=None, gt=0, le=10)
    overrides: dict[str, float] | None = None

    @field_validator("nombres")
    @classmethod
    def _nombres(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        out = []
        for n in v:
            n = n.strip()
            if not n:
                raise ValueError("nombre vacío")
            if len(n) > 120:
                raise ValueError("nombre de más de 120 caracteres")
            if _CTRL.search(n):
                raise ValueError("el nombre contiene caracteres de control")
            out.append(n)
        return out

    @field_validator("seg_m")
    @classmethod
    def _seg(cls, v: int) -> int:
        if v not in (100, 500):
            raise ValueError("seg_m debe ser 100 o 500")
        return v

    @field_validator("overrides")
    @classmethod
    def _ov(cls, v: dict[str, float] | None) -> dict[str, float] | None:
        if v:
            for k, w in v.items():
                if len(k) > 120 or _CTRL.search(k) or not (0 < w <= 100):
                    raise ValueError("override inválido")
        return v


class VialidadPresupuesto(BaseModel):
    nombre: str = Field(min_length=1, max_length=200, pattern=r"\S")
    neta_asfalto_m2: float = Field(ge=0, allow_inf_nan=False, strict=True)


class DatosBacheo(BaseModel):
    porcentaje_danado: float = Field(ge=0, le=100, allow_inf_nan=False, strict=True)
    espesor_cm: float = Field(gt=0, allow_inf_nan=False, strict=True)
    densidad_t_m3: float = Field(gt=0, allow_inf_nan=False, strict=True)
    precio_por_tonelada: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    precio_por_m2: float | None = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    rendimiento_m2_dia_cuadrilla: float | None = Field(default=None, gt=0, allow_inf_nan=False, strict=True)
    cuadrillas: int = Field(default=1, ge=1, strict=True)


class PresupuestoRequest(BaseModel):
    vialidades: list[VialidadPresupuesto] = Field(min_length=1, max_length=50)
    parametros: DatosBacheo
    base: Literal[
        "Medición IA", "Estimación cartográfica", "Medición IA · Total", "Medición IA · Solo directo",
    ] | None = None


def _programa(req: PresupuestoRequest) -> dict:
    parametros = req.parametros.model_dump()
    try:
        programa = calcular_programa(
            [(v.nombre.strip(), v.neta_asfalto_m2) for v in req.vialidades],
            ParametrosBacheo(**parametros),
        )
        json.dumps(programa, allow_nan=False)
    except (ValueError, OverflowError, ZeroDivisionError) as e:
        raise HTTPException(422, "Los parámetros producen un resultado fuera de rango") from e
    return {**programa, "parametros": parametros, "base": req.base}


class ExportRequest(AnalyzeRequest):
    nombres: list[str] | None = Field(default=None, min_length=1, max_length=50)  # type: ignore[assignment]
    resultado: dict | None = None
    presupuesto: PresupuestoRequest | None = None


app = FastAPI(title="PLATINUS", version="0.1.0")
app.add_middleware(GZipMiddleware, minimum_size=1024)  # teselas GeoJSON de la capa Ciudad: ~10x menos
app.middleware("http")(auth.middleware)


def _run(req: AnalyzeRequest) -> dict:
    try:
        return analyze(
            req.nombres,
            seg_m=req.seg_m,
            ancho_carril_m=req.ancho_carril_m,
            overrides=req.overrides or None,
        )
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except Exception as e:
        raise HTTPException(502, f"Error al analizar la vialidad: {e}") from e


def _find(module: str, names: tuple[str, ...]) -> Callable | None:
    try:
        mod = importlib.import_module(module)
    except ImportError:
        return None
    for n in names:
        fn = getattr(mod, n, None)
        if callable(fn):
            return fn
    return None


def _render(fn: Callable, resultado: dict, fmt: str) -> Any:
    """Ejecuta una función de exportación que devuelve datos o escribe a una ruta."""
    if len(inspect.signature(fn).parameters) < 2:
        return fn(resultado)
    with tempfile.TemporaryDirectory() as d:
        ruta = Path(d) / f"platinus.{fmt}"
        out = fn(resultado, ruta)
        return out if out is not None else ruta.read_bytes()


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "app": "PLATINUS"}


@app.post("/api/analyze")
def api_analyze(req: AnalyzeRequest) -> dict:
    return _run(req)


@app.post("/api/presupuesto")
def api_presupuesto(req: PresupuestoRequest) -> dict:
    return _programa(req)


@app.post("/api/export/{fmt}")
def api_export(fmt: str, req: ExportRequest) -> Response:
    if fmt not in MEDIA:
        raise HTTPException(404, "Formato no soportado (csv, xlsx, geojson, kml)")
    fn = _find("platinus.kml", ("to_kml",)) if fmt == "kml" else _find("platinus.export", _EXPORT_NAMES[fmt])
    if fn is None:
        raise HTTPException(501, f"Exportación {fmt.upper()} no disponible")
    if req.resultado is not None:
        resultado = req.resultado
    elif req.nombres:
        resultado = _run(req)  # type: ignore[arg-type]
    else:
        raise HTTPException(422, "Se requiere 'nombres' o 'resultado'")
    if fmt == "xlsx":
        resultado = dict(resultado)
        resultado.pop("programa_bacheo", None)
        if req.presupuesto is not None:
            resultado["programa_bacheo"] = _programa(req.presupuesto)
    try:
        data = _render(fn, resultado, fmt)
    except Exception as e:
        raise HTTPException(500, f"Error al exportar: {e}") from e
    if isinstance(data, str):
        data = data.encode("utf-8-sig" if fmt == "csv" else "utf-8")
    elif not isinstance(data, (bytes, bytearray)):
        data = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return Response(
        bytes(data),
        media_type=MEDIA[fmt],
        headers={"Content-Disposition": f'attachment; filename="platinus.{fmt}"'},
    )


ORTOFOTOS_DIR = config.DATA_DIR / "ortofotos"
MAX_ORTOFOTO_BYTES = 512 * 1024 * 1024
MAX_TESELAS = int(os.environ.get("PLATINUS_MAX_TESELAS", "200"))
MAX_MOSAICO_BYTES = 4 * 1024**3
TIFF_SIGNATURES = {b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"}


class MedirRequest(AnalyzeRequest):
    ortofoto_id: UUID | None = None
    # la primera es la referencia; las demás aportan evidencia multitemporal
    ortofoto_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=6)

    @model_validator(mode="after")
    def _referencia(self):
        if self.ortofoto_ids and self.ortofoto_id is None:
            self.ortofoto_id = self.ortofoto_ids[0]
        if self.ortofoto_id is None:
            raise ValueError("Se requiere ortofoto_id u ortofoto_ids")
        return self

    def adicionales(self) -> list[UUID]:
        ids = list(self.ortofoto_ids or [])
        if ids and ids[0] == self.ortofoto_id:
            ids = ids[1:]
        return [i for n, i in enumerate(ids) if i != self.ortofoto_id and i not in ids[:n]]


def _abrir_ortofoto() -> Callable:
    abrir = _find("platinus.raster", ("abrir",))
    if abrir is None:
        raise HTTPException(501, "Módulo de ortofotos no disponible")
    return abrir


@app.post("/api/ortofotos", status_code=201)
def api_subir_ortofoto(
    archivo: Annotated[UploadFile, File()],
    fuente: Annotated[str, Form(max_length=500)],
    licencia: Annotated[str, Form(max_length=500)],
    fecha: Annotated[date | None, Form()] = None,
) -> dict:
    abrir = _abrir_ortofoto()
    fuente, licencia = fuente.strip(), licencia.strip()
    if not fuente or not licencia:
        raise HTTPException(422, "Se requieren fuente y licencia de la ortofoto")
    if archivo.size is not None and archivo.size > MAX_ORTOFOTO_BYTES:
        raise HTTPException(413, "La ortofoto excede 512 MiB")
    encabezado = archivo.file.read(4)
    if encabezado not in TIFF_SIGNATURES:
        raise HTTPException(422, "El archivo debe ser un GeoTIFF")

    ortofoto_id = str(uuid4())
    ORTOFOTOS_DIR.mkdir(parents=True, exist_ok=True)
    ruta = ORTOFOTOS_DIR / f"{ortofoto_id}.tif"
    datos = ruta.with_suffix(".json")
    with tempfile.TemporaryDirectory(dir=ORTOFOTOS_DIR) as temp:
        tif = Path(temp) / ruta.name
        tam = len(encabezado)
        with tif.open("wb") as destino:
            destino.write(encabezado)
            while bloque := archivo.file.read(1024 * 1024):
                tam += len(bloque)
                if tam > MAX_ORTOFOTO_BYTES:
                    raise HTTPException(413, "La ortofoto excede 512 MiB")
                destino.write(bloque)
        fecha_iso = fecha.isoformat() if fecha else None
        try:
            orto = abrir(tif, fuente=fuente, licencia=licencia, fecha=fecha_iso)
        except (ValueError, OSError) as e:
            raise HTTPException(422, "GeoTIFF inválido o sin georreferencia") from e
        meta = {
            "id": ortofoto_id, "fuente": fuente, "licencia": licencia, "fecha": fecha_iso,
            "gsd_m": orto.gsd_m, "crs": orto.crs,
        }
        registro = tif.with_suffix(".json")
        registro.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        tif.replace(ruta)
        try:
            registro.replace(datos)
        except OSError:
            ruta.unlink(missing_ok=True)
            raise
    return meta


def _copiar_limitado(origen, destino: Path, restante: list[int]) -> None:
    with destino.open("wb") as out:
        while bloque := origen.read(1024 * 1024):
            restante[0] -= len(bloque)
            if restante[0] < 0:
                raise HTTPException(413, "El conjunto de GeoTIFF excede el límite de tamaño")
            out.write(bloque)


@app.post("/api/ortofotos/mosaico", status_code=201)
def api_subir_mosaico(
    archivos: Annotated[list[UploadFile], File()],
    fuente: Annotated[str, Form(max_length=500)],
    licencia: Annotated[str, Form(max_length=500)],
    fecha: Annotated[date | None, Form()] = None,
    fechas: Annotated[str | None, Form(max_length=20000)] = None,
) -> dict:
    """Varios GeoTIFF (o un ZIP) -> un mosaico VRT; `fechas` = JSON {archivo: AAAA-MM-DD} opcional."""
    abrir_conjunto = _find("platinus.raster", ("abrir_conjunto",))
    if abrir_conjunto is None:
        raise HTTPException(501, "Módulo de ortofotos no disponible")
    fuente, licencia = fuente.strip(), licencia.strip()
    if not fuente or not licencia:
        raise HTTPException(422, "Se requieren fuente y licencia de la ortofoto")
    try:
        por_archivo = json.loads(fechas) if fechas else {}
        if not isinstance(por_archivo, dict):
            raise ValueError
        por_archivo = {str(k): date.fromisoformat(v).isoformat() for k, v in por_archivo.items()}
    except (ValueError, TypeError) as e:
        raise HTTPException(422, "'fechas' debe ser un objeto JSON {archivo: AAAA-MM-DD}") from e

    mosaico_id = str(uuid4())
    ORTOFOTOS_DIR.mkdir(parents=True, exist_ok=True)
    final = ORTOFOTOS_DIR / f"{mosaico_id}_teselas"
    ruta, datos = ORTOFOTOS_DIR / f"{mosaico_id}.tif", ORTOFOTOS_DIR / f"{mosaico_id}.json"
    with tempfile.TemporaryDirectory(dir=ORTOFOTOS_DIR) as temp:
        carpeta = Path(temp) / final.name
        carpeta.mkdir()
        restante = [MAX_MOSAICO_BYTES]
        rutas: list[Path] = []

        def agregar(nombre: str, origen) -> None:
            nombre = Path(nombre.replace("\\", "/")).name  # sin rutas: evita escapes de directorio
            if not nombre.lower().endswith((".tif", ".tiff")) or nombre.startswith("."):
                return
            if len(rutas) >= MAX_TESELAS:
                raise HTTPException(413, f"Más de {MAX_TESELAS} teselas")
            if (carpeta / nombre).exists():
                raise HTTPException(422, f"Nombre de GeoTIFF repetido: {nombre}")
            destino = carpeta / nombre
            _copiar_limitado(origen, destino, restante)
            with destino.open("rb") as f:
                if f.read(4) not in TIFF_SIGNATURES:
                    raise HTTPException(422, f"{nombre} no es un GeoTIFF")
            rutas.append(destino)

        for up in archivos:
            nombre = up.filename or ""
            if nombre.lower().endswith(".zip"):
                try:
                    with zipfile.ZipFile(up.file) as z:
                        for info in z.infolist():
                            if not info.is_dir():
                                with z.open(info) as f:
                                    agregar(info.filename, f)
                except zipfile.BadZipFile as e:
                    raise HTTPException(422, "ZIP inválido") from e
            else:
                agregar(nombre, up.file)
        if len(rutas) < 1:
            raise HTTPException(422, "No se recibió ningún GeoTIFF")
        vrt = carpeta / "mosaico.vrt"
        fecha_iso = fecha.isoformat() if fecha else None
        try:
            orto = abrir_conjunto(
                rutas, vrt, fuente=fuente, licencia=licencia, fechas=por_archivo, fecha=fecha_iso
            )
        except (ValueError, OSError) as e:
            raise HTTPException(422, f"Conjunto de GeoTIFF inválido: {e}") from e
        fechas_t = sorted(t["fecha"] for t in orto.teselas if t["fecha"])
        meta = {
            "id": mosaico_id, "fuente": fuente, "licencia": licencia, "fecha": orto.fecha,
            "fecha_min": fechas_t[0] if fechas_t else None, "fecha_max": fechas_t[-1] if fechas_t else None,
            "gsd_m": orto.gsd_m, "crs": orto.crs, "teselas": orto.teselas,
        }
        # El VRT se guarda como {id}.tif (GDAL lo detecta por contenido) con rutas relativas a la carpeta.
        vrt_final = vrt.read_text(encoding="utf-8").replace(
            "relativeToVRT=\"1\">", f"relativeToVRT=\"1\">{final.name}/"
        )
        carpeta_vrt = Path(temp) / ruta.name
        carpeta_vrt.write_text(vrt_final, encoding="utf-8")
        registro = Path(temp) / datos.name
        registro.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        vrt.unlink()
        shutil.move(str(carpeta), final)
        carpeta_vrt.replace(ruta)
        registro.replace(datos)
    return meta


@app.get("/api/ortofotos")
def api_listar_ortofotos() -> list[dict]:
    return [
        json.loads(registro.read_text(encoding="utf-8"))
        for registro in sorted(ORTOFOTOS_DIR.glob("*.json"))
        if registro.with_suffix(".tif").is_file()
    ]


@app.post("/api/medir")
def api_medir(req: MedirRequest) -> dict:
    from platinus.corridor import ViaNoEncontrada
    from platinus.overpass import OverpassError

    medir = _find("platinus.medicion", ("medir",))
    segmentador = _find("platinus.medicion", ("crear_segmentador",))
    if medir is None or segmentador is None:
        raise HTTPException(501, "Motor de medición por imagen no disponible")
    abrir = _abrir_ortofoto()
    ruta = ORTOFOTOS_DIR / f"{req.ortofoto_id}.tif"
    registro = ruta.with_suffix(".json")
    if not registro.is_file() or not ruta.is_file():
        raise HTTPException(404, "Ortofoto no encontrada")
    meta = json.loads(registro.read_text(encoding="utf-8"))
    try:
        orto = abrir(ruta, fuente=meta["fuente"], licencia=meta["licencia"], fecha=meta["fecha"])
        orto.teselas = meta.get("teselas") or []
        extras = []
        for otro in req.adicionales():
            ruta_x = ORTOFOTOS_DIR / f"{otro}.tif"
            reg_x = ruta_x.with_suffix(".json")
            if not reg_x.is_file() or not ruta_x.is_file():
                raise HTTPException(404, "Ortofoto adicional no encontrada")
            meta_x = json.loads(reg_x.read_text(encoding="utf-8"))
            extras.append(
                abrir(ruta_x, fuente=meta_x["fuente"], licencia=meta_x["licencia"], fecha=meta_x["fecha"])
            )
        modelo = segmentador()
        vialidades = []
        for nombre in req.nombres:
            try:
                kw = {"ortos_adicionales": extras} if extras else {}
                vialidades.append({"nombre_consultado": nombre, **medir(nombre, orto, modelo, **kw)})
            except (ViaNoEncontrada, OverpassError, ValueError) as e:
                vialidades.append({"nombre_consultado": nombre, "error": str(e)})
        return {"tipo": "medicion_imagen", "ortofoto": meta, "vialidades": vialidades}
    except (ImportError, NotImplementedError) as e:
        raise HTTPException(501, "Motor de medición por imagen no disponible") from e
    except Exception as e:
        raise HTTPException(502, "No se pudo completar la medición por imagen") from e


def _medir_auto(nombres: list[str]) -> dict:
    from platinus import unificada

    try:
        return unificada.medir_auto(nombres)
    except Exception as e:
        raise HTTPException(502, "No se pudo completar la medición unificada") from e


@app.get("/api/medir_auto")
def api_medir_auto_get(nombres: Annotated[list[str], Query(min_length=1, max_length=50)]) -> dict:
    return _medir_auto(nombres)


@app.post("/api/medir_auto")
def api_medir_auto(req: AnalyzeRequest) -> dict:
    return _medir_auto(req.nombres)


@app.get("/api/medir_auto/{nombre}.kmz")
def api_medir_auto_kmz(nombre: str) -> Response:
    from platinus import kml

    return Response(
        kml.to_kmz(_medir_auto([nombre])),
        media_type="application/vnd.google-earth.kmz",
        headers={"Content-Disposition": 'attachment; filename="platinus.kmz"'},
    )


@app.get("/api/prioritarias")
def api_prioritarias() -> dict:
    import csv

    from platinus.prioritarias import PRIORITARIAS

    filas: list[dict] = []
    ruta = Path(__file__).resolve().parent.parent / "docs" / "evaluacion" / "prioritarias_inegi.csv"
    try:
        with ruta.open(encoding="utf-8", errors="replace", newline="") as f:
            filas = [dict(r) for r in csv.DictReader(f)]
    except (OSError, csv.Error):
        pass
    return {"prioritarias": list(PRIORITARIAS), "inegi": filas}


@app.on_event("startup")
def _arrancar_vigia() -> None:
    """Con PLATINUS_VIGIA=1 busca imágenes abiertas nuevas en segundo plano (no bloquea el arranque)."""
    if os.environ.get("PLATINUS_VIGIA") != "1":
        return
    import threading

    from platinus import vigia_imagenes

    threading.Thread(target=vigia_imagenes.vigilar, daemon=True, name="vigia").start()


PROYECTOS_DB = config.DATA_DIR / "proyectos.sqlite"
_TextoProyecto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
_VersionProyecto = Annotated[int, Field(ge=1)]


class DatosProyecto(BaseModel):
    version: int = 1
    guardado: str | None = Field(default=None, max_length=40)
    vialidades: list[_TextoProyecto] = Field(default_factory=list, max_length=50)
    params: dict | None = None
    result: dict | None = None
    auto: dict | None = None
    medicion: dict | None = None
    overrides: dict = Field(default_factory=dict)
    history: list = Field(default_factory=list)
    presupuesto: dict | None = None
    correcciones_superficie: dict | None = None

    @field_validator("result", "auto", "medicion")
    @classmethod
    def _resultado(cls, valor: dict | None) -> dict | None:
        if valor is not None:
            vias = valor.get("vialidades")
            if not isinstance(vias, list) or len(vias) > 50 or not all(isinstance(v, dict) for v in vias):
                raise ValueError("El resultado debe contener hasta 50 vialidades")
        return valor

    @field_validator("presupuesto")
    @classmethod
    def _presupuesto(cls, valor: dict | None) -> dict | None:
        if valor is not None and not isinstance(valor.get("parametros", {}), dict):
            raise ValueError("Los parámetros de bacheo deben ser un objeto")
        return valor


class ProyectoNuevo(BaseModel):
    nombre: _TextoProyecto
    datos: DatosProyecto
    autor: _TextoProyecto | None = None


class ProyectoGuardado(ProyectoNuevo):
    version: _VersionProyecto


class ProyectoRestaurado(BaseModel):
    version_actual: _VersionProyecto
    autor: _TextoProyecto | None = None


def _operar_proyecto(operacion: str, *args):
    try:
        return getattr(proyectos.Almacen(PROYECTOS_DB), operacion)(*args)
    except proyectos.NoEncontrado as exc:
        raise HTTPException(404, str(exc)) from exc
    except proyectos.DatosInvalidos as exc:
        raise HTTPException(422, str(exc)) from exc
    except proyectos.VersionAnterior as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/proyectos")
def api_listar_proyectos() -> list[dict]:
    return _operar_proyecto("listar")


@app.post("/api/proyectos", status_code=201)
def api_crear_proyecto(req: ProyectoNuevo) -> dict:
    return _operar_proyecto("crear", req.nombre, req.datos.model_dump(), req.autor)


@app.get("/api/proyectos/{proyecto_id}")
def api_abrir_proyecto(proyecto_id: UUID) -> dict:
    return _operar_proyecto("abrir", str(proyecto_id))


@app.put("/api/proyectos/{proyecto_id}")
def api_guardar_proyecto(proyecto_id: UUID, req: ProyectoGuardado) -> dict:
    return _operar_proyecto(
        "guardar", str(proyecto_id), req.nombre, req.datos.model_dump(), req.autor, req.version,
    )


@app.delete("/api/proyectos/{proyecto_id}", status_code=204)
def api_eliminar_proyecto(proyecto_id: UUID) -> Response:
    _operar_proyecto("eliminar", str(proyecto_id))
    return Response(status_code=204)


@app.get("/api/proyectos/{proyecto_id}/historial")
def api_historial_proyecto(
    proyecto_id: UUID, desde: Annotated[int | None, Query(ge=1)] = None,
    hasta: Annotated[int | None, Query(ge=1)] = None,
) -> dict:
    if (desde is None) != (hasta is None):
        raise HTTPException(422, "Se requieren ambas versiones para comparar")
    return _operar_proyecto("historial", str(proyecto_id), desde, hasta)


@app.post("/api/proyectos/{proyecto_id}/restaurar/{version}")
def api_restaurar_proyecto(proyecto_id: UUID, version: _VersionProyecto, req: ProyectoRestaurado) -> dict:
    return _operar_proyecto("restaurar", str(proyecto_id), version, req.autor, req.version_actual)


@app.get("/api/proyectos/{proyecto_id}/reporte.pdf")
def api_reporte_proyecto(proyecto_id: UUID) -> Response:
    from .reporte import generar

    proyecto = _operar_proyecto("abrir", str(proyecto_id))
    return Response(
        generar(proyecto), media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="platinus-{proyecto_id}.pdf"'},
    )


ANOTACIONES_DB = config.DATA_DIR / "anotaciones.sqlite"


class DatosAnotacion(BaseModel):
    ortofoto_id: UUID
    clase: int = Field(ge=0, le=6, strict=True)
    autor: _TextoProyecto | None = None
    geometria: dict


def _ruta_ortofoto(ortofoto_id: UUID) -> Path:
    ruta = ORTOFOTOS_DIR / f"{ortofoto_id}.tif"
    if not ruta.is_file() or not ruta.with_suffix(".json").is_file():
        raise HTTPException(404, "Ortofoto no encontrada")
    return ruta


@app.get("/api/ortofotos/{ortofoto_id}/extension")
def api_extension_ortofoto(ortofoto_id: UUID) -> dict:
    return {"bbox": anotaciones.extension(_ruta_ortofoto(ortofoto_id))}


@app.get("/api/ortofotos/{ortofoto_id}/teselas/{z}/{x}/{y}.png")
def api_tesela_ortofoto(ortofoto_id: UUID, z: int, x: int, y: int) -> Response:
    try:
        contenido = anotaciones.tesela_png(_ruta_ortofoto(ortofoto_id), z, x, y)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return Response(contenido, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/anotaciones")
def api_listar_anotaciones(ortofoto_id: UUID) -> dict:
    _ruta_ortofoto(ortofoto_id)
    return anotaciones.Almacen(ANOTACIONES_DB).listar(str(ortofoto_id))


def _guardar_anotacion(req: DatosAnotacion, identificador: UUID | None = None) -> dict:
    _ruta_ortofoto(req.ortofoto_id)
    try:
        return anotaciones.Almacen(ANOTACIONES_DB).guardar(
            str(req.ortofoto_id), req.clase, req.autor, req.geometria,
            str(identificador) if identificador is not None else None,
        )
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/api/anotaciones", status_code=201)
def api_crear_anotacion(req: DatosAnotacion) -> dict:
    return _guardar_anotacion(req)


@app.get("/api/anotaciones/{identificador}")
def api_obtener_anotacion(identificador: UUID) -> dict:
    try:
        return anotaciones.Almacen(ANOTACIONES_DB).obtener(str(identificador))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@app.put("/api/anotaciones/{identificador}")
def api_editar_anotacion(identificador: UUID, req: DatosAnotacion) -> dict:
    return _guardar_anotacion(req, identificador)


@app.delete("/api/anotaciones/{identificador}", status_code=204)
def api_eliminar_anotacion(identificador: UUID) -> Response:
    try:
        anotaciones.Almacen(ANOTACIONES_DB).eliminar(str(identificador))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    return Response(status_code=204)


COLA_LOTES = lotes.Cola()


class LoteRequest(AnalyzeRequest):
    tipo: Literal["estimacion", "medicion"] = "estimacion"
    ortofoto_id: UUID | None = None
    ortofoto_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=6)


@app.post("/api/lotes", status_code=202)
def api_crear_lote(req: LoteRequest) -> dict:
    ortofoto = None
    if req.tipo == "medicion":
        ids = list(req.ortofoto_ids or [])
        referencia = req.ortofoto_id or (ids[0] if ids else None)
        if referencia is None:
            raise HTTPException(422, "Selecciona una ortofoto para medir")
        ruta = _ruta_ortofoto(referencia)
        registro = ruta.with_suffix(".json")
        ortofoto = str(ruta), json.loads(registro.read_text(encoding="utf-8"))
        extras = []
        for otro in dict.fromkeys(i for i in ids if i != referencia):
            ruta_x = _ruta_ortofoto(otro)
            extras.append((str(ruta_x), json.loads(ruta_x.with_suffix(".json").read_text(encoding="utf-8"))))
        if extras:
            ortofoto = (*ortofoto, extras)
    opciones = {
        "seg_m": req.seg_m,
        "ancho_carril_m": config.ANCHO_CARRIL_M if req.ancho_carril_m is None else req.ancho_carril_m,
        "overrides": req.overrides,
    }
    try:
        return {"id": COLA_LOTES.crear(req.tipo, req.nombres, opciones, ortofoto)}
    except lotes.ColaLlena as exc:
        raise HTTPException(429, str(exc)) from exc


@app.get("/api/lotes/{identificador}")
def api_lote(identificador: UUID) -> dict:
    try:
        return COLA_LOTES.obtener(str(identificador))
    except KeyError as exc:
        raise HTTPException(404, "Lote no encontrado o caducado") from exc


@app.post("/api/lotes/{identificador}/cancelar", status_code=204)
def api_cancelar_lote(identificador: UUID) -> Response:
    try:
        COLA_LOTES.cancelar(str(identificador))
    except KeyError as exc:
        raise HTTPException(404, "Lote no encontrado o caducado") from exc
    return Response(status_code=204)


class OperacionSuperficie(BaseModel):
    vialidad: str = Field(min_length=1, max_length=120)
    tipo: Literal["agregar", "eliminar", "limite", "tramo"]
    geometria: dict
    clase: Literal["asfalto", "concreto", "no_confirmado"] | None = None
    extremo: Literal["inicio", "fin"] | None = None
    ancho_m: float | None = Field(default=None, gt=0, le=100, allow_inf_nan=False)


class CorreccionesRequest(BaseModel):
    resultado: dict
    operaciones: list[OperacionSuperficie] = Field(max_length=100)


@app.post("/api/correcciones")
def api_correcciones(req: CorreccionesRequest) -> dict:
    try:
        if not isinstance(req.resultado.get("vialidades"), list) or len(req.resultado["vialidades"]) > 50:
            raise ValueError("Se requieren hasta 50 vialidades")
        for op in req.operaciones:
            if op.tipo in {"agregar", "tramo"} and op.clase is None:
                raise ValueError("Elige la clase de superficie")
            if op.tipo == "tramo" and op.ancho_m is None:
                raise ValueError("Indica el ancho total del tramo")
            if op.tipo == "limite" and op.extremo is None:
                raise ValueError("Selecciona el extremo que quieres mover")
        operaciones = [op.model_dump() for op in req.operaciones]
        return cache_medicion.ejecutar(
            "correccion-v1", (req.resultado, operaciones),
            lambda: correcciones.aplicar(req.resultado, operaciones),
        )
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise HTTPException(422, str(e)) from e


COLA_CIUDAD = lotes.Cola(calcular=ciudad._calcular_bloque, finalizar=ciudad._finalizar)


class ConsultaCiudad(BaseModel):
    clases: list[Literal["troncal", "primaria", "secundaria", "terciaria", "residencial"]] | None = None
    zona: dict | None = None


@app.get("/api/ciudad/catalogo")
def api_catalogo_ciudad(
    clase: Annotated[list[str] | None, Query()] = None, offset: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    try:
        if clase and set(clase) - set(ciudad.CLASES):
            raise ValueError("Clase vial inválida")
        filas, meta = ciudad.catalogo(clase)
    except FileNotFoundError as e:
        raise HTTPException(503, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"vialidades": filas[offset:offset+limite], "total": len(filas), "snapshot": meta}


@app.post("/api/ciudad/estimar", status_code=202)
def api_estimar_ciudad(req: ConsultaCiudad) -> dict:
    try:
        bloques, opciones = ciudad.preparar(req.clases, req.zona, ORTOFOTOS_DIR)
        if not bloques:
            raise ValueError("La selección no contiene vialidades")
        return {"id": COLA_CIUDAD.crear("ciudad", bloques, opciones), "bloques": len(bloques)}
    except FileNotFoundError as e:
        raise HTTPException(503, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except lotes.ColaLlena as e:
        raise HTTPException(429, str(e)) from e


@app.get("/api/ciudad/estimar/{id_}")
def api_ciudad_estado(id_: UUID) -> dict:
    try:
        return COLA_CIUDAD.obtener(str(id_))
    except KeyError as e:
        raise HTTPException(404, "Trabajo de ciudad caducado o desconocido") from e


@app.get("/api/ciudad/estimar/{id_}/xlsx")
def api_ciudad_excel(id_: UUID) -> Response:
    datos = api_ciudad_estado(id_)
    if datos["estado"] != "completo":
        raise HTTPException(409, "El trabajo aún no tiene resultados finales")
    return Response(ciudad.excel(datos["resultado"]), media_type=MEDIA["xlsx"],
                    headers={"Content-Disposition": 'attachment; filename="hermosillo.xlsx"'})


from . import mapa as _mapa  # noqa: E402
from . import mapa_ciudad as _mapa_ciudad  # noqa: E402
from . import mapa_imagen as _mapa_imagen  # noqa: E402
from . import mapa_via as _mapa_via  # noqa: E402
from . import mapillary_web as _mapillary_web  # noqa: E402

app.include_router(_mapa.router)
app.include_router(_mapa_imagen.router)
app.include_router(_mapa_via.router)
app.include_router(_mapa_ciudad.router)
app.include_router(_mapillary_web.router)

if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

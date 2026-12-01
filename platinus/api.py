"""API FastAPI de PLATINUS. Ejecutar: ``uvicorn platinus.api:app``."""

from __future__ import annotations

import importlib
import inspect
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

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


class ExportRequest(AnalyzeRequest):
    nombres: list[str] | None = Field(default=None, min_length=1, max_length=50)  # type: ignore[assignment]
    resultado: dict | None = None


app = FastAPI(title="PLATINUS", version="0.1.0")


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
    try:
        data = _render(fn, resultado, fmt)
    except Exception as e:
        raise HTTPException(500, f"Error al exportar: {e}") from e
    if isinstance(data, str):
        data = data.encode("utf-8-sig" if fmt == "csv" else "utf-8")
    elif not isinstance(data, (bytes, bytearray)):
        import json

        data = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return Response(
        bytes(data),
        media_type=MEDIA[fmt],
        headers={"Content-Disposition": f'attachment; filename="platinus.{fmt}"'},
    )


if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

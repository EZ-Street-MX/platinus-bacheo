"""Mapa por vía: lista de vías, resumen (m², fotos 2023+, advertencias), vista «Ciudad» y exportación KML/CSV.

Solo lee lo ya guardado (motor, fotos, `docs/evaluacion/mapa_resumen.csv`); no mide ni recalcula.
"""

from __future__ import annotations

import csv
import io
import json
import re
import statistics
from datetime import date
from pathlib import Path
from typing import Annotated
from xml.etree import ElementTree as ET

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from . import kml, mapa
from .prioritarias import PRIORITARIAS

router = APIRouter(prefix="/api/mapa")
CATEGORIAS = ("medido", "inferido", "estimado", "incierto", "excluido")
_KML_COLOR = {
    "medido": "ff4f9e2e",
    "inferido": "ff30c2f2",
    "estimado": "ff248af0",
    "incierto": "ff988f8a",
    "excluido": "ff3a3ad6",
}
ANIO_FOTOS = 2023
_RESUMEN_CSV: Path | None = None  # solo para pruebas; por omisión `mapa.dir_evaluacion()/mapa_resumen.csv`
_Via = Annotated[str, Query(min_length=1, max_length=120)]


def _clave(nombre: str) -> str:
    return mapa._etiqueta(re.sub(r"(?i)\bboulevard\b", "Bulevar", nombre))


_GENERICAS = {"boulevard", "bulevar", "avenida", "calle", "calzada", "de", "del", "la", "el"}
_CAUSAS = ("sombra", "vehiculo", "vegetacion", "baja_resolucion", "falta_contraste", "confusion_material",
           "error_geometrico", "desfase_imagen_mapa", "cambio_historico", "sin_informacion",
           "fallo_algoritmo")


def _toks(nombre: str) -> frozenset:
    return frozenset(t for t in _clave(nombre).lower().split("-") if t not in _GENERICAS)


def _num(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _leer_csv(nombre: str) -> list[dict]:
    try:
        with (mapa.dir_evaluacion() / nombre).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except (OSError, csv.Error):
        return []


def archivo_rango() -> str:
    """El `rango_m2_vN.csv` de mayor N (motor vigente como cota inferior)."""
    cands = [(int(m.group(1)), p.name) for p in mapa.dir_evaluacion().glob("rango_m2_v*.csv")
             if (m := re.fullmatch(r"rango_m2_v(\d+)\.csv", p.name))]
    return max(cands)[1] if cands else "rango_m2_v7.csv"


def tabla_rango() -> list[dict]:
    """Rango oficial por vía (`rango_m2_v7.csv`: inferior v7 – superior v5; incierto aparte) + causas del
    incierto (`incertidumbre_causas.csv`; solo hay causas para algunas vías: el resto queda en None)."""
    causas = [(_toks(r["via"]), r) for r in _leer_csv("incertidumbre_causas.csv")]
    out = []
    for r in _leer_csv(archivo_rango()):
        t = _toks(r["via"])
        hit = [c for k, c in causas if k == t] or [c for k, c in causas if t and (t <= k or k <= t)]
        cs = None
        if r.get("causas_incierto_m2"):
            try:
                cs = [(c, float(x)) for c, x in json.loads(r["causas_incierto_m2"]).items()]
            except (ValueError, TypeError, AttributeError):
                cs = None
        if cs is None and len(hit) == 1:
            cs = sorted(((c, _num(hit[0].get(c)) or 0.0) for c in _CAUSAS if (_num(hit[0].get(c)) or 0) > 0),
                        key=lambda x: -x[1])
        inf = next((k for k in r if k.startswith("inferior_m2_")), "")
        inc = next((k for k in r if k.startswith("incierto_m2_")), "")
        out.append({"via": r["via"], "inferior_m2": _num(r.get(inf)),
                    "superior_m2": _num(r.get("superior_m2_v5")), "amplitud_pct": _num(r.get("amplitud_pct")),
                    "incierto_m2": _num(r.get(inc)), "causas_incierto": cs,
                    "motor_inferior": inf.removeprefix("inferior_m2_")})
    return out


def rango_de(via: str) -> dict | None:
    k = _toks(via)
    for r in tabla_rango():
        if _toks(r["via"]) == k:
            return r
    return None


def _anio(fecha) -> int | None:
    m = re.match(r"(\d{4})", str(fecha or ""))
    return int(m.group(1)) if m else None


def reciente(p: dict, requiere_ancho: bool = True) -> bool:
    """Tramo con foto de 2023 o posterior (y ancho medido, si se pide)."""
    if requiere_ancho and p.get("ancho_m") is None:
        return False
    return (p.get("n_fotos") or 0) > 0 and (_anio(p.get("fecha_mas_reciente")) or 0) >= ANIO_FOTOS


def listar_vias() -> list[dict]:
    """Las 51 prioritarias + cualquier vía con resultado o fotos en caché, con lo disponible de cada una."""
    cache = {_clave(v["nombre"]): v for v in mapa.listar()["vialidades"]}
    fotos = {_clave(v["via"].replace("-", " ")): v for v in mapa.listar_mapillary()["vias"]}
    nombres = {_clave(n): n for n in PRIORITARIAS}
    for k, v in cache.items():
        nombres.setdefault(k, v["nombre"])
    for k, v in fotos.items():
        nombres.setdefault(k, v["via"].replace("-", " ").title())
    out = []
    for k, n in nombres.items():
        c, f = cache.get(k), fotos.get(k)
        out.append(
            {
                "nombre": n,
                "prioritaria": any(_clave(p) == k for p in PRIORITARIAS),
                "motores": c["motores"] if c else [],
                "fotos": f["metodos"] if f else [],
                "cobertura": mapa.cargar_cobertura(n) is not None,
            }
        )
    return sorted(out, key=lambda v: (not v["prioritaria"], v["nombre"]))


def _mediana(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 2) if xs else None


def _resultado(via: str, motor: str | None) -> tuple[dict | None, str | None]:
    if motor:
        return mapa.cargar(via, motor), motor
    for m in ("anterior", None):
        r = mapa.cargar(via, m)
        if r:
            return r, m or mapa.version_motor()
    for v in mapa.listar()["vialidades"]:  # cualquier otro motor guardado
        if _clave(v["nombre"]) == _clave(via) and v["motores"]:
            return mapa.cargar(via, v["motores"][0]), v["motores"][0]
    return None, None


def _fotos(via: str) -> dict:
    fc = mapa.cargar_mapillary(via, "imagen")
    cob = mapa.cargar_cobertura(via)
    tr = (fc or {}).get("features", [])
    base = (cob or fc or {}).get("features", [])
    out: dict = {
        "hay_datos": bool(fc or cob),
        "tramos": len(base),
        "fuente_cobertura": "cobertura" if cob else "tramos de ancho",
    }
    if not base:
        return out
    con = [f for f in base if reciente(f.get("properties") or {}, requiere_ancho=not cob)]
    fechas = sorted(
        str(f["properties"]["fecha_mas_reciente"])
        for f in base
        if (f.get("properties") or {}).get("fecha_mas_reciente")
    )
    pr = [f.get("properties") or {} for f in tr if reciente(f.get("properties") or {})]
    w, w10 = [p["ancho_m"] for p in pr], [p["ancho_motor_2010_m"] for p in pr if p.get("ancho_motor_2010_m")]
    dif = [p["dif_pct"] for p in pr if p.get("dif_pct") is not None]
    out.update(
        cobertura_pct=round(100 * len(con) / len(base), 1),
        tramos_con_foto=len(con),
        fecha_min=fechas[0] if fechas else None,
        fecha_max=fechas[-1] if fechas else None,
        ancho_mediano_fotos_m=_mediana(w),
        ancho_mediano_2010_m=_mediana(w10),
        dif_mediana_pct=_mediana(dif),
        sintetico=any("SINT" in str(f.get("properties", {})).upper() for f in base),
    )
    return out


def resumen_via(via: str, motor: str | None = None) -> dict:
    res, motor_usado = _resultado(via, motor)
    v = ((res or {}).get("vialidades") or [{}])[0]
    m2, meta = v.get("m2_por_categoria") or {}, v.get("categorias_meta") or {}
    cats = []
    for c in CATEGORIAS:
        val = m2.get(c, v.get("excluido_m2") if c == "excluido" else None)
        cats.append(
            {
                "categoria": c,
                "m2": val,
                **{k: (meta.get(c) or {}).get(k) for k in ("modo", "fuente", "fecha")},
            }
        )
    fotos = _fotos(via)
    adv = list(v.get("advertencias") or [])
    fechas = [_anio(c["fecha"]) for c in cats if c["m2"] and _anio(c["fecha"])]
    if fechas:
        edad = date.today().year - min(fechas)
        if edad >= 5:
            adv.insert(
                0,
                f"Imagen del motor desactualizada ({min(fechas)}, {edad} años): obras nuevas no aparecen",
            )
    elif res:
        adv.insert(0, "Sin fecha de imagen en el resultado guardado.")
    if not res:
        adv.insert(0, "Sin resultado del motor guardado para esta vía.")
    if not fotos["hay_datos"]:
        adv.append("Sin capa de fotos de calle 2023+ para esta vía.")
    elif fotos.get("cobertura_pct", 0) < 50:
        adv.append(f"Cobertura de fotos 2023+ baja ({fotos.get('cobertura_pct', 0)} % de tramos).")
    adv.append("Sin validación independiente < 5 %: las cifras no son precisión verificada.")
    sint = fotos.get("sintetico") or any("SINT" in str(c.get("modo")).upper() for c in cats)
    return {
        "via": via,
        "motor": motor_usado,
        "hay_resultado": bool(res),
        "categorias": cats,
        "fotos": fotos,
        "advertencias": adv,
        "sintetico": bool(sint),
        "rango": rango_de(via),
    }


def _csv_resumen(r: dict) -> str:
    f, filas = r["fotos"], [("concepto", "valor", "unidad", "fuente", "fecha")]
    for c in r["categorias"]:
        filas.append((f"m2_{c['categoria']}", c["m2"], "m2", c["fuente"], c["fecha"]))
    if f.get("hay_datos"):
        for k, u in (
            ("cobertura_pct", "%"),
            ("ancho_mediano_fotos_m", "m"),
            ("ancho_mediano_2010_m", "m"),
            ("dif_mediana_pct", "%"),
        ):
            filas.append(
                (
                    k,
                    f.get(k),
                    u,
                    "fotos de calle (Mapillary, CC-BY-SA)",
                    f"{f.get('fecha_min')} a {f.get('fecha_max')}",
                )
            )
    filas += [("advertencia", a, "", "", "") for a in r["advertencias"]]
    filas.append(("via", r["via"], "", f"motor {r['motor']}", ""))
    buf = io.StringIO()
    csv.writer(buf).writerows(filas)
    return buf.getvalue()


def _geoms(g: dict | None):
    """Polígonos/líneas de una geometría o colección (otros tipos se omiten)."""
    if not g:
        return
    if g.get("type") == "GeometryCollection":
        for x in g.get("geometries", []):
            yield from _geoms(x)
    elif g.get("type") in ("Polygon", "MultiPolygon", "LineString"):
        yield g


def _kml_via(via: str, r: dict, res: dict | None) -> bytes:
    ET.register_namespace("", kml._NS)
    raiz = ET.Element(f"{{{kml._NS}}}kml")
    doc = ET.SubElement(raiz, "Document")
    kml._texto(doc, "name", f"PLATINUS · {via}")
    aviso = (
        "Polígonos del motor: imagen aérea antigua (ver fecha por categoría). Fotos de calle: 2023+. "
        "Solo visor KML; sin validación independiente < 5 %."
        + (" DATOS SINTÉTICOS." if r["sintetico"] else "")
    )
    kml._texto(doc, "description", aviso)
    for c, col in _KML_COLOR.items():
        st = ET.SubElement(doc, "Style", {"id": c})
        kml._texto(ET.SubElement(st, "LineStyle"), "color", col)
        kml._texto(ET.SubElement(st, "PolyStyle"), "color", "80" + col[2:])
    gc = (((res or {}).get("vialidades") or [{}])[0]).get("geometrias_categorias") or {}
    for c in CATEGORIAS:
        g = gc.get(c)
        if not g:
            continue
        carpeta = ET.SubElement(doc, "Folder")
        cat = next(x for x in r["categorias"] if x["categoria"] == c)
        kml._texto(carpeta, "name", f"{c} ({cat['m2'] if cat['m2'] is not None else 's/d'} m2)")
        piezas = (
            [(f.get("geometry"), f.get("properties") or {}) for f in g["features"]]
            if g.get("type") == "FeatureCollection"
            else [(g, {})]
        )
        for geom, props in piezas:
            for sub in _geoms(geom):
                mk = kml._marcador(carpeta, c)
                kml._texto(mk, "styleUrl", f"#{c}")
                kml._texto(
                    mk,
                    "description",
                    f"{c}; fuente: {cat['fuente']}; fecha: {cat['fecha']}"
                    + (f"; causa: {props['causa']}" if props.get("causa") else ""),
                )
                kml._geometria(mk, sub)
    fc = mapa.cargar_mapillary(via, "imagen", comparar=False)
    if fc and fc.get("features"):
        carpeta = ET.SubElement(doc, "Folder")
        kml._texto(carpeta, "name", "Fotos de calle 2023+ (ancho por tramo)")
        for f in fc["features"]:
            p = f.get("properties") or {}
            if p.get("ancho_m") is None:
                continue
            mk = kml._marcador(carpeta, f"Ancho {p['ancho_m']} m")
            kml._texto(
                mk,
                "description",
                f"ancho {p['ancho_m']} m ({p.get('ancho_min_m')}-{p.get('ancho_max_m')}); "
                f"fecha {p.get('fecha_mas_reciente')}; fotos {p.get('n_fotos')}; "
                f"confianza {p.get('confianza')}",
            )
            for sub in _geoms(f.get("geometry")):
                kml._geometria(mk, sub)
    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True)


@router.get("/vias")
def api_vias() -> dict:
    return {"vias": listar_vias(), "motor_vigente": mapa.version_motor()}


@router.get("/rango")
def api_rango() -> dict:
    """Rango oficial de las vías prioritarias (inferior vigente – superior v5, incierto aparte) y causas."""
    filas = tabla_rango()
    return {"fuente": f"docs/evaluacion/{archivo_rango()} (causas: JSON del motor)", "filas": filas,
            "total": {k: round(sum(f[k] or 0 for f in filas), 1)
                      for k in ("inferior_m2", "superior_m2", "incierto_m2")}}


@router.get("/via/resumen")
def api_resumen_via(via: _Via, motor: Annotated[str | None, Query(max_length=60)] = None) -> dict:
    return resumen_via(via, motor)


@router.get("/via/exportar")
def api_exportar(via: _Via, formato: Annotated[str, Query(pattern="^(kml|csv)$")] = "kml") -> Response:
    res, _ = _resultado(via, None)
    r = resumen_via(via)
    if not res and not r["fotos"]["hay_datos"]:
        raise HTTPException(404, "Sin datos guardados para esa vialidad")
    nombre = mapa._etiqueta(via)
    if formato == "csv":
        cuerpo, tipo = _csv_resumen(r).encode("utf-8-sig"), "text/csv; charset=utf-8"
    else:
        cuerpo, tipo = _kml_via(via, r, res), "application/vnd.google-earth.kml+xml"
    return Response(
        cuerpo,
        media_type=tipo,
        headers={"Content-Disposition": f'attachment; filename="platinus-{nombre}.{formato}"'},
    )


@router.get("/ciudad")
def api_ciudad() -> dict:
    """Tabla de la vista «Ciudad»: `mapa_resumen.csv` tal cual; si no existe, la disponibilidad por vía."""
    try:
        with (_RESUMEN_CSV or mapa.dir_evaluacion() / "mapa_resumen.csv").open(
            encoding="utf-8-sig", newline=""
        ) as f:
            filas = list(csv.DictReader(f))
        cols = list(filas[0]) if filas else []
        return {"fuente": "mapa_resumen.csv", "columnas": cols, "filas": filas}
    except (OSError, csv.Error):
        vias = listar_vias()
        filas = [
            {
                "via": v["nombre"],
                "resultado": "sí" if v["motores"] else "no",
                "fotos_2023": "sí" if v["fotos"] else "no",
            }
            for v in vias
        ]
        return {
            "fuente": "sin mapa_resumen.csv: solo disponibilidad",
            "columnas": ["via", "resultado", "fotos_2023"],
            "filas": filas,
        }

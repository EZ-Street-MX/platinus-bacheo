"""Diagnóstico de la superficie INCIERTA: asigna a cada polígono una causa (sin cambiar áreas).

El motor (contexto.reconstruir, medicion, unificada) entrega trozos inciertos con una causa base
("fallo_algoritmo", "error_geometrico", "cambio_historico", "desfase_imagen_mapa", "sin_informacion") o
"indeterminada". Las indeterminadas se resuelven aquí con el raster bajo el polígono (sombra, vegetación,
resolución, contraste, material). Umbrales = heurísticas sin verdad de campo: la causa es una hipótesis
diagnóstica, no una medición. La partición es disjunta y suma exactamente el incierto final.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely
from rasterio.features import rasterize
from rasterio.transform import from_origin

from . import config

CAUSAS = (
    "sombra", "vehiculo", "vegetacion", "baja_resolucion", "falta_contraste", "confusion_material",
    "error_geometrico", "desfase_imagen_mapa", "cambio_historico", "sin_informacion", "fallo_algoritmo",
    "sin_calzada_visible", "limite_fisico_mds",
)  # fmt: skip

METODOS = {  # métodos que el motor ya intentó antes de dejar el trozo incierto
    "cota_saturada": ["cota_adaptativa"],
    "interrupcion_artificial": ["borde_robusto", "interpolacion_bilateral"],
    "calzadas_solapadas": ["identidad_de_calzada"],
    "desplazamiento_multitemporal": ["recuperacion_multitemporal"],
    "tramo_sin_evidencia": ["tramos_sin_evidencia"],
    "via_no_visible_en_imagen": ["tramos_sin_evidencia", "vision_existencia"],
    "fuera_de_imagen_o_osm_no_confirmado": [],
}
PROPIEDADES = ("causa", "detalle", "senal", "area_m2", "metodos", "acuerdo", "confianza")
DIAG_MIN_FRAC = 0.4  # fracción de píxeles bajo el polígono para atribuir sombra/vegetación
DIAG_PAV_FRAC = 0.5  # fracción "tipo pavimento" (poco saturado, no verde ni sombra)
DIAG_V_CLARO = 0.60  # brillo medio sobre el cual un pavimento no-asfalto se considera material claro
DIAG_VEHICULO_M2 = 40.0  # área máxima de un trozo aislado atribuible a un vehículo
DIAG_ANCHO_PX = 2.0  # ancho medio (2A/P) < N píxeles: el trozo no es resoluble
DIAG_VEG_TERRENO = 0.90  # firma de terreno/vegetación sin calzada: fracción verde bajo el trozo...
DIAG_PAV_TERRENO = 0.10  # ...y casi nada con aspecto de pavimento
DIAG_VEG_DELTA_REF = 0.05  # ...y más verde que el asfalto medido de la misma vía (si hay referencia)
DIAG_REF_VENTANA_M = 60.0  # radio donde se busca asfalto medido de referencia
DETALLES_TERRENO = ("via_no_visible_en_imagen", "interrupcion_artificial:tramo_largo", "cota_saturada:")
DIAG_MAX_PARTES = 400  # partes con lectura de raster por vía (las mayores); el resto hereda la causa base
DIAG_MAX_PX = 1_000_000


def _stats(rgb: np.ndarray, valida: np.ndarray, masc: np.ndarray) -> dict | None:
    m = masc & valida
    n = int(m.sum())
    if n < 4:
        return None
    a = np.moveaxis(rgb, 0, -1)[m] / 255.0
    v = a.max(-1)
    sat = np.where(v > 0, (v - a.min(-1)) / np.maximum(v, 1e-6), 0)
    exg = (2 * a[:, 1] - a[:, 0] - a[:, 2]) / np.maximum(a.sum(-1), 1e-6)
    sombra = v < config.SEG_V_SOMBRA
    veg = (exg > config.SEG_EXG_VEG_TEXTURA) & ~sombra
    pav = (sat < config.SEG_S_MAX_PAVIMENTO) & ~veg & ~sombra
    return {"n": n, "sombra": float(sombra.mean()), "veg": float(veg.mean()), "pav": float(pav.mean()),
            "v": float(np.median(v))}  # fmt: skip


def causa_por_senal(e: dict | None, area_m2: float, ancho_m: float, gsd_m: float) -> tuple[str, str, float]:
    """(causa, señal) de un trozo indeterminado a partir de estadística de píxeles. Orden = prioridad."""
    if e is None or ancho_m < DIAG_ANCHO_PX * gsd_m:
        return "baja_resolucion", ("ancho_menor_2px" if e is not None else "sin_pixeles"), 0.6
    if e["veg"] >= DIAG_MIN_FRAC:
        return "vegetacion", f"veg={e['veg']:.2f}", round(min(e["veg"], 1.0), 2)
    if e["sombra"] >= DIAG_MIN_FRAC:
        return "sombra", f"sombra={e['sombra']:.2f}", round(min(e["sombra"], 1.0), 2)
    if e["pav"] >= DIAG_PAV_FRAC:
        if e["v"] >= DIAG_V_CLARO:
            return "confusion_material", f"pav={e['pav']:.2f};v={e['v']:.2f}", 0.4
        return "falta_contraste", f"pav={e['pav']:.2f};v={e['v']:.2f}", 0.5
    if area_m2 <= DIAG_VEHICULO_M2:
        return "vehiculo", f"aislado;{area_m2:.0f}m2", 0.3
    return "confusion_material", f"pav={e['pav']:.2f};v={e['v']:.2f}", 0.3


def _senal_parte(p, ruta, gsd_m: float, leer) -> dict | None:
    w, s, e, n = p.buffer(gsd_m).bounds
    nx, ny = int(np.ceil((e - w) / gsd_m)), int(np.ceil((n - s) / gsd_m))
    if nx * ny > DIAG_MAX_PX or nx < 1 or ny < 1:
        return None
    tr = from_origin(w, n, gsd_m, gsd_m)
    rgb, cob = leer(ruta, tr, nx, ny)
    masc = rasterize([(p, 1)], out_shape=(ny, nx), transform=tr, all_touched=True) > 0
    return _stats(rgb, cob & (rgb.sum(0) > 0), masc)


def firma_terreno(e: dict | None, e_ref: dict | None) -> bool:
    """Terreno/vegetación sin calzada visible: casi todo verde (exg), nada de pavimento ni sombra y,
    si hay asfalto
    medido cerca, más verde que él. Sin ancho supuesto. Hipótesis de imagen 1 m RGB, sin verdad de campo."""
    if (
        e is None
        or e["veg"] < DIAG_VEG_TERRENO
        or e["pav"] > DIAG_PAV_TERRENO
        or e["sombra"] >= DIAG_MIN_FRAC
    ):
        return False
    return e_ref is None or e["veg"] >= e_ref["veg"] + DIAG_VEG_DELTA_REF


def _stats_referencia(t, referencia, ruta, gsd_m: float, leer) -> dict | None:
    """Estadística del asfalto medido (`referencia`, UTM) a <= DIAG_REF_VENTANA_M del trozo."""
    near = referencia.intersection(t["geom"].buffer(DIAG_REF_VENTANA_M))
    if near.is_empty:
        return None
    return _senal_parte(near.buffer(0), ruta, gsd_m, leer) if near.area > 4 * gsd_m**2 else None


def particionar(
    piezas: list, incierto, *, ruta=None, gsd_m: float | None = None, leer=None, referencia=None
) -> list[dict]:
    """Reparte `incierto` (geometría UTM) en trozos con causa. `piezas`: [(causa, detalle, geom UTM)] en
    orden de prioridad. Devuelve [{causa, detalle, senal, area_m2, geom, destino}]
    disjuntos (suman incierto.area).
    `referencia`: asfalto medido (UTM) para contrastar la firma de terreno;
    `destino` = "rechazado" si la imagen
    muestra terreno sin calzada (no es incierto de medición: no hay asfalto que medir), si no "incierto"."""
    if incierto is None or incierto.is_empty:
        return []
    partes = [q for q in shapely.get_parts(incierto) if q.geom_type == "Polygon" and q.area > 0]
    resto = list(partes)  # lo no asignado de cada parte original (índice espacial: vías de decenas de km)
    arbol = shapely.STRtree(partes)
    trozos: list[dict] = []
    for causa, detalle, g in piezas:
        if g is None or g.is_empty:
            continue
        shapely.prepare(g)
        for i in arbol.query(g, predicate="intersects"):
            if resto[i].is_empty:
                continue
            parte = resto[i].intersection(g)
            if parte.is_empty or parte.area <= 0:
                continue
            try:
                resto[i] = resto[i].difference(g)
            except shapely.errors.GEOSException:  # segmentos casi coincidentes: rejilla de 1 mm
                a, b = shapely.make_valid(resto[i]), shapely.make_valid(g)
                resto[i] = shapely.difference(a, b, grid_size=0.001)
            trozos += [
                {"causa": causa, "detalle": detalle, "senal": "", "geom": q}
                for q in shapely.get_parts(parte) if q.geom_type == "Polygon" and q.area > 0
            ]  # fmt: skip
    for r in resto:
        for q in shapely.get_parts(r):
            if q.geom_type == "Polygon" and q.area > 0:
                trozos.append({"causa": "indeterminada", "detalle": "fuera_de_imagen_o_osm_no_confirmado",
                               "senal": "", "geom": q})  # fmt: skip
    if ruta is not None and gsd_m:
        if leer is None:
            from . import raster

            leer = raster.leer_grilla_utm
        orden = sorted(range(len(trozos)), key=lambda i: -trozos[i]["geom"].area)[:DIAG_MAX_PARTES]
        for i in orden:
            t = trozos[i]
            if t["detalle"] == "fuera_de_imagen_o_osm_no_confirmado":
                continue
            try:
                e = _senal_parte(t["geom"], ruta, gsd_m, leer)
            except Exception:  # noqa: BLE001 - diagnóstico opcional
                continue
            a = t["geom"].area
            c, sen, conf = causa_por_senal(e, a, 2 * a / max(t["geom"].length, 1e-9), gsd_m)
            t["senal"] = sen
            if t["detalle"].startswith(DETALLES_TERRENO) and e is not None and e["veg"] >= DIAG_VEG_TERRENO:
                e_ref = None
                if referencia is not None and not referencia.is_empty:
                    try:
                        e_ref = _stats_referencia(t, referencia, ruta, gsd_m, leer)
                    except Exception:  # noqa: BLE001 - referencia opcional
                        e_ref = None
                if firma_terreno(e, e_ref):
                    hist = t["detalle"] == "via_no_visible_en_imagen"  # eje OSM actual, sin calzada en 2010
                    t["destino"] = "rechazado"
                    t["causa"] = "cambio_historico" if hist else "sin_calzada_visible"
                    t["senal"] = f"terreno;veg={e['veg']:.2f};pav={e['pav']:.2f}"
                    t["metodos"] = ["clasificacion_raster", "firma_terreno"]
                    continue
            if t["causa"] == "fallo_algoritmo" and t["detalle"] == "interrupcion_artificial:tramo_largo":
                # racha larga sin borde: fallo solo si no hay oclusión/vegetación/material que la explique
                t["causa"] = c if c in ("sombra", "vegetacion", "confusion_material") else "falta_contraste"
                t["confianza"] = conf
            if t["causa"] == "indeterminada":
                t["causa"], t["confianza"] = c, conf
                t["metodos"] = ["clasificacion_raster", "estadistica_pixeles"]
    for t in trozos:
        if t["causa"] == "indeterminada":
            sin_imagen = t["detalle"] == "fuera_de_imagen_o_osm_no_confirmado"
            t["causa"] = "sin_informacion" if sin_imagen else "falta_contraste"
            t["senal"] = t["senal"] or ("sin_imagen" if sin_imagen else "no_evaluado_raster")
        t["area_m2"] = round(float(t["geom"].area), 2)
        t.setdefault("metodos", METODOS.get(t["detalle"].split(":")[0], ["reconstruccion_contextual"]))
        t.setdefault("confianza", 0.9 if t["causa"] != "sin_informacion" else 1.0)
        t.setdefault("destino", "incierto")
        t.setdefault("acuerdo", None)  # reservado: concordancia entre métodos independientes
    return trozos


def a_featurecollection(trozos: list[dict], a_lonlat) -> dict:
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": a_lonlat(t["geom"]),
         "properties": {k: t[k] for k in PROPIEDADES}} for t in trozos
    ]}  # fmt: skip


def m2_por_causa(trozos: list[dict]) -> dict[str, float]:
    r: dict[str, float] = defaultdict(float)
    for t in trozos:
        r[t["causa"]] += t["area_m2"]
    return {k: round(v, 2) for k, v in sorted(r.items(), key=lambda kv: -kv[1])}


def escribir_csv(ruta: Path, filas: dict[str, dict[str, float]]) -> None:
    """filas: {vía: {causa: m²}} -> CSV ancho (todas las causas, 0 si no aparece)."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    cols = [*CAUSAS]
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["via", *cols, "total_incierto_m2"])
        for via, d in filas.items():
            w.writerow([via, *[d.get(c, 0.0) for c in cols], round(sum(d.values()), 2)])

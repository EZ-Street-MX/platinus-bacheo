# ruff: noqa: E501
"""Capa de "material dudoso" (indicios de concreto hidráulico). NO altera los m² del motor.

Fuentes (docs/research/pmduh-material.md): (1) OSM `surface=concrete*`; (2) PMDUH 2023 §10.4.1.3 num. 20: las "calles canal"
deben ser de concreto hidráulico (el documento NO enumera cuáles: lista vacía salvo `data/pmduh/calles_canal.csv`);
(3) misma norma: pendiente < 4 ‰ o > 6 % → concreto. La pendiente es norma de diseño para obra nueva: indicio, no prueba.
La pendiente sale del MDT INEGI 1.5 m (ruido vertical de metros): se reporta con su error estándar y una bandera
`resoluble` (|s| + 1.96·EE < 4 ‰) para no presentar como indicio lo que el MDT no puede resolver.
Atribución: IMPLAN Hermosillo, PMDUH 2023 (documento público municipal, uso educativo).
"""

from __future__ import annotations

import csv
import math

import numpy as np
from shapely.geometry import LineString
from shapely.ops import substring

from . import area, config, names

FUENTE_PMDUH = "IMPLAN Hermosillo, PMDUH 2023, §10.4.1.3 num. 20 (norma de diseño, no medición)"
UMBRAL_BAJO = 0.004  # 4 ‰
UMBRAL_ALTO = 0.06  # 6 %
TRAMO_M, VENTANA_M, PASO_M, SEMI_LAT_M, MIN_ESTACIONES = 50.0, 200.0, 5.0, 4.0, 20
SEMI_BUFFER_M = 20.0
FUENTES = ("osm_concreto", "pmduh_canal", "pendiente_lt4", "pendiente_lt4_resoluble", "pendiente_gt6")


def calles_canal() -> set[str]:
    """Nombres normalizados de calles canal declaradas (data/pmduh/calles_canal.csv, columna `via`)."""
    ruta = config.DATA_DIR / "pmduh" / "calles_canal.csv"
    if not ruta.is_file():
        return set()
    with ruta.open(encoding="utf-8") as f:
        return {names.normalize(r["via"]) for r in csv.DictReader(f) if r.get("via")}


def pendiente_ajuste(s: np.ndarray, z: np.ndarray) -> tuple[float, float] | None:
    """(pendiente adimensional, error estándar) de z(s) por mínimos cuadrados; None si faltan datos."""
    ok = np.isfinite(z)
    if ok.sum() < MIN_ESTACIONES:
        return None
    s, z = s[ok], z[ok]
    sxx = float(((s - s.mean()) ** 2).sum())
    if sxx <= 0:
        return None
    m, b = np.polyfit(s, z, 1)
    res = z - (m * s + b)
    ee = math.sqrt(float((res**2).sum()) / (len(s) - 2) / sxx)
    return float(m), ee


def clasificar_pendiente(m: float, ee: float) -> dict[str, bool]:
    a = abs(m)
    return {
        "pendiente_lt4": a < UMBRAL_BAJO,
        "pendiente_lt4_resoluble": a + 1.96 * ee < UMBRAL_BAJO,
        "pendiente_gt6": a > UMBRAL_ALTO,
    }


def pendiente_tramo(sup, ln: LineString, dc: float) -> tuple[float, float] | None:
    """Pendiente longitudinal en la ventana de 200 m centrada en `dc`: mediana transversal (±4 m) del MDT por estación."""
    d0, d1 = max(0.0, dc - VENTANA_M / 2), min(ln.length, dc + VENTANA_M / 2)
    if d1 - d0 < VENTANA_M / 2:
        return None
    s = np.arange(d0, d1 + 1e-9, PASO_M)
    z = np.full(len(s), np.nan)
    for i, d in enumerate(s):
        p, q = ln.interpolate(max(0.0, d - 2)), ln.interpolate(min(ln.length, d + 2))
        u = np.array([q.x - p.x, q.y - p.y])
        if np.hypot(*u) < 1e-6:
            continue
        u /= np.hypot(*u)
        c = ln.interpolate(d)
        off = np.arange(-SEMI_LAT_M, SEMI_LAT_M + 1e-9, 2.0)
        zz = sup.mdt_en(c.x - off * u[1], c.y + off * u[0])
        if np.isfinite(zz).sum() >= 3:
            z[i] = float(np.nanmedian(zz))
    return pendiente_ajuste(s, z)


def etiqueta_osm(tags: dict) -> str:
    return area.material_via(tags)  # asfalto / concreto / no_confirmado (sin dato o paved)


def tramos_via(corr, sup, canales: set[str] | None = None) -> list[dict]:
    """Tramos de 50 m por way con banderas de indicio (sin áreas)."""
    canales = calles_canal() if canales is None else canales
    out = []
    for via in corr.vias:
        if len(via.xy) < 2:
            continue
        ln = LineString(via.xy)
        mat = etiqueta_osm(via.tags)
        canal = names.normalize(via.nombre) in canales if via.nombre else False
        for k in range(math.ceil(ln.length / TRAMO_M - 1e-9)):
            d0, d1 = k * TRAMO_M, min((k + 1) * TRAMO_M, ln.length)
            pt = ln.interpolate((d0 + d1) / 2)
            r = pendiente_tramo(sup, ln, (d0 + d1) / 2) if sup is not None and sup.cubre(pt.x, pt.y) else None
            fl = {"osm_concreto": mat == area.CONCRETO, "pmduh_canal": canal,
                  "pendiente_lt4": False, "pendiente_lt4_resoluble": False, "pendiente_gt6": False}
            if r:
                fl.update(clasificar_pendiente(*r))
            seg = substring(ln, d0, d1)
            out.append({"way": via.id, "d0": d0, "d1": d1, "osm": mat, "pend": r, "evaluable": r is not None,
                        "banderas": fl, "buffer": seg.buffer(SEMI_BUFFER_M, cap_style="flat")})
    return out


def asignar_m2(poligono, tramos: list[dict]) -> list[float]:
    """m² del polígono del motor por tramo, sin doble conteo (cada trozo se asigna una sola vez)."""
    usado, res = None, []
    for t in tramos:
        trozo = poligono.intersection(t["buffer"]) if poligono is not None and not poligono.is_empty else None
        if trozo is None or trozo.is_empty:
            res.append(0.0)
            continue
        if usado is not None:
            trozo = trozo.difference(usado)
        res.append(float(trozo.area))
        usado = trozo if usado is None else usado.union(trozo)
        t["_trozo"] = trozo
    return res


def resumen(poligono, tramos: list[dict]) -> dict:
    """Propiedad `material_indicios` de una vialidad: m² del motor con indicio por fuente (informativo)."""
    m2 = asignar_m2(poligono, tramos)
    por = {f: 0.0 for f in FUENTES}
    union = osm_conc_sin_pend = osm_asf_pend = ev = 0.0
    for t, a in zip(tramos, m2, strict=True):
        b = t["banderas"]
        ev += a if t["evaluable"] else 0.0
        for f in FUENTES:
            por[f] += a if b[f] else 0.0
        union += a if any(b[f] for f in FUENTES) else 0.0
        if t["evaluable"]:
            osm_conc_sin_pend += a if b["osm_concreto"] and not b["pendiente_lt4"] and not b["pendiente_gt6"] else 0.0
            osm_asf_pend += a if t["osm"] == area.ASFALTO and (b["pendiente_lt4"] or b["pendiente_gt6"]) else 0.0
    total = sum(m2)
    return {
        "m2_asignado": round(total, 1), "m2_evaluable_pendiente": round(ev, 1),
        "m2_por_fuente": {f: round(v, 1) for f, v in por.items()}, "m2_union_indicios": round(union, 1),
        "discrepancias": {"osm_concreto_sin_apoyo_pendiente_m2": round(osm_conc_sin_pend, 1),
                          "osm_asfalto_con_pendiente_de_concreto_m2": round(osm_asf_pend, 1)},
        "nota": "Indicios de material dudoso; NO modifican los m² medidos (norma de diseño, no medición). "
                "pmduh_canal: el PMDUH no enumera las calles canal. Pendiente: MDT INEGI con ruido de metros.",
        "fuentes": ["OSM surface", FUENTE_PMDUH, "INEGI MDT 1.5 m (pendiente)"],
    }


def para_via(corr, poligono_utm, sup=None) -> dict:
    """Entrada de `unificada`: carga el MDT local si existe; sin MDT solo OSM/canal."""
    if sup is None:
        try:
            from . import fuente_mds

            sup = fuente_mds.Superficie.local() if (fuente_mds.carpeta()).is_dir() else None
            if sup is not None and not sup.mdt:
                sup = None
        except Exception:  # noqa: BLE001
            sup = None
    return resumen(poligono_utm, tramos_via(corr, sup))

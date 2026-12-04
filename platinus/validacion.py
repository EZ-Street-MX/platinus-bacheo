"""Validación: compara mediciones contra referencias reales. No inventa cifras."""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from . import config
from .geo import _IDA, solo_poligonos

MIN_ANCHOS = 8
MIN_BOOTSTRAP = 5
SEMILLA = 12345
N_BOOT = 2000


def _a_utm(entrada) -> BaseGeometry:
    """GeoJSON WGS84 (dict) o geometría shapely ya en UTM -> geometría UTM."""
    if isinstance(entrada, BaseGeometry):
        return solo_poligonos(entrada)
    if not isinstance(entrada, dict):
        raise TypeError("se esperaba dict GeoJSON o geometría shapely")
    tipo = entrada.get("type")
    if tipo == "FeatureCollection":
        geoms = [shape(f["geometry"]) for f in entrada.get("features", []) if f.get("geometry")]
    elif tipo == "Feature":
        geoms = [shape(entrada["geometry"])]
    else:
        geoms = [shape(entrada)]
    if not geoms:
        return solo_poligonos(shapely.Polygon())
    union = unary_union(geoms)
    utm = shapely.transform(union, lambda c: np.column_stack(_IDA.transform(c[:, 0], c[:, 1])))
    return solo_poligonos(utm)


def _div(a: float, b: float) -> float | None:
    return a / b if b > 0 else None


def comparar_poligonos(medido, referencia) -> dict:
    m, r = _a_utm(medido), _a_utm(referencia)
    am, ar = m.area, r.area
    inter = m.intersection(r).area
    union = m.union(r).area
    return {
        "crs_calculo": config.CRS_CALCULO,
        "area_medida_m2": am,
        "area_referencia_m2": ar,
        "error_abs_m2": am - ar,
        "error_rel_pct": None if ar <= 0 else (am - ar) / ar * 100,
        "iou": _div(inter, union),
        "precision": _div(inter, am),
        "exhaustividad": _div(inter, ar),
        "falsos_positivos_m2": am - inter,
        "falsos_negativos_m2": ar - inter,
    }


def _num(x) -> float | None:
    if x is None:
        return None
    if isinstance(x, str):
        x = x.strip().replace(",", ".")
        if not x:
            return None
    try:
        return float(x)
    except ValueError:
        return None


def comparar_anchos(filas: list[dict]) -> dict:
    puntos = []
    for f in filas:
        mod, med = _num(f.get("ancho_modelo_m")), _num(f.get("ancho_medido_m"))
        if mod is None or med is None:
            continue
        err = mod - med
        puntos.append(
            {
                "km": f.get("km"),
                "ancho_modelo_m": mod,
                "ancho_medido_m": med,
                "error_m": err,
                "error_rel_pct": None if med <= 0 else err / med * 100,
            }
        )
    n = len(puntos)
    errs = [p["error_m"] for p in puntos]
    rels = [p["error_rel_pct"] for p in puntos if p["error_rel_pct"] is not None]
    return {
        "n": n,
        "puntos": puntos,
        "mae_m": float(np.mean(np.abs(errs))) if n else None,
        "sesgo_medio_m": float(np.mean(errs)) if n else None,
        "error_rel_medio_pct": float(np.mean(rels)) if rels else None,
        "muestra_insuficiente": n < MIN_ANCHOS,
    }


def leer_tabla_validacion(ruta) -> list[dict]:
    """Parsea la tabla del Protocolo 1 de VALIDACION.md; filas sin datos se conservan con None."""
    filas = []
    cab = None
    for linea in Path(ruta).read_text(encoding="utf-8").splitlines():
        if not linea.strip().startswith("|"):
            if cab and filas:
                break
            continue
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if cab is None:
            if any("ancho modelo" in c.lower() for c in celdas):
                cab = [c.lower() for c in celdas]
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in celdas if c):
            continue
        i_km = next(i for i, c in enumerate(cab) if c == "km")
        i_mod = next(i for i, c in enumerate(cab) if "ancho modelo" in c)
        i_med = next(i for i, c in enumerate(cab) if "ancho medido" in c)
        celdas += [""] * (len(cab) - len(celdas))
        filas.append(
            {
                "km": _num(celdas[i_km]),
                "ancho_modelo_m": _num(celdas[i_mod]),
                "ancho_medido_m": _num(celdas[i_med]),
            }
        )
    return filas


def resumen(resultados: list[dict]) -> dict:
    """Agrega comparaciones de área por tramo (salidas de comparar_poligonos)."""
    val = [r for r in resultados if r.get("error_rel_pct") is not None]
    n = len(val)
    if n == 0:
        return {"n": 0, "error_rel_total_pct": None, "error_rel_medio_pct": None,
                "error_rel_max_pct": None, "intervalo_bootstrap_pct": None,
                "motivo_sin_intervalo": "sin comparaciones válidas"}
    ref = np.array([r["area_referencia_m2"] for r in val])
    err = np.array([r["error_abs_m2"] for r in val])
    rel_abs = np.abs([r["error_rel_pct"] for r in val])
    out = {
        "n": n,
        "error_rel_total_pct": float(np.abs(err).sum() / ref.sum() * 100),
        "sesgo_rel_total_pct": float(err.sum() / ref.sum() * 100),
        "error_rel_medio_pct": float(rel_abs.mean()),
        "error_rel_max_pct": float(rel_abs.max()),
    }
    if n >= MIN_BOOTSTRAP:
        rng = np.random.default_rng(SEMILLA)
        idx = rng.integers(0, n, size=(N_BOOT, n))
        medias = rel_abs[idx].mean(axis=1)
        lo, hi = np.percentile(medias, [2.5, 97.5])
        out["intervalo_bootstrap_pct"] = [float(lo), float(hi)]
        out["motivo_sin_intervalo"] = None
    else:
        out["intervalo_bootstrap_pct"] = None
        out["motivo_sin_intervalo"] = f"n={n} < {MIN_BOOTSTRAP}: muestra insuficiente"
    return out


# --- Indicadores automáticos de consistencia (issue #129). No son verdad de campo. ---
# Umbrales heurísticos sin fuente externa: calibrar cuando exista referencia real (#117).
UMBRAL_INCIERTO_REVISAR = 0.15  # fracción incierta sobre el total clasificado
UMBRAL_IMAGEN_INSUFICIENTE = 0.5  # (medido+inferido)/total mínimo para no ser "insuficiente"
TOL_M2M_INF, TOL_M2M_SUP = 0.8, 1.5  # holgura sobre el rango de ancho esperado por carriles OSM
UMBRAL_SALTO_P90_P10 = 3.0
UMBRAL_COHERENCIA_CALZADAS = 0.30  # diferencia relativa de ancho/esperado entre calzadas
UMBRAL_DIF_HOJAS_PCT = 15.0


def anchos_locales(linea, util, semiancho_m: float, seg_m: float = 25.0) -> list[float]:
    """Ancho local (m) = área de `util` (UTM) en cada segmento del eje / su longitud; 0 si no hay."""
    from .area import cortar

    out = []
    for s in cortar(linea, seg_m):
        if s.length <= 0:
            continue
        franja = s.buffer(semiancho_m, cap_style="flat")
        out.append(util.intersection(franja).area / s.length)
    return out


def salto_ancho(anchos: list[float]) -> dict:
    """p10, p90 y razón p90/p10 de los anchos locales positivos; fracción de segmentos sin medición."""
    pos = [a for a in anchos if a > 0]
    vacio = {"p10_m": None, "p90_m": None, "razon_p90_p10": None}
    frac = None if not anchos else round(1 - len(pos) / len(anchos), 4)
    if len(pos) < 4:
        return {**vacio, "frac_sin_medicion": frac}
    p10, p90 = (float(x) for x in np.percentile(pos, [10, 90]))
    return {"p10_m": round(p10, 2), "p90_m": round(p90, 2),
            "razon_p90_p10": round(p90 / p10, 3) if p10 > 0 else None, "frac_sin_medicion": frac}


def coherencia_calzadas(
    calzadas: list[tuple[float, float, float]], min_largo_m: float = 100.0
) -> float | None:
    """Diferencia relativa de (ancho medido / ancho esperado) entre las dos calzadas más largas.

    `calzadas`: (largo_m, ancho_medio_medido_m, ancho_esperado_m). None si hay menos de dos útiles.
    """
    c = sorted((x for x in calzadas if x[0] >= min_largo_m and x[2] > 0 and x[1] > 0), reverse=True)
    if len(c) < 2:
        return None
    a, b = c[0][1] / c[0][2], c[1][1] / c[1][2]
    return round(abs(a - b) / max(a, b), 4)


def consistencia_hojas(geom_a, geom_b, region) -> dict:
    """Compara dos mediciones (UTM) del mismo tramo en `region`; consistencia, no verdad."""
    a, b = geom_a.intersection(region), geom_b.intersection(region)
    union = a.union(b).area
    return {
        "m2_a": round(a.area, 2), "m2_b": round(b.area, 2),
        "dif_pct": round(100 * (b.area - a.area) / a.area, 2) if a.area > 0 else None,
        "iou": round(a.intersection(b).area / union, 4) if union > 0 else None,
        "area_region_m2": round(region.area, 2),
    }


def clasificar_via(ind: dict) -> tuple[str, list[str]]:
    """confiable / revisar / insuficiente con motivos (reglas heurísticas; no es verdad de campo)."""
    if ind.get("error"):
        return "insuficiente", [f"error de medición: {str(ind['error'])[:60]}"]
    tot = ind.get("total_clasificado_m2") or 0
    util = (ind.get("medido_m2") or 0) + (ind.get("inferido_m2") or 0)
    if tot <= 0 or util / tot < UMBRAL_IMAGEN_INSUFICIENTE:
        motivo = f"imagen explica {100 * util / tot:.0f} % del total" if tot > 0 else "sin área"
        return "insuficiente", [motivo]
    motivos = []
    if (ind.get("frac_incierta") or 0) > UMBRAL_INCIERTO_REVISAR:
        motivos.append(f"incierto {100 * ind['frac_incierta']:.0f} %")
    m, lo, hi = ind.get("m2_por_m"), ind.get("m2m_esperado_min"), ind.get("m2m_esperado_max")
    if m is not None and lo is not None and hi is not None and not TOL_M2M_INF * lo <= m <= TOL_M2M_SUP * hi:
        motivos.append(f"m2/m {m:.1f} fuera de esperado [{lo:.1f}, {hi:.1f}]")
    r = ind.get("razon_p90_p10")
    if r is not None and r > UMBRAL_SALTO_P90_P10:
        motivos.append(f"saltos de ancho p90/p10 {r:.1f}")
    c = ind.get("coherencia_calzadas")
    if c is not None and c > UMBRAL_COHERENCIA_CALZADAS:
        motivos.append(f"calzadas incoherentes {100 * c:.0f} %")
    if ind.get("sin_evidencia_2010"):
        motivos.append("tramos sin evidencia en imagen antigua")
    d = ind.get("dif_hojas_max_pct")
    if d is not None and d > UMBRAL_DIF_HOJAS_PCT:
        motivos.append(f"hojas difieren {d:.0f} %")
    return ("revisar", motivos) if motivos else ("confiable", ["sin alertas automáticas"])


def _fmt(v, f="{:.2f}") -> str:
    return "n/d" if v is None else f.format(v)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m platinus.validacion")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("areas")
    a.add_argument("medido")
    a.add_argument("referencia")
    b = sub.add_parser("anchos")
    b.add_argument("tabla")
    for s in (a, b):
        s.add_argument("--json", action="store_true", help="salida JSON")
    args = p.parse_args(argv)

    if args.cmd == "areas":
        med = json.loads(Path(args.medido).read_text(encoding="utf-8"))
        ref = json.loads(Path(args.referencia).read_text(encoding="utf-8"))
        res = comparar_poligonos(med, ref)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            for k, v in res.items():
                print(f"{k:22s} {v if isinstance(v, str) else _fmt(v, '{:.4f}')}")
    else:
        res = comparar_anchos(leer_tabla_validacion(args.tabla))
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"n={res['n']}  MAE={_fmt(res['mae_m'])} m  sesgo={_fmt(res['sesgo_medio_m'])} m  "
                  f"err.rel.medio={_fmt(res['error_rel_medio_pct'])} %")
            for q in res["puntos"]:
                print(f"km {q['km']}: modelo {q['ancho_modelo_m']} medido {q['ancho_medido_m']} "
                      f"error {q['error_m']:+.2f} m")
            if res["muestra_insuficiente"]:
                print(f"AVISO: muestra insuficiente (n < {MIN_ANCHOS}); no calibrar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

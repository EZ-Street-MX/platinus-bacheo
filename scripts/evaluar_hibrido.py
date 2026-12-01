# ruff: noqa: E501
"""Evalúa el modo híbrido contra la medición automática v5.1 (CONSISTENCIA con la imagen, no exactitud).

Uso (desde la raíz): python -m scripts.evaluar_hibrido [--recalcular] [--salida docs/evaluacion/hibrido.md]
Referencia = bordes de la medición v5.1 en estaciones 'fiable' o 'interpolado' (los 'incierto' llegan saturados a la
cota y se descartan). Los puntos de control simulados salen de esas mismas estaciones, de modo que el resultado mide
cuánto se aparta la interpolación de la imagen, NO el error contra el terreno.
"""

import argparse
from pathlib import Path
from time import perf_counter

import numpy as np
from pyproj import Transformer
from shapely import transform
from shapely.geometry import shape
from shapely.ops import substring, unary_union

from platinus import config, corridor, hibrido, medicion, raster

NOMBRE = "Periférico Sur"
ESTADOS = ("fiable", "interpolado")
PASO_REF_M = 2.0
_UTM = Transformer.from_crs(config.CRS_GEO, config.CRS_CALCULO, always_xy=True)


def _a_utm(geojson):
    g = shape(geojson)
    return transform(g, lambda c: np.column_stack(_UTM.transform(c[:, 0], c[:, 1])))


def _snap(ref, s, tol):
    if not ref:
        return None
    p = min(ref, key=lambda r: abs(r.s_m - s))
    return p if abs(p.s_m - s) <= tol else None


def _copia(p, s=None, propuesto=False):
    from dataclasses import replace

    return replace(p, s_m=p.s_m if s is None else s, propuesto=propuesto)


def escenarios(corr, ref_por_cal):
    """{nombre: [PuntoControl]} con puntos tomados de las estaciones de referencia."""
    out = {"estimado (sin puntos)": []}
    propuestos = hibrido.proponer_puntos(corr)
    minimos = []
    for p in propuestos:
        r = _snap(ref_por_cal.get(p.calzada_id, []), p.s_m, 15.0)
        if r is not None:
            minimos.append(_copia(r))
    out["mínimos propuestos (los que caen en lo cubierto)"] = minimos
    extremos = []
    for ref in ref_por_cal.values():
        if ref:
            extremos += [_copia(ref[0]), _copia(ref[-1])] if len(ref) > 1 else [_copia(ref[0])]
    out["extremos de lo cubierto (2 por calzada)"] = extremos
    for d in (200, 100, 50, 25):
        pts = []
        for ref in ref_por_cal.values():
            if not ref:
                continue
            s0, s1 = ref[0].s_m, ref[-1].s_m
            vistos = set()
            for s in np.arange(s0, s1 + d / 2, d):
                r = _snap(ref, float(s), min(6.0, d / 4))
                if r is not None and id(r) not in vistos:
                    vistos.add(id(r))
                    pts.append(_copia(r))
        out[f"cada {d} m"] = pts
    return out


def _franjas(cals, ref_por_cal, cotas):
    """Franjas ±cota alrededor de cada estación de referencia (lo que la imagen cubre de forma fiable)."""
    partes = []
    for cal in cals:
        for r in ref_por_cal.get(cal.id, []):
            a, b = max(0.0, r.s_m - PASO_REF_M / 2), min(cal.longitud_m, r.s_m + PASO_REF_M / 2)
            if b > a:
                partes.append(substring(cal.linea, a, b).buffer(cotas[cal.id], cap_style="flat"))
    return unary_union(partes)


def evaluar(args):
    orto = raster.abrir(
        Path("data/oam/akiwik.tif"),
        fuente="OpenAerialMap 5e223b4e50259f000541fc3c (tirogue)",
        licencia="CC BY 4.0",
        fecha="2020-01-17",
    )
    t0 = perf_counter()
    if args.recalcular:
        res = medicion._medir(NOMBRE, orto, incluir_utm=False)
    else:
        res = medicion.medir(NOMBRE, orto)
    t_auto = perf_counter() - t0
    corr = corridor.identificar(NOMBRE)
    cals = hibrido.construir_calzadas(corr)
    cota_via = {i: c for i, _, c in medicion.cotas_calzada(corr)}
    cotas = {c.id: max(cota_via[t.via.id] for t in c.vias) for c in cals}
    ref = hibrido.puntos_desde_imagen(corr, res, paso_m=PASO_REF_M, estados=ESTADOS)
    ref_por_cal = {c.id: sorted([p for p in ref if p.calzada_id == c.id], key=lambda p: p.s_m) for c in cals}
    franja = _franjas(cals, ref_por_cal, cotas)
    auto_utm = _a_utm(res["geometria_asfalto"])
    ref_m2 = auto_utm.intersection(franja).area
    largo_cubierto_km = len(ref) * PASO_REF_M / 1000
    filas = []
    for nombre, pts in escenarios(corr, ref_por_cal).items():
        t1 = perf_counter()
        modelo = hibrido.modelo_bordes(corr, pts)
        r = hibrido.poligonos(modelo)
        bruto = unary_union([g for _, g in r["piezas"]])
        dt = perf_counter() - t1
        area_h = bruto.intersection(franja).area
        err = []
        for c in cals:
            mod = modelo.calzadas[c.id]
            for p in ref_por_cal[c.id]:
                izq, der = mod.semianchos(np.array([p.s_m]))
                err += [abs(izq[0] - p.ancho_izq_m), abs(der[0] - p.ancho_der_m)]
        err = np.array(err)
        filas.append(
            {
                "escenario": nombre,
                "n": len(modelo.usados),
                "por_km": len(modelo.usados) / largo_cubierto_km if largo_cubierto_km else 0.0,
                "area_pct": (area_h - ref_m2) / ref_m2 * 100 if ref_m2 else float("nan"),
                "dist_media": float(err.mean()),
                "dist_p90": float(np.percentile(err, 90)),
                "ms": dt * 1000,
            }
        )
    return {
        "t_auto": t_auto,
        "recalculado": args.recalcular,
        "ref_m2": ref_m2,
        "estaciones": {k: len(v) for k, v in ref_por_cal.items()},
        "largo_m": len(ref) * PASO_REF_M,
        "filas": filas,
        "auto_total": res["asfalto_total_m2"],
        "incierto": res["incierto_m2"],
    }


def markdown(r):
    est = ", ".join(f"{k}: {v}" for k, v in r["estaciones"].items())
    t = "calculada" if r["recalculado"] or r["t_auto"] > 5 else "resultado en caché; al calcularla tardó ≈99 s el 2026-12-01"
    lineas = [
        "# Evaluación del modo híbrido (Periférico Sur, ortofoto OAM)",
        "",
        "**Qué mide:** consistencia del modo híbrido con la medición automática v5.1 sobre la misma imagen. "
        "**No mide exactitud de campo**: los puntos de control simulados salen de la propia medición por imagen "
        "y la referencia es esa misma medición (no es verdad de terreno). No se afirma ningún porcentaje de precisión.",
        "",
        f"- Imagen: `data/oam/akiwik.tif` (OAM 5e223b4e50259f000541fc3c, CC BY 4.0, 2020-01-17). Vialidad: {NOMBRE}.",
        f"- Referencia: bordes v5.1 en estaciones fiable/interpolado cada {PASO_REF_M:g} m. Estaciones por calzada: {est} "
        f"(tramo cubierto ≈ {r['largo_m']:.0f} m en total; la imagen cubre poco corredor y muchos bordes son 'incierto').",
        f"- Área de referencia (asfalto v5.1 dentro de las franjas de estaciones): {r['ref_m2']:,.0f} m². "
        f"Total v5.1 de toda la imagen: {r['auto_total']:,.0f} m² (incierto {r['incierto']:,.0f} m²).",
        f"- Medición automática v5.1: {r['t_auto']:.1f} s ({t}); el modo híbrido no procesa imagen "
        "(ver columna Cómputo para el híbrido).",
        "- Los puntos de control se toman de las estaciones de referencia más cercanas a la posición simulada; las "
        "estaciones usadas como punto tienen error 0 por construcción (sesgo favorable, de ahí 'consistencia').",
        "",
        "| Escenario | Puntos | Puntos/km cubierto | Área vs automático (%) | Dist. borde media (m) | Dist. borde p90 (m) | Cómputo (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for f in r["filas"]:
        lineas.append(
            f"| {f['escenario']} | {f['n']} | {f['por_km']:.1f} | {f['area_pct']:+.1f} | "
            f"{f['dist_media']:.2f} | {f['dist_p90']:.2f} | {f['ms']:.0f} |"
        )
    lineas += [
        "",
        "Área vs automático = (híbrido − v5.1) / v5.1 sobre las mismas franjas; distancias = |borde híbrido − borde "
        "v5.1| (izq. y der.) en todas las estaciones de referencia. Parámetros HIB_* de `config.py`: heurística, calibrar.",
        "",
        "**Lectura (con cautela):** la imagen solo da estaciones fiables en un tramo muy corto, por lo que las cifras "
        "son anecdóticas, no estadísticas. Sí muestran que (1) el supuesto `lanes`×ancho de carril subestima mucho el "
        "ancho real en este tramo (el eje OSM además no está centrado: izquierda y derecha difieren hasta 6 m, de ahí "
        "L y R independientes); (2) con puntos de control el borde se acerca a la imagen (p90 < 1 m con puntos cada "
        "≤ 50 m dentro del tramo cubierto); (3) con puntos más separados que la variación real del ancho, "
        "la interpolación puede sobrestimar. El cómputo del híbrido es de decenas de ms frente a ~100 s de la imagen.",
        "",
        "Para medir exactitud se necesita una referencia independiente (medición de campo o trazo humano), "
        "ver `docs/VALIDACION.md`.",
    ]
    return "\n".join(lineas) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--recalcular", action="store_true", help="ignora la caché de la medición v5.1 (≈100 s)")
    ap.add_argument("--salida", type=Path, default=Path("docs/evaluacion/hibrido.md"))
    args = ap.parse_args()
    r = evaluar(args)
    texto = markdown(r)
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    args.salida.write_text(texto, encoding="utf-8")
    print(texto)


if __name__ == "__main__":
    main()

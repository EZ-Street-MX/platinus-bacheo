"""Valida v5/v8/v9x contra catálogos de licitación municipales (docs/evaluacion/referencias_m2.csv).

Por fila (vía, de, a, m²): recorta medido+inferido entre los cruces (OSM, índice local) con una banda plana
perpendicular a la línea de la calzada, calcula el error con y sin bocacalles (método Colosio,
docs/research/colosio-licitacion.md), y evalúa la partición AJUSTE/PRUEBA congelada.

Uso: nice python -m scripts.validacion_licitaciones [--etapa recorte|ajuste|prueba]
  recorte: CSV de tramos; ajuste: sesgo en AJUSTE; prueba: error base en PRUEBA (IC bootstrap).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import re
from pathlib import Path

import numpy as np
from shapely import STRtree
from shapely.geometry import MultiPoint, Point, Polygon
from shapely.ops import nearest_points, unary_union, voronoi_diagram

from platinus import indice, names
from scripts.licitaciones_cruce import _utm

RAIZ = Path(__file__).resolve().parents[1]
DATOS = Path(os.getenv("PLATINUS_DATA_DIR", "/home/user/platinus-bacheo/data"))
RES = DATOS / "resultados"
INDICE = DATOS / "indice_hermosillo.sqlite"
REFS = RAIZ / "docs/evaluacion/referencias_m2.csv"
SALIDA = Path(os.environ.get("PLATINUS_VAL_SALIDA", RAIZ / "docs/evaluacion/validacion_licitaciones.csv"))
VERSIONES = tuple(os.environ.get("PLATINUS_VAL_VERSIONES", "v5 v8 v9x").split())
SEMILLA = 20261204
RADIO_BANDA_M = 45.0
# Ancho nominal por clase OSM de la huella de bocacalle (igual que scripts/componentes_vias.py).
AN = {
    "primary": 12,
    "secondary": 10,
    "tertiary": 8,
    "trunk": 12,
    "primary_link": 6,
    "secondary_link": 6,
    "tertiary_link": 6,
    "trunk_link": 6,
    "residential": 7,
    "unclassified": 7,
    "living_street": 6,
    "service": 5,
}

SLUG = {
    "Boulevard García Morales": "boulevard-garcia-morales",
    "Boulevard Quiroga": "boulevard-quiroga",
    "Calle Reforma": "calle-reforma",
    "Calle Quijada": "calle-quijada",
    "Calle Leandro P. Gaxiola": "calle-leandro-p.-gaxiola",
    "Benito Juárez": "benito-juarez",
    "Avenida Mazatán": "avenida-mazatan",
    "Calle Gastón Madrid": "calle-gaston-madrid",
    "Boulevard Colosio": "boulevard-colosio",
}
COLOSIO = dict(
    via="Boulevard Colosio",
    tramo_de="Blvd. Solidaridad",
    tramo_a="Blvd. Carlos Quintero Arce",
    m2="41366",
    concepto="recarpeteo",
    anio="2018",
    incluye_bocacalles="no_verificado",
    fuente="CompraNet contrato 1938233 (docs/research/colosio-licitacion.md)",
    notas="Colosio 2018 con colector; ambos cuerpos",
)
# Vías de la partición (universo primario). Mazatán y Juárez = sensibilidad (ver documento).
PRIMARIAS = (
    "Boulevard Colosio",
    "Boulevard García Morales",
    "Boulevard Quiroga",
    "Calle Gastón Madrid",
    "Calle Leandro P. Gaxiola",
    "Calle Quijada",
    "Calle Reforma",
)
SENSIBILIDAD = ("Avenida Mazatán", "Benito Juárez")

# Ampliación de cobertura (2026-12-04): el motor v8 se corre sobre la vía OSM que contiene el tramo exacto
# (`python -m platinus.unificada "<consulta>" --congelado --json data/resultados/v8t/<slug>.json`). Solo v8.
# Clave = (vía, tramo_de) -> consulta al motor. Evidencia: docs/research/validacion-licitaciones.md §6.
CONSULTAS = {
    ("Calle Quijada", "Blvd. Solidaridad"): "Avenida Enrique Quijada",
    ("Calle Quijada", "Calle López del Castillo"): "Avenida Enrique Quijada",
    ("Calle Leandro P. Gaxiola", "Periférico Norte"): "Leonardo P Gaxiola",
}
# Alias de nombre de cruce -> nombres OSM aceptados (igualdad exacta normalizada). Solo si la vía OSM
# cruza topológicamente la calle principal; si no hay cruce topológico no se usa la búsqueda aproximada.
CRUCE_ALIAS = {
    "ignacio lopez rayon": ("Rayon",),  # única 'Rayon' que cruza Gastón Madrid (la otra está a 497 m)
    "campeche": ("Campeche",),  # clave = names.normalize('Calle Campeche'); excluye 'Callejon Campeche'
}


def particion() -> dict[str, str]:
    """Colosio en PRUEBA; las otras 6 ordenadas, barajadas con semilla fija: 3 AJUSTE / 3 PRUEBA."""
    resto = sorted(v for v in PRIMARIAS if v != "Boulevard Colosio")
    random.Random(SEMILLA).shuffle(resto)
    g = {v: "AJUSTE" for v in resto[:3]} | {v: "PRUEBA" for v in resto[3:]} | {"Boulevard Colosio": "PRUEBA"}
    return g | {v: "SENSIBILIDAD" for v in SENSIBILIDAD}


def leer_filas() -> list[dict]:
    with REFS.open(newline="", encoding="utf-8") as fh:
        filas = list(csv.DictReader(fh))
    for f in filas:
        f["uso_validacion"] = "usable_municipal" if f["fuente"].startswith("http") else "excluida_prensa"
    return filas + [COLOSIO | {"uso_validacion": "usable_municipal"}]


def marcar_referencias() -> None:
    """Agrega la columna uso_validacion a referencias_m2.csv (prensa = excluida)."""
    with REFS.open(newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        campos, filas = list(rd.fieldnames), list(rd)
    if "uso_validacion" in campos:
        return
    for f in filas:
        f["uso_validacion"] = "usable_municipal" if f["fuente"].startswith("http") else "excluida_prensa"
    with REFS.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=[*campos, "uso_validacion"])
        w.writeheader()
        w.writerows(filas)


def cuerpo_de(f: dict) -> str:
    n = f["notas"].upper()
    for c in ("NORTE", "SUR", "ORIENTE"):
        if f"CUERPO {c}" in n:
            return c.lower()
    return "ambos"


# ---------- red OSM ----------
_RED = None


def red():
    global _RED
    if _RED is None:
        filas, (arbol, lineas) = indice._red_utm(str(INDICE))
        _RED = (filas, arbol, lineas, {fi["id"]: i for i, fi in enumerate(filas)})
    return _RED


def _contiene(nombre_osm: str, clave: str) -> bool:
    return re.search(rf"(^| ){re.escape(clave)}( |$)", names.normalize(nombre_osm)) is not None


def _coincide(nm: str, clave: str, exactos: set[str]) -> bool:
    return names.normalize(nm) in exactos if exactos else _contiene(nm, clave)


def puntos_cruce(nombre: str, principal) -> tuple[list[Point], float]:
    """Puntos (clusters a 60 m) donde vías con ese nombre cruzan la calle principal (a <= 15 m)."""
    filas, arbol, lineas, _ = red()
    clave = names.normalize(nombre)
    exactos = {names.normalize(x) for x in CRUCE_ALIAS.get(clave, ())}
    zona = principal.buffer(15)
    pts = []
    for i in arbol.query(zona, predicate="intersects"):
        nm = filas[i]["tags"].get("name", "")
        if nm and _coincide(nm, clave, exactos):
            inter = lineas[i].intersection(zona)
            if not inter.is_empty:
                pts.append(inter.centroid)
    grupos: list[list[Point]] = []
    for p in pts:
        for g in grupos:
            if g[0].distance(p) < 60:
                g.append(p)
                break
        else:
            grupos.append([p])
    if grupos:
        return [MultiPoint(g).centroid for g in grupos], 0.0
    if exactos:  # alias: sin cruce topológico no se ubica (no se adivina)
        return [], 0.0
    # sin cruce topológico: vía de ese nombre más cercana (<= 300 m; desnivel o corredor truncado)
    mejor = None
    for i in arbol.query(principal.buffer(300), predicate="intersects"):
        nm = filas[i]["tags"].get("name", "")
        if nm and _contiene(nm, clave):
            d = lineas[i].distance(principal)
            if mejor is None or d < mejor[0]:
                mejor = (d, nearest_points(principal, lineas[i])[0])
    return ([mejor[1]], mejor[0]) if mejor else ([], 0.0)


def _lineas_ids(ids) -> list:
    _, _, lineas, pos = red()
    return [lineas[pos[i]] for i in ids if i in pos]


def calle_principal(v) -> tuple[list[tuple[int, object]], set[int]]:
    """Ways con el nombre de la vía (índice OSM) encadenados a <= 80 m del corredor del motor."""
    filas, arbol, lineas, pos = red()
    ids = {s["via_osm_id"] for s in v["segmentos"]}
    nombres = {names.normalize(n) for n in [v["nombre_osm"], *v.get("nombres_osm_fusionados", [])]}
    cand = {i for i, fi in enumerate(filas) if names.normalize(fi["tags"].get("name", "")) in nombres}
    sel = {pos[i] for i in ids if i in pos}
    cambio = True
    while cambio:
        cambio = False
        zona = unary_union([lineas[i] for i in sel]).buffer(80)
        for i in cand - sel:
            if lineas[i].intersects(zona):
                sel.add(i)
                cambio = True
    return [(filas[i]["id"], lineas[i]) for i in sorted(sel)], ids


def _tangente(linea, p):
    s = linea.project(p)
    a, b = linea.interpolate(max(s - 10, 0)), linea.interpolate(min(s + 10, linea.length))
    d = math.hypot(b.x - a.x, b.y - a.y) or 1.0
    return (b.x - a.x) / d, (b.y - a.y) / d


def _semiplano(p, n, grande=30000.0):
    """Polígono del semiplano {x: (x-p)·n >= 0}."""
    tx, ty = -n[1], n[0]
    return Polygon(
        [
            (p.x + tx * grande, p.y + ty * grande),
            (p.x + tx * grande + n[0] * grande, p.y + ty * grande + n[1] * grande),
            (p.x - tx * grande + n[0] * grande, p.y - ty * grande + n[1] * grande),
            (p.x - tx * grande, p.y - ty * grande),
        ]
    )


def losa(pa, ta, pb, tb):
    """Región entre dos cortes perpendiculares a la calle en pa y pb."""

    def mirando(p, t, q):
        s = 1.0 if (q.x - p.x) * t[0] + (q.y - p.y) * t[1] >= 0 else -1.0
        return (t[0] * s, t[1] * s)

    return _semiplano(pa, mirando(pa, ta, pb)).intersection(_semiplano(pb, mirando(pb, tb, pa)))


def asignar_cuerpo(poly, lineas_a, lineas_b, cuerpo_a: bool):
    """Parte de `poly` más cercana a las líneas A (cuerpo_a) o B: Voronoi de puntos muestreados cada 5 m."""

    def muestras(ls):
        out = []
        for ln in ls:
            n = max(2, int(ln.length / 5))
            out += [ln.interpolate(ln.length * k / n) for k in range(n + 1)]
        return out

    pa, pb = muestras(lineas_a), muestras(lineas_b)
    todos = pa + pb
    celdas = voronoi_diagram(MultiPoint(todos), envelope=poly.buffer(200))
    sem = STRtree(todos)
    zona = []
    for c in celdas.geoms:
        for j in sem.query(c, predicate="contains"):
            if (j < len(pa)) == cuerpo_a:
                zona.append(c)
    return poly.intersection(unary_union(zona))


def bocacalles(asf, main_ids):
    filas, arbol, lineas, _ = red()
    ml = unary_union(_lineas_ids(main_ids))
    zb = asf.buffer(12)
    bocas = []
    for i in arbol.query(asf.buffer(15), predicate="intersects"):
        hw = filas[i]["tags"].get("highway")
        if filas[i]["id"] in main_ids or hw not in AN or lineas[i].distance(ml) >= 4:
            continue
        seg = lineas[i].intersection(zb)
        if not seg.is_empty and seg.length > 0:
            bocas.append(seg.buffer(AN[hw] / 2, cap_style=2))
    return unary_union(bocas) if bocas else None


def geom_mi(v) -> object:
    gs = v.get("geometrias_categorias") or {}
    partes = [_utm(gs[k]) for k in ("medido", "inferido") if gs.get(k)]
    return unary_union(partes).buffer(0) if partes else None


def _fc(g):
    if g and g["type"].lower() == "featurecollection":
        return {"type": "GeometryCollection", "geometries": [ft["geometry"] for ft in g["features"]]}
    return g


def procesar(version: str, f: dict) -> dict:
    ruta = RES / version / f"{SLUG[f['via']]}.json"
    consulta = CONSULTAS.get((f["via"], f["tramo_de"]))
    if consulta:  # ampliación: <motor>t (v8t, v10x4t, v11xt); sin ese directorio no hay resultado
        ruta = RES / f"{version}t" / f"{names.normalize(consulta).replace(' ', '-')}.json"
    if not ruta.exists():
        return {"banderas": "sin_resultado_motor"}
    v = json.loads(ruta.read_text())["vialidades"][0]
    ways, ids = calle_principal(v)
    por_sent = {s: {x["via_osm_id"] for x in v["segmentos"] if x["sentido"] == s} for s in ("A→B", "B→A")}
    cuerpo, banderas = cuerpo_de(f), []
    todas = unary_union([ln for _, ln in ways])
    lin_a = lin_b = None
    cuerpo_a = True
    if cuerpo != "ambos":
        # sentido de cada way: el del segmento más cercano que sea exclusivo de un sentido
        ref_a = unary_union(_lineas_ids(por_sent["A→B"] - por_sent["B→A"]) or [Point(1e9, 1e9)])
        ref_b = unary_union(_lineas_ids(por_sent["B→A"] - por_sent["A→B"]) or [Point(1e9, 1e9)])
        lin_a = [ln for _, ln in ways if ln.distance(ref_a) < ln.distance(ref_b)]
        lin_b = [ln for _, ln in ways if ln.distance(ref_a) >= ln.distance(ref_b)]
        if not lin_a or not lin_b:
            banderas.append("cuerpo_no_separable")
            cuerpo = "ambos"
        else:
            eje = 1 if cuerpo in ("norte", "sur") else 0
            ca, cb = unary_union(lin_a).centroid.coords[0][eje], unary_union(lin_b).centroid.coords[0][eje]
            cuerpo_a = (ca > cb) == (cuerpo in ("norte", "oriente"))
    ref = unary_union(lin_a if cuerpo_a else lin_b) if cuerpo != "ambos" else todas
    cands = {}
    for k in ("tramo_de", "tramo_a"):
        cands[k], aprox = puntos_cruce(f[k], ref)
        if not cands[k]:
            return {"banderas": f"sin_cruce_en_OSM:{f[k]}"}
        if aprox:
            banderas.append(f"cruce_aproximado_{aprox:.0f}m:{f[k]}")
        if len(cands[k]) > 1:
            banderas.append(f"cruce_multiple:{f[k]}({len(cands[k])})")
    pa, pb = min(
        ((a, b) for a in cands["tramo_de"] for b in cands["tramo_a"]), key=lambda ab: ab[0].distance(ab[1])
    )
    ta = _tangente(min(ways, key=lambda w: w[1].distance(pa))[1], pa)
    tb = _tangente(min(ways, key=lambda w: w[1].distance(pb))[1], pb)
    slab = losa(pa, ta, pb, tb)
    calle_tramo = ref.intersection(slab)
    cob = (
        calle_tramo.intersection(_utm(v["geometria_bruta"]).buffer(15)).length / calle_tramo.length
        if calle_tramo.length
        else 0.0
    )
    if cob < 0.9:
        banderas.append(f"tramo_fuera_corredor_motor({cob:.0%})")
    asf = geom_mi(v)
    if asf is None or asf.is_empty:
        return {"banderas": "sin_geometria"}
    radio = RADIO_BANDA_M * (2 if cuerpo == "ambos" else 1.2)
    zona = asf.intersection(slab).intersection(calle_tramo.buffer(radio))
    inc_g = _fc((v.get("geometrias_categorias") or {}).get("incierto"))
    inc = (
        unary_union(list(_utm(inc_g).geoms))
        .buffer(0)
        .intersection(slab)
        .intersection(calle_tramo.buffer(radio))
        .area
        if inc_g
        else 0.0
    )
    if cuerpo != "ambos":
        zona = asignar_cuerpo(zona, lin_a, lin_b, cuerpo_a)
    boc = bocacalles(zona, ids | {i for i, _ in ways})
    a_boc = zona.intersection(boc).area if boc is not None else 0.0
    lon = pa.distance(pb)
    return {
        "m2_mi": zona.area,
        "m2_bocacalles": a_boc,
        "m2_incierto": inc,
        "longitud_tramo_m": lon,
        "cuerpo_aplicado": cuerpo,
        "km": f"{pa.distance(pb) / 1000:.3f}(recta)",
        "cobertura": cob,
        "banderas": ";".join(banderas),
    }


def construir() -> list[dict]:
    grupos = particion()
    salida = []
    for f in leer_filas():
        base = {
            "via": f["via"],
            "tramo_de": f["tramo_de"],
            "tramo_a": f["tramo_a"],
            "cuerpo": cuerpo_de(f),
            "anio": f["anio"],
            "concepto": f["concepto"],
            "ref_m2": f["m2"],
            "uso_validacion": f["uso_validacion"],
            "grupo": grupos.get(f["via"], "EXCLUIDA"),
        }
        if f["uso_validacion"] != "usable_municipal":
            salida.append(base | {"version": "", "banderas": "prensa_no_referencia"})
            continue
        m2 = float(f["m2"])
        for ver in VERSIONES:
            r = procesar(ver, f)
            fila = base | {"version": ver, "banderas": r.get("banderas", "")}
            if "m2_mi" in r:
                sin = r["m2_mi"] - r["m2_bocacalles"]
                fila |= {
                    "longitud_tramo_m": round(r["longitud_tramo_m"], 1),
                    "km": r["km"],
                    "cuerpo_aplicado": r["cuerpo_aplicado"],
                    "m2_mi": round(r["m2_mi"], 1),
                    "m2_bocacalles": round(r["m2_bocacalles"], 1),
                    "m2_mi_sin_bocacalles": round(sin, 1),
                    "m2_incierto_en_tramo": round(r["m2_incierto"], 1),
                    "ancho_eq_m": round(r["m2_mi"] / r["longitud_tramo_m"], 1)
                    if r["longitud_tramo_m"]
                    else "",
                    "m2_mi_mas_incierto": round(r["m2_mi"] + r["m2_incierto"], 1),
                    "err_mi_mas_incierto_pct": round(100 * (r["m2_mi"] + r["m2_incierto"] - m2) / m2, 1),
                    "cobertura_calle_pct": round(100 * r["cobertura"]),
                    "evaluable": "si" if r["cobertura"] >= 0.9 else "no",
                    "err_pct": round(100 * (r["m2_mi"] - m2) / m2, 1),
                    "err_sin_bocacalles_pct": round(100 * (sin - m2) / m2, 1),
                }
            salida.append(fila)
    return salida


CAMPOS = [
    "via",
    "tramo_de",
    "tramo_a",
    "cuerpo",
    "cuerpo_aplicado",
    "anio",
    "concepto",
    "ref_m2",
    "uso_validacion",
    "grupo",
    "version",
    "km",
    "longitud_tramo_m",
    "m2_mi",
    "m2_bocacalles",
    "m2_mi_sin_bocacalles",
    "m2_incierto_en_tramo",
    "m2_mi_mas_incierto",
    "err_mi_mas_incierto_pct",
    "cobertura_calle_pct",
    "evaluable",
    "ancho_eq_m",
    "err_pct",
    "err_sin_bocacalles_pct",
    "banderas",
]


def escribir(filas: list[dict]) -> None:
    with SALIDA.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS, extrasaction="ignore")
        w.writeheader()
        w.writerows(filas)


def leer() -> list[dict]:
    with SALIDA.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ---------- estadística por vía ----------
def por_via(filas, version, grupo, campo="m2_mi", corr=None):
    """{vía: (suma modelo corregido, suma ref)} para filas con resultado."""
    acc: dict[str, list[float]] = {}
    for r in filas:
        if r["version"] != version or r["grupo"] != grupo or r.get("evaluable") != "si" or not r.get(campo):
            continue
        m = float(r[campo])
        if corr:
            m = corr(r, m)
        a = acc.setdefault(r["via"], [0.0, 0.0])
        a[0] += m
        a[1] += float(r["ref_m2"])
    return acc


def errores(acc) -> dict[str, float]:
    return {v: 100 * (m / ref - 1) for v, (m, ref) in acc.items()}


def bootstrap(err: list[float], n=20000, seed=SEMILLA):
    """Media del error relativo por vía (remuestreo de vías) y media del |error|; IC95 percentil."""
    rng = np.random.default_rng(seed)
    e = np.array(err)
    idx = rng.integers(0, len(e), size=(n, len(e)))
    med, mab = e[idx].mean(1), np.abs(e[idx]).mean(1)
    q = lambda x: (round(float(np.percentile(x, 2.5)), 1), round(float(np.percentile(x, 97.5)), 1))  # noqa: E731
    return {
        "n_vias": len(e),
        "sesgo_medio_pct": round(float(e.mean()), 1),
        "ic95_sesgo": q(med),
        "mae_pct": round(float(np.abs(e).mean()), 1),
        "ic95_mae": q(mab),
    }


def etapa_ajuste(filas):
    for ver in VERSIONES:
        for campo in ("m2_mi", "m2_mi_sin_bocacalles"):
            e = errores(por_via(filas, ver, "AJUSTE", campo))
            print(
                ver,
                campo,
                {k: round(x, 1) for k, x in e.items()},
                "media",
                round(sum(e.values()) / max(len(e), 1), 1),
            )


def etapa_prueba(filas):
    """Error base (sin corrección: sin sesgo consistente en AJUSTE) en PRUEBA por vía, IC bootstrap."""
    for ver in VERSIONES:
        for campo in ("m2_mi", "m2_mi_sin_bocacalles", "m2_mi_mas_incierto"):
            e = errores(por_via(filas, ver, "PRUEBA", campo))
            if e:
                print(ver, campo, {k: round(x, 1) for k, x in e.items()}, bootstrap(list(e.values())))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--etapa", default="recorte", choices=["recorte", "ajuste", "prueba"])
    a = ap.parse_args()
    if a.etapa == "recorte":
        marcar_referencias()
        filas = construir()
        escribir(filas)
        for r in filas:
            if r["version"] == "v8":
                ver_err = (
                    r["grupo"] != "PRUEBA"
                )  # los errores de PRUEBA no se miran hasta fijar la corrección
                print(
                    r["via"][:22],
                    r["tramo_de"][:12],
                    r["tramo_a"][:12],
                    r["cuerpo"],
                    r["grupo"],
                    r["ref_m2"],
                    r.get("longitud_tramo_m"),
                    r.get("m2_mi") if ver_err else "-",
                    r.get("err_pct") if ver_err else "-",
                    r["banderas"],
                )
    elif a.etapa == "ajuste":
        etapa_ajuste(leer())
    else:
        etapa_prueba(leer())


if __name__ == "__main__":
    main()

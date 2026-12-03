"""Cruza registros de licitación (m² declarados por tramo) con los resultados del motor v6/v5 (issue #117).

Para cada registro con vía + dos cruces + m² se recorta la geometría del motor entre los cruces:
km de cada cruce = lista `cruces` del resultado (mismo eje que el motor); si falta, se busca la vía
transversal en el índice OSM local y se proyecta su intersección con la calzada bruta sobre el eje
(eje aproximado inicio→fin del corredor, convención km de platinus.corridor).
Salida: docs/evaluacion/referencia_licitaciones.csv
Uso: python -m scripts.licitaciones_cruce
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
from pyproj import Transformer
from shapely.geometry import LineString, Polygon, shape
from shapely.ops import transform, unary_union

from platinus import indice, names

RAIZ = Path(__file__).resolve().parents[1]
RES = Path("/home/user/platinus-bacheo/data/resultados")
SALIDA = RAIZ / "docs/evaluacion/referencia_licitaciones.csv"
FUENTE = ("CompraNet histórico (SABG) vía datastore www.datos.gob.mx, resource "
          "59d2ed60-ef81-48a4-96ba-46483e373bff, codigo_contrato={}")
A_UTM = Transformer.from_crs(4326, 32612, always_xy=True).transform

# Registros con m² declarado en el texto del contrato y tramo identificable (scripts/licitaciones_extraer.py).
REGISTROS = [
    dict(contrato="1938233", slug="boulevard-colosio", via="Blvd. Luis Donaldo Colosio",
         a="Solidaridad", b="Quintero Arce", anio=2018, m2=41366.0, tipo="recarpeteo asfáltico",
         notas="Recarpeteo de pavimento existente (2018) + colector; m² de contrato (cantidad licitada, "
               "no finiquito). Probablemente toda la superficie de rodamiento del tramo; imagen motor 2010."),
    dict(contrato="1969483", slug="boulevard-quiroga", via="Blvd. Antonio Quiroga",
         a="Progreso", b="Pueblo Grande", anio=2018, m2=28006.0, tipo="carpeta asfáltica nueva",
         notas="Pavimentación nueva 2018: posterior a la imagen 2010 y puede ser solo un cuerpo/ampliación; "
               "no comparable como área total sin confirmar la sección."),
    dict(contrato="2010005", slug="boulevard-francisco-serna", via="Blvd. Francisco Serna",
         a="Quiroga", b="Hector Espino", anio=2019, m2=91557.0, tipo="concreto hidráulico",
         notas="Concreto hidráulico 2019 (construcción): el motor excluye concreto; en 2010 la vía era "
               "otra superficie; referencia solo de superficie pavimentada total, no de carpeta."),
    dict(contrato="2394706", slug="boulevard-francisco-serna", via="Blvd. Francisco Serna",
         a="Quintero Arce", b="Quiroga", anio=2020, m2=18092.0, tipo="concreto hidráulico",
         notas="Concreto hidráulico 2020 (construcción): el motor excluye concreto; referencia solo de "
               "superficie pavimentada total, no de carpeta."),
]


def _utm(g):
    return transform(A_UTM, shape(g))


def _norm(s: str) -> str:
    return names.normalize(s)


def _eje(v: dict):
    x0, y0 = A_UTM(*v["inicio"]["coordinates"])
    x1, y1 = A_UTM(*v["fin"]["coordinates"])
    d = math.hypot(x1 - x0, y1 - y0)
    return x0, y0, (x1 - x0) / d, (y1 - y0) / d


def _km_cruce(v: dict, nombre: str, bruta) -> tuple[float | None, str]:
    """km del cruce en el mismo eje que la banda de recorte (inicio→fin).

    Primero la vía transversal del índice OSM local intersecada con la calzada bruta (consistente con
    `_eje`); si no existe, el km de la lista `cruces` del motor (eje PCA, difiere ≤ ~70 m).
    """
    ways = [e for e in indice.buscar(nombre)["elements"] if e.get("geometry")]
    clave = _norm(nombre)
    ways = [w for w in ways if clave in _norm(w["tags"].get("name", ""))]
    lineas = unary_union([transform(A_UTM, LineString([(p["lon"], p["lat"]) for p in w["geometry"]]))
                          for w in ways if len(w["geometry"]) > 1])
    inter = lineas.intersection(bruta.buffer(30)) if ways else lineas
    if ways and not inter.is_empty:
        x0, y0, ux, uy = _eje(v)
        c = inter.centroid
        return ((c.x - x0) * ux + (c.y - y0) * uy) / 1000.0, "índice OSM"
    for c in v["cruces"]:
        if clave in _norm(c["nombre"]):
            return c["km"], "cruces motor"
    return None, "no cruza el corredor" if ways else "sin vía OSM"


def _banda(v: dict, km_a: float, km_b: float) -> Polygon:
    x0, y0, ux, uy = _eje(v)
    nx, ny, w = -uy, ux, 5000.0
    t0, t1 = sorted((km_a * 1000, km_b * 1000))
    pts = [(x0 + ux * t + nx * s, y0 + uy * t + ny * s) for t, s in ((t0, -w), (t1, -w), (t1, w), (t0, w))]
    return Polygon(pts)


def _areas(version: str, r: dict) -> dict:
    ruta = RES / version / f"{r['slug']}.json"
    if not ruta.exists():
        return {}
    v = json.loads(ruta.read_text())["vialidades"][0]
    bruta = _utm(v["geometria_bruta"])
    ka, fa = _km_cruce(v, r["a"], bruta)
    kb, fb = _km_cruce(v, r["b"], bruta)
    if ka is None or kb is None:
        return {"km": f"{ka}|{kb}", "metodo_cruces": f"{fa}|{fb}"}
    banda = _banda(v, ka, kb)
    area = {k: _utm(v[g]).intersection(banda).area for k, g in
            (("asfalto", "geometria"), ("incierto", "geometria_no_confirmado"),
             ("concreto", "geometria_concreto"), ("bruta", "geometria_bruta")) if v.get(g)}
    area.update(km=f"{ka:.3f}-{kb:.3f}", metodo_cruces=f"{fa}|{fb}", long_m=abs(kb - ka) * 1000)
    return area


def main() -> None:
    filas = []
    for r in REGISTROS:
        a6, a5, a7, a8 = _areas("v6", r), _areas("v5", r), _areas("v7", r), _areas("v8s", r)
        f = {"via": r["via"], "tramo": f"entre {r['a']} y {r['b']}", "anio": r["anio"],
             "tipo_obra": r["tipo"], "m2_licitacion": r["m2"], "km_tramo": a6.get("km"),
             "longitud_tramo_m": round(a6.get("long_m", 0), 1),
             "metodo_cruces": a6.get("metodo_cruces")}
        for ver, a in (("v6", a6), ("v5", a5), ("v7", a7), ("v8s", a8)):
            m = a.get("asfalto")
            f[f"m2_{ver}"] = round(m, 1) if m is not None else None
            f[f"m2_{ver}_con_incierto"] = round(m + a.get("incierto", 0), 1) if m is not None else None
            f[f"error_{ver}_pct"] = round(100 * (m - r["m2"]) / r["m2"], 1) if m is not None else None
        f["m2_v6_concreto"] = round(a6.get("concreto", 0), 1)
        f["m2_bruta_osm"] = round(a6.get("bruta", 0), 1)
        f["notas"] = r["notas"]
        f["fuente"] = FUENTE.format(r["contrato"])
        filas.append(f)
    df = pd.DataFrame(filas)
    df.to_csv(SALIDA, index=False)
    print(df[["via", "tramo", "m2_licitacion", "longitud_tramo_m", "m2_v6", "m2_v6_con_incierto", "m2_v5",
              "error_v6_pct", "error_v5_pct", "error_v7_pct", "error_v8s_pct",
              "metodo_cruces"]].to_string(index=False))


if __name__ == "__main__":
    main()

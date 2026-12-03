"""Resumen ciudad: km medidos, m² por categoría (suma y DESDUPLICADO por unión de geometrías),
cobertura % por clase y vías con error. Lee data/resultados/{v7,v7_sinnombre}/*.json;
escribe data/resultados/_ciudad_resumen.json.
Prioridad al desduplicar (un m² cuenta una vez): medido > inferido > estimado > incierto > rechazado.
Uso: python scripts/resumen_ciudad.py [--carpetas v7 v7_sinnombre]"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import numpy as np  # noqa: E402
import shapely  # noqa: E402
from pyproj import Transformer  # noqa: E402
from shapely.geometry import shape  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from platinus import mapa, names  # noqa: E402

CATS = ("medido", "inferido", "estimado", "incierto", "rechazado")
_T = Transformer.from_crs(4326, 32612, always_xy=True)


def _utm(g):
    return shapely.transform(g, lambda c: np.column_stack(_T.transform(c[:, 0], c[:, 1])))


def _geoms(g) -> list:
    if not g:
        return []
    items = [f["geometry"] for f in g["features"]] if g.get("type") == "FeatureCollection" else [g]
    return [shape(x) for x in items if x]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--carpetas", nargs="+", default=["v7", "v7_sinnombre"])
    a = ap.parse_args()
    raiz = mapa._raiz()
    cola = {}
    try:
        cola = {
            names.normalize(n): (c, m)
            for n, c, m in json.loads((raiz / "_cola_ciudad.json").read_text("utf-8"))
        }
    except OSError:
        pass
    total_cola = defaultdict(float)
    for c, m in cola.values():
        total_cola[c] += m / 1000
    sumas = {c: 0.0 for c in CATS}
    partes = {c: [] for c in CATS}
    km_cl = defaultdict(float)
    n_cl = defaultdict(int)
    n_vias, km_med, errores = 0, 0.0, []
    por_carpeta: dict = {}
    for carpeta in a.carpetas:
        d = raiz / carpeta
        if not d.is_dir():
            continue
        pc = {"vias": 0, "m2": {c: 0.0 for c in CATS}}
        for f in sorted(d.glob("*.json")):
            if f.name.startswith("_"):
                continue
            try:
                res = json.loads(f.read_text(encoding="utf-8"))
                v = res["vialidades"][0]
                if not v.get("encontrada"):
                    continue
                m2 = v["m2_por_categoria"]
                gc = v.get("geometrias_categorias") or {}
            except (OSError, ValueError, KeyError, IndexError):
                continue
            n_vias += 1
            pc["vias"] += 1
            long_m = v.get("longitud_corredor_m") or 0.0
            km_med += long_m / 1000
            cl = cola.get(names.normalize(v.get("nombre_osm", "")), ("sin_clase", 0))[0]
            km_cl[cl] += cola.get(names.normalize(v.get("nombre_osm", "")), (0, 0))[1] / 1000
            n_cl[cl] += 1
            for c in CATS:
                sumas[c] += m2.get(c, 0.0) if c != "rechazado" else v.get("rechazado_m2", 0.0)
                pc["m2"][c] += m2.get(c, 0.0) if c != "rechazado" else v.get("rechazado_m2", 0.0)
                gs = _geoms(gc.get(c))
                if gs:
                    partes[c].append(unary_union([_utm(g) for g in gs]))
        por_carpeta[carpeta] = {"vias": pc["vias"], "m2": {k: round(x) for k, x in pc["m2"].items()}}
    dedup, ocupado = {}, shapely.Polygon()
    for c in CATS:
        u = unary_union(partes[c]) if partes[c] else shapely.Polygon()
        dedup[c] = round(u.difference(ocupado).area, 1)
        ocupado = unary_union([ocupado, u])
    for carpeta in a.carpetas:
        try:
            for r in csv.DictReader((raiz / carpeta / "_errores.csv").open(encoding="utf-8")):
                errores.append({"carpeta": carpeta, **r})
        except OSError:
            pass
    ult = {}
    for e in errores:
        ult[e["via"]] = e  # solo el último error por vía
    pendientes_error = [
        e for e in ult.values() if not (raiz / "v7" / f"{mapa._etiqueta(e['via'])}.json").exists()
    ]
    inv = {}
    try:
        inv = json.loads((raiz / "_inventario_ciudad.json").read_text("utf-8"))
    except OSError:
        pass
    km_red = (inv.get("nombradas_km") or 0) + (inv.get("sin_nombre_km") or 0)
    km_eje = sum(km_cl.values())
    est_rec = 0.0
    for f in (raiz / "v7_reciente").glob("*.json"):
        try:
            est_rec += json.loads(f.read_text("utf-8")).get("intervalo_m2", [0, 0])[1]
        except (OSError, ValueError, IndexError, AttributeError):
            pass
    sn_dir = raiz / "v7_sinnombre"
    out = {
        "m2_por_categoria": {c: round(x) for c, x in dedup.items()},
        "km_medidos": round(km_eje, 1),
        "km_red": round(km_red, 1),
        "cobertura_red_pct": round(100 * km_eje / km_red, 1) if km_red else None,
        "vias_con_nombre": por_carpeta.get("v7", {}).get("vias", 0),
        "vias_sin_nombre": por_carpeta.get("v7_sinnombre", {}).get("vias", 0) if sn_dir.is_dir() else 0,
        "estimado_reciente_m2": round(est_rec),
        "generado": datetime.now(UTC).isoformat(timespec="seconds"),
        "vias_medidas": n_vias,
        "km_medidos_corredor": round(km_med, 1),
        "m2_suma_por_categoria": {c: round(x) for c, x in sumas.items()},
        "m2_desduplicado_por_categoria": {c: round(x) for c, x in dedup.items()},
        "m2_desduplicado_asfalto_medido_inferido": round(dedup["medido"] + dedup["inferido"]),
        "m2_desduplicado_asfalto_con_estimado": round(
            dedup["medido"] + dedup["inferido"] + dedup["estimado"]
        ),
        "m2_doble_conteo_evitado": round(sum(sumas.values()) - sum(dedup.values())),
        "cobertura_por_clase": {
            c: {
                "vias_medidas": n_cl.get(c, 0),
                "km_ejes_medidos": round(km_cl.get(c, 0), 1),
                "km_ejes_clase": round(total_cola.get(c, 0), 1),
                "cobertura_pct": round(100 * km_cl.get(c, 0) / total_cola[c], 1)
                if total_cola.get(c)
                else None,
            }
            for c in ("troncal", "primaria", "secundaria", "terciaria", "residencial")
        },
        "cobertura_total_pct": round(100 * sum(km_cl.values()) / max(sum(total_cola.values()), 1e-9), 1),
        "por_carpeta": por_carpeta,
        "vias_con_error": [{"via": e["via"], "error": e["error"][:160]} for e in pendientes_error],
        "n_vias_con_error": len(pendientes_error),
        "nota": "desduplicado = unión, prioridad medido>inferido>estimado>incierto>rechazado",
    }
    (raiz / "_ciudad_resumen.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in out.items() if k != "vias_con_error"}, ensure_ascii=False)[:1800])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

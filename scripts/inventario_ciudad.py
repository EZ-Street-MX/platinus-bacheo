"""Inventario de vialidades de Hermosillo (índice OSM local, dentro de BBOX_CIUDAD).

Nombradas: clases vehiculares (ciudad.OSM, incl. *_link). Sin nombre: solo se reporta (residential,
unclassified, living_street y troncales); `service`/`track` NO son vía pública y se excluyen.
Escribe data/resultados/_inventario_ciudad.json y data/resultados/_cola_ciudad.json (orden de medición).
Uso: python scripts/inventario_ciudad.py"""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from shapely.geometry import LineString  # noqa: E402

from platinus import ciudad, config, geo, mapa, names  # noqa: E402


def km_sin_nombre(region) -> Counter:
    c: Counter = Counter()
    with closing(sqlite3.connect(config.RUTA_INDICE.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for tags, geom in db.execute("SELECT tags_json, geom_json FROM ways WHERE name IS NULL"):
            t = json.loads(tags)
            clase = ciudad.OSM.get(t.get("highway", "").removesuffix("_link"))
            if not clase:
                continue
            p = json.loads(geom)
            if len(p) < 2:
                continue
            ln = LineString(geo.a_utm([q["lon"] for q in p], [q["lat"] for q in p]))
            if ln.intersects(region):
                c[clase] += ln.intersection(region).length
    return c


def medidas_v7() -> set[str]:
    claves = set()
    for f in (mapa._raiz() / "v7").glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            for v in d["vialidades"]:
                if v.get("encontrada"):
                    claves.add(names.normalize(v["nombre_osm"]))
        except (OSError, ValueError, KeyError):
            pass
    return claves


def main() -> int:
    filas, _ = ciudad.catalogo()
    region = ciudad._zona(None)
    prio = medidas_v7()
    por_clase: dict[str, dict] = {c: {"vias": 0, "km": 0.0, "km_prioritarias": 0.0} for c in ciudad.CLASES}
    for f in filas:
        d = por_clase[f["clase"]]
        d["vias"] += 1
        d["km"] += f["longitud_ejes_m"] / 1000
        if f["id"] in prio:
            d["km_prioritarias"] += f["longitud_ejes_m"] / 1000
    sn = km_sin_nombre(region)
    tot = sum(d["km"] for d in por_clase.values())
    totp = sum(d["km_prioritarias"] for d in por_clase.values())
    out = {
        "nombradas_por_clase": {k: {a: round(b, 1) for a, b in v.items()} for k, v in por_clase.items()},
        "nombradas_km": round(tot, 1),
        "nombradas_vias": len(filas),
        "prioritarias_km": round(totp, 1),
        "prioritarias_pct_km_nombradas": round(100 * totp / tot, 2),
        "sin_nombre_km_por_clase": {k: round(v / 1000, 1) for k, v in sn.items()},
        "sin_nombre_km": round(sum(sn.values()) / 1000, 1),
        "nota": "km de ejes OSM (cada sentido de calzada doble cuenta aparte); service/track excluidos",
    }
    raiz = mapa._raiz()
    raiz.mkdir(parents=True, exist_ok=True)
    (raiz / "_inventario_ciudad.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    cola = sorted(filas, key=lambda f: (ciudad.CLASES.index(f["clase"]), -f["longitud_ejes_m"]))
    (raiz / "_cola_ciudad.json").write_text(
        json.dumps([[f["nombre"], f["clase"], f["longitud_ejes_m"]] for f in cola], ensure_ascii=False),
        encoding="utf-8",
    )
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

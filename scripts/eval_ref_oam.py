"""Evalúa motores contra la referencia independiente OAM (`ref_oam_independiente.geojson`) con el banco común.

Nivel segmentador (ventana OAM 400x400 m del banco; ámbito ventana y corredor 18 m de las vías OSM):
  anterior = segmentador clásico sin la corrección bimodal (SEG_K_BIMODAL_REF -> inf); v3 = actual;
  v4 = igual que v3 a este nivel (v4 solo cambia contexto.py: tramo largo ocluido).
Nivel producción (JSON de `platinus.unificada` "Periférico Sur", uno por motor):
  referencia recortada a un búfer de BUFER_M m del corredor producido (todas las categorías salvo estimado).
Variantes de referencia: estricta (dudosa excluida) y liberal (dudosa = calzada).

Uso: python -m scripts.eval_ref_oam --salida CSV [--uni motor=archivo.json ...]
"""

from __future__ import annotations

import argparse
import dataclasses
import json
from pathlib import Path

from shapely.geometry import shape
from shapely.ops import unary_union

REF = Path("docs/evaluacion/banco/ref_oam_independiente.geojson")
BUFER_M = 12.0


def variante(fc: dict, liberal: bool) -> dict:
    """Liberal: la clase dudosa pasa a calzada_segura (cota superior de positivos)."""
    fs = []
    for f in fc["features"]:
        c = f["properties"]["clase"]
        fs.append({**f, "properties": {"clase": "calzada_segura" if liberal and c == "dudosa" else c}})
    return {"type": "FeatureCollection", "features": fs}


def recortar(fc: dict, uni: dict, bufer_m: float = BUFER_M) -> dict:
    """Recorta la referencia (4326) al búfer (m, vía UTM) del corredor que el motor produjo."""
    from shapely.ops import transform as sh_t

    from platinus import geo
    from scripts import banco_comun as bc

    gc = (uni["vialidades"][0] if "vialidades" in uni else uni).get("geometrias_categorias", uni)
    gs = [shape(geo.geometria_plana(g)) for k, g in gc.items() if g and k != "estimado"]
    to_utm = lambda g: sh_t(lambda x, y, z=None: bc._T(x, y), g)  # noqa: E731
    cor = unary_union([to_utm(g).buffer(0) for g in gs]).buffer(bufer_m)
    inv = lambda g: sh_t(lambda x, y, z=None: bc._T_inv(x, y), g)  # noqa: E731
    fs = []
    for f in fc["features"]:
        g = to_utm(shape(f["geometry"])).buffer(0).intersection(cor)
        if not g.is_empty:
            fs.append({**f, "geometry": json.loads(json.dumps(inv(g).__geo_interface__))})
    return {"type": "FeatureCollection", "features": fs}


def main(argv=None) -> int:
    from platinus import config
    from scripts import banco_comun as bc

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ref", type=Path, default=REF)
    p.add_argument("--salida", type=Path, required=True)
    p.add_argument("--uni", nargs="*", default=[], help="motor=archivo.json (salida de platinus.unificada)")
    p.add_argument("--tmp", type=Path, default=Path("/tmp"))
    a = p.parse_args(argv)
    fc = json.loads(a.ref.read_text())
    vs = [v for v in bc.cargar_particion() if v.grupo == "oam"]
    filas = []
    k0 = config.SEG_K_BIMODAL_REF

    orig = bc.ref_geojson

    def en_corredor(v, ruta):
        r = orig(v, ruta)
        return None if r is None else dataclasses.replace(r, ambito="corredor")

    def correr(motor, nivel, f, ref_fc, ambitos=("ventana",)):
        for amb in ambitos:
            bc.ref_geojson = en_corredor if amb == "corredor" else orig
            for nom, lib in (("estricta", False), ("liberal", True)):
                t = a.tmp / "ref_tmp.geojson"
                t.write_text(json.dumps(variante(ref_fc, lib)))
                for r in bc.evaluar_metodo(f, vs, t):
                    if r["referencia"].startswith("geojson:"):
                        ref = f"ref_indep_{nom}" + ("_corredor18m" if amb == "corredor" else "")
                        filas.append({**r, "motor": motor, "nivel": nivel, "referencia": ref})

    for motor, k in (("anterior", 1e9), ("v3", k0), ("v4", k0)):
        config.SEG_K_BIMODAL_REF = k
        correr(motor, "segmentador", bc.metodo_clasico(), fc, ("ventana", "corredor"))
    config.SEG_K_BIMODAL_REF = k0
    for par in a.uni:
        motor, ruta = par.split("=", 1)
        uni = json.loads(Path(ruta).read_text())
        gc = uni["vialidades"][0]["geometrias_categorias"]
        t = a.tmp / "uni_tmp.json"
        t.write_text(json.dumps({"geometrias_categorias": gc}))
        correr(motor, "unificada", bc.metodo_geojson(t), recortar(fc, uni))
    bc.CAMPOS = list(bc.CAMPOS) + [c for c in ("motor", "nivel") if c not in bc.CAMPOS]
    bc.guardar(filas, a.salida)
    print(len(filas), "filas ->", a.salida)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

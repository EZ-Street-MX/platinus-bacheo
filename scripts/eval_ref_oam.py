"""Evalúa motores contra la referencia independiente OAM (`ref_oam_independiente.geojson`) con el banco común.

Nivel segmentador (ventana OAM 400x400 m del banco; ámbito ventana y corredor 18 m de las vías OSM):
  anterior = segmentador clásico sin la corrección bimodal (SEG_K_BIMODAL_REF -> inf); v3 = actual;
  v4 = igual que v3 a este nivel (v4 solo cambia contexto.py: tramo largo ocluido).
Nivel producción (JSON de `platinus.unificada` "Periférico Sur", uno por motor):
  referencia rasterizada en la misma ventana del banco para todos los motores.
Variantes de referencia: estricta (dudosa excluida) y liberal (dudosa = calzada).

Uso: python -m scripts.eval_ref_oam --salida CSV [--uni motor=archivo.json ...]
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import json
from pathlib import Path

import numpy as np

REF = Path("docs/evaluacion/banco/ref_oam_independiente.geojson")


def variante(fc: dict, liberal: bool) -> dict:
    """Liberal: la clase dudosa pasa a calzada_segura (cota superior de positivos)."""
    fs = []
    for f in fc["features"]:
        c = f["properties"]["clase"]
        fs.append({**f, "properties": {"clase": "calzada_segura" if liberal and c == "dudosa" else c}})
    return {"type": "FeatureCollection", "features": fs}


def evaluar_unificada(motor, metodo, referencias, ventanas):
    """Evalúa sobre la ventana fija; no requiere releer las ortofotos."""
    from scripts import banco_comun as bc

    filas = []
    for v in ventanas:
        clases, inferido = metodo(v)
        for nombre, ruta in referencias.items():
            ref = bc.ref_geojson(v, ruta)
            if ref is None:
                continue
            m = bc.metricas(clases, inferido, ref, np.ones(v.shape, bool))
            filas.append({
                "ventana": v.id, "calle": v.calle, "grupo": v.grupo, "particion": v.particion,
                **m, "motor": motor, "nivel": "unificada", "referencia": f"ref_indep_{nombre}_area_comun",
            })
    return filas


def main(argv=None) -> int:
    from platinus import config
    from scripts import banco_comun as bc

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ref", type=Path, default=REF)
    p.add_argument("--salida", type=Path, required=True)
    p.add_argument("--uni", nargs="*", default=[], help="motor=archivo.json (salida de platinus.unificada)")
    p.add_argument("--tmp", type=Path, default=Path("/tmp"))
    p.add_argument("--solo-unificada", action="store_true", help="evalúa JSON guardados sin releer ortos")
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

    if not a.solo_unificada:
        try:
            for motor, k in (("anterior", 1e9), ("v3", k0), ("v4", k0)):
                config.SEG_K_BIMODAL_REF = k
                correr(motor, "segmentador", bc.metodo_clasico(), fc, ("ventana", "corredor"))
        finally:
            config.SEG_K_BIMODAL_REF = k0
            bc.ref_geojson = orig
    pares = [par.split("=", 1) for par in a.uni]
    if not pares and a.solo_unificada:
        for motor in ("v4", "v5", "v6"):
            ruta = config.DATA_DIR / "resultados" / motor / "periferico-sur.json"
            if not ruta.is_file():
                p.error(f"falta {ruta}; proporciona los JSON guardados con --uni")
            pares.append((motor, ruta))
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=a.tmp) as temp:
        referencias = {}
        for nombre, liberal in (("estricta", False), ("liberal", True)):
            ruta_ref = Path(temp) / f"{nombre}.geojson"
            ruta_ref.write_text(json.dumps(variante(fc, liberal)), encoding="utf-8")
            referencias[nombre] = ruta_ref
        for motor, ruta in pares:
            uni = json.loads(Path(ruta).read_text(encoding="utf-8"))
            t = Path(temp) / "uni.json"
            t.write_text(json.dumps({"geometrias_categorias": uni["vialidades"][0]["geometrias_categorias"]}))
            filas.extend(evaluar_unificada(motor, bc.metodo_geojson(t), referencias, vs))
    if a.solo_unificada and a.salida.is_file():
        with a.salida.open(encoding="utf-8", newline="") as archivo:
            anteriores = list(csv.DictReader(archivo))
        campos_clave = ("motor", "nivel", "ventana", "referencia")
        nuevas = {tuple(f[k] for k in campos_clave) for f in filas}
        filas = [f for f in anteriores if tuple(f[k] for k in campos_clave) not in nuevas] + filas
    bc.CAMPOS = list(bc.CAMPOS) + [c for c in ("motor", "nivel") if c not in bc.CAMPOS]
    bc.guardar(filas, a.salida)
    print(len(filas), "filas ->", a.salida)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

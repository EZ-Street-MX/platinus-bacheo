"""Diagnóstico OFFLINE (sin token) del método v2 con fotos Mapillary (todos los años): dónde se pierde.
Usa meta_todos.json + detecciones en caché (data/recientes/calle/det) + miniaturas; no llama a la API.
`computed_rotation` NO está en meta_todos.json: se supone cabeceo 0 (sensibilidad ±5° para h).
Es un diagnóstico, no una medición. Uso (raíz): python scripts/diagnostico_mapillary.py [Vía ...]"""
from __future__ import annotations

import datetime
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
os.chdir(RAIZ)
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts" / "poc"), str(RAIZ / "scripts")]
os.environ.setdefault("MLY", "")
import calle_lote as cl  # noqa: E402
import calle_medir as cm  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from platinus import fuente_mapillary as fm  # noqa: E402

VIAS = ["Boulevard Kino", "Boulevard García Morales", "Avenida Doctor Paliza",
        "Boulevard Ignacio Salazar", "Calle 14 de Abril"]
DET = RAIZ / "data" / "recientes" / "calle" / "det"
ROT0 = [float(np.pi / 2), 0.0, 0.0]  # rotvec con R[2][2]=0 -> cabeceo 0
cm.luminancia = lambda im, rf: None  # sin red


def anio(im):
    return datetime.datetime.fromtimestamp(int(im["captured_at"]) / 1000, datetime.UTC).year


def cargar(via):
    slug = fm.slug(via)
    meta = json.loads((RAIZ / "data" / "mapillary" / slug / "meta_todos.json").read_text())
    th = RAIZ / "data" / "mapillary" / slug / "thumbs_todos"
    ims = []
    for im in meta["imagenes"]:
        if not (DET / f"{im['id']}.json").exists():
            continue
        p = th / f"{im['id']}.jpg"
        w, h = Image.open(p).size if p.exists() else (2048, 1536)
        ims.append({**im, "width": w, "height": h, "computed_rotation": ROT0})
    return meta["imagenes"], ims


def diagnosticar(via):
    todas, ims = cargar(via)
    ests = [{"s": s, "sen": sen, "x": x, "y": y, "ux": ux, "uy": uy, "imgs": ims}
            for s, x, y, ux, uy, sen in cl.estaciones(via)]
    st = Counter()
    por_anio = defaultdict(Counter)
    for im in todas:
        por_anio[anio(im)]["meta"] += 1
    proc = {}
    for im in ims:
        a = anio(im)
        por_anio[a]["con_det"] += 1
        r = cm.procesar_imagen(im)
        proc[im["id"]] = (im, r)
        fr = float(r["road"].mean())
        por_anio[a]["calzada>2%"] += fr > 0.02
        hs = cm.h_imagen(r)
        por_anio[a]["autos_validos"] += len(hs)
        por_anio[a]["fotos_con_auto"] += bool(hs)
    # altura por secuencia (pitch 0 y sensibilidad)
    seqh = defaultdict(list)
    for im, r in proc.values():
        seqh[im["sequence"]].extend(cm.h_imagen(r))
    sens = {}
    for dp in (-5, 0, 5):
        v = []
        for _, r in proc.values():
            v.extend(cm.h_imagen({**r, "pitch": r["pitch"] + dp}))
        sens[dp] = (round(float(np.median(v)), 2), len(v)) if v else (None, 0)
    hseq = {s: float(np.median(v)) for s, v in seqh.items() if len(v) >= 5}
    h_prop = [h for h in hseq.values()]
    # estaciones
    sel = [cm.elegir(e) for e in ests]
    st["estaciones"] = len(ests)
    st["con_foto_elegida"] = sum(bool(s) for s in sel)
    gl = [x for v in seqh.values() for x in v]
    hglob = float(np.median(gl)) if len(gl) >= 10 else 1.5
    for e, s in zip(ests, sel, strict=False):
        if not s:
            continue
        P, Q = [], []
        for c in s:
            im, r = proc[c[1]["id"]]
            h = hseq.get(im["sequence"], hglob)
            g = cm.L2U.transform(*im["computed_geometry"]["coordinates"])
            hd = np.radians(im["computed_compass_angle"])
            P.append(cl._puntos(r["road"], r, h, g[0], g[1], hd))
            Q.append(cl._puntos(r["isla"], r, h, g[0], g[1], hd))
        pts = np.vstack(P)
        st["con_puntos_calzada"] += len(pts) > 0
        res = cm.ancho_union(e, pts, np.vstack(Q)) if len(pts) else None
        st["con_ancho"] += res is not None
    cl.RECHAZOS.clear()
    filas, hg = cl.medir_estaciones(ests)  # pipeline real de calle_lote con los rechazos nuevos
    st["PIPELINE_tramos"] = len(cl.contrato(ests, filas)["features"])
    st["PIPELINE_rechazos"] = dict(cl.RECHAZOS)
    pct = [round(float(x), 2) for x in np.percentile(h_prop, [10, 50, 90])] if h_prop else None
    return por_anio, st, {"h_glob": round(hglob, 2), "autos": len(gl), "seq_con_h": len(hseq),
                          "seq": len(seqh), "h_seq_P10_50_90": pct, "sens_pitch": sens}


if __name__ == "__main__":
    for via in sys.argv[1:] or VIAS:
        pa, st, h = diagnosticar(via)
        print(f"== {via}")
        for a in sorted(pa):
            print("  ", a, dict(pa[a]))
        print("   estaciones:", dict(st))
        print("   altura:", h)

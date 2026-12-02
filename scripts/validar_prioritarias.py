"""Indicadores automáticos de consistencia para las vialidades prioritarias (issue #129).

Uso: python -m scripts.validar_prioritarias [--workers 3] [--solo-csv]
Consistencia interna, NO verdad de campo. Reanuda desde data/qa/validacion_prioritarias/*.json.
"""

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from shapely import from_wkb
from shapely.ops import unary_union

from platinus import validacion

CAMPOS = (
    "vialidad", "clase", "motivos", "longitud_m", "medido_m2", "inferido_m2", "estimado_m2", "incierto_m2",
    "frac_incierta", "m2_por_m", "m2m_esperado_min", "m2m_esperado_max", "p10_m", "p90_m",
    "razon_p90_p10", "frac_sin_medicion", "coherencia_calzadas", "sin_evidencia_2010",
    "n_pares_hojas", "dif_hojas_max_pct", "iou_hojas_min", "error",
)
SEG_M = 25.0
MIN_SOLAPE_M2 = 2000.0
MAX_PARES = 3


def _slug(nombre):
    return re.sub(r"\W+", "_", nombre.lower())


def _dir():
    from platinus import config

    d = config.DATA_DIR / "qa" / "validacion_prioritarias"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _util_hojas(nombre, zona, imgs):
    """Pares de hojas con solape sobre la zona: mide cada hoja sola y compara en el solape."""
    from platinus import medicion, raster
    from platinus.unificada import _a_utm

    for i in imgs:
        i["_h"] = from_wkb(i["huella"])
    pares = []
    for a in range(len(imgs)):
        for b in range(a + 1, len(imgs)):
            sol = imgs[a]["_h"].intersection(imgs[b]["_h"]).intersection(zona)
            if sol.area >= MIN_SOLAPE_M2:
                pares.append((sol.area, a, b, sol))
    pares = sorted(pares, key=lambda t: -t[0])[:MAX_PARES]
    medidas = {}

    def medir(k):
        if k not in medidas:
            im = imgs[k]
            meta = {k: im[k] for k in ("fuente", "licencia", "fecha")}
            orto = raster.abrir(Path(im["ruta"]), **meta)
            g = medicion.medir(nombre, orto)["geometrias_clases"]
            medidas[k] = unary_union([_a_utm(g.get("directo")), _a_utm(g.get("inferido"))])
        return medidas[k]

    out = []
    for _, a, b, sol in pares:
        try:
            out.append(validacion.consistencia_hojas(medir(a), medir(b), sol))
        except Exception as exc:  # noqa: BLE001
            out.append({"error": str(exc)[:80]})
    return out


def medir_via(nombre):
    """Indicadores de una vía; no lanza: los errores quedan en el campo `error`."""
    from platinus import area, ciudad, config, corridor, medicion, unificada
    from platinus.unificada import _a_utm

    ruta = _dir() / f"{_slug(nombre)}.json"
    if ruta.is_file():
        return json.loads(ruta.read_text(encoding="utf-8"))
    ind = {"vialidad": nombre}
    try:
        corr = corridor.identificar(nombre)
        zona, _ = medicion.zona_y_calzadas(corr)
        v = unificada.medir_vialidad(nombre, registrar_calibracion=False)["vialidades"][0]
        gc = v["geometrias_categorias"]
        util = unary_union([_a_utm(gc["medido"]), _a_utm(gc["inferido"])])
        m2 = v["m2_por_categoria"]
        total = sum(m2.values())
        largo = v["longitud_corredor_m"]
        ind.update({
            "longitud_m": largo, "medido_m2": m2["medido"], "inferido_m2": m2["inferido"],
            "estimado_m2": m2["estimado"], "incierto_m2": m2["incierto"], "total_clasificado_m2": total,
            "frac_incierta": round(m2["incierto"] / total, 4) if total else None,
            "m2_por_m": round((m2["medido"] + m2["inferido"] + m2["estimado"]) / largo, 2) if largo else None,
        })
        # ancho esperado por carriles OSM (rango), ponderado por largo de cada vía del corredor
        lo = hi = 0.0
        todos, calzadas = [], []
        cotas = {i: sa for i, _, sa in medicion.cotas_calzada(corr)}
        for via in corr.vias:
            doble = corr.sentidos[via.id] == corridor.SENT_AMBOS
            an = area.ancho_via(via.tags, doble, config.ANCHO_CARRIL_M, config.RANGO_ANCHO_CARRIL_M)
            lo += an.min_m * via.linea.length
            hi += an.max_m * via.linea.length
            w = validacion.anchos_locales(via.linea, util, cotas[via.id], SEG_M)
            todos += w
            if not doble:
                pos = [x for x in w if x > 0]
                calzadas.append((via.linea.length, float(np.mean(pos)) if pos else 0.0, an.nom_m))
        ind["m2m_esperado_min"], ind["m2m_esperado_max"] = round(lo / largo, 2), round(hi / largo, 2)
        ind.update(validacion.salto_ancho(todos))
        ind["coherencia_calzadas"] = validacion.coherencia_calzadas(calzadas)
        ind["sin_evidencia_2010"] = any("poca evidencia visible" in a for a in v["advertencias"])
        imgs = [
            i for i in ciudad.imagenes()
            if i["gsd_m"] <= config.gsd_max(i["fuente"]) and from_wkb(i["huella"]).intersection(zona).area > 0
        ]
        pares = _util_hojas(nombre, zona, imgs) if len(imgs) > 1 else []
        ok = [p for p in pares if p.get("dif_pct") is not None]
        ind["n_pares_hojas"] = len(ok)
        ind["dif_hojas_max_pct"] = max((abs(p["dif_pct"]) for p in ok), default=None)
        ind["iou_hojas_min"] = min((p["iou"] for p in ok if p["iou"] is not None), default=None)
    except Exception as exc:  # noqa: BLE001
        ind["error"] = f"{type(exc).__name__}: {exc}"[:120]
    clase, motivos = validacion.clasificar_via(ind)
    ind["clase"], ind["motivos"] = clase, "; ".join(motivos)
    if not ind.get("error"):
        ruta.write_text(json.dumps(ind, ensure_ascii=False), encoding="utf-8")
    return ind


def escribir_csv(filas, ruta):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(filas)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", type=Path, default=Path("docs/evaluacion/validacion_prioritarias.csv"))
    p.add_argument("--entrada", type=Path, default=Path("docs/evaluacion/prioritarias_inegi.csv"))
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args(argv)
    os.environ.setdefault("PLATINUS_AUTO_INEGI", "0")
    with a.entrada.open(encoding="utf-8", newline="") as f:
        nombres = [r["vialidad"] for r in csv.DictReader(f)]
    with ProcessPoolExecutor(a.workers) as ex:
        filas = list(ex.map(medir_via, nombres))
    escribir_csv(filas, a.csv)
    print(dict(Counter(f["clase"] for f in filas)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

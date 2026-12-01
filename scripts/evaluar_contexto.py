"""Evalúa recuperación de oclusiones sobre el banco sintético de PLATINUS."""

import argparse
import csv
import importlib
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio
from rasterio.features import rasterize

from platinus import correcciones, escenas, medicion, raster
from platinus.segmentacion import SegmentadorClasico


def _mascara(geometry, referencia):
    if geometry is None:
        return np.zeros(referencia.shape, dtype=bool)
    utm = correcciones._utm(geometry, {"Polygon", "MultiPolygon"})
    return rasterize([(utm, 1)], out_shape=referencia.shape, transform=referencia.transform) != 0


def metricas(verdad, oclusiones, directo, inferido, incierto, px_m2):
    total = directo | inferido
    real_oculta = verdad & (oclusiones != 0)
    n = np.count_nonzero
    area = lambda m: float(n(m) * px_m2)  # noqa: E731
    union = n(total | verdad)
    a_real, a_detectada = area(verdad), area(total)
    return {
        "verdad_m2": a_real,
        "directo_m2": area(directo),
        "inferido_m2": area(inferido),
        "total_m2": a_detectada,
        "incierto_m2": area(incierto),
        "oculto_real_m2": area(real_oculta),
        "tp_inferido_m2": area(inferido & real_oculta),
        "fp_inferido_m2": area(inferido & ~verdad),
        "fn_m2": area(verdad & ~total),
        "fn_oculto_m2": area(real_oculta & ~total),
        "interseccion_m2": area(total & verdad),
        "union_m2": area(total | verdad),
        "iou": float(n(total & verdad) / union) if union else None,
        "error_pct": 100 * (a_detectada - a_real) / a_real if a_real else None,
    }


def evaluar(escena, segmentador):
    orto = raster.abrir(escena.imagen, fuente="Escena sintética PLATINUS", licencia="Fixture")
    res = medicion.medir(escenas.NOMBRE, orto, segmentador, fetch=lambda _: escena.ejes_osm)
    clases = res.get("geometrias_clases", {})
    with rasterio.open(escena.verdad) as ref, rasterio.open(escena.oclusiones) as occ:
        directo = _mascara(
            clases.get("directo") if "directo" in clases else res.get("geometria_asfalto"), ref
        )
        inferido = _mascara(clases.get("inferido"), ref)
        incierto = _mascara(clases.get("incierto", clases.get("desconocido")), ref)
        return metricas(ref.read(1) != 0, occ.read(1), directo, inferido, incierto, escena.gsd_m**2)


def _agregado(filas):
    total = {k: sum(f[k] for f in filas) for k in filas[0] if k.endswith("_m2")}
    return total | {
        "iou": total["interseccion_m2"] / total["union_m2"],
        "error_pct": 100 * (total["total_m2"] - total["verdad_m2"]) / total["verdad_m2"],
    }


def escribir(filas, destino, *, semilla, gsd):
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=filas[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(filas)
    campos = (
        "verdad_m2",
        "directo_m2",
        "inferido_m2",
        "total_m2",
        "incierto_m2",
        "tp_inferido_m2",
        "fp_inferido_m2",
        "fn_m2",
        "iou",
        "error_pct",
    )
    titulos = (
        "Verdad",
        "Directo",
        "Inferido",
        "Total",
        "Incierto",
        "TP inferido",
        "FP inferido",
        "FN",
        "IoU",
        "Error %",
    )
    lineas = [
        "# Evaluación sintética de oclusiones",
        "",
        f"Semilla {semilla}; GSD {gsd:g} m; áreas en m² sobre la cuadrícula de verdad.",
        "El TP inferido exige calzada real y oclusión. El FP inferido queda fuera de la calzada.",
        "El FN es área real ausente del total. El agregado usa sumas de área y micro-IoU.",
        "",
        "| Modelo | Escena | " + " | ".join(titulos) + " |",
        "|---|---|" + "---:|" * len(titulos),
    ]
    for fila in filas:
        cifras = [f"{fila[k]:.3f}" if fila[k] is not None else "—" for k in campos]
        lineas.append(f"| {fila['modelo']} | {fila['escena']} | " + " | ".join(cifras) + " |")
    if not any("contextual" in f["modelo"] for f in filas):
        lineas += ["", "El contextual aún no estaba conectado; solo se evaluó el segmentador clásico."]
    lineas += ["", "Las cifras del banco sintético no acreditan precisión en campo."]
    destino.write_text("\n".join(lineas) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--semilla", type=int, default=67)
    parser.add_argument("--gsd", type=float, default=0.2)
    parser.add_argument("--salida", type=Path, default=Path("docs/evaluacion/contexto.md"))
    parser.add_argument("--contextual", help="fábrica explícita módulo:función, si está disponible")
    args = parser.parse_args()
    def base():  # línea base: segmentador clásico sin reconstrucción contextual
        seg = SegmentadorClasico()
        seg.contexto = False
        return seg

    variantes = {"clasico": base}
    if args.contextual:
        modulo, fabrica = args.contextual.split(":", 1)
        variantes["contextual"] = getattr(importlib.import_module(modulo), fabrica)
    elif importlib.util.find_spec("platinus.contexto"):
        variantes["contextual"] = SegmentadorClasico  # el contexto está activo por defecto en medicion
    with TemporaryDirectory() as temporal:
        banco = [
            escenas.generar(n, Path(temporal), semilla=args.semilla, gsd=args.gsd) for n in escenas.CASOS
        ]
        filas = []
        for nombre, fabrica in variantes.items():
            segmentador = fabrica()
            detalle = [{"modelo": nombre, "escena": e.nombre, **evaluar(e, segmentador)} for e in banco]
            filas += [*detalle, {"modelo": nombre, "escena": "Agregado", **_agregado(detalle)}]
        escribir(filas, args.salida, semilla=args.semilla, gsd=args.gsd)


if __name__ == "__main__":
    main()

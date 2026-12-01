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


def evaluar_multitemporal(semilla, gsd, destino):
    """Referencia con oclusor + otra fecha con otro oclusor (y desplazamiento conocido) → métricas."""
    filas = []
    seg = SegmentadorClasico()
    with TemporaryDirectory() as temporal:
        tmp = Path(temporal)
        otra = escenas.generar("vehiculos", tmp / "otra", semilla=semilla, gsd=gsd)
        for caso in ("follaje", "sombra_puente", "vehiculos"):
            ref = escenas.generar(caso, tmp / caso, semilla=semilla, gsd=gsd)
            orto_ref = raster.abrir(ref.imagen, fuente="Escena sintética", licencia="Fixture", fecha="T0")
            with rasterio.open(ref.verdad) as v, rasterio.open(ref.oclusiones) as occ:
                verdad, oculto, forma = v.read(1) != 0, occ.read(1), v
                for dx, dy in ((0.0, 0.0), (0.4, -0.3), (2.0, 0.0)):
                    p = tmp / f"{caso}_{dx}_{dy}.tif"
                    with rasterio.open(otra.imagen) as src:
                        datos, perfil, t = src.read(), src.profile, src.transform
                    perfil["transform"] = t * t.translation(dx / t.a, -dy / t.a)
                    with rasterio.open(p, "w", **perfil) as dst:
                        dst.write(datos)
                    orto_b = raster.abrir(p, fuente="Escena sintética", licencia="Fixture", fecha="T1")
                    for nombre, extras in (("una fecha", None), ("dos fechas", [orto_b])):
                        osm = ref.ejes_osm
                        r = medicion.medir(
                            escenas.NOMBRE, orto_ref, seg, fetch=lambda _, e=osm: e, ortos_adicionales=extras,
                        )  # fmt: skip
                        c = r["geometrias_clases"]
                        m = metricas(
                            verdad, oculto, _mascara(c["directo"], forma), _mascara(c["inferido"], forma),
                            _mascara(c["incierto"], forma), gsd**2,
                        )  # fmt: skip
                        filas.append({
                            "caso": caso, "desp_m": float(np.hypot(dx, dy)), "modo": nombre,
                            "recuperado_m2": r.get("recuperado_multitemporal_m2", 0.0),
                            "combinada": bool(r.get("fechas_multitemporal")), **m,
                        })  # fmt: skip
    lineas = [
        "", "## Multitemporal (sintético)", "",
        f"Semilla {semilla}; GSD {gsd:g} m. Segunda fecha: escena `vehiculos` (otros oclusores),",
        "desplazada (dx, dy) conocido. Verdad = máscara de la escena de referencia.",
        "Ambas fechas comparten semilla de ruido (con ruido independiente la fase no fija el registro",
        "en escenas sin textura). 'Fecha usada' = aportó píxeles; con 2 m de desplazamiento no se combina.",
        "El caso `vehiculos` repite los mismos oclusores en ambas fechas: nada que recuperar.",
        "No hay segunda fecha real disponible: son cifras sintéticas, no precisión de campo.",
        "",
        "| Caso | Desp. (m) | Modo | Fecha usada | Recuperado | Directo | Inferido | Incierto | Total "
        "| Error % | IoU |",
        "|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]  # fmt: skip
    for f in filas:
        lineas.append(
            f"| {f['caso']} | {f['desp_m']:.2f} | {f['modo']} | {'sí' if f['combinada'] else 'no'} | "
            f"{f['recuperado_m2']:.1f} | {f['directo_m2']:.1f} | {f['inferido_m2']:.1f} | "
            f"{f['incierto_m2']:.1f} | {f['total_m2']:.1f} | {f['error_pct']:.2f} | {f['iou']:.4f} |"
        )
    marca = "\n## Multitemporal (sintético)"
    previo = destino.read_text(encoding="utf-8") if destino.exists() else ""
    previo = previo.split(marca)[0].rstrip("\n") + "\n"
    destino.write_text(previo + "\n".join(lineas) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--semilla", type=int, default=67)
    parser.add_argument("--gsd", type=float, default=0.2)
    parser.add_argument("--salida", type=Path, default=Path("docs/evaluacion/contexto.md"))
    parser.add_argument("--contextual", help="fábrica explícita módulo:función, si está disponible")
    parser.add_argument("--multitemporal", action="store_true", help="solo añade la sección multitemporal")
    args = parser.parse_args()
    if args.multitemporal:
        return evaluar_multitemporal(args.semilla, args.gsd, args.salida)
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

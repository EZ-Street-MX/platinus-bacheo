"""Inventario y estimación de todas las vialidades nombradas del índice urbano."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import rasterio
from openpyxl import Workbook
from rasterio.warp import transform_bounds
from shapely import from_wkb, to_wkb
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from . import area, cache_medicion, config, correcciones, exclusiones, geo, medicion, names, raster

CLASES = ("troncal", "primaria", "secundaria", "terciaria", "residencial")
OSM = {
    "motorway": "troncal",
    "trunk": "troncal",
    "primary": "primaria",
    "secondary": "secundaria",
    "tertiary": "terciaria",
    "unclassified": "residencial",
    "residential": "residencial",
    "living_street": "residencial",
}
MATERIALES = (area.ASFALTO, area.CONCRETO, area.NO_CONFIRMADO)
_SIN_PAVIMENTO = {"unpaved", "dirt", "ground", "sand", "gravel", "fine_gravel", "earth", "grass", "mud"}


@lru_cache(maxsize=2)
def _leer(ruta, firma):
    grupos = defaultdict(list)
    with closing(sqlite3.connect(Path(ruta).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        meta = json.loads(db.execute("SELECT json FROM metadatos").fetchone()[0])
        for id_, nombre, tags, nodos, geojson in db.execute(
            "SELECT id, name, tags_json, nodes_json, geom_json FROM ways WHERE name IS NOT NULL ORDER BY id"
        ):
            tags, coords = json.loads(tags), json.loads(geojson)
            clase = OSM.get(tags.get("highway", "").removesuffix("_link"))
            clave = names.normalize(nombre)
            if clase and clave and len(coords) > 1:
                linea = LineString(geo.a_utm([c["lon"] for c in coords], [c["lat"] for c in coords]))
                grupos[clave].append(
                    (
                        linea,
                        clase,
                        {
                            "type": "way",
                            "id": id_,
                            "tags": tags,
                            "nodes": json.loads(nodos),
                            "geometry": coords,
                        },
                    )
                )
    return grupos, meta


def indice():
    ruta = config.RUTA_INDICE
    if not ruta.is_file():
        raise FileNotFoundError("Construye o selecciona un índice OSM local antes de calcular")
    return _leer(str(ruta), cache_medicion.firma(ruta))


def _zona(zona):
    if zona is None:
        s, w, n, e = config.BBOX_CIUDAD
        zona = {"type": "Polygon", "coordinates": [[(w, s), (e, s), (e, n), (w, n), (w, s)]]}
    return correcciones._utm(zona, {"Polygon", "MultiPolygon"})


def catalogo(clases=None, zona=None):
    grupos, meta = indice()
    region = _zona(zona)
    filas = []
    for clave, vias in grupos.items():
        longitudes = Counter()
        nombres = Counter()
        for linea, clase, way in vias:
            if not linea.intersects(region):
                continue
            largo = linea.intersection(region).length
            if largo > 0:
                longitudes[clase] += largo
                nombres[way["tags"]["name"]] += largo
        if not longitudes:
            continue
        clase = max(longitudes, key=lambda k: (longitudes[k], -CLASES.index(k)))
        if clases and clase not in clases:
            continue
        filas.append(
            {
                "id": clave,
                "nombre": nombres.most_common(1)[0][0],
                "clase": clase,
                "longitud_ejes_m": round(sum(longitudes.values()), 2),
            }
        )
    filas.sort(key=lambda v: (CLASES.index(v["clase"]), v["id"]))
    return filas, meta


def imagenes(carpeta: Path | None = None):
    carpeta = config.DATA_DIR / "ortofotos" if carpeta is None else carpeta
    registradas = []
    for meta in sorted(carpeta.glob("*.json")):
        ruta = meta.with_suffix(".tif")
        if not ruta.is_file():
            continue
        try:
            info = json.loads(meta.read_text(encoding="utf-8"))
            orto = raster.abrir(
                ruta, fuente=info["fuente"], licencia=info["licencia"], fecha=info.get("fecha")
            )
            with rasterio.open(ruta) as src:
                huella = box(*transform_bounds(src.crs, config.CRS_CALCULO, *src.bounds))
        except (ValueError, OSError, KeyError):
            continue
        registradas.append(
            {
                "ruta": str(ruta),
                "fuente": orto.fuente,
                "licencia": orto.licencia,
                "fecha": orto.fecha,
                "gsd_m": orto.gsd_m,
                "huella": to_wkb(huella, hex=True),
            }
        )
    return sorted(registradas, key=lambda x: x["gsd_m"])


def _poligonos(vias, region):
    por_material = defaultdict(list)
    for linea, _, way in vias:
        if not linea.intersects(region):
            continue
        tags = way["tags"]
        if tags.get("surface") in _SIN_PAVIMENTO:
            continue
        doble = tags.get("oneway") not in {"yes", "true", "1", "-1", "reverse"}
        ancho = area.ancho_via(tags, doble, config.ANCHO_CARRIL_M, config.RANGO_ANCHO_CARRIL_M).nom_m
        por_material[area.material_via(tags)].append(area.buffer_linea(linea, ancho).intersection(region))
    return {k: unary_union(v) for k, v in por_material.items()}


def _medida(fila, vias, huellas, superficie, region, modelo):
    errores = []
    for info, huella in huellas:
        if not superficie.intersects(huella):
            continue
        try:
            orto = raster.abrir(
                Path(info["ruta"]), fuente=info["fuente"], licencia=info["licencia"], fecha=info["fecha"]
            )
            orto = replace(orto, gsd_m=max(orto.gsd_m, .3))
            datos = {"elements": [v[2] for v in vias]}
            r = medicion.medir(
                fila["nombre"], orto, modelo, fetch=lambda _, datos=datos: datos, max_pixeles=4_000_000
            )
            if not r["cobertura_imagen_pct"]:
                errores.append("Sin píxeles de imagen válidos sobre el corredor")
                continue
            g = r.get("geometria_asfalto")
            g = correcciones._utm(g, {"Polygon", "MultiPolygon"}).intersection(region) if g else Polygon()
            return to_wkb(g, hex=True), {
                "fuente": r["fuente_imagen"],
                "fecha": r["fecha_imagen"],
                "cobertura_pct": r["cobertura_imagen_pct"],
                "modelo": r.get("modelo"),
            }
        except (ValueError, RuntimeError, OSError, LookupError) as exc:
            errores.append(str(exc)[:180])
    return None, {"error": "; ".join(errores)} if errores else None


def _calcular_bloque(tipo, filas, opciones, ortofoto):
    grupos, _ = indice()
    region = _zona(opciones["zona"])
    ortos = opciones["imagenes"]
    huellas = [(i, from_wkb(i["huella"])) for i in ortos]
    clave = (
        [v["id"] for v in filas],
        opciones["zona"],
        cache_medicion.firma(config.RUTA_INDICE),
        [[cache_medicion.firma_ortofoto(i["ruta"]), i["fuente"], i["licencia"], i["fecha"]] for i in ortos],
        medicion._firma_codigo(),
    )

    def calcular():
        modelo = medicion.crear_segmentador() if huellas else None
        partes = []
        local = exclusiones.indice_disponible(config.RUTA_INDICE)
        for fila in filas:
            vias = grupos[fila["id"]]
            por_material = _poligonos(vias, region)
            huella = unary_union(list(por_material.values()))
            if local and not huella.is_empty:
                retiro = unary_union(list(exclusiones.buscar_local(huella, config.RUTA_INDICE).values()))
                por_material = {k: g.difference(retiro) for k, g in por_material.items()}
            medida, info = _medida(fila, vias, huellas, huella, region, modelo) if huellas else (None, None)
            partes.append([fila, {k: to_wkb(g, hex=True) for k, g in por_material.items()}, medida, info])
        return partes

    partes = cache_medicion.ejecutar("ciudad-bloques-v2", clave, calcular)
    return {"vialidades_preparadas": len(partes)}, partes


def _deduplicar(geometrias):
    if not geometrias:
        return []
    arbol = STRtree(geometrias)
    areas = []
    for i, g in enumerate(geometrias):
        solapes = sorted(int(j) for j in arbol.query(g, predicate="intersects") if j < i)
        propia = g.difference(unary_union([geometrias[j] for j in solapes])) if solapes else g
        areas.append(propia)
    return areas


def _finalizar(tipo, parciales, bloques, opciones, ortofoto):
    partes = [c for bloque in bloques if bloque for c in bloque]
    por_material = [{k: from_wkb(v) for k, v in g.items()} for _, g, _, _ in partes]
    huellas = [unary_union(list(c.values())) for c in por_material]
    propias = _deduplicar(huellas)
    medida = _deduplicar([from_wkb(g) if g is not None else Polygon() for _, _, g, _ in partes])
    huella_img = unary_union([from_wkb(i["huella"]) for i in opciones["imagenes"]])
    filas = []
    for (fila, _, _, info), g, propia, med in zip(partes, por_material, propias, medida, strict=True):
        restantes = propia
        datos = {}
        for material in MATERIALES:
            pol = g.get(material)
            rec = restantes.intersection(pol) if pol is not None else Polygon()
            datos[f"{material}_m2"] = rec.area
            restantes = restantes.difference(rec)
        filas.append(
            fila
            | datos
            | {
                "rodamiento_modelado_m2": propia.area,
                "pavimento_confirmado_osm_m2": datos["asfalto_m2"] + datos["concreto_m2"],
                "modelo_en_huella_imagen_m2": propia.intersection(huella_img).area,
                "medido_asfalto_m2": med.area if info and "error" not in info else None,
                "imagen": info,
            }
        )
    totales = []
    for clase in (*CLASES, "total"):
        incluidas = [v for v in filas if clase == "total" or v["clase"] == clase]
        suma = {
            k: round(sum(v[k] for v in incluidas), 2)
            for k in (
                "longitud_ejes_m",
                "rodamiento_modelado_m2",
                "pavimento_confirmado_osm_m2",
                "asfalto_m2",
                "concreto_m2",
                "no_confirmado_m2",
                "modelo_en_huella_imagen_m2",
            )
        }
        medidas = [v["medido_asfalto_m2"] for v in incluidas if v["medido_asfalto_m2"] is not None]
        totales.append(
            {
                "clase": clase,
                "vialidades": len(incluidas),
                **suma,
                "medido_asfalto_m2": round(sum(medidas), 2) if medidas else None,
                "vialidades_medidas": len(medidas),
            }
        )
    return {
        "vialidades": filas,
        "totales": totales,
        "snapshot": opciones["snapshot"],
        "huellas_imagen": [geo.a_geojson(from_wkb(i["huella"])) for i in opciones["imagenes"]],
        "fallos_lote": [p["error"] for p in parciales if p.get("error")],
    }


def preparar(clases=None, zona=None, carpeta=None):
    filas, meta = catalogo(clases, zona)
    opciones = {"zona": zona, "snapshot": meta, "imagenes": imagenes(carpeta)}
    return [filas[i : i + 50] for i in range(0, len(filas), 50)], opciones


def excel(resultado):
    columnas = [
        ("longitud_ejes_m", "Longitud de ejes (m)"),
        ("rodamiento_modelado_m2", "Rodamiento modelado (m²)"),
        ("pavimento_confirmado_osm_m2", "Asfalto + concreto etiquetados en OSM (m²)"),
        ("no_confirmado_m2", "Material no confirmado en OSM (m²)"),
        ("modelo_en_huella_imagen_m2", "Rodamiento modelado dentro de huella de imagen (m²)"),
        ("medido_asfalto_m2", "Asfalto medido por imagen (m²)"),
    ]
    wb = Workbook()
    resumen = wb.active
    resumen.title = "Por clase"
    resumen.append(["Clase", "Vialidades", *[t for _, t in columnas]])
    for fila in resultado["totales"]:
        resumen.append([fila["clase"], fila["vialidades"], *[fila[k] for k, _ in columnas]])
    resumen.append(["Snapshot OSM", resultado["snapshot"].get("fecha_snapshot")])
    resumen.append(
        ["Estimación", "Anchos OSM o supuestos por carril. Medición de imagen en columna separada."]
    )
    for clase in CLASES:
        ws = wb.create_sheet(clase.capitalize())
        ws.append(
            ["Vialidad", *[t for _, t in columnas], "Fuente de imagen", "Fecha", "Cobertura de imagen (%)"]
        )
        for fila in (v for v in resultado["vialidades"] if v["clase"] == clase):
            i = fila["imagen"] or {}
            ws.append(
                [
                    fila["nombre"],
                    *[fila[k] for k, _ in columnas],
                    i.get("fuente"),
                    i.get("fecha"),
                    i.get("cobertura_pct"),
                ]
            )
            for c in ws[ws.max_row]:
                if isinstance(c.value, str):
                    c.data_type = "s"
        ws.freeze_panes = "B2"
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salida", type=Path)
    args = parser.parse_args()
    bloques, opciones = preparar()
    datos = [_calcular_bloque("ciudad", b, opciones, None) for b in bloques]
    resultado = _finalizar("ciudad", [x[0] for x in datos], [x[1] for x in datos], opciones, None)
    if args.salida:
        args.salida.write_text(json.dumps(resultado, ensure_ascii=False), encoding="utf-8")
        args.salida.with_suffix(".xlsx").write_bytes(excel(resultado))
    print(json.dumps(resultado["totales"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

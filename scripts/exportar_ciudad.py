"""Exporta las 51 vías prioritarias desde resultados locales a GeoPackage, KML y CSV."""

import argparse
import csv
import json
import math
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from shapely.ops import unary_union

from platinus import config, geo, kml, mapa, unificada
from platinus.prioritarias import PRIORITARIAS

COLORES = {
    "medido": "2e9e4f", "inferido": "f2c230", "estimado": "f08a24",
    "incierto": "8a8f98", "excluido": "d63a3a",
}
CAPAS = (
    "asfalto_2010", "incierto_causas", "ancho_fotos_2023", "cobertura_fotos", "cambio_sentinel2",
)
CAMPOS = (
    "vialidad", *(f"{k}_m2" for k in COLORES), "pct_incierto", "causa_dominante",
    "fuente_motor", "fecha_motor", "pct_cobertura_fotos_2023", "ancho_mediano_fotos_m",
    "ancho_mediano_2010_m", "fecha_fotos", "pct_tramos_posible_cambio",
    "fecha_s2_antes", "fecha_s2_despues",
)
ESQUEMA = {
    "vialidad": "str", "categoria": "str", "causa": "str", "confianza": "float",
    "fuente": "str", "fecha": "str", "fecha_antes": "str", "fecha_despues": "str",
    "area_m2": "float", "ancho_m": "float", "ancho_2010_m": "float",
    "n_fotos": "int", "con_foto": "int", "clase": "str", "detalle_json": "str",
}
_CAMBIO = {"posible_repavimentacion", "posible_ampliacion", "posible_obra_nueva"}


def _leer(carpeta, nombre, sufijo, extension):
    for variante in mapa.variantes(nombre):
        ruta = carpeta / f"{mapa._etiqueta(variante)}{sufijo}{extension}"
        if ruta.is_file():
            return json.loads(ruta.read_text(encoding="utf8"))
    return {}


def _features(dato):
    if not dato:
        return []
    if dato["type"] == "FeatureCollection":
        return dato["features"]
    if dato["type"] == "Feature":
        return [dato]
    return [{"geometry": dato, "properties": {}}]


def _fecha(valores):
    return " | ".join(sorted({x for x in valores if x and x not in {"n/d", "s/f"}})) or None


def _numero(valor):
    if type(valor) in (int, float) and math.isfinite(valor):
        return valor
    return None


def _ficha(nombre, geometria, info):
    datos = {**info, "vialidad": nombre, "fecha": info.get("fecha_mas_reciente") or info.get("fecha")}
    propiedades = {k: datos.get(k) for k in ESQUEMA}
    for k, tipo in ESQUEMA.items():
        if tipo in {"int", "float"}:
            valor = propiedades[k]
            propiedades[k] = int(valor) if isinstance(valor, bool) else _numero(valor)
    propiedades["detalle_json"] = json.dumps(datos, ensure_ascii=False, sort_keys=True)
    return {"geometry": geometria, "properties": propiedades}


def _extraer(nombre, origen, capas):
    fila = {"vialidad": nombre}
    dato = _leer(origen / "nuevo", nombre, "", ".json")
    vialidades = dato.get("vialidades", [])
    motor = next((v for v in vialidades if v.get("encontrada", True)), {})
    areas = motor.get("m2_por_categoria") or {}
    meta = motor.get("categorias_meta") or {}
    causas, asfalto, fechas, fuentes = {}, [], [], []
    for cat in COLORES:
        fila[f"{cat}_m2"] = _numero(areas.get(cat))
        if cat == "excluido" and fila["excluido_m2"] is None:
            fila["excluido_m2"] = _numero(motor.get("excluido_m2"))
        categoria = (motor.get("geometrias_categorias") or {}).get(cat)
        for f in _features(categoria):
            if not f.get("geometry"):
                continue
            geometria = unificada._a_utm(f["geometry"])
            info = {**meta.get(cat, {}), **(f.get("properties") or {}), "categoria": cat}
            info["area_m2"] = round(geometria.area, 2)
            ficha = _ficha(nombre, f["geometry"], info)
            capas["asfalto_2010"].append(ficha)
            if cat == "incierto" and info.get("causa"):
                capas["incierto_causas"].append(ficha)
                causas.setdefault(info["causa"], []).append(geometria)
            if cat in {"medido", "inferido"}:
                asfalto.append(geometria)
            if cat != "estimado":
                fechas.append(info.get("fecha"))
                fuentes.append(info.get("fuente"))
    sumables = [fila[f"{cat}_m2"] for cat in COLORES if cat != "excluido"]
    if all(v is not None for v in sumables) and sum(sumables) > 0:
        fila["pct_incierto"] = round(100 * fila["incierto_m2"] / sum(sumables), 2)
    if causas:
        fila["causa_dominante"] = max(sorted(causas), key=lambda c: unary_union(causas[c]).area)
    fila["fecha_motor"], fila["fuente_motor"] = _fecha(fechas), _fecha(fuentes)

    carpeta = origen / "mapillary"
    fotos = _features(_leer(carpeta, nombre, "", ".geojson"))
    cobertura = _features(_leer(carpeta, nombre, "_cobertura", ".geojson"))
    ancho_fotos, ancho_2010, fechas_fotos = [], [], []
    asfaltada = unary_union(asfalto)
    for f in fotos:
        if not f.get("geometry"):
            continue
        p = {**(f.get("properties") or {}), "fuente": "Mapillary"}
        ancho = _numero(p.get("ancho_m"))
        if ancho is not None and ancho > 0:
            ancho_fotos.append(ancho)
            if not asfaltada.is_empty:
                comparacion = mapa._ancho_motor(f, asfaltada, geo._IDA.transform)
                if comparacion:
                    p["ancho_2010_m"] = comparacion["ancho_motor_2010_m"]
                    ancho_2010.append(p["ancho_2010_m"])
        fechas_fotos.append(p.get("fecha_mas_reciente"))
        capas["ancho_fotos_2023"].append(_ficha(nombre, f["geometry"], p))
    observadas = []
    for f in cobertura:
        if not f.get("geometry"):
            continue
        p = {**(f.get("properties") or {}), "fuente": "Mapillary"}
        if isinstance(p.get("con_foto"), bool):
            observadas.append(p["con_foto"])
        fechas_fotos.append(p.get("fecha_mas_reciente"))
        capas["cobertura_fotos"].append(_ficha(nombre, f["geometry"], p))
    if observadas:
        fila["pct_cobertura_fotos_2023"] = round(100 * sum(observadas) / len(observadas), 2)
    fila["ancho_mediano_fotos_m"] = round(median(ancho_fotos), 2) if ancho_fotos else None
    fila["ancho_mediano_2010_m"] = round(median(ancho_2010), 2) if ancho_2010 else None
    fila["fecha_fotos"] = _fecha(fechas_fotos)

    clases, antes, despues = [], [], []
    for f in _features(_leer(origen / "sentinel2", nombre, "", ".geojson")):
        if not f.get("geometry"):
            continue
        p = {**(f.get("properties") or {}), "fuente": "Sentinel-2"}
        clases.append(p.get("clase"))
        antes.append(p.get("fecha_antes"))
        despues.append(p.get("fecha_despues"))
        capas["cambio_sentinel2"].append(_ficha(nombre, f["geometry"], p))
    con_datos = [c for c in clases if c in _CAMBIO or c == "sin_cambio"]
    if con_datos:
        n_cambio = sum(c in _CAMBIO for c in con_datos)
        fila["pct_tramos_posible_cambio"] = round(100 * n_cambio / len(con_datos), 2)
    fila["fecha_s2_antes"], fila["fecha_s2_despues"] = _fecha(antes), _fecha(despues)
    return fila


def _escribir_kml(ruta, capas):
    raiz = ET.Element("kml", xmlns=kml._NS)
    doc = ET.SubElement(raiz, "Document")
    kml._texto(doc, "name", "PLATINUS · Hermosillo")
    for categoria, rgb in COLORES.items():
        bgr = rgb[4:6] + rgb[2:4] + rgb[:2]
        estilo = ET.SubElement(doc, "Style", id=categoria)
        kml._texto(ET.SubElement(estilo, "LineStyle"), "color", f"ff{bgr}")
        kml._texto(ET.SubElement(estilo, "PolyStyle"), "color", f"80{bgr}")
        kml._texto(ET.SubElement(estilo, "IconStyle"), "color", f"ff{bgr}")
    for capa, fichas in capas.items():
        carpeta = ET.SubElement(doc, "Folder")
        kml._texto(carpeta, "name", capa)
        if capa == "incierto_causas":
            kml._texto(carpeta, "visibility", 0)
        for ficha in fichas:
            p = ficha["properties"]
            m = kml._marcador(carpeta, p["vialidad"])
            estilo = p["categoria"]
            if capa == "cobertura_fotos":
                estilo = {1: "medido", 0: "excluido"}.get(p["con_foto"], "incierto")
            if capa == "cambio_sentinel2" and p["clase"] in _CAMBIO:
                estilo = "estimado"
            kml._texto(m, "styleUrl", "#" + (estilo or "incierto"))
            kml._datos(m, p, tuple(k for k in p if p[k] is not None and k != "detalle_json"))
            g = ficha["geometry"]
            if g["type"] == "MultiLineString":
                multi = ET.SubElement(m, "MultiGeometry")
                for linea in g["coordinates"]:
                    kml._geometria(multi, {"type": "LineString", "coordinates": linea})
            else:
                kml._geometria(m, g)
    ET.ElementTree(raiz).write(ruta, xml_declaration=True, encoding="utf-8")


def exportar(origen, destino, resumen, vias=PRIORITARIAS):
    import fiona

    capas = {c: [] for c in CAPAS}
    filas = [_extraer(n, origen, capas) for n in vias]
    if not any(capas.values()):
        raise ValueError(f"Sin geometrías de las vías seleccionadas en {origen}")
    destino.mkdir(parents=True, exist_ok=True)
    resumen.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destino) as temporal:
        base = Path(temporal) / "platinus_hermosillo"
        for capa, fichas in capas.items():
            with fiona.open(
                base.with_suffix(".gpkg"), "w", driver="GPKG", layer=capa, crs="EPSG:4326",
                schema={"geometry": "Unknown", "properties": ESQUEMA},
            ) as salida:
                salida.writerecords(fichas)
        _escribir_kml(base.with_suffix(".kml"), capas)
        for artefacto in base.parent.iterdir():
            artefacto.replace(destino / artefacto.name)
    with resumen.open("w", encoding="utf8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=CAMPOS, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(filas)
    return {k: len(v) for k, v in capas.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--resultados", type=Path, default=config.DATA_DIR / "resultados")
    p.add_argument("--destino", type=Path, default=config.DATA_DIR / "exportes")
    p.add_argument("--resumen", type=Path, default=Path("docs/evaluacion/ciudad_resumen.csv"))
    a = p.parse_args()
    print(exportar(a.resultados, a.destino, a.resumen))


if __name__ == "__main__":
    main()

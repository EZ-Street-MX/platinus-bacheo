"""Exporta las 51 vías prioritarias desde resultados locales a GeoPackage, KML y CSV."""

import argparse
import csv
import hashlib
import json
import math
from concurrent.futures import ProcessPoolExecutor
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
    "fuente_motor", "fecha_motor", "inferior_m2_v7", "superior_m2_v5", "amplitud_pct",
    "incierto_causas_m2_json", "pct_cobertura_fotos_2023", "ancho_mediano_fotos_m",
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


def _medido_inferido(dato):
    c = ((dato.get("vialidades") or [{}])[0].get("m2_por_categoria")) or (dato.get("totales") or {}).get(
        "m2_por_categoria") or {}
    return (_numero(c.get("medido")) or 0) + (_numero(c.get("inferido")) or 0)


def _rango(fila, motor_dato, alto_dato):
    """Rango oficial: cota inferior = motor bajo (v7), superior = motor alto (v5); no es IC."""
    if not motor_dato or not alto_dato:
        return
    bajo, alto = _medido_inferido(motor_dato), _medido_inferido(alto_dato)
    lo, hi = min(bajo, alto), max(bajo, alto)
    fila["inferior_m2_v7"], fila["superior_m2_v5"] = round(lo), round(hi)
    fila["amplitud_pct"] = round(100 * (hi - lo) / hi, 1) if hi else None


def _extraer(nombre, origen, capas, motor="nuevo", alto="v5"):
    fila = {"vialidad": nombre}
    dato = _leer(origen / motor, nombre, "", ".json")
    _rango(fila, dato, _leer(origen / alto, nombre, "", ".json") if alto else {})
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
    causas_m2 = motor.get("incierto_causas_m2")
    fila["incierto_causas_m2_json"] = (
        json.dumps(causas_m2, ensure_ascii=False, sort_keys=True) if causas_m2 else None
    )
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


def exportar(origen, destino, resumen, vias=PRIORITARIAS, motor="nuevo", alto="v5"):
    import fiona

    capas = {c: [] for c in CAPAS}
    filas = [_extraer(n, origen, capas, motor, alto) for n in vias]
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


# --- Exportación de TODA la ciudad (incremental, por fuente y categoría) ---
FUENTES_CIUDAD = {
    "v7": ("v7", "via"),
    "v7_sinnombre": ("v7_sinnombre", "via"),
    "reciente_ciudad": ("reciente_ciudad", "celda"),
    "reciente_ciudad_2010_2017": ("reciente_ciudad_2010_2017", "celda"),
}
CATEGORIAS = ("medido", "inferido", "estimado", "incierto", "excluido")
CAMPOS_VIA = (
    "fuente", "vialidad", "km", *(f"{c}_m2" for c in CATEGORIAS), "km_sin_evidencia",
    "fuente_dato", "fecha", "celda_1km",
)
CAMPOS_CELDA = ("fuente", "celda_x_km", "celda_y_km", "n_vias", "km", *(f"{c}_m2" for c in CATEGORIAS))
ESQUEMA_CIUDAD = {
    "vialidad": "str", "categoria": "str", "fuente": "str", "fecha": "str",
    "causa": "str", "area_m2": "float",
}
_VERSION_CACHE = 1
_TOL_SIMPLIFICA = 5e-6  # ~0,5 m: solo visualización; los m² del CSV salen del motor


def _celda(lon, lat):
    x, y = geo._IDA.transform(lon, lat)
    return math.floor(x / 1000), math.floor(y / 1000)


def _simple(g):
    from shapely.geometry import mapping, shape

    s = shape(g)
    if s.geom_type != "Point":
        s = s.simplify(_TOL_SIMPLIFICA)
    return None if s.is_empty else mapping(s)


def _acumular(celdas, clave, categoria, area, km, via):
    c = celdas.setdefault(f"{clave[0]},{clave[1]}", {"km": 0.0, "vias": [], **{k: 0.0 for k in CATEGORIAS}})
    c["km"] += km
    if via not in c["vias"]:
        c["vias"].append(via)
    if categoria and area:
        c[categoria] += area


def _procesar_via(ruta, fuente):
    """Extrae filas, geometrías y aportes por celda de un JSON del motor (v7 / v7_sinnombre)."""
    dato = json.loads(Path(ruta).read_text(encoding="utf8"))
    vias, features, celdas = [], [], {}
    for v in dato.get("vialidades", []):
        if not v.get("encontrada", True):
            continue
        nombre = v.get("nombre_osm") or v.get("nombre_consultado") or Path(ruta).stem
        if fuente == "v7_sinnombre":
            nombre = (dato.get("sin_nombre") or {}).get("id") or Path(ruta).stem
        areas = v.get("m2_por_categoria") or {}
        meta = v.get("categorias_meta") or {}
        km = round((v.get("longitud_corredor_m") or 0) / 1000, 3)
        fila = {"fuente": fuente, "vialidad": nombre, "km": km}
        for c in CATEGORIAS:
            fila[f"{c}_m2"] = _numero(areas.get(c))
        if fila["excluido_m2"] is None:
            fila["excluido_m2"] = _numero(v.get("excluido_m2"))
        fila["km_sin_evidencia"] = None
        fila["fuente_dato"] = _fecha(m.get("fuente") for k, m in meta.items() if k != "estimado")
        fila["fecha"] = _fecha(m.get("fecha") for k, m in meta.items() if k != "estimado")
        puntos = [(v.get(k) or {}).get("coordinates") for k in ("inicio", "fin")]
        fila["celda_1km"] = None
        if all(puntos):
            cx, cy = _celda((puntos[0][0] + puntos[1][0]) / 2, (puntos[0][1] + puntos[1][1]) / 2)
            fila["celda_1km"] = f"{cx}_{cy}"
            _acumular(celdas, (cx, cy), None, 0, fila["km"], nombre)
            for c in CATEGORIAS:
                _acumular(celdas, (cx, cy), c, fila[f"{c}_m2"], 0, nombre)
        vias.append(fila)
        for cat in CATEGORIAS:
            for f in _features((v.get("geometrias_categorias") or {}).get(cat)):
                g = f.get("geometry") and _simple(f["geometry"])
                if g:
                    p = f.get("properties") or {}
                    features.append({"geometry": g, "properties": {
                        "vialidad": nombre, "categoria": cat, "fuente": fuente,
                        "fecha": (meta.get(cat) or {}).get("fecha"), "causa": p.get("causa"),
                        "area_m2": _numero(p.get("area_m2")),
                    }})
    return {"vias": vias, "features": features, "celdas": celdas}


def _procesar_celda(ruta, fuente):
    """Extrae un geojson de estimado reciente: con área = estimado; sin evidencia = incierto."""
    vias, features, celdas = {}, [], {}
    for f in _features(json.loads(Path(ruta).read_text(encoding="utf8"))):
        if not f.get("geometry"):
            continue
        p = f.get("properties") or {}
        nombre = p.get("nombre") or f"way_{p.get('way_id')}"
        area = _numero(p.get("area_m2"))
        cat = "estimado" if area is not None else "incierto"
        km = (_numero(p.get("largo_m")) or 0) * (_numero(p.get("frac_en_zona")) or 1) / 1000
        g = _simple(f["geometry"])
        if not g:
            continue
        lon, lat = (g["coordinates"][0] if g["type"] == "LineString" else g["coordinates"][0][0])[:2]
        cx, cy = _celda(lon, lat)
        v = vias.setdefault(nombre, {
            "fuente": fuente, "vialidad": nombre, "km": 0.0, **{f"{c}_m2": None for c in CATEGORIAS},
            "km_sin_evidencia": 0.0, "fuente_dato": p.get("fuente"), "fecha": p.get("fecha"),
            "celda_1km": f"{cx}_{cy}",
        })
        v["km"] = round(v["km"] + km, 3)
        if cat == "estimado":
            v["estimado_m2"] = round((v["estimado_m2"] or 0) + area, 2)
        else:
            v["km_sin_evidencia"] = round(v["km_sin_evidencia"] + km, 3)
        _acumular(celdas, (cx, cy), cat, area, km, nombre)
        features.append({"geometry": g, "properties": {
            "vialidad": nombre, "categoria": cat, "fuente": fuente, "fecha": p.get("fecha"),
            "causa": p.get("estado"), "area_m2": area,
        }})
    return {"vias": list(vias.values()), "features": features, "celdas": celdas}


def _trabajo(args):
    ruta, fuente, tipo, cache = args
    resultado = (_procesar_via if tipo == "via" else _procesar_celda)(ruta, fuente)
    estado = Path(ruta).stat()
    resultado["clave"] = [_VERSION_CACHE, estado.st_mtime_ns, estado.st_size]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(resultado, ensure_ascii=False), encoding="utf8")
    return cache.stem, resultado


def _archivos(carpeta, tipo):
    patron = "celda_*.geojson" if tipo == "celda" else "*.json"
    return sorted(r for r in carpeta.glob(patron) if not r.name.startswith("_"))


def _cargar_fuente(origen, cache_dir, fuente, procesos):
    """Devuelve (resultados, huella). Solo reprocesa archivos nuevos o modificados."""
    carpeta, tipo = FUENTES_CIUDAD[fuente]
    resultados, pendientes, huella = [], [], hashlib.sha1()
    for ruta in _archivos(origen / carpeta, tipo):
        e = ruta.stat()
        clave = [_VERSION_CACHE, e.st_mtime_ns, e.st_size]
        huella.update(f"{ruta.name}{clave}".encode())
        cache = cache_dir / fuente / f"{ruta.stem}.json"
        previo = None
        if cache.is_file():
            try:
                previo = json.loads(cache.read_text(encoding="utf8"))
            except ValueError:
                previo = None
        if previo and previo.get("clave") == clave:
            resultados.append(previo)
        else:
            pendientes.append((ruta, fuente, tipo, cache))
    if pendientes:
        if procesos > 1 and len(pendientes) > 4:
            with ProcessPoolExecutor(procesos) as ex:
                resultados += [r for _, r in ex.map(_trabajo, pendientes, chunksize=8)]
        else:
            resultados += [_trabajo(a)[1] for a in pendientes]
    return resultados, huella.hexdigest()


def _kml_fuente(ruta, fuente, features):
    raiz = ET.Element("kml", xmlns=kml._NS)
    doc = ET.SubElement(raiz, "Document")
    kml._texto(doc, "name", f"PLATINUS · {fuente}")
    kml._texto(doc, "description", "Solo visualización. El estimado NO es medición ni se suma al medido.")
    for cat in CATEGORIAS:
        rgb = COLORES[cat]
        bgr = rgb[4:6] + rgb[2:4] + rgb[:2]
        estilo = ET.SubElement(doc, "Style", id=cat)
        kml._texto(ET.SubElement(estilo, "LineStyle"), "color", f"ff{bgr}")
        kml._texto(ET.SubElement(estilo, "PolyStyle"), "color", f"80{bgr}")
    for cat in CATEGORIAS:
        carpeta = ET.SubElement(doc, "Folder")
        kml._texto(carpeta, "name", cat)
        kml._texto(carpeta, "visibility", int(cat in {"medido", "inferido"}))
        for f in features[cat]:
            p = f["properties"]
            m = kml._marcador(carpeta, p["vialidad"])
            kml._texto(m, "styleUrl", "#" + cat)
            kml._datos(m, p, tuple(k for k in p if p[k] is not None))
            g = f["geometry"]
            if g["type"] == "MultiLineString":
                multi = ET.SubElement(m, "MultiGeometry")
                for linea in g["coordinates"]:
                    kml._geometria(multi, {"type": "LineString", "coordinates": linea})
            else:
                kml._geometria(m, g)
    ET.ElementTree(raiz).write(ruta, xml_declaration=True, encoding="utf-8")


def _escribir_fuente(destino, fuente, resultados):
    import fiona

    features = {c: [] for c in CATEGORIAS}
    for r in resultados:
        for f in r["features"]:
            features[f["properties"]["categoria"]].append(f)
    with TemporaryDirectory(dir=destino) as tmp:
        temporal = Path(tmp) / f"{fuente}.gpkg"
        for cat, fichas in features.items():
            if not fichas:
                continue
            with fiona.open(
                temporal, "w", driver="GPKG", layer=f"{fuente}_{cat}", crs="EPSG:4326",
                schema={"geometry": "Unknown", "properties": ESQUEMA_CIUDAD},
            ) as salida:
                salida.writerecords(fichas)
        _kml_fuente(Path(tmp) / f"{fuente}.kml", fuente, features)
        for a in Path(tmp).iterdir():
            a.replace(destino / a.name)
    return {c: len(v) for c, v in features.items()}


def exportar_toda(origen, destino, fuentes=tuple(FUENTES_CIUDAD), procesos=2):
    """GPKG/KML por fuente (capa por categoría), CSV por vía y totales por celda de 1 km.

    Incremental: caché por archivo en `destino/_cache` y huella por fuente; si nada cambió no reescribe.
    No hay polígonos de colonias en el repositorio: los totales usan celdas de 1 km (UTM 12N).
    """
    destino.mkdir(parents=True, exist_ok=True)
    manifiesto_ruta = destino / "_manifiesto.json"
    try:
        manifiesto = json.loads(manifiesto_ruta.read_text(encoding="utf8"))
    except (OSError, ValueError):
        manifiesto = {}
    informe, totales = {}, {}
    for fuente in fuentes:
        if not (origen / FUENTES_CIUDAD[fuente][0]).is_dir():
            informe[fuente] = "sin carpeta"
            continue
        resultados, huella = _cargar_fuente(origen, destino / "_cache", fuente, procesos)
        salidas = [destino / f"{fuente}.gpkg", destino / f"{fuente}.kml", destino / f"vias_{fuente}.csv"]
        if manifiesto.get(fuente) == huella and all(s.is_file() for s in salidas):
            informe[fuente] = "sin cambios"
        else:
            informe[fuente] = _escribir_fuente(destino, fuente, resultados)
            filas = sorted((v for r in resultados for v in r["vias"]), key=lambda v: str(v["vialidad"]))
            with salidas[2].open("w", encoding="utf8", newline="") as a:
                w = csv.DictWriter(a, fieldnames=CAMPOS_VIA, lineterminator="\n")
                w.writeheader()
                w.writerows(filas)
            manifiesto[fuente] = huella
        for r in resultados:
            for clave, c in r["celdas"].items():
                vacio = {"km": 0.0, "vias": set(), **{k: 0.0 for k in CATEGORIAS}}
                t = totales.setdefault((fuente, clave), vacio)
                t["km"] += c["km"]
                t["vias"].update(c["vias"])
                for k in CATEGORIAS:
                    t[k] += c[k]
    if totales:
        with (destino / "totales_celda_1km.csv").open("w", encoding="utf8", newline="") as a:
            w = csv.DictWriter(a, fieldnames=CAMPOS_CELDA, lineterminator="\n")
            w.writeheader()
            for (fuente, clave), t in sorted(totales.items()):
                x, y = clave.split(",")
                w.writerow({
                    "fuente": fuente, "celda_x_km": x, "celda_y_km": y, "n_vias": len(t["vias"]),
                    "km": round(t["km"], 3), **{f"{k}_m2": round(t[k], 2) for k in CATEGORIAS},
                })
    manifiesto_ruta.write_text(json.dumps(manifiesto), encoding="utf8")
    return informe


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--resultados", type=Path, default=config.DATA_DIR / "resultados")
    p.add_argument("--destino", type=Path, default=config.DATA_DIR / "exportes")
    p.add_argument("--resumen", type=Path, default=Path("docs/evaluacion/ciudad_resumen.csv"))
    p.add_argument("--ciudad", action="store_true", help="opcional: toda la ciudad")
    p.add_argument("--motor", default="v7", help="carpeta del motor = cota inferior (defecto v7)")
    p.add_argument("--alto", default="v5", help="carpeta del motor de cota superior (defecto v5)")
    p.add_argument("--procesos", type=int, default=2)
    a = p.parse_args()
    if a.ciudad:
        por_defecto = config.DATA_DIR / "exportes"
        destino = a.destino if a.destino != por_defecto else por_defecto / "ciudad"
        print(exportar_toda(a.resultados, destino, procesos=a.procesos))
        return
    print(exportar(a.resultados, a.destino, a.resumen, motor=a.motor, alto=a.alto))


if __name__ == "__main__":
    main()

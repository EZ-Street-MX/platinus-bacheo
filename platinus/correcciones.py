"""Correcciones ordenadas de superficies viales en UTM 12N."""

from collections import defaultdict
from math import hypot

import numpy as np
from pyproj import Transformer
from shapely import GEOSException, get_coordinates, transform
from shapely.geometry import Polygon, shape
from shapely.ops import unary_union

from . import config, geo

PROYECCION = Transformer.from_crs(config.CRS_GEO, config.CRS_CALCULO, always_xy=True)
CLASES = ("asfalto", "concreto", "no_confirmado")
CAMPOS = ("neta_asfalto_m2", "concreto_m2", "no_confirmado_m2")
GEOMETRIAS = ("geometria", "geometria_concreto", "geometria_no_confirmado")


def _utm(json, tipos):
    if not json or json.get("type") not in tipos:
        raise ValueError("Tipo de geometría incorrecto para la operación")
    try:
        g = shape(json)
        puntos = get_coordinates(g)
    except (ValueError, TypeError, KeyError, IndexError, GEOSException) as e:
        raise ValueError("Geometría GeoJSON inválida") from e
    if not (
        0 < len(puntos) <= 100_000
        and g.is_valid
        and (abs(puntos[:, 0]) <= 180).all()
        and (abs(puntos[:, 1]) <= 90).all()
    ):
        raise ValueError("Coordenadas inválidas o demasiados vértices")
    return transform(g, lambda xy: np.column_stack(PROYECCION.transform(xy[:, 0], xy[:, 1])))


def _corte(poligonos, inicio, fin, punto, extremo):
    a = _utm(inicio, {"Point"}) if extremo == "fin" else _utm(fin, {"Point"})
    b = _utm(fin, {"Point"}) if extremo == "fin" else _utm(inicio, {"Point"})
    p = _utm(punto, {"Point"})
    dx, dy = b.x - a.x, b.y - a.y
    norma = hypot(dx, dy)
    if not norma:
        raise ValueError("Se necesitan extremos distintos para recortar")
    dx, dy = dx / norma, dy / norma
    esquinas = [c for g in poligonos if not g.is_empty for c in (g.bounds[:2], g.bounds[2:])]
    tamaño = 2 * max([1, *(hypot(x - p.x, y - p.y) for x, y in esquinas)])
    q = (p.x - dy * tamaño, p.y + dx * tamaño)
    r = (p.x + dy * tamaño, p.y - dx * tamaño)
    return Polygon([q, r, (r[0] - dx * tamaño, r[1] - dy * tamaño), (q[0] - dx * tamaño, q[1] - dy * tamaño)])


def aplicar(resultado: dict, operaciones: list[dict]) -> dict:
    """Recalcula superficies en UTM y conserva la atribución original de la primera vialidad."""
    medicion = resultado.get("tipo") == "medicion_imagen"
    agrupadas = defaultdict(list)
    for op in operaciones:
        agrupadas[op["vialidad"]].append(op)
    if not agrupadas:
        return resultado
    vialidades = []
    ocupado = Polygon()
    for v in resultado["vialidades"]:
        nombre = v["nombre_consultado"]
        cambios = agrupadas.pop(nombre, [])
        origen = (
            v.get("geometrias_clases", {})
            if medicion
            else dict(zip(CLASES, (v.get(k) for k in GEOMETRIAS), strict=True))
        )
        geometrias = {
            k: _utm(g, {"Polygon", "MultiPolygon"}) if g else Polygon()
            for k, g in origen.items()
            if k in CLASES
        }
        # Una versión cartográfica anterior puede carecer de la geometría de concreto.
        if cambios and v.get("concreto_m2") and not origen.get("concreto"):
            raise ValueError("Vuelve a calcular la vialidad para obtener los polígonos editables")
        original = {k: geometrias.get(k, Polygon()) for k in CLASES}
        corregidas = original.copy()
        inicio, fin = v.get("inicio"), v.get("fin")
        for op in cambios:
            tipo, g = op["tipo"], op["geometria"]
            if tipo == "limite":
                extremo = op["extremo"]
                corte = _corte(corregidas.values(), inicio, fin, g, extremo)
                corregidas = {k: geo.solo_poligonos(p.intersection(corte)) for k, p in corregidas.items()}
                inicio, fin = (g, fin) if extremo == "inicio" else (inicio, g)
                continue
            if tipo == "tramo":
                linea = _utm(g, {"LineString"})
                poligono = linea.buffer(op["ancho_m"] / 2, cap_style="flat")
                if not inicio:
                    inicio = {"type": "Point", "coordinates": g["coordinates"][0]}
                if not fin:
                    fin = {"type": "Point", "coordinates": g["coordinates"][-1]}
            else:
                poligono = _utm(g, {"Polygon", "MultiPolygon"})
            for k, p in corregidas.items():
                if tipo != "eliminar" and k == op["clase"]:
                    corregidas[k] = p.union(poligono)
                else:
                    corregidas[k] = geo.solo_poligonos(p.difference(poligono))
        # La geometría automática ya tiene la deduplicación de su propio análisis.
        for k, p in corregidas.items():
            corregidas[k] = geo.solo_poligonos(p.difference(ocupado))
        ocupado = ocupado.union(unary_union(list(corregidas.values())))
        if not cambios and all(original[k].equals(g) for k, g in corregidas.items()):
            vialidades.append(v)
            continue
        campos = ("asfalto_m2", *CAMPOS[1:]) if medicion else CAMPOS
        antes = sum(v.get(campo, 0) for campo in campos[:2])
        valores = {k: round(g.area, 2) for k, g in corregidas.items()}
        despues = valores["asfalto"] + valores["concreto"]
        salida = {
            **v,
            **dict(zip(campos, valores.values(), strict=True)),
            "inicio": inicio,
            "fin": fin,
            "correccion_superficie": {
                "fuente": "manual",
                "automatico_m2": antes,
                "corregido_m2": round(despues, 2),
                "delta_pct": round(100 * (despues - antes) / antes, 2) if antes else None,
            },
        }
        exportadas = {k: geo.a_geojson(g) for k, g in corregidas.items()}
        if medicion:
            if cambios and v.get("error"):
                salida.pop("error", None)
                salida["nombre_osm"] = nombre
                salida["advertencias"] = ["Superficie definida manualmente sin medición."]
            salida["geometrias_clases"] = origen | exportadas
            salida["geometria_asfalto"] = exportadas["asfalto"]
        else:
            salida.update(zip(GEOMETRIAS, exportadas.values(), strict=True))
            if not v.get("encontrada") and cambios:
                salida.update(
                    encontrada=True,
                    nombre_osm=nombre,
                    segmentos=[],
                    longitud_corredor_m=0,
                    compartida_m2=0,
                    excluidas_m2={"total": 0},
                    cruce_inicial="",
                    cruce_final="",
                    rango_neta_m2=[0, 0],
                    rango_no_confirmado_m2=[0, 0],
                    advertencias=[],
                )
            salida["geometria_bruta"] = geo.a_geojson(unary_union(list(corregidas.values())))
            salida["superficie_bruta_m2"] = round(sum(valores.values()), 2) + salida.get("compartida_m2", 0)
        vialidades.append(salida)
    if agrupadas:
        raise ValueError("Hay operaciones para una vialidad que no pertenece al resultado")
    salida = resultado | {"vialidades": vialidades}
    if not medicion:
        from .pipeline import _totales

        salida["totales"] = _totales(vialidades)
    return salida

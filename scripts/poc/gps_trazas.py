"""Ensayo de ancho circulable con geometría OSM y GPX públicos. Ejecutar desde el repo."""

import argparse
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import numpy as np
from shapely.geometry import Point

from platinus import corridor, geo, hibrido

API = "https://api.openstreetmap.org/api/0.6"
PERIFERICO = (-110.9564, 29.0355, -110.9502, 29.0403)
CACHE = Path("data/poc/gps")


def descargar(cliente, archivo, recurso, **params):
    if not archivo.is_file():
        time.sleep(1)
        respuesta = cliente.get(f"{API}/{recurso}", params=params)
        respuesta.raise_for_status()
        archivo.write_bytes(respuesta.content)
    return ET.parse(archivo).getroot()


def mapa_local(raiz):
    nodos = {n.get("id"): n for n in raiz.findall("node")}
    ways = []
    for w in raiz.findall("way"):
        ids = [n.get("ref") for n in w.findall("nd")]
        if not all(i in nodos for i in ids):
            continue
        ways.append({
            "type": "way", "id": int(w.get("id")), "nodes": [int(i) for i in ids],
            "tags": {t.get("k"): t.get("v") for t in w.findall("tag")},
            "geometry": [{k: float(nodos[i].get(k)) for k in ("lon", "lat")} for i in ids],
        })
    return {"elements": ways}


def cajas(calzadas, paso=0.02):
    coords = [geo.punto_a_wgs84(*p) for c in calzadas for p in c.linea.coords]
    xs, ys = zip(*coords, strict=True)
    oeste, sur = min(xs) - 0.0003, min(ys) - 0.0003
    for lon in np.arange(oeste, max(xs) + 0.0003, paso):
        for lat in np.arange(sur, max(ys) + 0.0003, paso):
            yield (lon, lat, lon + paso, lat + paso)


def segmentos(cliente, prefijo, bboxes):
    vistos = set()
    for i, bbox in enumerate(bboxes):
        for pagina in range(200):
            raiz = descargar(
                cliente, CACHE / f"{prefijo}-{i}-{pagina:03}.gpx", "trackpoints",
                bbox=",".join(f"{v:.7f}" for v in bbox), page=pagina,
            )
            grupos = raiz.findall(".//{*}trkseg")
            if not grupos:
                break
            for grupo in grupos:
                puntos = [tuple(float(p.get(k)) for k in ("lon", "lat")) for p in grupo.findall("{*}trkpt")]
                clave = tuple(puntos)
                if puntos and clave not in vistos:
                    vistos.add(clave)
                    yield np.asarray(geo.a_utm(*zip(*puntos, strict=True)))
        else:
            raise RuntimeError(f"límite de paginación en caja {i}")


def asociar(calzadas, xy, rumbo):
    punto = Point(xy)
    candidatos = []
    for c in calzadas:
        linea = c.linea
        distancia = linea.distance(punto)
        if distancia > 20:
            continue
        estacion = linea.project(punto)
        antes = np.array(linea.interpolate(max(0, estacion - 2)).coords[0])
        despues = np.array(linea.interpolate(min(linea.length, estacion + 2)).coords[0])
        tangent = despues - antes
        tangent /= np.linalg.norm(tangent)
        alineacion = rumbo @ tangent
        if c.sentido == corridor.SENT_BA:
            alineacion = -alineacion
        elif c.sentido != corridor.SENT_AB:
            alineacion = abs(alineacion)
        if alineacion >= math.cos(math.radians(30)):
            eje = np.array(linea.interpolate(estacion).coords[0])
            lateral = np.array([-tangent[1], tangent[0]]) @ (xy - eje)
            candidatos.append((distancia, c.id, estacion, lateral))
    candidatos.sort()
    if not candidatos or (len(candidatos) > 1 and candidatos[1][0] - candidatos[0][0] < 2):
        return None
    _, cid, estacion, lateral = candidatos[0]
    return cid, estacion, lateral


def resumen(calzadas, trazas):
    ventanas = defaultdict(list)
    total = admisibles = 0
    for traza in trazas:
        total += len(traza)
        for a, b in zip(traza, traza[1:]):
            delta = b - a
            distancia = np.linalg.norm(delta)
            if not 5 <= distancia <= 100:
                continue
            admisibles += 1
            ubicacion = asociar(calzadas, a, delta / distancia)
            if ubicacion:
                cid, s, lateral = ubicacion
                ventanas[cid, int(s // 100) * 100].append(lateral)
    filas = []
    for (cid, inicio), desplazamientos in sorted(ventanas.items()):
        cal = next(c for c in calzadas if c.id == cid)
        fin = min(cal.longitud_m, inicio + 100)
        histograma, bordes = np.histogram(desplazamientos, bins=np.arange(-20, 22, 2))
        p02, p98 = np.percentile(desplazamientos, [2, 98])
        filas.append({
            "calzada": cid, "inicio_m": inicio, "fin_m": round(fin, 1), "puntos": len(desplazamientos),
            "lanes_osm": sorted({
                tramo.via.tags["lanes"] for tramo in cal.vias
                if tramo.s1 > inicio and tramo.s0 < fin and "lanes" in tramo.via.tags
            }),
            "dispersion_p02_p98_m": round(float(p98 - p02), 2),
            "histograma_2m": {int(x): int(n) for x, n in zip(bordes, histograma) if n},
        })
    return {
        "puntos_publicados": total, "con_vector_apto": admisibles,
        "asociados": sum(f["puntos"] for f in filas),
        "ventanas_con_puntos": len(filas), "ventanas_con_200": sum(f["puntos"] >= 200 for f in filas),
        "ventanas_geometricas": sum(math.ceil(c.longitud_m / 100) for c in calzadas),
        "filas": filas,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tramo", choices=["periferico", "solidaridad"])
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    with httpx.Client(
        headers={"User-Agent": "PLATINUS-GPS-PoC/0.1 (+https://github.com/EZ-Street-MX/platinus-bacheo)"},
        timeout=30,
    ) as cliente:
        if args.tramo == "periferico":
            mapa = descargar(
                cliente, CACHE / "periferico-mapa.osm", "map", bbox=",".join(map(str, PERIFERICO)),
            )
            datos = mapa_local(mapa)
            corr = corridor.identificar("Periférico Sur", fetch=lambda _: datos)
            bboxes = [PERIFERICO]
        else:
            corr = corridor.identificar("Bulevar Solidaridad")
            bboxes = cajas(hibrido.construir_calzadas(corr))
        calzadas = hibrido.construir_calzadas(corr)
        resultado = resumen(calzadas, segmentos(cliente, args.tramo, bboxes))
    salida = CACHE / f"{args.tramo}-resumen.json"
    salida.write_text(json.dumps(resultado, indent=2) + "\n")
    print(json.dumps({k: v for k, v in resultado.items() if k != "filas"}))


if __name__ == "__main__":
    main()

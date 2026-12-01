"""Planea un levantamiento fotogramétrico de corredor usando el índice local."""

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

from shapely.affinity import rotate
from shapely.geometry import LineString, box
from shapely.ops import unary_union

from platinus import config, corridor, geo

KML = "http://www.opengis.net/kml/2.2"


@dataclass(frozen=True)
class Camara:
    focal_mm: float
    sensor_ancho_mm: float
    foto_ancho_px: int
    foto_alto_px: int


def _centros(a, b, huella, traslape):
    if b - a <= huella:
        return [(a + b) / 2]
    distancia = b - a - huella
    n = math.ceil(distancia / (huella * (1 - traslape)))
    return [a + huella / 2 + distancia * i / n for i in range(n + 1)]


def planear(zona, eje_grados, camara, *, gsd_cm, velocidad_m_s, bateria_min, tramo_m=300):
    valores = (
        camara.focal_mm,
        camara.sensor_ancho_mm,
        camara.foto_ancho_px,
        camara.foto_alto_px,
        gsd_cm,
        velocidad_m_s,
        bateria_min,
        tramo_m,
    )
    if any(not math.isfinite(v) or v <= 0 for v in valores) or zona.is_empty or zona.area <= 0:
        raise ValueError("Se requieren dimensiones, superficie y parámetros positivos y finitos")
    if gsd_cm > 5:
        raise ValueError("PLATINUS requiere GSD objetivo de 5 cm o mejor")
    gsd = gsd_cm / 100
    altura = gsd * camara.foto_ancho_px * camara.focal_mm / camara.sensor_ancho_mm
    if altura > 122:
        raise ValueError("La altura calculada supera 122 m AGL; reduce GSD o cambia la cámara")
    ancho_foto = gsd * camara.foto_ancho_px
    largo_foto = gsd * camara.foto_alto_px
    giro = -eje_grados
    origen = zona.centroid
    alineada = rotate(zona, giro, origin=origen)
    x1, y1, x2, y2 = alineada.bounds
    franjas = []
    for i in range(math.ceil((x2 - x1) / tramo_m)):
        sub = alineada.intersection(box(x1 + i * tramo_m, y1, x1 + (i + 1) * tramo_m, y2))
        if sub.is_empty or sub.area <= 0:
            continue
        izq, ab, der, arr = sub.bounds
        xs = _centros(izq, der, largo_foto, 0.75)
        ys = _centros(ab, arr, ancho_foto, 0.65)
        puntos = [(x, y) for j, y in enumerate(ys) for x in (xs if j % 2 == 0 else xs[::-1])]
        traza_plana = LineString(puntos) if len(puntos) > 1 else None
        traza = rotate(traza_plana, eje_grados, origin=origen) if traza_plana is not None else None
        tiempo = (traza.length if traza is not None else 0) / velocidad_m_s / 60
        franjas.append(
            {
                "tramo": i + 1,
                "zona": rotate(sub, eje_grados, origin=origen),
                "ruta": traza,
                "area_objetivo_m2": sub.area,
                "fotos": len(puntos),
                "tiempo_min": tiempo,
                "baterias_equivalentes": math.ceil(tiempo / (bateria_min * 0.8)) if tiempo else 1,
            }
        )
    return {
        "altura_agl_m": altura,
        "gsd_cm": gsd_cm,
        "traslape_frontal_pct": 75,
        "traslape_lateral_pct": 65,
        "tramos": franjas,
        "fotos": sum(v["fotos"] for v in franjas),
    }


def _guardar(plan, destino):
    destino.mkdir(parents=True, exist_ok=True)
    datos = {k: v for k, v in plan.items() if k != "tramos"}
    features = []
    kml = ET.Element("kml", xmlns=KML)
    doc = ET.SubElement(kml, "Document")
    for v in plan["tramos"]:
        meta = {k: val for k, val in v.items() if k not in {"zona", "ruta"}} | datos
        for tipo in ("zona", "ruta"):
            g = v[tipo]
            if g is None:
                continue
            if tipo == "ruta":
                coords = [geo.punto_a_wgs84(*xy) for xy in g.coords]
                geometria = {"type": "LineString", "coordinates": coords}
            else:
                geometria = geo.a_geojson(g)
            if not geometria:
                continue
            features.append({"type": "Feature", "geometry": geometria, "properties": meta | {"tipo": tipo}})
            p = ET.SubElement(doc, "Placemark")
            ET.SubElement(p, "name").text = f"Tramo {v['tramo']} · {tipo}"
            ET.SubElement(
                p, "description"
            ).text = f"Altura planificada AGL {plan['altura_agl_m']:.1f} m; {v['fotos']} fotos; verificar."
            if tipo == "ruta":
                g_kml = ET.SubElement(p, "LineString")
                ET.SubElement(g_kml, "coordinates").text = " ".join(f"{x:.8f},{y:.8f},0" for x, y in coords)
            else:
                poligonos = geometria["coordinates"]
                if geometria["type"] == "Polygon":
                    poligonos = [poligonos]
                multi = ET.SubElement(p, "MultiGeometry")
                for poligono in poligonos:
                    g_kml = ET.SubElement(multi, "Polygon")
                    for i, anillo in enumerate(poligono):
                        b = ET.SubElement(g_kml, "outerBoundaryIs" if i == 0 else "innerBoundaryIs")
                        a = ET.SubElement(b, "LinearRing")
                        ET.SubElement(a, "coordinates").text = " ".join(f"{x},{y},0" for x, y in anillo)
    (destino / "plan.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    ET.ElementTree(kml).write(destino / "plan.kml", encoding="utf-8", xml_declaration=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("vialidad")
    p.add_argument("destino", type=Path)
    p.add_argument("--focal-mm", required=True, type=float)
    p.add_argument("--sensor-ancho-mm", required=True, type=float)
    p.add_argument("--foto-ancho-px", required=True, type=int)
    p.add_argument("--foto-alto-px", required=True, type=int)
    p.add_argument("--gsd-cm", default=5, type=float)
    p.add_argument("--margen-m", required=True, type=float, help="semiancho del levantamiento desde cada eje")
    p.add_argument("--velocidad-m-s", required=True, type=float)
    p.add_argument("--bateria-min", required=True, type=float)
    p.add_argument("--tramo-m", default=300, type=float)
    a = p.parse_args()
    if not config.RUTA_INDICE.is_file():
        p.error("Necesitas el índice local de vialidades")
    if a.margen_m <= 0:
        p.error("El margen debe ser positivo")
    c = corridor.identificar(a.vialidad)
    zona = unary_union([v.linea.buffer(a.margen_m, cap_style="flat") for v in c.vias])
    rumbo = math.degrees(math.atan2(c.eje.uy, c.eje.ux))
    cam = Camara(a.focal_mm, a.sensor_ancho_mm, a.foto_ancho_px, a.foto_alto_px)
    plan = planear(
        zona,
        rumbo,
        cam,
        gsd_cm=a.gsd_cm,
        velocidad_m_s=a.velocidad_m_s,
        bateria_min=a.bateria_min,
        tramo_m=a.tramo_m,
    )
    _guardar(plan, a.destino)
    print(f"{plan['fotos']} fotos · {plan['altura_agl_m']:.1f} m AGL · {len(plan['tramos'])} tramos")


if __name__ == "__main__":
    main()

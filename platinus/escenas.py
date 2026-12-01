"""Banco determinista de escenas de calzada georreferenciadas y verdad independiente."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import Affine, from_origin
from shapely.affinity import rotate
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

from . import geo

_X = 500_000
_Y = 3_220_000
NOMBRE = "Bulevar Escenario"
CASOS = (
    "recta_limpia",
    "sombras_arbol",
    "sombra_edificio",
    "sombras_postes",
    "sombra_puente",
    "vehiculos",
    "follaje",
    "curva_cruce",
    "curva_t",
    "camellon",
    "ensanche_estacionamiento",
    "tonos_concreto",
    "estacionamiento_sombra",
    "paralelas_sombra",
    "interseccion_hueco",
    "isla_hueco",
)


@dataclass
class Escena:
    nombre: str
    imagen: Path
    verdad: Path
    oclusiones: Path
    ejes_osm: dict
    area_analitica_m2: float
    gsd_m: float


def _mask(geom, forma, transform):
    return rasterize([(geom, 1)], out_shape=forma, transform=transform, dtype="uint8") != 0


def _sombra(mascara, intensidad, gsd):
    alfa = mascara.astype(np.float32)
    radio = max(1, round(0.6 / gsd))
    kernel = np.hanning(2 * radio + 3).astype(np.float32)
    kernel /= kernel.sum()
    for eje in (0, 1):
        alfa = np.apply_along_axis(lambda fila: np.convolve(fila, kernel, mode="same"), eje, alfa)
    return alfa * intensidad


def _way(id_, eje, *, nombre=NOMBRE, ancho=12, oneway=False, nodos=None, geometria=True):
    elemento = {
        "type": "way",
        "id": id_,
        "nodes": nodos or [1000 * id_ + i for i in range(len(eje.coords))],
        "tags": {
            "name": nombre,
            "highway": "primary",
            "surface": "asphalt",
            "width": str(ancho),
            **({"oneway": "yes"} if oneway else {}),
        },
    }
    if geometria:  # sin geometría = way que solo comparte nodos (como devuelve la consulta de cruces)
        elemento["geometry"] = [
            {"lon": lon, "lat": lat} for lon, lat in (geo.punto_a_wgs84(x, y) for x, y in eje.coords)
        ]
    return elemento


def generar(nombre: str, destino: Path, *, semilla: int = 67, gsd: float = 0.2) -> Escena:
    if nombre not in CASOS or not 0.05 <= gsd <= 0.3:
        raise ValueError("Caso desconocido o GSD fuera de 0,05–0,3 m")
    rng = np.random.default_rng(semilla)
    eje = LineString([(_X + 8, _Y), (_X + 88, _Y)])
    calzada = eje.buffer(6, cap_style="flat")
    cemento = box(_X + 8, _Y - 8, _X + 88, _Y - 6)
    camellon = None
    externo = []
    ejes = [_way(1, eje)]
    if nombre.startswith("curva_"):
        radio = 70 if nombre == "curva_cruce" else 160
        d = np.linspace(-40, 40, 41)
        altura = radio - np.sqrt(radio**2 - d**2)
        eje = LineString(np.column_stack((d + _X + 48, altura + _Y)))
        calzada = eje.buffer(6, cap_style="flat")
        cemento = eje.buffer(8, cap_style="flat").difference(calzada)
        eje_cruce = LineString([(_X + 50, _Y - 25 if nombre == "curva_cruce" else _Y), (_X + 50, _Y + 29)])
        externo.append(eje_cruce.buffer(3, cap_style="flat"))
        ejes = [_way(1, eje), _way(2, eje_cruce, nombre="Calle Transversal", ancho=6)]
    elif nombre == "camellon":
        inferior = LineString([(_X + 8, _Y - 5), (_X + 88, _Y - 5)])
        superior = LineString([(_X + 88, _Y + 5), (_X + 8, _Y + 5)])
        calzada = unary_union([inferior.buffer(3, cap_style="flat"), superior.buffer(3, cap_style="flat")])
        ejes = [_way(1, inferior, ancho=6, oneway=True), _way(2, superior, ancho=6, oneway=True)]
        camellon = box(_X + 8, _Y - 2, _X + 88, _Y + 2)
    elif nombre == "ensanche_estacionamiento":
        calzada = calzada.union(box(_X + 30, _Y + 6, _X + 57, _Y + 9))
        calzada = calzada.difference(box(_X + 69, _Y + 4, _X + 88, _Y + 6))
        externo.append(box(_X + 60, _Y - 19, _X + 88, _Y - 6))
    elif nombre == "estacionamiento_sombra":
        # Estacionamiento con el mismo asfalto pegado al borde sur; la sombra cubre el borde entre ambos.
        externo.append(box(_X + 34, _Y - 22, _X + 66, _Y - 6))
    elif nombre == "paralelas_sombra":
        inferior = LineString([(_X + 8, _Y - 5), (_X + 88, _Y - 5)])
        superior = LineString([(_X + 88, _Y + 5), (_X + 8, _Y + 5)])
        calzada = unary_union([inferior.buffer(3, cap_style="flat"), superior.buffer(3, cap_style="flat")])
        ejes = [_way(1, inferior, ancho=6, oneway=True), _way(2, superior, ancho=6, oneway=True)]
    elif nombre == "interseccion_hueco":
        # Calle transversal que cruza dentro del hueco de sombra; comparte el nodo con el eje.
        eje = LineString([(_X + 8, _Y), (_X + 50, _Y), (_X + 88, _Y)])
        calzada = eje.buffer(6, cap_style="flat")
        transversal = LineString([(_X + 50, _Y - 25), (_X + 50, _Y + 29)])
        externo.append(transversal.buffer(3, cap_style="flat"))
        ejes = [
            _way(1, eje, nodos=[1000, 1001, 1002]),
            _way(2, transversal, nombre="Calle Transversal", ancho=6, nodos=[1001, 2001], geometria=False),
        ]
    elif nombre == "isla_hueco":
        isla = box(_X + 44, _Y - 1.5, _X + 58, _Y + 1.5)
        calzada = calzada.difference(isla)
        cemento = cemento.union(isla)
    elif nombre == "tonos_concreto":
        tramo = box(_X + 64, _Y - 6, _X + 76, _Y + 6)
        cemento = cemento.union(tramo)
        calzada = calzada.difference(tramo)

    forma = (int(np.ceil(64 / gsd)), int(np.ceil(96 / gsd)))
    transform = from_origin(_X, _Y + 32, gsd, gsd)
    verdad = _mask(calzada, forma, transform)
    rgb = np.broadcast_to(np.array([116, 101, 78], np.float32), (*forma, 3)).copy()
    rgb[_mask(cemento, forma, transform)] = [178, 176, 166]
    for g in externo:
        rgb[_mask(g, forma, transform)] = [92, 91, 93]
    if camellon is not None:
        rgb[_mask(camellon.intersection(box(_X + 48, _Y - 2, _X + 88, _Y + 2)), forma, transform)] = [
            43,
            116,
            47,
        ]
    rgb[verdad] = [94, 93, 97]
    if nombre == "tonos_concreto":
        for x, gris in ((8, 63), (22, 113), (36, 78), (50, 100), (76, 58)):
            rgb[verdad & _mask(box(_X + x, _Y - 6, _X + x + 14, _Y + 6), forma, transform)] = gris
        for _ in range(6):
            p = Point(_X + rng.uniform(38, 49), _Y + rng.uniform(-4, 4)).buffer(rng.uniform(0.3, 1.2))
            rgb[verdad & _mask(p, forma, transform)] = [55, 57, 60]
    rgb += rng.normal(0, 3, (*forma, 1))
    oculto = np.zeros(forma, np.uint8)
    sombras = {
        "sombras_arbol": (Point(_X + 42, _Y + 1).buffer(6), 0.45),
        "sombra_edificio": (box(_X + 28, _Y - 1, _X + 57, _Y + 16), 0.65),
        "sombras_postes": (
            unary_union([rotate(box(_X + x, _Y - 7, _X + x + 1, _Y + 8), 18) for x in (18, 42, 66)]),
            0.2,
        ),
        "sombra_puente": (box(_X + 39, _Y - 12, _X + 56, _Y + 12), 0.8),
        "estacionamiento_sombra": (Point(_X + 50, _Y - 6).buffer(6), 0.8),
        "paralelas_sombra": (box(_X + 36, _Y - 9, _X + 56, _Y + 9), 0.8),
        "interseccion_hueco": (box(_X + 45, _Y - 8, _X + 55, _Y + 8), 0.8),
        "isla_hueco": (box(_X + 40, _Y - 8, _X + 50, _Y + 8), 0.8),
    }
    if nombre in sombras:
        forma_sombra, fuerza = sombras[nombre]
        sombra = _mask(forma_sombra, forma, transform)
        rgb *= (1 - _sombra(sombra, fuerza, gsd))[..., None]
        oculto[sombra] = 1
    if nombre == "vehiculos":
        for x, y, largo, ancho, rot, color in (
            (25, 1, 4.2, 1.8, 0, [245, 246, 235]),
            (46, -4.7, 5.5, 2, 6, [48, 71, 145]),
            (65, 2, 11, 2.8, -15, [183, 54, 51]),
            (76, 4.8, 3.6, 1.7, 9, [65, 66, 71]),
        ):
            coche = rotate(
                box(_X + x - largo / 2, _Y + y - ancho / 2, _X + x + largo / 2, _Y + y + ancho / 2), rot
            )
            m = _mask(coche, forma, transform)
            rgb[m], oculto[m] = color, 2
    if nombre == "follaje":
        copa = unary_union([Point(_X + x, _Y + 5).buffer(r) for x, r in ((32, 5), (47, 7), (65, 4))])
        m = _mask(copa, forma, transform)
        rgb[m] = [39, 102, 44]
        rgb[m] += rng.normal(0, 14, (m.sum(), 1))
        oculto[m] = 3

    destino.mkdir(parents=True, exist_ok=True)
    imagen, mascara, oclusion = (
        destino / f"{nombre}-{tipo}.tif" for tipo in ("rgb", "calzada", "oclusiones")
    )
    _escribir(imagen, np.moveaxis(rgb.clip(0, 255).astype(np.uint8), -1, 0), transform)
    _escribir(mascara, verdad[None].astype(np.uint8), transform)
    _escribir(oclusion, oculto[None], transform)
    return Escena(nombre, imagen, mascara, oclusion, {"elements": ejes}, calzada.area, gsd)


def _escribir(ruta: Path, array: np.ndarray, transform: Affine):
    k, h, w = array.shape
    with rasterio.open(
        ruta,
        "w",
        driver="GTiff",
        width=w,
        height=h,
        count=k,
        dtype="uint8",
        crs="EPSG:32612",
        transform=transform,
        compress="deflate",
    ) as archivo:
        archivo.write(array)

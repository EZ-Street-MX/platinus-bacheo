"""Anchos, segmentación, buffers UTM y superficie sin doble conteo (METODOLOGIA §3-5)."""

import math
import re
from dataclasses import dataclass

import shapely
from shapely.geometry import LineString, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import substring, unary_union

from . import config, geo
from .corridor import SENT_AMBOS, Corredor, Via

ASFALTO, CONCRETO, NO_CONFIRMADO = "asfalto", "concreto", "no_confirmado"
VARIANTES = ("nom", "min", "max")
FUENTE_WIDTH = "osm:width"
FUENTE_LANES = "osm:lanes×ancho_carril_m (supuesto)"
FUENTE_CLASE = "supuesto:carriles_por_clase×ancho_carril_m (config.py)"
FUENTE_MANUAL = "manual"


@dataclass
class Ancho:
    carriles: int | None
    nom_m: float
    min_m: float
    max_m: float
    fuente: str
    confianza: str


@dataclass
class Segmento:
    id: str
    via_id: int
    sentido: str
    km_ini: float
    km_fin: float
    longitud_m: float
    carriles: int | None
    ancho_m: float
    ancho_min_m: float
    ancho_max_m: float
    fuente_ancho: str
    confianza: str
    material: str
    linea: LineString

    def ancho_variante_m(self, variante: str) -> float:
        return {"nom": self.ancho_m, "min": self.ancho_min_m, "max": self.ancho_max_m}[variante]


@dataclass
class Superficie:
    """Zonas (UTM) de una variante de ancho tras restar lo ya ocupado y las exclusiones."""

    bruto: BaseGeometry  # propio, antes de compartida/exclusiones
    restante: BaseGeometry  # bruto menos lo ocupado por vialidades previas
    compartida: BaseGeometry
    excluida: BaseGeometry
    asfalto: BaseGeometry
    concreto: BaseGeometry
    no_confirmado: BaseGeometry


def _numero(valor: str | None) -> float | None:
    if not valor or "'" in valor:
        return None
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)", valor)
    num = float(m.group(1).replace(",", ".")) if m else 0.0
    return num if num > 0 else None


def ancho_via(tags: dict, doble_sentido: bool, ancho_carril_m: float, rango: tuple[float, float]) -> Ancho:
    """Ancho efectivo por prioridad width > lanes > carriles por clase (METODOLOGIA §3)."""
    lmin, lmax = rango
    ancho_w = _numero(tags.get("width"))
    n_tag = _numero(tags.get("lanes"))
    carriles_tag = round(n_tag) if n_tag else None
    if ancho_w:
        return Ancho(carriles_tag, ancho_w, ancho_w, ancho_w, FUENTE_WIDTH, "media")
    if carriles_tag:
        n = carriles_tag
        return Ancho(n, n * ancho_carril_m, n * lmin, n * lmax, FUENTE_LANES, "baja")
    n = config.CARRILES_POR_SENTIDO[tags["highway"]] * (2 if doble_sentido else 1)
    return Ancho(n, n * ancho_carril_m, n * lmin, n * lmax, FUENTE_CLASE, "muy_baja")


def material_via(tags: dict) -> str:
    surface = tags.get("surface", "")
    if surface == "asphalt":
        return ASFALTO
    if surface.startswith("concrete"):
        return CONCRETO
    return NO_CONFIRMADO


def cortar(linea: LineString, seg_m: float) -> list[LineString]:
    """Partes iguales de longitud ≤ seg_m."""
    n = max(1, math.ceil(linea.length / seg_m - 1e-9))
    paso = linea.length / n
    return [substring(linea, i * paso, (i + 1) * paso) for i in range(n)]


def _ancho_manual(valor_m: float) -> Ancho:
    if not valor_m or valor_m <= 0:
        raise ValueError(f"ancho manual inválido: {valor_m!r}")
    return Ancho(None, valor_m, valor_m, valor_m, FUENTE_MANUAL, "manual")


def segmentos_de_via(
    corredor: Corredor, via: Via, ancho: Ancho, seg_m: float, overrides: dict[str, float]
) -> list[Segmento]:
    out = []
    for i, pieza in enumerate(cortar(via.linea, seg_m)):
        sid = f"w{via.id}.{i}"
        efectivo = ancho
        manual = overrides.get(sid, overrides.get(f"w{via.id}"))
        if manual is not None:
            efectivo = _ancho_manual(manual)
        ks = [corredor.km(*pieza.coords[0]), corredor.km(*pieza.coords[-1])]
        out.append(
            Segmento(
                id=sid,
                via_id=via.id,
                sentido=corredor.sentidos[via.id],
                km_ini=min(ks),
                km_fin=max(ks),
                longitud_m=pieza.length,
                carriles=efectivo.carriles,
                ancho_m=efectivo.nom_m,
                ancho_min_m=efectivo.min_m,
                ancho_max_m=efectivo.max_m,
                fuente_ancho=efectivo.fuente,
                confianza=efectivo.confianza,
                material=material_via(via.tags),
                linea=pieza,
            )
        )
    return out


def construir_segmentos(
    corredor: Corredor,
    seg_m: float = config.SEGMENTO_M,
    ancho_carril_m: float = config.ANCHO_CARRIL_M,
    overrides: dict[str, float] | None = None,
) -> list[Segmento]:
    lmin, lmax = config.RANGO_ANCHO_CARRIL_M
    rango = (min(lmin, ancho_carril_m), max(lmax, ancho_carril_m))
    segmentos = []
    for via in corredor.vias:
        doble = corredor.sentidos[via.id] == SENT_AMBOS
        ancho = ancho_via(via.tags, doble, ancho_carril_m, rango)
        segmentos += segmentos_de_via(corredor, via, ancho, seg_m, overrides or {})
    return sorted(segmentos, key=lambda s: (s.sentido, s.km_ini, s.id))


def buffer_linea(linea: LineString, ancho_m: float) -> BaseGeometry:
    """Densifica a DENSIFICACION_M y aplica buffer ancho/2 (flat, mitre)."""
    densa = shapely.segmentize(linea, config.DENSIFICACION_M)
    return densa.buffer(ancho_m / 2, cap_style="flat", join_style="mitre")


def buffers(segmentos: list[Segmento], variante: str) -> list[BaseGeometry]:
    return [buffer_linea(s.linea, s.ancho_variante_m(variante)) for s in segmentos]


def _union(geoms: list[BaseGeometry]) -> BaseGeometry:
    return unary_union(geoms) if geoms else Polygon()


def calcular_superficie(
    segmentos: list[Segmento],
    bufs: list[BaseGeometry],
    exclusion: BaseGeometry | None = None,
    ocupado: BaseGeometry | None = None,
) -> Superficie:
    """Unión sin doble conteo; prioridad de material en solapes: concreto > asfalto > no confirmado."""
    por_material: dict[str, list[BaseGeometry]] = {ASFALTO: [], CONCRETO: [], NO_CONFIRMADO: []}
    for s, b in zip(segmentos, bufs, strict=True):
        por_material[s.material].append(b)
    zonas = {m: _union(g) for m, g in por_material.items()}
    bruto = _union(bufs)
    vacio = Polygon()
    ocupado = ocupado if ocupado is not None else vacio
    exclusion = exclusion if exclusion is not None else vacio
    restante = bruto.difference(ocupado)
    util = restante.difference(exclusion)
    concreto = geo.solo_poligonos(zonas[CONCRETO].intersection(util))
    asfalto = geo.solo_poligonos(zonas[ASFALTO].intersection(util).difference(concreto))
    no_conf = geo.solo_poligonos(
        zonas[NO_CONFIRMADO].intersection(util).difference(concreto).difference(asfalto)
    )
    return Superficie(
        bruto=bruto,
        restante=restante,
        compartida=bruto.intersection(ocupado),
        excluida=restante.intersection(exclusion),
        asfalto=asfalto,
        concreto=concreto,
        no_confirmado=no_conf,
    )

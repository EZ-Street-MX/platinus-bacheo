"""Orquestación: nombres -> resultado JSON-serializable (por vialidad y totales del lote)."""

from collections import defaultdict
from collections.abc import Callable

from shapely import Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from . import area, config, corridor, exclusiones, geo, overpass

FUENTE_OSM = "OpenStreetMap vía Overpass API (© colaboradores de OpenStreetMap, ODbL)"
AVISO_MODELADO = (
    "Etapa 1: anchos modelados (OSM/supuestos), no medidos; "
    "sin validación de precisión (ver docs/VALIDACION.md)"
)
AVISO_SIN_EXCLUSIONES = (
    "exclusiones OSM (áreas verdes, isletas) no consultadas; camellones ya excluidos por geometría"
)


def _r(valor: float, nd: int = 2) -> float:
    return round(float(valor), nd)


def _punto(xy: tuple[float, float]) -> dict:
    return geo.a_geojson(Point(*xy))


def _segmento_json(s: area.Segmento, buf: BaseGeometry) -> dict:
    return {
        "id": s.id,
        "via_osm_id": s.via_id,
        "sentido": s.sentido,
        "km_ini": _r(s.km_ini, 3),
        "km_fin": _r(s.km_fin, 3),
        "longitud_m": _r(s.longitud_m, 1),
        "carriles": s.carriles,
        "ancho_m": _r(s.ancho_m),
        "fuente_ancho": s.fuente_ancho,
        "confianza": s.confianza,
        "material": s.material,
        "area_m2": _r(buf.area),
        "geometry": geo.a_geojson(buf),
    }


def _excluidas_por_tipo(restante: BaseGeometry, por_tipo: dict[str, BaseGeometry]) -> dict[str, float]:
    return {t: _r(restante.intersection(g).area) for t, g in por_tipo.items()}


def _pct_longitud_por_confianza(segmentos: list[area.Segmento]) -> dict[str, float]:
    largo: dict[str, float] = defaultdict(float)
    for s in segmentos:
        largo[s.confianza] += s.longitud_m
    total = sum(largo.values()) or 1.0
    return {k: _r(v / total * 100, 1) for k, v in sorted(largo.items())}


def _exclusiones(
    bruto: BaseGeometry, consultar: bool | None, fetch: Callable[[str], dict], avisos: list[str]
) -> dict[str, BaseGeometry] | None:
    if consultar is not False and fetch is overpass.fetch and config.RUTA_INDICE.is_file():
        if exclusiones.indice_disponible(config.RUTA_INDICE):
            return exclusiones.buscar_local(bruto, config.RUTA_INDICE)
        avisos.append(f"{AVISO_SIN_EXCLUSIONES}: reconstruir el índice local para agregar polígonos")
        return None
    if not consultar:
        avisos.append(AVISO_SIN_EXCLUSIONES)
        return None
    try:
        return exclusiones.obtener(bruto, fetch)
    except overpass.OverpassError as exc:
        avisos.append(f"{AVISO_SIN_EXCLUSIONES}: {exc}")
        return None


def _avisos_superficie(sup: area.Superficie, excluidas: float, restante: float) -> list[str]:
    avisos = []
    if restante > 0 and excluidas / restante * 100 > config.UMBRAL_EXCLUSION_PCT:
        avisos.append(
            f"exclusiones OSM suman {excluidas / restante * 100:.1f} % del bruto "
            "(revisar polígonos pasto/parque que puedan cubrir la calzada)"
        )
    if sup.no_confirmado.area > 0 and sup.restante.area > 0:
        avisos.append(
            f"material no confirmado: {sup.no_confirmado.area / sup.restante.area * 100:.1f} % del bruto "
            "(sin tag surface=asphalt; no se suma al neto asfáltico)"
        )
    return avisos


def _analizar_vialidad(
    corr: corridor.Corredor,
    seg_m: float,
    ancho_carril_m: float,
    overrides: dict[str, float] | None,
    consultar_exclusiones: bool | None,
    ocupado: dict[str, BaseGeometry],
    fetch: Callable[[str], dict],
) -> dict:
    preparada = preparar_vialidad(corr, seg_m, ancho_carril_m, overrides, consultar_exclusiones, fetch)
    return finalizar_vialidad(preparada, ocupado)


def preparar_vialidad(
    corr, seg_m, ancho_carril_m, overrides, consultar_exclusiones=None, fetch=overpass.fetch,
):
    segmentos = area.construir_segmentos(corr, seg_m, ancho_carril_m, overrides)
    bufs = {v: area.buffers(segmentos, v) for v in area.VARIANTES}
    bruto_nom = unary_union(bufs["nom"])
    avisos = list(corr.advertencias) + [AVISO_MODELADO]
    por_tipo = _exclusiones(bruto_nom, consultar_exclusiones, fetch, avisos)
    excl = unary_union(list(por_tipo.values())) if por_tipo else None
    return corr, ancho_carril_m, segmentos, bufs, avisos, por_tipo, excl


def superficies_vialidad(preparada, ocupado, previas=None):
    _, _, segmentos, bufs, _, _, excl = preparada
    return {
        v: previas[v] if previas is not None and not previas[v].bruto.intersects(ocupado[v])
        else area.calcular_superficie(segmentos, bufs[v], excl, ocupado[v])
        for v in area.VARIANTES
    }


def finalizar_vialidad(preparada, ocupado, previas=None) -> dict:
    corr, ancho_carril_m, segmentos, bufs, avisos_base, por_tipo, _ = preparada
    avisos = list(avisos_base)
    sup = superficies_vialidad(preparada, ocupado, previas)
    nom = sup["nom"]
    excl_nom = nom.excluida.area
    avisos += _avisos_superficie(nom, excl_nom, nom.restante.area)
    if any(s.fuente_ancho == area.FUENTE_MANUAL for s in segmentos):
        avisos.append("anchos manuales aplicados a algunos segmentos (fuente 'manual')")
    for v in area.VARIANTES:
        ocupado[v] = unary_union([ocupado[v], sup[v].bruto])

    def rango(f: Callable[[area.Superficie], float]) -> list[float]:
        return [_r(f(sup["min"])), _r(f(sup["max"]))]

    fuentes = [
        f"{FUENTE_OSM}; base de datos OSM al {corr.meta.get('osm_base')}; "
        f"obtenido {corr.meta.get('obtenido_utc', 'desde caché')}"
    ]
    return {
        "encontrada": True,
        "nombre_consultado": corr.nombre_consultado,
        "nombre_osm": corr.nombre_osm,
        "nombres_osm_fusionados": corr.nombres_fusionados,
        "puntaje_coincidencia": _r(corr.puntaje, 1),
        "alternativas": corr.alternativas,
        "cruce_inicial": corr.cruce_inicial,
        "cruce_final": corr.cruce_final,
        "cruces": [{"nombre": c.nombre, "km": _r(corr.km(*c.xy), 3)} for c in corr.cruces],
        "inicio": _punto(corr.inicio_xy),
        "fin": _punto(corr.fin_xy),
        "longitud_corredor_m": _r(corr.longitud_corredor_m, 1),
        "longitud_por_sentido_m": {k: _r(v, 1) for k, v in corr.longitud_por_sentido_m.items()},
        "segmentos": [_segmento_json(s, b) for s, b in zip(segmentos, bufs["nom"], strict=True)],
        "superficie_bruta_m2": _r(nom.bruto.area),
        "compartida_m2": _r(nom.compartida.area),
        "excluidas_m2": {
            **(
                _excluidas_por_tipo(nom.restante, por_tipo)
                if por_tipo
                else dict.fromkeys(exclusiones.TIPOS, 0.0)
            ),
            "total": _r(excl_nom),
        },
        "neta_asfalto_m2": _r(nom.asfalto.area),
        "no_confirmado_m2": _r(nom.no_confirmado.area),
        "concreto_m2": _r(nom.concreto.area),
        "rango_bruta_m2": rango(lambda s: s.bruto.area),
        "rango_neta_m2": rango(lambda s: s.asfalto.area),
        "rango_no_confirmado_m2": rango(lambda s: s.no_confirmado.area),
        "confianza_pct_longitud": _pct_longitud_por_confianza(segmentos),
        "fuentes": fuentes,
        "advertencias": avisos,
        "supuestos": config.supuestos(ancho_carril_m),
        "geometria": geo.a_geojson(nom.asfalto),
        "geometria_concreto": geo.a_geojson(nom.concreto),
        "geometria_no_confirmado": geo.a_geojson(nom.no_confirmado),
        "geometria_bruta": geo.a_geojson(nom.restante),
    }


def _totales(vialidades: list[dict]) -> dict:
    ok = [v for v in vialidades if v.get("encontrada")]

    def suma(k: str) -> float:
        return _r(sum(v[k] for v in ok))

    def par(k: str, i: int) -> float:
        return _r(sum(v[k][i] for v in ok))

    return {
        "vialidades": len(ok),
        "longitud_corredor_m": _r(sum(v["longitud_corredor_m"] for v in ok), 1),
        "superficie_bruta_m2": _r(sum(v["superficie_bruta_m2"] - v["compartida_m2"] for v in ok)),
        "compartida_m2": suma("compartida_m2"),
        "excluidas_m2": _r(sum(v["excluidas_m2"]["total"] for v in ok)),
        "neta_asfalto_m2": suma("neta_asfalto_m2"),
        "no_confirmado_m2": suma("no_confirmado_m2"),
        "concreto_m2": suma("concreto_m2"),
        "rango_neta_m2": [par("rango_neta_m2", 0), par("rango_neta_m2", 1)],
        "rango_no_confirmado_m2": [par("rango_no_confirmado_m2", 0), par("rango_no_confirmado_m2", 1)],
        "nota": "bruta total sin doble conteo (área compartida asignada a la primera vialidad de la lista)",
    }


def analyze(
    nombres: list[str],
    seg_m: float = config.SEGMENTO_M,
    ancho_carril_m: float | None = None,
    overrides: dict[str, float] | None = None,
    *,
    consultar_exclusiones: bool | None = None,
    fetch: Callable[[str], dict] = overpass.fetch,
) -> dict:
    """Carpeta asfáltica por vialidad y del lote. `overrides` = {segment_id | 'w<osm_id>': ancho_m}."""
    carril = config.ANCHO_CARRIL_M if ancho_carril_m is None else ancho_carril_m
    ocupado: dict[str, BaseGeometry] = {v: unary_union([]) for v in area.VARIANTES}
    vialidades = []
    for nombre in nombres:
        try:
            corr = corridor.identificar(nombre, fetch=fetch)
        except (corridor.ViaNoEncontrada, overpass.OverpassError) as exc:
            # una vialidad fallida no detiene el lote; se reporta y puede reintentarse
            falla = {"encontrada": False, "nombre_consultado": nombre, "advertencias": [str(exc)[:300]]}
            vialidades.append(falla)
            continue
        vialidades.append(
            _analizar_vialidad(corr, seg_m, carril, overrides, consultar_exclusiones, ocupado, fetch)
        )
    return {
        "vialidades": vialidades,
        "totales": _totales(vialidades),
        "supuestos": config.supuestos(carril),
        "segmentacion_m": seg_m,
    }

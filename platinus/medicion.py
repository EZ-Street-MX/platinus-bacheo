"""Medición de asfalto a partir de píxeles de una ortofoto (docs/CONTRATOS_IA.md, Etapa 3).

Etiqueta `tipo: "medicion_imagen"`: distinta de la estimación cartográfica (carriles × ancho).
"""

from __future__ import annotations

import math
import tempfile
from collections.abc import Callable
from pathlib import Path

import numpy as np
import shapely
from shapely import from_wkb, to_wkb
from shapely.affinity import translate
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from . import area, cache_medicion, config, contexto, coregistro, corridor, geo, indice
from .segmentacion import (
    ASFALTO,
    BANQUETA,
    CAMELLON,
    CONCRETO,
    DESCONOCIDO,
    OTRO,
    VEGETACION,
    Segmentador,
    SegmentadorClasico,
    componentes_conectados,
)


def _modulos():
    try:
        from . import raster, vectorizar
    except ImportError as e:
        raise NotImplementedError("pendiente #8/#9") from e
    return raster, vectorizar


def _prior_alineado(corredor, prior_geom, orto):
    """Desplaza el prior por tramo al pavimento de la imagen (|d| <= 8 m); sin evidencia fiable, no mueve."""
    if not config.COREG_EJE_ACTIVO or getattr(orto, "ruta", None) is None:
        return prior_geom
    from . import coreg_eje

    lineas = [v.linea for v in corredor.vias if v.linea is not None]
    return coreg_eje.alinear_prior(lineas, prior_geom, orto.ruta, orto.gsd_m)[0]


def zona_y_calzadas(corredor: corridor.Corredor):
    """(zona de análisis, prior de calzada) en UTM; los anchos son supuestos usados solo para zona/prior."""
    lmin, lmax = config.RANGO_ANCHO_CARRIL_M
    calzadas, priors = [], []
    for via in corredor.vias:
        doble = corredor.sentidos[via.id] == corridor.SENT_AMBOS
        ancho = area.ancho_via(via.tags, doble, config.ANCHO_CARRIL_M, (lmin, lmax)).nom_m
        calzadas.append(area.buffer_linea(via.linea, ancho))
        ancho_prior = ancho * config.PRIOR_FACTOR_ANCHO + config.PRIOR_HOLGURA_M
        priors.append(area.buffer_linea(via.linea, ancho_prior))
    zona = unary_union(calzadas).buffer(config.MARGEN_ZONA_M)
    return zona, unary_union(priors)


def cotas_calzada(corredor: corridor.Corredor) -> list[tuple[int, object, float]]:
    """(id, eje, semiancho máx.) por vía: cota superior de seguridad, no el ancho (ese se mide en imagen).

    semiancho = ancho OSM con carriles de ANCHO_CARRIL_MAX_M (o `width`) / 2 + MARGEN_COTA_M.
    """
    lmin, lmax = config.RANGO_ANCHO_CARRIL_M
    out = []
    for via in corredor.vias:
        doble = corredor.sentidos[via.id] == corridor.SENT_AMBOS
        ancho = area.ancho_via(via.tags, doble, config.ANCHO_CARRIL_MAX_M, (lmin, lmax)).nom_m
        out.append((via.id, via.linea, ancho / 2 + config.MARGEN_COTA_M))
    return out


def otras_vias(corredor: corridor.Corredor) -> list:
    """[(línea UTM, semiancho_m)] de ways OSM vehiculares que NO son del corredor, cerca de él.

    Semiancho = cota superior de esa otra vía (carriles de ANCHO_CARRIL_MAX_M, o `width`, / 2 + margen): el
    asfalto saturado dentro de él es pavimento de esa vía (transversal, frontal), no de la consultada.
    Solo con el índice local (`meta.fuente` PBF local); con Overpass/pruebas devuelve [].
    """
    if "PBF local" not in str(corredor.meta.get("fuente", "")) or not config.RUTA_INDICE.is_file():
        return []
    propios = {v.id for v in corredor.vias}
    nombres = {n.lower() for n in corredor.nombres_fusionados} | {corredor.nombre_osm.lower()}
    zona = unary_union([v.linea for v in corredor.vias if v.linea is not None])
    lmin, lmax = config.RANGO_ANCHO_CARRIL_M
    out = []
    for wid, tags, linea in indice.lineas_cercanas(zona, config.CTX_COTA_MAX_M):
        hw = tags.get("highway", "")
        if wid in propios or hw not in (*config.CARRILES_POR_SENTIDO, "service", "track", "road"):
            continue
        if tags.get("name", "").lower() in nombres:
            continue
        t = {**tags, "highway": hw if hw in config.CARRILES_POR_SENTIDO else "residential"}
        semi = area.ancho_via(t, True, config.ANCHO_CARRIL_MAX_M, (lmin, lmax)).nom_m / 2
        out.append((linea, semi + config.CTX_OTRA_VIA_MARGEN_M))
    return out


def puntos_topologia(corredor: corridor.Corredor) -> list:
    """Puntos UTM donde cambia la topología: cruces con otras vías, extremos de *_link y nodos entre
    ways con distinto número de carriles. La interpolación de bordes no cruza estos puntos."""
    pts = [Point(c.xy) for c in corredor.cruces]
    carriles: dict[int, set] = {}
    xy_nodo: dict[int, tuple] = {}
    for via in corredor.vias:
        if via.es_enlace and via.linea is not None:
            pts += [Point(via.xy[0]), Point(via.xy[-1])]
        for n, xy in zip(via.nodos, via.xy, strict=False):
            carriles.setdefault(n, set()).add(via.tags.get("lanes", ""))
            xy_nodo[n] = xy
    pts += [Point(xy_nodo[n]) for n, c in carriles.items() if len(c) > 1]
    return pts


def envolvente_calzada(corredor: corridor.Corredor):
    """Unión de buffers de las cotas por vía (cota superior para la ampliación de zona)."""
    return unary_union([eje.buffer(c) for _, eje, c in cotas_calzada(corredor) if eje is not None])


ESTADOS_BORDE = ("fiable", "interpolado", "incierto")
# clave interna en por_clase: (gris 0-1, transform) solo si config.BORDE_MODO usa el perfil de imagen
IMAGEN_CLASE = 101
SOMBRA_CLASE = 100  # clave interna en por_clase: parches oscuros de baja saturación (no es una clase)


def _rasterizar(geom, transform, shape) -> np.ndarray:
    from rasterio import features

    return features.rasterize([(geom, 1)], out_shape=shape, transform=transform, fill=0, dtype="uint8")


def crear_segmentador() -> Segmentador:
    if config.SEGMENTADOR == "clasico":
        return SegmentadorClasico()
    if config.SEGMENTADOR == "onnx":
        from .segmentador_onnx import SegmentadorONNX

        return SegmentadorONNX(config.RUTA_MODELO_ONNX)
    raise ValueError("PLATINUS_SEGMENTADOR debe ser clasico u onnx")


def _firma_codigo() -> str:
    """Hash del código que determina el resultado: evita reutilizar mediciones tras cambiar el algoritmo."""
    import hashlib

    h = hashlib.sha256()
    for nombre in ("contexto.py", "calzada.py", "medicion.py", "segmentacion.py", "config.py"):
        h.update((Path(__file__).parent / nombre).read_bytes())
    return h.hexdigest()[:16]


def medir(
    nombre: str,
    orto,
    segmentador: Segmentador | None = None,
    *,
    fetch: Callable[[str], dict] | None = None,
    max_pixeles: int | None = None,
    incluir_utm: bool = False,
    ortos_adicionales: list | None = None,
) -> dict:
    segmentador = crear_segmentador() if segmentador is None else segmentador
    extras = list(ortos_adicionales or [])
    if fetch is not None:
        return _medir(
            nombre, orto, segmentador, fetch=fetch, max_pixeles=max_pixeles, incluir_utm=incluir_utm,
            ortos_adicionales=extras,
        )
    clave = (
        nombre.strip(), cache_medicion.firma_ortofoto(orto.ruta), orto.gsd_m, orto.fuente, orto.licencia,
        orto.fecha, getattr(orto, "fecha_hasta", None), segmentador.nombre, segmentador.version,
        getattr(segmentador, "firma_pesos", None), cache_medicion.firma(config.RUTA_INDICE), max_pixeles,
        getattr(segmentador, "contexto", True), _firma_codigo(),
    )
    if extras:  # sin adicionales la clave (y el resultado) no cambia
        clave += (tuple(
            (cache_medicion.firma_ortofoto(e.ruta), e.gsd_m, e.fecha, getattr(e, "fecha_hasta", None))
            for e in extras
        ),)  # fmt: skip

    def calcular():
        r = _medir(
            nombre, orto, segmentador, max_pixeles=max_pixeles, incluir_utm=True, ortos_adicionales=extras
        )
        return r | {"_poligonos_utm": {str(k): to_wkb(v, hex=True) for k, v in r["_poligonos_utm"].items()}}

    r = cache_medicion.ejecutar("medicion-v5", clave, calcular)
    r = dict(r)
    poligonos = r.pop("_poligonos_utm")
    if incluir_utm:
        r["_poligonos_utm"] = {int(k): from_wkb(v) for k, v in poligonos.items()}
    return r


def _dominio(geoms):
    """Zona con datos de imagen (unión de todas las clases) con holgura de 0.1 m.

    Las clases salen de vectorizar un mismo ráster: forman una cobertura sin solapes, así que
    coverage_union es lineal; buffer sobre la unión de 20 km (Solidaridad) tardaba > 25 min.
    """
    gs = [g for g in geoms if g is not None and not g.is_empty]
    if not gs:
        return None
    partes = shapely.get_parts(gs)
    try:
        u = shapely.coverage_union_all(partes)
    except shapely.errors.GEOSException:
        u = unary_union(partes)
    return u.buffer(0.1, quad_segs=1, join_style="mitre")


def _medir(
    nombre: str,
    orto,
    segmentador: Segmentador | None = None,
    *,
    fetch: Callable[[str], dict] | None = None,
    max_pixeles: int | None = None,
    incluir_utm: bool = False,
    ortos_adicionales: list | None = None,
) -> dict:
    if segmentador is None:
        segmentador = crear_segmentador()
    raster, vectorizar = _modulos()
    corredor = corridor.identificar(nombre, fetch=fetch) if fetch else corridor.identificar(nombre)
    zona, prior_geom = zona_y_calzadas(corredor)
    prior_geom = _prior_alineado(corredor, prior_geom, orto)
    extremos = unary_union([v.linea.boundary for v in corredor.vias if v.linea is not None])
    envolvente = envolvente_calzada(corredor)
    expansiones = 0
    while True:
        (zona_px, con_datos_px, px_m2, cobertura, por_clase, diagnosticos, gsd) = _medir_zona(
            orto, zona, prior_geom, segmentador, raster, vectorizar, max_pixeles
        )
        # Solo asfalto dentro de la envolvente de calzada: el pavimento contiguo ajeno (estacionamientos)
        # tocando el borde de zona disparaba ampliaciones que generaban bultos semicirculares. La
        # cota (ancho OSM/2 + MARGEN_COTA_M) queda dentro de la zona (margen 25 m), así que solo la
        # calzada misma puede indicar un ensanche recortado.
        asf_env = por_clase.get(ASFALTO)
        if asf_env is not None:
            asf_env = asf_env.intersection(envolvente)
        anchos = _contactos_anchos(asf_env, zona, gsd, extremos)
        if not anchos or expansiones >= config.MAX_EXPANSIONES_ZONA:
            break
        # Asfalto ancho tocando el borde: la zona nominal lo estaba recortando; crecer solo ahí.
        zona = unary_union([zona, *(c.buffer(config.MARGEN_ZONA_M) for c in anchos)])
        expansiones += 1

    sombra = por_clase.pop(SOMBRA_CLASE, None)
    imagen = por_clase.pop(IMAGEN_CLASE, None)

    def _u(*claves):
        gs = [por_clase[k] for k in claves if k in por_clase]
        return unary_union(gs) if gs else None

    if getattr(segmentador, "contexto", True):
        ctx = contexto.reconstruir(
            por_clase.get(ASFALTO), cotas_calzada(corredor), gsd,
            {
                "sombra": sombra, "follaje": _u(VEGETACION), "desconocido": _u(DESCONOCIDO),
                "nopavimento": _u(CONCRETO, BANQUETA, CAMELLON), "otro": _u(OTRO),
                "dominio": _dominio(por_clase.values()),
                "topologia": puntos_topologia(corredor), "imagen": imagen,
                "otras_vias": otras_vias(corredor),
            },
        )  # fmt: skip
    else:  # línea base: asfalto visible tal cual, sin modelo de calzada ni inferencia
        vacio = Polygon()
        ctx = {
            "directo": por_clase.get(ASFALTO) or vacio, "inferido_sombra": vacio, "inferido_vehiculo": vacio,
            "inferido_follaje": vacio, "excluido": vacio, "incierto": vacio, "bordes": [], "anchos": [],
        }  # fmt: skip
    multi = None
    avisos_multi: list[str] = []
    if ortos_adicionales:
        if not getattr(segmentador, "contexto", True):
            avisos_multi.append("fechas adicionales ignoradas: requieren el segmentador contextual")
        else:
            multi = _recuperar_multitemporal(
                ctx, orto, ortos_adicionales, zona, prior_geom, segmentador, raster, vectorizar,
                max_pixeles, avisos_multi,
            )  # fmt: skip
            ctx = multi["ctx"]
    inferido = unary_union(
        [
            ctx["inferido_sombra"], ctx["inferido_vehiculo"], ctx["inferido_follaje"],
            ctx.get("inferido_continuidad") or Polygon(),
        ]  # fmt: skip
    )
    if por_clase.get(ASFALTO) is not None:
        por_clase[ASFALTO] = unary_union([ctx["directo"], inferido])
    contiguo = ctx["excluido"]
    directo_m2 = float(ctx["directo"].area)
    inf_m2 = {
        k: float((ctx.get(f"inferido_{k}") or Polygon()).area)
        for k in ("sombra", "vehiculo", "follaje", "continuidad")
    }
    inferido_m2 = sum(inf_m2.values())
    resumen_ancho = ctx["anchos"]

    def a(k: int) -> float:
        return float(por_clase[k].area) if k in por_clase else 0.0

    area_datos = con_datos_px * px_m2
    clasificada = {k: a(k) for k in (ASFALTO, CONCRETO, BANQUETA, CAMELLON, VEGETACION, OTRO)}
    etiquetas = {
        ASFALTO: "asfalto", CONCRETO: "concreto", BANQUETA: "banqueta", CAMELLON: "camellon",
        VEGETACION: "vegetacion", DESCONOCIDO: "desconocido", OTRO: "otro",
    }
    geometrias = {etiqueta: geo.a_geojson(por_clase.get(k)) for k, etiqueta in etiquetas.items()}
    geometrias["pavimento_contiguo"] = geo.a_geojson(contiguo)
    geometrias |= {
        "directo": geo.a_geojson(ctx["directo"]), "inferido": geo.a_geojson(inferido),
        "excluido": geo.a_geojson(ctx["excluido"]), "incierto": geo.a_geojson(ctx["incierto"]),
    }  # fmt: skip
    causas_incierto = [  # diagnóstico (platinus.diagnostico): causa base de cada trozo incierto
        {"causa": c, "detalle": d, "geometria": geo.a_geojson(g)}
        for c, d, g in ctx.get("incierto_causas", []) if g is not None and not g.is_empty
    ]
    geoms_bordes = geo.a_geojson_lote([ln for _, _, _, ln in ctx["bordes"]])
    bordes = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "geometry": gj,
             "properties": {"via_id": vid, "lado": lado, "estado": ESTADOS_BORDE[est]}}
            for (vid, lado, est, _), gj in zip(ctx["bordes"], geoms_bordes, strict=True)
        ],
    }  # fmt: skip
    contiguo_m2 = float(contiguo.area) if contiguo is not None else 0.0
    banderas = sorted({b for d in diagnosticos for b in d.get("banderas", [])})
    advertencias = list(corredor.advertencias)
    if cobertura < 100.0:
        advertencias.append(f"imagen cubre {cobertura:.1f} % de la zona de análisis")
    if anchos:
        banderas = sorted({*banderas, "asfalto_toca_borde_zona"})
        advertencias.append(
            f"asfalto ancho llega al borde de la zona de análisis ({len(anchos)} contacto(s)) tras "
            f"{expansiones} ampliación(es): asfalto_m2 puede estar subestimado"
        )
    if "concreto_no_separable" in banderas:
        advertencias.append("concreto no separable de asfalto en algunas teselas: concreto_m2 puede ser 0")
    advertencias += avisos_multi
    extra_multi = (
        {
            "recuperado_multitemporal_m2": multi["m2"] if multi else 0.0,
            "fechas_multitemporal": multi["fechas"] if multi else [],
            "cobertura_otras_fechas_pct": multi["cobertura_pct"] if multi else None,
        }
        if ortos_adicionales
        else {}
    )
    return {
        **({"_poligonos_utm": por_clase} if incluir_utm else {}),
        **extra_multi,
        "tipo": "medicion_imagen",
        "nombre_osm": corredor.nombre_osm,
        "inicio": {"type": "Point", "coordinates": geo.punto_a_wgs84(*corredor.inicio_xy)},
        "fin": {"type": "Point", "coordinates": geo.punto_a_wgs84(*corredor.fin_xy)},
        "asfalto_m2": clasificada[ASFALTO],
        "concreto_m2": clasificada[CONCRETO],
        # Desconocido = píxeles con dato no asignados a clases 1-6 (sombra, astillas); aparte.
        "desconocido_m2": max(0.0, area_datos - sum(clasificada.values()) - contiguo_m2 + inferido_m2),
        # Asfalto fuera del ancho medido de calzada (picos cortos, contiguo ajeno); NO suma a asfalto_m2.
        "pavimento_contiguo_m2": contiguo_m2,
        # asfalto_m2 = asfalto_total_m2 = directo + inferido (inferido: sombra/vehículo/follaje, no visto).
        "asfalto_directo_m2": directo_m2,
        "asfalto_inferido_m2": inferido_m2,
        "asfalto_inferido_desglose_m2": {
            "por_sombra": inf_m2["sombra"], "por_vehiculo": inf_m2["vehiculo"],
            "por_follaje": inf_m2["follaje"], "por_continuidad": inf_m2["continuidad"],
            "por_multitemporal": 0.0,
        },
        "asfalto_total_m2": directo_m2 + inferido_m2,
        "incierto_m2": float(ctx["incierto"].area),
        "excluido_m2": float(ctx["excluido"].area),
        "bordes_calzada": bordes,
        "ancho_calzada_m": resumen_ancho,  # medido en imagen por transectos, no es el ancho de OSM
        "fuera_de_imagen_m2": max(0.0, zona_px * px_m2 - area_datos),
        "excluidas_m2": {
            "banqueta": clasificada[BANQUETA],
            "camellon": clasificada[CAMELLON],
            "vegetacion": clasificada[VEGETACION],
            "otro": clasificada[OTRO],
        },
        "cobertura_imagen_pct": cobertura,
        "geometria_asfalto": geometrias["asfalto"],
        "geometrias_clases": geometrias,
        "incierto_causas": causas_incierto,
        "fuente_imagen": orto.fuente,
        "licencia_imagen": orto.licencia,
        "fecha_imagen": orto.fecha,
        **_extra_teselas(orto),
        "gsd_m": orto.gsd_m,
        "modelo": segmentador.nombre,
        "version": segmentador.version,
        "banderas": banderas,
        "advertencias": advertencias,
        "zona_m2": float(zona.area),
        "ampliaciones_zona": expansiones,
        "metodo": f"segmentación {segmentador.nombre} por píxel; sin validación de campo",
    }


def _recuperar_multitemporal(
    ctx, orto, extras, zona, prior_geom, segmentador, raster, vectorizar, max_pixeles, avisos
) -> dict:
    """Pasa a directo lo inferido/incierto de la referencia que otra fecha compatible ve como asfalto.

    La geometría (bordes) la fija la referencia: solo se recupera dentro de `ctx["calzada"]` y solo
    desde inferido (sombra/vehículo/follaje) o incierto; el excluido nunca cambia. Cada fecha se
    alinea trasladando la zona (y los polígonos resultantes) por el desplazamiento estimado.
    Lo que la referencia no cubre (sin dato) NO se mide: solo se informa `cobertura_pct`.
    """
    vacio = Polygon()
    calzada = ctx.get("calzada") or vacio
    claves = ("inferido_sombra", "inferido_vehiculo", "inferido_follaje", "inferido_continuidad", "incierto")
    restante = {k: ctx.get(k) or vacio for k in claves}
    recuperado, fechas = vacio, []
    huella_ref = _huella_utm(orto)
    sin_dato = zona.difference(huella_ref.buffer(orto.gsd_m * 2)) if huella_ref is not None else vacio
    cubierto_otras = vacio
    desfase: list = []
    for extra in extras:
        etiqueta = extra.fecha or extra.ruta.name
        huella = _huella_utm(extra)
        if huella is not None and not sin_dato.is_empty:
            cubierto_otras = unary_union([cubierto_otras, sin_dato.intersection(huella)])
        try:
            reg = coregistro.estimar_desplazamiento(orto, extra, zona)
        except ValueError as e:
            avisos.append(f"Fecha {etiqueta} no combinada: {e}")
            continue
        if not reg.combinable:
            dz = "" if reg.dx_m is None else f" (desplazamiento {math.hypot(reg.dx_m, reg.dy_m):.2f} m)"
            avisos.append(f"Fecha {etiqueta} no combinada{dz}: {reg.advertencia}")
            continue
        dx, dy = reg.dx_m, reg.dy_m
        try:
            por_clase_b = _medir_zona(
                extra, translate(zona, -dx, -dy), translate(prior_geom, -dx, -dy),
                segmentador, raster, vectorizar, max_pixeles,
            )[4]  # fmt: skip
        except ValueError as e:
            avisos.append(f"Fecha {etiqueta} no combinada: {e}")
            continue
        asf_b = por_clase_b.get(ASFALTO)
        if asf_b is None or asf_b.is_empty:
            continue
        visible = translate(asf_b, dx, dy).intersection(calzada)
        # Desfase comparable al ancho local de calzada: lo que esta fecha aporta ahí no es directo.
        desp = math.hypot(dx, dy)
        anchos = {a["via_id"]: a["mediana_m"] for a in ctx.get("anchos", [])}
        dudosa = unary_union([
            z for v, z in ctx.get("zonas_via", {}).items()
            if v in anchos and desp >= config.CTX_COREG_FRAC_ANCHO * anchos[v]
        ]) if anchos else vacio  # fmt: skip
        nuevo = vacio
        for k in claves:
            if restante[k].is_empty:
                continue
            ap = config.m_gsd(0.15, orto.gsd_m, 0.5)
            ganado = contexto._poligonos(restante[k].intersection(visible).buffer(-ap).buffer(ap))
            if ganado.is_empty:
                continue
            restante[k] = contexto._poligonos(restante[k].difference(ganado))
            if not dudosa.is_empty:
                incierta = contexto._poligonos(ganado.intersection(dudosa))
                if not incierta.is_empty:
                    desfase.append(("desfase_imagen_mapa", "desplazamiento_multitemporal", incierta))
                    restante["incierto"] = contexto._poligonos(unary_union([restante["incierto"], incierta]))
                    ganado = contexto._poligonos(ganado.difference(dudosa))
                    msg = (
                        f"Fecha {etiqueta}: desplazamiento {desp:.2f} m >= "
                        f"{config.CTX_COREG_FRAC_ANCHO:.0%} del ancho local; área recuperada marcada incierta"
                    )
                    if msg not in avisos:
                        avisos.append(msg)
            nuevo = unary_union([nuevo, ganado])
        if not nuevo.is_empty:
            recuperado = unary_union([recuperado, nuevo])
            fechas.append(etiqueta)
    ctx = {**ctx, **restante}
    ctx["incierto_causas"] = [*(ctx.get("incierto_causas") or []), *desfase]
    if not recuperado.is_empty:
        ctx["directo"] = contexto._poligonos(unary_union([ctx["directo"], recuperado]))
    pct = None
    if not sin_dato.is_empty and sin_dato.area > 0:
        pct = 100.0 * cubierto_otras.area / sin_dato.area
    return {"ctx": ctx, "m2": float(recuperado.area), "fechas": fechas, "cobertura_pct": pct}


def _contactos_anchos(asfalto, zona, gsd: float, extremos):
    """Trozos de asfalto que tocan el borde de la zona con extensión > ANCHO_CRUCE_MAX_M.

    Las calles transversales (<= ANCHO_CRUCE_MAX_M) y los extremos del corredor no cuentan: son la
    continuación normal de la red, no un ensanche recortado por la zona.
    """
    if asfalto is None or asfalto.is_empty:
        return []
    contacto = asfalto.intersection(zona.boundary.buffer(max(2 * gsd, 1.0)))
    if contacto.is_empty:
        return []
    cerca_extremo = extremos.buffer(config.MARGEN_ZONA_M + config.ANCHO_CRUCE_MAX_M)
    out = []
    for pieza in getattr(contacto, "geoms", [contacto]):
        xmin, ymin, xmax, ymax = pieza.bounds
        grande = math.hypot(xmax - xmin, ymax - ymin) > config.ANCHO_CRUCE_MAX_M
        if grande and not pieza.intersects(cerca_extremo):
            out.append(pieza)
    return out


def _huella_utm(orto):
    """Rectángulo (EPSG:32612) que contiene la ortofoto; None si no se puede leer."""
    import rasterio
    from rasterio.warp import transform_bounds
    from shapely.geometry import box

    try:
        with rasterio.open(orto.ruta) as src:
            return box(*transform_bounds(src.crs, config.CRS_CALCULO, *src.bounds, densify_pts=21))
    except Exception:  # noqa: BLE001 - conjuntos virtuales u otros: sin recorte previo
        return None


def _medir_zona(orto, zona, prior_geom, segmentador, raster, vectorizar, max_pixeles):
    import rasterio

    # Procesar solo la parte de la zona que la imagen puede cubrir: con ortofotos parciales evita
    # recortar y segmentar kilómetros de zona vacía. La cobertura se reporta contra la zona completa.
    zona_total = zona
    huella = _huella_utm(orto)
    if huella is not None:
        zona = zona.intersection(huella.buffer(orto.gsd_m * 2))
        if zona.is_empty:
            px_m2 = orto.gsd_m**2
            return int(round(zona_total.area / px_m2)), 0, px_m2, 0.0, {}, [], orto.gsd_m

    if max_pixeles is not None:
        xmin, ymin, xmax, ymax = zona.bounds
        gsd = orto.gsd_m
        if not math.isfinite(gsd) or gsd <= 0:
            raise ValueError("GSD de ortofoto inválido")
        pixeles = (math.ceil(xmax / gsd) - math.floor(xmin / gsd)) * (
            math.ceil(ymax / gsd) - math.floor(ymin / gsd)
        )
        if pixeles > max_pixeles:
            raise ValueError(f"El recorte supera el límite de {max_pixeles:,} píxeles por vialidad")

    with tempfile.TemporaryDirectory(prefix="platinus_") as tmp:
        tmp = Path(tmp)
        recorte = raster.recortar(orto, zona, tmp / "recorte.tif")
        diagnosticos: list[dict] = []
        if hasattr(segmentador, "gsd_m"):
            segmentador.gsd_m = orto.gsd_m

        def con_probs():
            respaldo = None
            hay_datos = False
            for tesela in raster.teselas(recorte):
                arr = tesela.array
                if not arr.any():  # el recorte codifica fuera de imagen/zona como RGB 0
                    if respaldo is None:
                        respaldo = tesela
                    continue
                hay_datos = True
                prior = _rasterizar(prior_geom, tesela.transform, arr.shape[:2])
                if config.TECHOS_MODO and hasattr(segmentador, "techos"):
                    from . import techos

                    usar = "osm" in config.TECHOS_MODO
                    forma = arr.shape[:2]
                    segmentador.techos = techos.mascara_huellas(tesela.transform, forma) if usar else None
                probs, diag = _predecir(segmentador, arr, prior)
                diagnosticos.append(diag)
                yield tesela, probs
            if not hay_datos and respaldo is not None:
                # Mantener el contrato del mosaico para recortes completamente vacíos.
                probs, _ = _predecir(segmentador, respaldo.array, None)
                yield respaldo, np.zeros_like(probs)

        mosaico = raster.mosaico(con_probs(), recorte, tmp / "probs.tif", compress=None)  # temporal
        with rasterio.open(mosaico) as src:
            transform = src.transform
            clases = np.empty((src.height, src.width), dtype=np.uint8)
            for _, ventana in src.block_windows(1):
                probs = src.read(window=ventana)
                filas, columnas = ventana.toslices()
                clases[filas, columnas] = np.where(probs.sum(0) > 0, probs.argmax(0), DESCONOCIDO)
        with rasterio.open(recorte) as src:
            datos = src.dataset_mask() > 0
            gsd = float(abs(src.transform.a))
            rgb = src.read([1, 2, 3]).astype(np.float32) / 255.0
        if datos.shape != clases.shape:
            raise ValueError("el mosaico y el recorte difieren de tamaño")

    en_zona = _rasterizar(zona, transform, clases.shape).astype(bool)
    px_m2 = abs(transform.a * transform.e)
    zona_px = max(int(en_zona.sum()), int(round(zona_total.area / px_m2)))
    con_datos_px = int((en_zona & datos).sum())
    cobertura = 100.0 * con_datos_px / zona_px if zona_px else 0.0
    # El fondo queda separado de los píxeles desconocidos que sí tienen imagen.
    sin_imagen = 255
    clases = np.where(en_zona & datos, clases, sin_imagen).astype(np.uint8)
    polis = vectorizar.a_poligonos(clases, transform, gsd_m=gsd)
    por_clase = {
        k: geo.solo_poligonos(g.intersection(zona))
        for k, g in polis.items()
        if k != sin_imagen
    }

    por_clase[SOMBRA_CLASE] = _parches_sombra(rgb, clases, transform, zona, gsd)
    if "escalon" in config.BORDE_MODO:  # escalon y escalon_cont
        por_clase[IMAGEN_CLASE] = (rgb.mean(0).astype(np.float32), transform, rgb)
    return zona_px, con_datos_px, px_m2, cobertura, por_clase, diagnosticos, gsd


def _parches_sombra(rgb, clases, transform, zona, gsd=None):
    """Polígonos de sombra (contexto.detectar_sombra) dentro de la zona; None si no hay."""
    from rasterio import features
    from shapely.geometry import shape

    mask = contexto.detectar_sombra(rgb, clases, clases == ASFALTO, gsd)
    if not mask.any():
        return None
    etiquetas, n = componentes_conectados(mask)
    tam = np.bincount(etiquetas.ravel(), minlength=n + 1)
    mask &= (tam >= config.px_area_gsd(config.SOMBRA_MIN_PX, gsd))[etiquetas] & (etiquetas > 0)
    formas = features.shapes(mask.astype(np.uint8), mask=mask, transform=transform)
    polis = [shape(g) for g, v in formas if v == 1]
    return geo.solo_poligonos(unary_union(polis).intersection(zona)) if polis else None


def _extra_teselas(orto) -> dict:
    """Metadatos por tesela y rango de fechas si la ortofoto es un mosaico."""
    teselas = getattr(orto, "teselas", None)
    if not teselas:
        return {}
    fechas = sorted(t["fecha"] for t in teselas if t.get("fecha"))
    return {
        "teselas_imagen": teselas,
        "fecha_imagen_min": fechas[0] if fechas else None,
        "fecha_imagen_max": fechas[-1] if fechas else None,
    }


def _predecir(segmentador, arr, prior):
    """Usa el diagnóstico si el segmentador lo ofrece; si no, diagnóstico vacío."""
    f = getattr(segmentador, "predecir_con_diagnostico", None)
    if f is not None:
        return f(arr, prior)
    return segmentador.predecir(arr, prior), {}

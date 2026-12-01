"""Medición de asfalto a partir de píxeles de una ortofoto (docs/CONTRATOS_IA.md, Etapa 3).

Etiqueta `tipo: "medicion_imagen"`: distinta de la estimación cartográfica (carriles × ancho).
"""

from __future__ import annotations

import math
import tempfile
from collections.abc import Callable
from pathlib import Path

import numpy as np
from shapely import from_wkb, to_wkb
from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import area, cache_medicion, config, contexto, corridor, geo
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


def envolvente_calzada(corredor: corridor.Corredor):
    """Unión de buffers de las cotas por vía (cota superior para la ampliación de zona)."""
    return unary_union([eje.buffer(c) for _, eje, c in cotas_calzada(corredor) if eje is not None])


ESTADOS_BORDE = ("fiable", "interpolado", "incierto")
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
) -> dict:
    segmentador = crear_segmentador() if segmentador is None else segmentador
    if fetch is not None:
        return _medir(
            nombre, orto, segmentador, fetch=fetch, max_pixeles=max_pixeles, incluir_utm=incluir_utm,
        )
    clave = (
        nombre.strip(), cache_medicion.firma_ortofoto(orto.ruta), orto.gsd_m, orto.fuente, orto.licencia,
        orto.fecha, getattr(orto, "fecha_hasta", None), segmentador.nombre, segmentador.version,
        getattr(segmentador, "firma_pesos", None), cache_medicion.firma(config.RUTA_INDICE), max_pixeles,
        getattr(segmentador, "contexto", True), _firma_codigo(),
    )

    def calcular():
        r = _medir(nombre, orto, segmentador, max_pixeles=max_pixeles, incluir_utm=True)
        return r | {"_poligonos_utm": {str(k): to_wkb(v, hex=True) for k, v in r["_poligonos_utm"].items()}}

    r = cache_medicion.ejecutar("medicion-v5", clave, calcular)
    r = dict(r)
    poligonos = r.pop("_poligonos_utm")
    if incluir_utm:
        r["_poligonos_utm"] = {int(k): from_wkb(v) for k, v in poligonos.items()}
    return r


def _medir(
    nombre: str,
    orto,
    segmentador: Segmentador | None = None,
    *,
    fetch: Callable[[str], dict] | None = None,
    max_pixeles: int | None = None,
    incluir_utm: bool = False,
) -> dict:
    if segmentador is None:
        segmentador = crear_segmentador()
    raster, vectorizar = _modulos()
    corredor = corridor.identificar(nombre, fetch=fetch) if fetch else corridor.identificar(nombre)
    zona, prior_geom = zona_y_calzadas(corredor)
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

    def _u(*claves):
        gs = [por_clase[k] for k in claves if k in por_clase]
        return unary_union(gs) if gs else None

    if getattr(segmentador, "contexto", True):
        ctx = contexto.reconstruir(
            por_clase.get(ASFALTO), cotas_calzada(corredor), gsd,
            {
                "sombra": sombra, "follaje": _u(VEGETACION), "desconocido": _u(DESCONOCIDO),
                "nopavimento": _u(CONCRETO, BANQUETA, CAMELLON), "otro": _u(OTRO),
                "dominio": unary_union(list(por_clase.values())).buffer(0.1),
            },
        )  # fmt: skip
    else:  # línea base: asfalto visible tal cual, sin modelo de calzada ni inferencia
        vacio = Polygon()
        ctx = {
            "directo": por_clase.get(ASFALTO) or vacio, "inferido_sombra": vacio, "inferido_vehiculo": vacio,
            "inferido_follaje": vacio, "excluido": vacio, "incierto": vacio, "bordes": [], "anchos": [],
        }  # fmt: skip
    inferido = unary_union([ctx["inferido_sombra"], ctx["inferido_vehiculo"], ctx["inferido_follaje"]])
    if por_clase.get(ASFALTO) is not None:
        por_clase[ASFALTO] = unary_union([ctx["directo"], inferido])
    contiguo = ctx["excluido"]
    directo_m2 = float(ctx["directo"].area)
    inf_m2 = {k: float(ctx[f"inferido_{k}"].area) for k in ("sombra", "vehiculo", "follaje")}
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
    bordes = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "geometry": geo.a_geojson(ln),
             "properties": {"via_id": vid, "lado": lado, "estado": ESTADOS_BORDE[est]}}
            for vid, lado, est, ln in ctx["bordes"]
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
    return {
        **({"_poligonos_utm": por_clase} if incluir_utm else {}),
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
            "por_follaje": inf_m2["follaje"],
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

        def con_probs():
            for tesela in raster.teselas(recorte):
                arr = tesela.array
                prior = _rasterizar(prior_geom, tesela.transform, arr.shape[:2])
                probs, diag = _predecir(segmentador, arr, prior)
                diagnosticos.append(diag)
                yield tesela, probs

        mosaico = raster.mosaico(con_probs(), recorte, tmp / "probs.tif")
        with rasterio.open(mosaico) as src:
            probs = src.read()
            transform = src.transform
        cubierto = probs.sum(0) > 0
        clases = np.where(cubierto, probs.argmax(0), DESCONOCIDO).astype(np.uint8)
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

    por_clase[SOMBRA_CLASE] = _parches_sombra(rgb, clases, transform, zona)
    return zona_px, con_datos_px, px_m2, cobertura, por_clase, diagnosticos, gsd


def _parches_sombra(rgb, clases, transform, zona):
    """Polígonos de sombra (contexto.detectar_sombra) dentro de la zona; None si no hay."""
    from rasterio import features
    from shapely.geometry import shape

    mask = contexto.detectar_sombra(rgb, clases, clases == ASFALTO)
    if not mask.any():
        return None
    etiquetas, n = componentes_conectados(mask)
    tam = np.bincount(etiquetas.ravel(), minlength=n + 1)
    mask &= (tam >= config.SOMBRA_MIN_PX)[etiquetas] & (etiquetas > 0)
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

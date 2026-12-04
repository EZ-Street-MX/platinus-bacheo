"""Medición unificada: el usuario solo da el nombre; el sistema decide imagen o estimación.

- Donde una ortofoto registrada cubre el corredor: medición por imagen (v5.1 contextual:
  directo / inferido / incierto; con >= 2 fechas, multitemporal). Categoría `medido`, `inferido`, `incierto`.
- Donde no hay imagen: estimación (carriles × ancho, sin puntos) CON INTERVALO empírico
  (ver `calibrar_estimado`).
- La parte medida reemplaza a la estimada en su huella (sin doble conteo).
Nunca se presenta una estimación como medición ni se afirma un porcentaje de precisión.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import unicodedata
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import shapely
from shapely import from_wkb
from shapely.geometry import shape
from shapely.ops import unary_union

from . import (
    area,
    ciudad,
    config,
    corridor,
    diagnostico,
    geo,
    hibrido,
    material_indicios,
    medicion,
    pipeline,
    raster,
    vision_existencia,
)
from .fuente_inegi import LICENCIA as LICENCIA_INEGI

CATEGORIAS = ("medido", "inferido", "estimado", "incierto")
NOTA_CALIBRACION = (
    "empírico: factores derivados de los tramos donde coexisten medición por imagen y estimado "
    "(semilla n=1: Periférico Sur, docs/evaluacion/hibrido.md, -49.6 %); recalibrar con más tramos medidos. "
    "Es un intervalo de sensibilidad empírica, no un intervalo de confianza estadístico."
)
MIN_ESTIMADO_CALIBRACION_M2 = 100.0


def _a_utm(geojson: dict | None):
    geojson = geo.geometria_plana(geojson)  # acepta FeatureCollection (diagnóstico por polígono)
    if not geojson:
        return shapely.Polygon()
    return shapely.transform(shape(geojson), lambda c: np.column_stack(geo._IDA.transform(c[:, 0], c[:, 1])))


# --- calibración del estimado ---
def _semilla() -> dict:
    return {
        "Periférico Sur": {
            "nombre": "Periférico Sur", "ratio": config.EST_FACTOR_SUPERIOR, "semilla": True,
            "origen": "docs/evaluacion/hibrido.md (estimado -49.6 % vs imagen v5.1, n=1)",
        }
    }  # fmt: skip


def _leer_calibracion() -> dict:
    try:
        return json.loads(Path(config.RUTA_CALIBRACION_ESTIMADO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def factores_estimado() -> tuple[float, float]:
    """(factor_inferior, factor_superior) vigentes: calibrados si existen, si no la semilla de config."""
    c = _leer_calibracion()
    if c.get("factor_superior"):
        return float(c["factor_inferior"]), float(c["factor_superior"])
    return _factor_inferior_base(), config.EST_FACTOR_SUPERIOR


def _factor_inferior_base() -> float:
    return config.RANGO_ANCHO_CARRIL_M[0] / config.ANCHO_CARRIL_M


def _clave_tramo(nombre: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", nombre.lower())
    return " ".join("".join(c for c in sin_tildes if unicodedata.category(c) != "Mn").split())


def calibrar_estimado(tramos: list[dict] | None = None) -> dict:
    """Recalcula los factores del intervalo del estimado con TODOS los tramos con imagen y estimado.

    Cada tramo: {nombre, imagen_m2, estimado_m2}. Se fusionan con los guardados en
    `data/calibracion_estimado.json` (un tramo medido de nuevo reemplaza al anterior y a la semilla).
    ratio = imagen/estimado. Superior = máx. de ratios (n<5) o percentil 90;
    inferior = min(ancho_min/nominal, mín. ratio).
    """
    previo = _leer_calibracion()
    guardados = dict(previo.get("tramos", {}))
    for t in tramos or []:
        if t.get("estimado_m2", 0) < MIN_ESTIMADO_CALIBRACION_M2 or t.get("imagen_m2", 0) <= 0:
            continue
        guardados[_clave_tramo(t["nombre"])] = {
            "nombre": t["nombre"], "imagen_m2": round(t["imagen_m2"], 1),
            "estimado_m2": round(t["estimado_m2"], 1),
            "ratio": round(t["imagen_m2"] / t["estimado_m2"], 4),
            **({"ortofotos": t["ortofotos"]} if t.get("ortofotos") else {}),
        }  # fmt: skip
    efectivos = {k: v for k, v in guardados.items() if not v.get("semilla")}
    for k, v in _semilla().items():
        if _clave_tramo(k) not in efectivos:  # la medición real del mismo tramo sustituye a la semilla
            efectivos[_clave_tramo(k)] = v
    ratios = [v["ratio"] for v in efectivos.values()]
    sup = max(ratios) if len(ratios) < 5 else float(np.percentile(ratios, 90))
    # con pocos tramos medidos se conserva como mínimo el factor semilla (conservador)
    semilla_sup = config.EST_FACTOR_SUPERIOR if len(ratios) < config.EST_MIN_TRAMOS else 1.0
    out = {
        "n_tramos": len(ratios),
        "n_tramos_medidos": sum(not v.get("semilla") for v in efectivos.values()),
        "factor_inferior": round(min(_factor_inferior_base(), min(ratios)), 4),
        "factor_superior": round(max(1.0, sup, semilla_sup), 4),
        "tramos": {k: v for k, v in efectivos.items()},
        "nota": NOTA_CALIBRACION,
        "actualizado_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    ruta = Path(config.RUTA_CALIBRACION_ESTIMADO)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)
    return out


# --- selección de imágenes ---
def _grupos(imgs: list[dict]) -> list[list[dict]]:
    """Componentes conexos por solape de huellas: cada grupo se mide una vez (sin doble conteo)."""
    for i in imgs:
        i["_h"] = from_wkb(i["huella"])
    grupos: list[list[dict]] = []
    for im in imgs:
        tocan = [
            g
            for g in grupos
            if any(im["_h"].intersects(o["_h"]) and im["_h"].intersection(o["_h"]).area > 0 for o in g)
        ]
        nuevo = [im] + [o for g in tocan for o in g]
        grupos = [g for g in grupos if g not in tocan] + [nuevo]
    return grupos


def _dif_robusta(a, b):
    """a − b solo con partes poligonales; si GEOS falla por robustez, reintenta con precisión de 1 cm."""

    def poli(g):
        g = shapely.make_valid(g)
        ps = [p for p in shapely.get_parts(g) if p.geom_type == "Polygon" and not p.is_empty]
        return unary_union(ps) if ps else shapely.Polygon()

    a, b = poli(a), poli(b)
    try:
        r = a.difference(b)
    except shapely.errors.GEOSException:
        r = a.buffer(0.01).buffer(-0.01).difference(b.buffer(0.01))
    return poli(r)


def _edad_anos(fecha: str | None) -> int | None:
    try:
        return date.today().year - int(str(fecha)[:4])
    except (TypeError, ValueError):
        return None


def _referencia(grupo: list[dict]) -> tuple[dict, list[dict]]:
    ordenado = sorted(grupo, key=lambda i: (i["gsd_m"], -(int((i["fecha"] or "0000")[:4]))))
    return ordenado[0], ordenado[1:]


def _campanas(grupo: list[dict]) -> list[list[dict]]:
    """Agrupa por campaña (misma fuente y año, GSD ±5 %): hojas contiguas de un vuelo forman un mosaico,
    no una «fecha adicional». La primera campaña es la referencia (menor GSD, más reciente)."""
    ref, resto = _referencia(grupo)
    campanas: list[list[dict]] = []
    for im in [ref, *resto]:
        for c in campanas:
            c0 = c[0]
            if (
                im["fuente"] == c0["fuente"]
                and (im["fecha"] or "")[:4] == (c0["fecha"] or "")[:4]
                and abs(im["gsd_m"] - c0["gsd_m"]) <= 0.05 * c0["gsd_m"]
            ):
                c.append(im)
                break
        else:
            campanas.append([im])
    return campanas


def _abrir_campana(c: list[dict]):
    meta = dict(fuente=c[0]["fuente"], licencia=c[0]["licencia"], fecha=c[0]["fecha"])
    if len(c) == 1:
        return raster.abrir(Path(c[0]["ruta"]), **meta)
    rutas = sorted(Path(i["ruta"]).resolve() for i in c)
    clave = hashlib.sha1("|".join(map(str, rutas)).encode()).hexdigest()[:16]
    # el VRT referencia las hojas por nombre relativo: va en su misma carpeta
    return raster.abrir_conjunto(rutas, rutas[0].parent / f"_mosaico_{clave}.vrt", **meta)


def _asegurar_inegi(nombre: str) -> list[str]:
    """Descarga/registra las hojas INEGI 1 m que falten; un fallo de red no impide medir con lo que haya."""
    from . import fuente_inegi

    try:
        r = fuente_inegi.asegurar_vialidad(nombre)
    except Exception as exc:  # noqa: BLE001
        return [f"INEGI: no se pudieron verificar hojas ({str(exc)[:120]})"]
    return [f"INEGI: hoja {e}" for e in r["errores"]] + (
        [f"INEGI: hojas descargadas ahora: {', '.join(r['registradas'])}"] if r["registradas"] else []
    )


def _area_en(franjas, geoms) -> np.ndarray:
    """Área de cada franja cubierta por `geoms` (polígonos sin solapes entre sí), con índice espacial."""
    partes = [p for g in geoms if g is not None and not g.is_empty for p in shapely.get_parts(g)]
    res = np.zeros(len(franjas))
    if not partes:
        return res
    partes = np.array(partes, dtype=object)
    i, j = shapely.STRtree(partes).query(franjas, predicate="intersects")
    np.add.at(res, i, shapely.area(shapely.intersection(franjas[i], partes[j])))
    return res


def _tramos_sin_evidencia(corr, zona_estimada, resultado, orto=None, motivos: list | None = None):
    """Tramos con imagen válida pero poco asfalto visible cerca del eje vigente.

    Con `orto`, añade la prueba de existencia independiente del clasificador (vision_existencia): banda de
    calzada sin contraste/bordes frente a sus laterales y sin aspecto de pavimento (monte, labrantío)."""
    clases = resultado["geometrias_clases"]
    pavimento = _a_utm(clases.get("directo"))
    # Clases base vectorizadas por medicion. Las zonas NoData quedan fuera.
    # Clases base vectorizadas por medicion (sin solapes entre sí). Las zonas NoData quedan fuera.
    datos = [
        _a_utm(g) for nombre, g in clases.items()
        if nombre in {"asfalto", "concreto", "banqueta", "camellon", "vegetacion", "desconocido", "otro"}
    ]  # fmt: skip
    candidatos = []
    for via in corr.vias:
        doble = corr.sentidos[via.id] == corridor.SENT_AMBOS
        ancho = area.ancho_via(via.tags, doble, config.ANCHO_CARRIL_M, config.RANGO_ANCHO_CARRIL_M)
        ejes = list(area.cortar(via.linea, config.EVID_TRAMO_M))
        if not ejes:
            continue
        franjas = shapely.buffer(np.array(ejes, dtype=object), config.EVID_FRANJA_M, cap_style="flat")
        a = shapely.area(franjas)
        con_datos = _area_en(franjas, datos) >= config.EVID_DATOS_MIN * a
        sin_pav = _area_en(franjas, [pavimento]) < config.EVID_PAVIMENTO_MIN * a
        for i in np.flatnonzero(con_datos & sin_pav & (a > 0)):
            candidatos.append(area.buffer_linea(ejes[i], ancho.nom_m).intersection(zona_estimada))
        if config.EXIST_ACTIVO and getattr(orto, "ruta", None) is not None:
            invisibles = vision_existencia.tramos_no_visibles(
                [(via.linea, ancho.nom_m)], orto.ruta, orto.gsd_m
            )
            if invisibles:
                if motivos is not None and vision_existencia.MOTIVO not in motivos:
                    motivos.append(vision_existencia.MOTIVO)
                candidatos += [g.intersection(zona_estimada) for g in invisibles]
    return unary_union(candidatos)


def medir_vialidad(
    nombre: str,
    *,
    fetch=None,
    carpeta: Path | None = None,
    ocupado: dict | None = None,
    registrar_calibracion=True,
) -> dict:
    kw = {"fetch": fetch} if fetch else {}
    auto = fetch is None and carpeta is None and config.AUTO_INEGI
    avisos_inegi = _asegurar_inegi(nombre) if auto else []
    corr = corridor.identificar(nombre, **kw)
    zona, _ = medicion.zona_y_calzadas(corr)
    base = hibrido.medir_hibrido(nombre, ocupado=ocupado, **kw)
    v = base["vialidades"][0]
    neta = _a_utm(v.get("geometria"))  # asfalto estimado confirmado (superficie OSM)
    no_conf = _a_utm(v.get("geometria_no_confirmado"))  # superficie OSM no confirmada como asfalto
    todo_est = unary_union([neta, no_conf])  # lo que la imagen mide sin importar la etiqueta OSM
    avisos = list(v["advertencias"]) + avisos_inegi

    imgs = [
        i for i in ciudad.imagenes(carpeta)
        if i["gsd_m"] <= config.gsd_max(i["fuente"]) or config.VIGIA_PERMITE_CONTEXTO_COMO_MEDICION
    ]  # fmt: skip
    imgs = [i for i in imgs if from_wkb(i["huella"]).intersection(zona).area > 0]
    medidos, inferidos, inciertos, excluidos, bordes, fuentes_img, usadas = [], [], [], [], [], [], []
    fechas_img: list[str] = []
    sin_evidencia = []
    piezas_causa: list = []  # diagnóstico del incierto (platinus.diagnostico); no altera áreas
    ref_diag = None
    motivo_hist = "tramo_sin_evidencia"
    huella = shapely.Polygon()
    for grupo in _grupos(imgs):
        campanas = _campanas(grupo)
        ref, extras = campanas[0][0], [c[0] for c in campanas[1:]]
        orto = _abrir_campana(campanas[0])
        adic = [_abrir_campana(c) for c in campanas[1:]]
        try:
            r = medicion.medir(nombre, orto, **kw, **({"ortos_adicionales": adic} if adic else {}))
        except Exception as exc:  # noqa: BLE001 - una imagen defectuosa no tumba la vialidad
            avisos.append(
                f"imagen {Path(ref['ruta']).stem} no se pudo medir ({str(exc)[:120]}): se usa estimación"
            )
            continue
        edad = _edad_anos(ref["fecha"])
        dudoso = shapely.Polygon()
        if ref["licencia"] == LICENCIA_INEGI and edad is not None and edad > config.IMAGEN_ANTIGUA_ANOS:
            motivos_exist: list[str] = []
            dudoso = _tramos_sin_evidencia(corr, todo_est, r, orto, motivos_exist)
            if not dudoso.is_empty:
                sin_evidencia.append(dudoso)
                if motivos_exist:
                    motivo_hist = "via_no_visible_en_imagen"
                avisos.append(
                    f"INEGI {ref['fecha'][:4]}: tramos del eje actual con poca evidencia visible; "
                    "posible obra posterior, oclusión o desalineación. Se marcan como inciertos."
                    + "".join(f" Motivo: {m}." for m in motivos_exist)
                )
        if r["asfalto_total_m2"] + r["incierto_m2"] <= 0 and dudoso.is_empty:
            continue
        g = r["geometrias_clases"]
        medidos.append(_a_utm(g.get("directo")).difference(dudoso))
        inferidos.append(_a_utm(g.get("inferido")).difference(dudoso))
        inciertos.append(_a_utm(g.get("incierto")))
        piezas_causa += [
            (c["causa"], c["detalle"], _a_utm(c["geometria"])) for c in r.get("incierto_causas", [])
        ]
        if ref_diag is None and getattr(orto, "ruta", None) is not None:
            ref_diag = (orto.ruta, orto.gsd_m)
        excluidos.append(_a_utm(g.get("excluido")))
        bordes += [f for f in r.get("bordes_calzada", {}).get("features", [])]
        huella = unary_union([huella] + [i["_h"] for i in grupo])
        usadas += [Path(i["ruta"]).stem for i in grupo]
        fechas_img += [i["fecha"] or "s/f" for i in grupo]
        fuentes_img.append(
            f"Imagen: {ref['fuente']} ({ref['licencia']}), fecha {ref['fecha'] or 's/f'}, "
            f"GSD {ref['gsd_m']:.3f} m"
            + (f", mosaico de {len(campanas[0])} hojas" if len(campanas[0]) > 1 else "")
            + (f"; {len(extras)} fecha(s) adicional(es) multitemporal" if extras else "")
        )
        avisos += [a for a in r.get("advertencias", []) if a not in avisos]
        if edad is not None and edad > config.IMAGEN_ANTIGUA_ANOS:
            avisos.append(
                f"imagen de referencia {ref['fuente']} de {ref['fecha'][:4]} ({edad} años): obras "
                "posteriores (ampliaciones, repavimentación, vías nuevas) no aparecen"
            )

    directo = unary_union(medidos or [shapely.Polygon()])
    inferido = unary_union(inferidos or [shapely.Polygon()]).difference(directo)
    incierto = unary_union(inciertos or [shapely.Polygon()]).difference(directo).difference(inferido)
    excluido = unary_union(excluidos or [shapely.Polygon()])
    duda_historica = _dif_robusta(_dif_robusta(unary_union(sin_evidencia), directo), excluido)
    inferido = inferido.difference(duda_historica)
    incierto = unary_union([incierto, duda_historica])
    en_huella = todo_est.intersection(huella) if not huella.is_empty else shapely.Polygon()
    estimado = geo.solo_poligonos(neta.difference(huella)) if not huella.is_empty else neta
    if not huella.is_empty:
        no_conf = geo.solo_poligonos(no_conf.difference(huella))
    incierto = unary_union([incierto, no_conf]).difference(directo).difference(inferido)
    trozos = diagnostico.particionar(
        [("cambio_historico", motivo_hist, duda_historica), *piezas_causa],
        incierto,
        ruta=ref_diag[0] if ref_diag else None,
        gsd_m=ref_diag[1] if ref_diag else None,
        referencia=directo,
    )
    rechazados = [t for t in trozos if t.get("destino") == "rechazado"]
    if (
        rechazados
    ):  # terreno sin calzada visible: sale de «incierto» (no hay asfalto que medir) y no suma al total
        trozos = [t for t in trozos if t.get("destino") != "rechazado"]
        incierto = incierto.difference(unary_union([t["geom"] for t in rechazados]))

    m2 = {
        "medido": directo.area, "inferido": inferido.area,
        "estimado": estimado.area, "incierto": incierto.area,
    }  # fmt: skip
    m2_rechazado = round(sum(t["area_m2"] for t in rechazados), 2)
    m2 = {k: round(x, 2) for k, x in m2.items()}
    fi, fs = factores_estimado()
    est_int = [round(m2["estimado"] * fi, 2), round(m2["estimado"] * fs, 2)]
    sin_incierto = m2["medido"] + m2["inferido"]
    tot_int = [round(sin_incierto + est_int[0], 2), round(sin_incierto + m2["incierto"] + est_int[1], 2)]
    cobertura = round(100.0 * en_huella.area / todo_est.area, 2) if todo_est.area > 0 else 0.0
    if not usadas:
        avisos.append(
            "sin imagen abierta submétrica que cubra la vialidad: TODO es estimación (carriles × ancho) con "
            f"intervalo empírico [{fi:.2f}×, {fs:.2f}×]; no es una medición"
        )
    else:
        avisos.append(f"la imagen cubre {cobertura:.1f} % de la superficie estimada; el resto es estimación")
    if m2["estimado"] > 0:
        avisos.append(f"estimado: {NOTA_CALIBRACION}")

    area_calibrable = en_huella.difference(duda_historica).area
    if usadas and registrar_calibracion and area_calibrable > 0:
        calibrar_estimado([{
            "nombre": v["nombre_osm"], "imagen_m2": m2["medido"] + m2["inferido"],
            "estimado_m2": area_calibrable, "ortofotos": sorted(usadas),
        }])  # fmt: skip

    gc = {
        "medido": geo.a_geojson(directo), "inferido": geo.a_geojson(inferido),
        "estimado": geo.a_geojson(estimado), "incierto": geo.a_geojson(incierto),
        "excluido": geo.a_geojson(excluido),
    }  # fmt: skip
    if rechazados:
        gc["rechazado"] = diagnostico.a_featurecollection(rechazados, geo.a_geojson)
    if trozos:  # contrato del mapa (docs/contrato-diagnostico.md): incierto = FeatureCollection con causa
        gc["incierto"] = diagnostico.a_featurecollection(trozos, geo.a_geojson)
    img_txt = "; ".join(fuentes_img) or "sin imagen"
    fecha_txt = ", ".join(sorted(set(fechas_img))) or "n/d"
    meta_cat = {
        "medido": {"modo": "imagen directa", "fuente": img_txt, "fecha": fecha_txt},
        "inferido": {"modo": "imagen, inferido", "fuente": img_txt, "fecha": fecha_txt},
        "incierto": {"modo": "imagen, no explicado", "fuente": img_txt, "fecha": fecha_txt},
        "estimado": {"modo": "estimación carriles × ancho (no medición)", "fuente": v["fuentes"][0],
                     "fecha": "según fuente OSM"},
        "excluido": {"modo": "excluido (no cuenta en el total)", "fuente": img_txt, "fecha": fecha_txt},
    }  # fmt: skip
    total = round(m2["medido"] + m2["inferido"] + m2["estimado"], 2)
    v.update(
        {
            "modo": "unificado",
            "m2_por_categoria": m2,
            "cobertura_imagen_pct": cobertura,
            "estimado_intervalo_m2": est_int,
            "total_intervalo_m2": tot_int,
            "factores_estimado": {
                "inferior": fi,
                "superior": fs,
                "n_tramos": _leer_calibracion().get("n_tramos", 1),
            },
            "ortofotos_usadas": usadas,
            "categorias_meta": meta_cat,
            "geometrias_categorias": gc,
            "bordes_imagen": {"type": "FeatureCollection", "features": bordes},
            "neta_asfalto_m2": total,
            "no_confirmado_m2": m2["incierto"],
            "rango_no_confirmado_m2": [m2["incierto"], m2["incierto"]],
            "incierto_causas_m2": diagnostico.m2_por_causa(trozos),
            "rechazado_m2": m2_rechazado,
            "rechazado_causas_m2": diagnostico.m2_por_causa(rechazados),
            "excluido_m2": round(excluido.area, 2),
            "rango_neta_m2": tot_int,
            "geometria": geo.a_geojson(unary_union([directo, inferido, estimado])),
            "advertencias": avisos,
        }
    )
    if config.MATERIAL_INDICIOS:
        try:
            poli = unary_union([directo, inferido, estimado])
            v["material_indicios"] = material_indicios.para_via(corr, poli)
        except Exception as exc:  # noqa: BLE001 - capa informativa, nunca rompe la medición
            v["material_indicios"] = {"error": str(exc)[:120]}
    v["fuentes"] = (
        [f for f in v["fuentes"] if not f.startswith("Anchos:")]
        + ["Anchos estimados: carriles × ancho (supuesto), intervalo empírico, sin puntos de control"]
        + fuentes_img
    )
    return {
        "vialidades": [v], "totales": pipeline._totales([v]), "supuestos": base["supuestos"],
        "segmentacion_m": None, "modo": "unificado",
    }  # fmt: skip


def medir_auto(
    nombres: list[str] | str, *, fetch=None, carpeta: Path | None = None, registrar_calibracion=True,
) -> dict:
    if isinstance(nombres, str):
        nombres = [nombres]
    vias, ocupado = [], {v: shapely.Polygon() for v in area.VARIANTES}
    for n in nombres:
        try:
            vias += medir_vialidad(
                n, fetch=fetch, carpeta=carpeta, ocupado=ocupado, registrar_calibracion=registrar_calibracion,
            )["vialidades"]
        except (corridor.ViaNoEncontrada, ValueError) as exc:
            vias.append({"encontrada": False, "nombre_consultado": n, "advertencias": [str(exc)[:300]]})
    ok = [v for v in vias if v.get("encontrada")]
    tot = pipeline._totales(vias)
    tot["m2_por_categoria"] = {c: round(sum(v["m2_por_categoria"][c] for v in ok), 2) for c in CATEGORIAS}
    return {"vialidades": vias, "totales": tot, "supuestos": config.supuestos(), "modo": "unificado"}


def _imprimir(res: dict) -> None:
    for v in res["vialidades"]:
        if not v.get("encontrada"):
            print(f"[no encontrada] {v['nombre_consultado']}: {'; '.join(v['advertencias'])}")
            continue
        print(f"{v['nombre_osm']}: total {v['neta_asfalto_m2']:,.0f} m² (rango {v['rango_neta_m2']})")
        print(f"  por categoría m²: {v['m2_por_categoria']}")
        print(
            f"  cobertura imagen {v['cobertura_imagen_pct']} %  "
            f"estimado intervalo {v['estimado_intervalo_m2']}"
        )
        print(f"  fuentes: {v['fuentes']}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="platinus.unificada", description="Medición unificada automática")
    p.add_argument("nombres", nargs="+")
    p.add_argument("--json", metavar="ARCHIVO")
    p.add_argument("--kmz", metavar="ARCHIVO")
    p.add_argument("--congelado", action="store_true", help="usa insumos locales sin actualizar calibración")
    a = p.parse_args(argv)
    if a.congelado:
        if not config.RUTA_INDICE.is_file():
            p.error("--congelado requiere el índice OSM local")
        res = medir_auto(a.nombres, carpeta=config.DATA_DIR / "ortofotos", registrar_calibracion=False)
    else:
        res = medir_auto(a.nombres)
    _imprimir(res)
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    if a.kmz:
        from . import kml

        Path(a.kmz).write_bytes(kml.to_kmz(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

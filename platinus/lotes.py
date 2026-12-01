"""Trabajos temporales por lotes, con cálculo por proceso y consolidación ordenada."""

import logging
import multiprocessing
import os
import threading
from concurrent.futures import Executor, ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from uuid import uuid4

from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import area, config, corridor, geo, medicion, pipeline, raster, vectorizar
from .segmentacion import ASFALTO, CONCRETO, DESCONOCIDO, NOMBRES_CLASE

_LOG = logging.getLogger(__name__)
_MAX_PIXELES = 4_000_000
_LIMITE_MEMORIA = 4 * 1024**3
_TTL = 30 * 60


class ColaLlena(RuntimeError):
    """Se alcanzó el límite de trabajos activos."""


def _limitar_memoria():
    # RLIMIT_AS actúa por proceso en Linux. El límite de píxeles se aplica en todas las plataformas.
    if os.name == "posix" and hasattr(os, "sched_getaffinity"):
        import resource

        _, duro = resource.getrlimit(resource.RLIMIT_AS)
        blando = _LIMITE_MEMORIA if duro == resource.RLIM_INFINITY else min(duro, _LIMITE_MEMORIA)
        resource.setrlimit(resource.RLIMIT_AS, (blando, duro))


def _ocupado():
    return {k: Polygon() for k in area.VARIANTES}


def _calcular(tipo, nombre, opciones, ortofoto):
    if tipo == "estimacion":
        corr = corridor.identificar(nombre)
        preparada = pipeline.preparar_vialidad(
            corr,
            opciones["seg_m"],
            opciones["ancho_carril_m"],
            opciones.get("overrides"),
        )
        previo = pipeline.superficies_vialidad(preparada, _ocupado())
        return pipeline.finalizar_vialidad(preparada, _ocupado(), previo), (preparada, previo)
    ruta, meta, *resto = ortofoto
    extras = [
        raster.abrir(Path(r), fuente=m["fuente"], licencia=m["licencia"], fecha=m.get("fecha"))
        for r, m in (resto[0] if resto else [])
    ]
    orto = raster.abrir(
        Path(ruta),
        fuente=meta["fuente"],
        licencia=meta["licencia"],
        fecha=meta.get("fecha"),
    )
    resultado = medicion.medir(
        nombre, orto, max_pixeles=_MAX_PIXELES, incluir_utm=True, ortos_adicionales=extras or None
    )
    poligonos = resultado.pop("_poligonos_utm")
    return {"nombre_consultado": nombre, **resultado}, poligonos


def _deduplicar_medicion(vialidades, brutos):
    # Usar la huella de todas las clases, porque dos inferencias pueden clasificar un mismo píxel distinto.
    huellas = [{0: unary_union(list(polis.values()))} if polis else {} for polis in brutos]
    propias, cedidas = vectorizar.deduplicar(huellas)
    finales = []
    for v, polis, propia, cedida in zip(vialidades, brutos, propias, cedidas, strict=True):
        if not polis or not cedida:
            finales.append(v)
            continue
        recortadas = {k: geo.solo_poligonos(g.intersection(propia[0])) for k, g in polis.items()}
        areas = vectorizar.area_por_clase(recortadas)
        desconocido_cedido = polis.get(DESCONOCIDO, Polygon()).area - areas.get(DESCONOCIDO, 0)
        geometrias = {nombre: geo.a_geojson(recortadas.get(k)) for k, nombre in NOMBRES_CLASE.items()}
        finales.append(
            {
                **v,
                "asfalto_m2": areas.get(ASFALTO, 0.0),
                "concreto_m2": areas.get(CONCRETO, 0.0),
                "desconocido_m2": max(0.0, v["desconocido_m2"] - desconocido_cedido),
                "excluidas_m2": {nombre: areas.get(k, 0.0) for k, nombre in NOMBRES_CLASE.items() if k >= 3},
                "compartida_m2": cedida,
                "geometria_asfalto": geometrias["asfalto"],
                "geometrias_clases": geometrias,
            }
        )
    return finales


def _finalizar(tipo, vialidades, brutos, opciones, ortofoto):
    if tipo == "medicion":
        return {
            "tipo": "medicion_imagen",
            "ortofoto": ortofoto[1],
            "vialidades": _deduplicar_medicion(vialidades, brutos),
        }
    ocupado = _ocupado()
    finales = []
    for v, trabajo in zip(vialidades, brutos, strict=True):
        if trabajo is None:
            finales.append(v)
        else:
            preparada, previo = trabajo
            if any(previo[k].bruto.intersects(ocupado[k]) for k in area.VARIANTES):
                finales.append(pipeline.finalizar_vialidad(preparada, ocupado, previo))
            else:
                for k in area.VARIANTES:
                    ocupado[k] = unary_union([ocupado[k], previo[k].bruto])
                finales.append(v)
    return {
        "vialidades": finales,
        "totales": pipeline._totales(finales),
        "supuestos": config.supuestos(opciones["ancho_carril_m"]),
        "segmentacion_m": opciones["seg_m"],
    }


@dataclass
class Trabajo:
    id: str
    tipo: str
    parciales: list[dict | None]
    estado: str = "en_curso"
    completadas: int = 0
    resultado: dict | None = None
    error: str | None = None
    fin: float | None = None
    futuros: list = field(default_factory=list)


class Cola:
    def __init__(self, executor: Executor | None = None, *, calcular=_calcular, finalizar=_finalizar):
        self._executor = executor
        self._calcular = calcular
        self._finalizar = finalizar
        self._trabajos: dict[str, Trabajo] = {}
        self._lock = threading.Lock()

    def _limpiar(self):
        ahora = monotonic()
        self._trabajos = {k: t for k, t in self._trabajos.items() if t.fin is None or ahora - t.fin <= _TTL}
        if len(self._trabajos) >= 20:
            finalizados = [t for t in self._trabajos.values() if t.fin is not None]
            if finalizados:
                del self._trabajos[min(finalizados, key=lambda t: t.fin).id]

    def crear(self, tipo, nombres, opciones, ortofoto=None):
        with self._lock:
            self._limpiar()
            if sum(t.fin is None for t in self._trabajos.values()) >= 2:
                raise ColaLlena("Hay dos lotes en ejecución. Intenta de nuevo al terminar uno.")
            if self._executor is None:
                cpus = (
                    len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
                )
                self._executor = ProcessPoolExecutor(
                    max_workers=min(4, cpus),
                    mp_context=multiprocessing.get_context("spawn"),
                    initializer=_limitar_memoria,
                )
            t = Trabajo(str(uuid4()), tipo, [None] * len(nombres))
            self._trabajos[t.id] = t
            threading.Thread(
                target=self._ejecutar,
                args=(t, nombres, opciones, ortofoto, self._executor),
                daemon=True,
            ).start()
            return t.id

    def _ejecutar(self, t, nombres, opciones, ortofoto, executor):
        averiado = False
        try:
            with self._lock:
                if t.estado == "cancelado":
                    return
                futuros = {}
                for i, nombre in enumerate(nombres):
                    futuro = executor.submit(self._calcular, t.tipo, nombre, opciones, ortofoto)
                    t.futuros.append(futuro)
                    futuros[futuro] = i
            brutos = [None] * len(nombres)
            for futuro in as_completed(futuros):
                i = futuros[futuro]
                with self._lock:
                    if t.estado == "cancelado":
                        return
                try:
                    v, bruto = futuro.result()
                except Exception as e:
                    averiado |= isinstance(e, BrokenProcessPool)
                    v = {
                        "nombre_consultado": nombres[i],
                        "encontrada": False,
                        "error": str(e)[:300],
                        "advertencias": [str(e)[:300]],
                    }
                    bruto = None
                with self._lock:
                    if t.estado == "cancelado":
                        return
                    t.parciales[i] = v
                    t.completadas += 1
                    brutos[i] = bruto
            resultado = self._finalizar(t.tipo, t.parciales, brutos, opciones, ortofoto)
            with self._lock:
                if t.estado != "cancelado":
                    t.resultado = resultado
                    t.parciales = resultado["vialidades"]
                    t.estado = "completo"
        except Exception as e:
            averiado |= isinstance(e, BrokenProcessPool)
            _LOG.exception("Falló la consolidación de un lote")
            with self._lock:
                if t.estado != "cancelado":
                    t.estado = "error"
                    t.error = "No se pudo completar el lote."
        finally:
            with self._lock:
                t.fin = monotonic()
                for futuro in t.futuros:
                    futuro.cancel()
                t.futuros.clear()
                retirar = averiado and self._executor is executor
                if retirar:
                    self._executor = None
            if retirar:
                executor.shutdown(wait=False, cancel_futures=True)

    def obtener(self, identificador):
        with self._lock:
            t = self._trabajos[identificador]
            if t.fin is not None and monotonic() - t.fin > _TTL:
                del self._trabajos[identificador]
                raise KeyError(identificador)
            return {
                "id": t.id,
                "tipo": t.tipo,
                "estado": t.estado,
                "total": len(t.parciales),
                "completadas": t.completadas,
                "parciales": list(t.parciales),
                "resultado": t.resultado,
                "error": t.error,
            }

    def cancelar(self, identificador):
        with self._lock:
            t = self._trabajos[identificador]
            if t.estado == "en_curso":
                t.estado = "cancelado"
                for futuro in t.futuros:
                    futuro.cancel()

    def cerrar(self):
        with self._lock:
            executor, self._executor = self._executor, None
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)

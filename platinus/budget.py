"""Cálculo de cantidades, costos y plazos de bacheo."""

from dataclasses import dataclass
from math import ceil, fsum, isfinite


@dataclass
class ParametrosBacheo:
    porcentaje_danado: float
    espesor_cm: float
    densidad_t_m3: float
    precio_por_tonelada: float | None = None
    precio_por_m2: float | None = None
    rendimiento_m2_dia_cuadrilla: float | None = None
    cuadrillas: int = 1


def _validar_numero(valor: float, campo: str, *, positivo: bool = False) -> None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not isfinite(valor):
        raise ValueError(f"{campo} debe ser un número finito")
    if valor < 0 or (positivo and valor == 0):
        rango = "mayor que cero" if positivo else "mayor o igual a cero"
        raise ValueError(f"{campo} debe ser {rango}")


def _validar_parametros(p: ParametrosBacheo) -> None:
    _validar_numero(p.porcentaje_danado, "porcentaje_danado")
    if p.porcentaje_danado > 100:
        raise ValueError("porcentaje_danado no puede superar 100")
    _validar_numero(p.espesor_cm, "espesor_cm", positivo=True)
    _validar_numero(p.densidad_t_m3, "densidad_t_m3", positivo=True)
    if p.precio_por_tonelada is not None:
        _validar_numero(p.precio_por_tonelada, "precio_por_tonelada")
    if p.precio_por_m2 is not None:
        _validar_numero(p.precio_por_m2, "precio_por_m2")
    if p.rendimiento_m2_dia_cuadrilla is not None:
        _validar_numero(p.rendimiento_m2_dia_cuadrilla, "rendimiento_m2_dia_cuadrilla", positivo=True)
    if isinstance(p.cuadrillas, bool) or not isinstance(p.cuadrillas, int) or p.cuadrillas < 1:
        raise ValueError("cuadrillas debe ser un entero mayor o igual a uno")


def _cantidades(neta_asfalto_m2: float, p: ParametrosBacheo) -> dict:
    bacheo_m2 = neta_asfalto_m2 * (p.porcentaje_danado / 100)
    mezcla_m3 = bacheo_m2 * (p.espesor_cm / 100)
    toneladas = mezcla_m3 * p.densidad_t_m3
    rendimiento = p.rendimiento_m2_dia_cuadrilla
    return {
        "superficie_carpeta_m2": neta_asfalto_m2,
        "bacheo_m2": bacheo_m2,
        "mezcla_m3": mezcla_m3,
        "toneladas": toneladas,
        "costo_por_tonelada": None if p.precio_por_tonelada is None else toneladas * p.precio_por_tonelada,
        "costo_por_m2": None if p.precio_por_m2 is None else bacheo_m2 * p.precio_por_m2,
        "dias": None if rendimiento is None else ceil(bacheo_m2 / (rendimiento * p.cuadrillas)),
    }


def calcular_vialidad(nombre: str, neta_asfalto_m2: float, p: ParametrosBacheo) -> dict:
    """Calcula el presupuesto a partir de la superficie neta de asfalto."""
    _validar_parametros(p)
    _validar_numero(neta_asfalto_m2, "neta_asfalto_m2")
    return {"nombre": nombre, **_cantidades(neta_asfalto_m2, p)}


def calcular_programa(vialidades: list[tuple[str, float]], p: ParametrosBacheo) -> dict:
    """Calcula el detalle y los totales suponiendo una programación continua."""
    _validar_parametros(p)
    detalle = []
    for nombre, superficie in vialidades:
        _validar_numero(superficie, "neta_asfalto_m2")
        detalle.append({"nombre": nombre, **_cantidades(superficie, p)})
    superficie_total = fsum(vialidad["superficie_carpeta_m2"] for vialidad in detalle)
    return {"vialidades": detalle, "totales": _cantidades(superficie_total, p)}

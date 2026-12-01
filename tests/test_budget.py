from dataclasses import replace
from math import inf, nan

import pytest

from platinus.budget import ParametrosBacheo, calcular_programa, calcular_vialidad


def test_calcular_vialidad_con_ambos_precios_y_cuadrillas():
    p = ParametrosBacheo(
        porcentaje_danado=25,
        espesor_cm=5,
        densidad_t_m3=2.4,
        precio_por_tonelada=2000,
        precio_por_m2=300,
        rendimiento_m2_dia_cuadrilla=40,
        cuadrillas=2,
    )

    assert calcular_vialidad("Solidaridad", 1000, p) == {
        "nombre": "Solidaridad",
        "superficie_carpeta_m2": 1000,
        "bacheo_m2": 250,
        "mezcla_m3": 12.5,
        "toneladas": 30,
        "costo_por_tonelada": 60000,
        "costo_por_m2": 75000,
        "dias": 4,
    }


def test_programa_redondea_una_vez_para_el_plazo_total():
    p = ParametrosBacheo(25, 10, 2, precio_por_m2=80, rendimiento_m2_dia_cuadrilla=100)
    resultado = calcular_programa([("Primera", 200), ("Segunda", 200)], p)

    assert [vialidad["nombre"] for vialidad in resultado["vialidades"]] == ["Primera", "Segunda"]
    assert [vialidad["dias"] for vialidad in resultado["vialidades"]] == [1, 1]
    assert resultado["totales"] == {
        "superficie_carpeta_m2": 400,
        "bacheo_m2": 100,
        "mezcla_m3": 10,
        "toneladas": 20,
        "costo_por_tonelada": None,
        "costo_por_m2": 8000,
        "dias": 1,
    }


def test_parametros_opcionales_ausentes():
    p = ParametrosBacheo(100, 10, 2)
    resultado = calcular_vialidad("Solidaridad", 20, p)

    assert resultado["bacheo_m2"] == 20
    assert resultado["costo_por_tonelada"] is None
    assert resultado["costo_por_m2"] is None
    assert resultado["dias"] is None


def test_cero_danio_o_programa_vacio():
    p = ParametrosBacheo(0, 5, 2, precio_por_tonelada=0, rendimiento_m2_dia_cuadrilla=5)
    resultado = calcular_vialidad("Solidaridad", 100, p)

    assert resultado["bacheo_m2"] == resultado["costo_por_tonelada"] == resultado["dias"] == 0
    programa = calcular_programa([], p)
    assert programa["vialidades"] == []
    assert programa["totales"]["superficie_carpeta_m2"] == programa["totales"]["dias"] == 0


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("porcentaje_danado", -1),
        ("porcentaje_danado", 101),
        ("porcentaje_danado", nan),
        ("espesor_cm", 0),
        ("espesor_cm", -1),
        ("densidad_t_m3", 0),
        ("densidad_t_m3", inf),
        ("precio_por_tonelada", -1),
        ("precio_por_m2", -1),
        ("rendimiento_m2_dia_cuadrilla", 0),
        ("cuadrillas", 0),
        ("cuadrillas", 1.5),
        ("cuadrillas", True),
    ],
)
def test_rechaza_parametros_invalidos(campo, valor):
    p = replace(ParametrosBacheo(25, 5, 2), **{campo: valor})
    with pytest.raises(ValueError, match=campo):
        calcular_vialidad("Solidaridad", 100, p)
    with pytest.raises(ValueError, match=campo):
        calcular_programa([], p)


@pytest.mark.parametrize("superficie", [-1, inf, nan])
def test_rechaza_superficie_invalida(superficie):
    p = ParametrosBacheo(25, 5, 2)
    with pytest.raises(ValueError, match="neta_asfalto_m2"):
        calcular_vialidad("Solidaridad", superficie, p)
    with pytest.raises(ValueError, match="neta_asfalto_m2"):
        calcular_programa([("Solidaridad", superficie)], p)

---
name: codigo-eficiente
description: Programación eficiente y reutilización de código (estructura de módulos, funciones puras, vectorización, sin dependencias innecesarias). Usar al escribir o refactorizar código del proyecto.
---

# Código eficiente y reutilizable

- Buscar antes de escribir: `rg "def nombre|class Nombre" src/` — reutilizar o extender, no duplicar.
- Funciones puras y pequeñas para cálculo (geometría, áreas); E/S y red aisladas en adaptadores (`sources/`).
- Algoritmos convencionales primero; **ningún LLM en la operación normal** del programa.
- Vectorizar (NumPy/GeoPandas/Shapely 2 ufuncs) en lugar de bucles Python por geometría.
- Dependencias: añadir solo con uso real; preferir stdlib; fijar versiones en `pyproject.toml`.
- Tipado (`typing`), docstrings de una línea, unidades en nombres (`ancho_m`, `area_m2`).
- Configuración en un solo lugar (`config`), sin constantes mágicas dispersas.
- Cada cambio: prueba específica + `ruff` sobre archivos tocados.

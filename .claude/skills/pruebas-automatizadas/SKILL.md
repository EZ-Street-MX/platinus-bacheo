---
name: pruebas-automatizadas
description: Estrategia de pruebas y detección de errores del proyecto (pytest, casos geométricos analíticos, fixtures de OSM en caché, regresión). Usar al escribir pruebas, depurar fallos o antes de dar algo por terminado.
---

# Pruebas automatizadas

- Framework: `pytest` (+ `hypothesis` para propiedades geométricas cuando aporte).
- Ejecutar **solo lo afectado**: `pytest tests/test_x.py::test_y -q`; suite completa solo antes de commit grande.
- Casos analíticos: rectángulo, curva circular (área de sector anular), intersección en cruz (sin doble conteo), camellón restado.
- Fixtures de red: respuestas Overpass/INEGI guardadas en `tests/fixtures/` (pequeñas); las pruebas **no** llaman a la red.
- Regresión: resultados de vialidades de referencia validadas en campo → comparar con tolerancia documentada. Sin validación de campo, no hay "valor correcto".
- Flujo: TDD (`test-driven-development`), depuración por causa raíz (`systematic-debugging`), verificación antes de afirmar éxito (`verification-before-completion`).
- Lint: `ruff check <archivos>`; tipos: `mypy` en módulos de cálculo cuando exista.

# Tres mejoras de ingeniería para v6

## 1. Congelar insumos antes de medir
- Archivos: `scripts/poblar_mapa.py`, `platinus/unificada.py`.
- Impacto: el modo `--congelado` desactiva nuevas ortofotos y escrituras de
  calibración durante el lote. Reduce diferencias por orden de ejecución.
- Costo: bajo. Implementado con una prueba de dos mediciones sintéticas.
  Los +3,077 m² de Navarrete siguen sin causa confirmada.
- Corrida real: fijar commit, índice OSM, hojas, sidecars, calibración,
  configuración y versiones. Usar la misma etiqueta de motor en dos
  directorios de resultado limpios y comparar m² por categoría y por vía.

## 2. Congelar tres recortes reales para regresión
- Archivos: `tests/test_unificada.py`, `docs/evaluacion/banco/`.
- Impacto: detectar si una revisión cambia m², geometrías o incertidumbre
  en Navarrete, un tramo con camellón y una ventana de cambio histórico.
- Costo: medio. Seleccionar recortes pequeños con licencia y atribución.
  Documentar su hash y salida esperada. El fixture verifica estabilidad,
  y la validación independiente mide exactitud.

## 3. Registrar identidad y rendimiento por corrida
- Archivos: `platinus/mapa.py`, `scripts/poblar_mapa.py`, `HANDOFF.md`.
- Impacto: separar etiqueta humana de identidad del cálculo. Evitar mezclar
  resultados con el mismo nombre y distintas hojas, código o calibración.
- Costo: medio. Registrar hashes de insumos, tiempos por etapa y RAM.
  Priorizar luego el mayor costo observado y comparar m² antes de adoptar.

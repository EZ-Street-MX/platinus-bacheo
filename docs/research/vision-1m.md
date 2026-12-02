# Visión a 1 m (INEGI 2010): clásico vs k-means Lab vs GMM Lab — resultado negativo (issue #128)

Banco: 6 recortes 400x400 m en `data/bench_vision/` (`python -m platinus.vision_banco --recortar --evaluar`;
resultados en `resultados.json`, 2026-12-02). Alternativas en `platinus/vision_alt.py` (numpy, sin pesos; no hay
modelo ONNX en `models/`, así que `segmentador_onnx.py` no se evaluó). Sin verdad manual: las métricas son de
consistencia, NO de exactitud. "No-asfalto dentro" = fracción de lo marcado asfalto que es claro (V>ref+0.15),
rojizo (r-b>ref+0.05) o verde (ExG>0.06) respecto a la mediana del eje (criterio fijo, ajeno a los métodos).

| Calle | Método | asfalto px | no-asf. dentro | incierto | IoU vs clásico |
|---|---|---|---|---|---|
| Solidaridad | clásico / kmeans / gmm | 20649 / 7581 / 12887 | 1.0 / 1.8 / 0.4 % | 0 / 4.1 / 5.7 % | - / .37 / .62 |
| Periférico Sur | idem | 12547 / 10238 / 8374 | 2.8 / 0.7 / 0.0 % | 0 / 3.4 / 4.4 % | - / .77 / .67 |
| Quiroga | idem | 23658 / 4317 / 14364 | 42 / 100 / 23 % | 0 / 4.1 / 11.6 % | - / .01 / .53 |
| Fco. Serna | idem | 3525 / 9586 / 1925 | 79 / 100 / 71 % | 0 / 6.1 / 4.5 % | - / .00 / .50 |
| Benito Juárez | idem | 13202 / 6138 / 4903 | 1.2 / 0.8 / 0.0 % | 0 / 3.5 / 8.3 % | - / .46 / .37 |
| L. P. Gaxiola | idem | 13744 / 6613 / 5534 | 2.6 / 1.2 / 0.0 % | 0 / 3.6 / 6.0 % | - / .48 / .40 |

Estabilidad en solape de hojas contiguas (8 ventanas, IoU asfalto, mediana): clásico 0.89, kmeans 0.75, gmm 0.79
(kmeans colapsa a 0.0 en una ventana). El clásico es el más estable.

Hallazgos
- Ninguna alternativa cumple "menos incierto sin más no-asfalto": ambas fabrican incierto (banda ambigua, 3-12 %) y
  reducen el asfalto 40-80 % (el GMM ajustado a un prior de 4 m excluye carriles/variación real; kmeans elige mal el
  cluster en Quiroga/Serna). GMM baja el no-asfalto dentro en vías limpias, pero a costa de área: no es mejora neta.
- Quiroga y Serna (incierto de campo): 30-78 % del corredor es verde en la imagen 2010 y 23-79 % de lo marcado asfalto
  sigue siendo verde/claro en los TRES métodos: el problema es el desajuste eje OSM actual vs ortofoto 2010 y la
  vegetación, no el clasificador. Un clasificador por color no lo resuelve; requiere ajustar el prior (coregistro).
- Concreto: solo Periférico Sur lo muestra (18-26 % del corredor, los tres coinciden). Camellón no vegetado, banqueta y
  sombra: indistinguibles por color a 1 m (sombra < 0.5 % en INEGI 2010 a mediodía). Vehículos: 2x4 px, solo
  "huecos pequeños" (2-40 px) dentro del corredor: clásico 21-278 por recorte, no separables de marcas viales.
- Decisión: `segmentacion.py` sin cambios. Se conservan `vision_alt.py`/`vision_banco.py` como banco reutilizable
  (prueba: `tests/test_segmentacion_alt.py`, sintético: verifica mecánica, no precisión).

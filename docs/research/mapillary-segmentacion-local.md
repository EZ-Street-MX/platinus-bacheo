# Segmentación local de calzada para fotos Mapillary <2019 (2026-12-04)
Código: `scripts/poc/calle_segloc.py` (modelo + máscaras), `scripts/validar_segloc.py` (validación). Resultados: `data/resultados/segloc_validacion_b2.json`.
**Estado: NEGATIVO para uso end-to-end; la máscara sola pasa. No se integró en `calle_lote.py` ni se corrieron las 5 vías.**

## Modelo y atribución
SegFormer (Xie et al., NeurIPS 2021), `nvidia/segformer-b2/b5-finetuned-cityscapes-1024-1024` (Hugging Face; licencia NVIDIA de SegFormer, no comercial/educativa;
pesos Cityscapes, CC-BY-NC). Pesos en `models/` (fuera de git). Clases usadas: road, sidewalk (como "isla"), car/truck/bus/moto/bici (se suman a calzada, como Mapillary).
Mask2Former Mapillary Vistas no estaba accesible (401 en HF). Hugging Face directo por `from_pretrained` falla por el proxy; se descarga con curl (`pytorch_model.bin`).

## Tiempo en CPU (4 vCPU, torch 2.15)
Inferencia pura (1024 px de ancho): B5 26 s, B2 13.6 s; 768 px: 19 / 10 s; 512 px: 14 / 5 s. Imagen completa con B2 @1024: ~15 s (medido, 113 fotos).
13,156 miniaturas con B2 = ~55 h; solo viable por lote reducido (p. ej. fotos elegidas por `elegir`, <=5/estación).

## Validación (fotos 2023+ con segmentación Mapillary: 30 estaciones de Morelos/Periférico, 113 fotos 2048 px, B2)
- IoU de calzada (road + vehículos): mediana **0.953**, P10 0.857; solo `flat--road`: mediana 0.925. La máscara es buena.
- Ancho (`ancho_union`, 24 estaciones con ancho Mapillary), misma altura de cámara en ambas: sesgo **+0.10 m**, mediana 0.0 m, MAE 0.70 m, P90 |error| 1.96 m (ancho mediano de referencia 11.5 m).
- Ancho con altura calibrada por cada fuente (pipeline completo): sesgo **-0.77 m**, MAE 1.20 m, P90 3.1 m -> **supera el umbral de 0.5 m**.
- Causa: la calibración de altura con autos segmentados localmente no es fiable. Autos válidos: Mapillary 113 vs local 42 (37 %); h por foto local/Mapillary (23 fotos con ambos): mediana 1.03 pero P10-P90 **0.68-2.26**;
  de las 4 secuencias con h propia en Mapillary solo 1 la logra la local (1.16 vs 1.56 m, -26 %). Muestra pequeña: no demuestra sesgo sistemático, pero tampoco permite confiar.
- Ojo (hallazgo ajeno a la máscara): en esta muestra la h global de Mapillary sale 0.83 m (<1.2 m, `calle_lote` la rechazaría); el ancho absoluto aquí no es referencia, solo la diferencia entre máscaras.

## Bloqueo adicional para 2015
`meta_todos.json` no guarda `computed_rotation` ni `width/height`; sin ellos no hay cabeceo (`elegir` los exige) y sin env MLY no se pueden recuperar. No se inventa cabeceo ni altura.
Con MLY: re-consultar metadatos de las 5 vías y exigir h calibrada por autos de la secuencia (sin h por defecto); sin autos -> rechazar tramo.

## Siguiente paso (si se retoma)
1. Validar calibración de altura con muestra grande (>=30 secuencias 2023+) o fijar h por otro método independiente; 2. con MLY, re-bajar metadatos 2015 de las 5 vías; 3. B2 a 1024 px en solo fotos elegidas.

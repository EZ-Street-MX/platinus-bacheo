# Concreto hidráulico en el motor v3 (2026-12-03)

## Diagnóstico: concreto_m2 = 0 no es un error del motor, es falta de evidencia
- El motor v3 SÍ reporta concreto cuando OSM etiqueta `surface=concrete*` (`area.material_via`, `calcular_superficie`
  con prioridad concreto > asfalto): 7 de 51 vías (Colosio, Kino, Lázaro Cárdenas, Quiroga, Garmendia, Reforma,
  Camino del Seri), 57 tramos (26.8 km), **concreto_m2 total 269 356** (data/resultados/v3, 2026-12-01).
- Las otras 44 vías dan 0 porque OSM no etiqueta material: tramos v3 = 407 `no_confirmado`, 190 `asfalto`, 57 `concreto`.
- El segmentador por imagen (`segmentacion.py`) solo separa concreto si hay dos grupos de brillo en el eje (Otsu); a 1 m
  y 2010 casi nunca ocurre (bandera `concreto_no_separable`). La medición por imagen en v3 no usa esa clase.
- Evidencia independiente: OSM `highway` con surface (índice local, 18 277 ways): asphalt 1166, paved 294, concrete 137
  (+5 asphalt;concrete), sin tag 16 406 (90 %). Mapillary en caché: 1 722 materiales, 1 694 `desconocido`, 18 asfalto,
  **0 concreto** (10 no_confirmado): inútil como etiqueta de concreto.

## Detector en ortofoto 2010 (1 m): resultado NEGATIVO
- `platinus/concreto.py` + `scripts/concreto_calibracion.py`: rasgos por tramo de 40 m en banda ±1.5 m del eje
  (V mediana, S, r-b, MAD de V, energía espectral de juntas 3–6 m), regresión logística; etiqueta débil `surface`
  asphalt/concrete; partición por calle (hash del nombre, 60/40).
- 12 401 tramos (810 concreto); ajuste 7 479 (322 concreto, 351 calles), evaluación 4 922 (488 concreto, 234 calles).
- Medianas asfalto vs concreto casi idénticas (V 0.353 vs 0.376; S 0.079 vs 0.087; juntas 0.22 vs 0.19).
- Evaluación: AUC 0.615 (tasa base 0.099). Umbral 0.5: precisión 0.137, recall 0.545; umbral 0.7: precisión 0.176,
  recall 0.094. Gradient boosting: AUC 0.49, precisión máx 0.33. **No alcanza 0.7** → `CONCRETO_MODO` apagado
  (`PLATINUS_CONCRETO`), no se re-midieron las 51 vías.
- Causas probables: 1 m es ~Nyquist para juntas de 3–6 m; asfalto envejecido 2010 ≈ concreto en brillo; etiquetas OSM
  débiles (ruido). Cifras de precisión valen frente a la etiqueta OSM, no frente a verdad de campo.

## Siguiente paso posible
Imagen de mayor resolución y reciente (≤0.3 m) o `road_surface` de Overture si trae cobertura; hasta entonces el
concreto solo se reporta donde OSM lo etiqueta, y el resto queda `no_confirmado` (incertidumbre explícita).

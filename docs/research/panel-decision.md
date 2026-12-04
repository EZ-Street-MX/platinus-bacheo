# Panel de expertos (2026-12-03): decisión sobre mejoras de precisión

Panel: A metrología, B visión, C datos externos, D auditor (agentes Claude); E Codex (#152, asíncrono).
Dos rondas: propuestas TOP-3 y crítica cruzada. Fuentes: docs/research/{formulas-error,triple-colocacion,borde-saturado,
ref-oam-independiente,vias-nuevas,incierto-vias-peores}.md.

## Consenso (4/4)
- No se ajustan más umbrales del motor contra Mapillary ni contra la ventana OAM: el MAE vs Mapillary (4.5 m) ya está en el
  piso de ruido de la referencia (σ_Mapillary ≈ 5.3 m) y solo hay 7–9 vías por partición → sobreajuste.
- v6 está respaldado sobre todo en calles estrechas (66 % de tramos de evaluación = Paseo Río Sonora); en bulevares el sesgo
  vs Mapillary sigue en +4..+9 m, y 56 % de la caída v5→v6 está en vías sin referencia. El único dato independiente
  (OAM, n=1) sugiere que v6 subestima.
- **Resultado oficial = rango entre motores**: inferior v6, superior v5, incierto aparte (`docs/evaluacion/rango_m2.csv`,
  `scripts/rango_motores.py`). 51 vías: **4.36 M – 5.50 M m²** (+ 1.18 M incierto). No es un IC; no se afirma < 5 %.
- UperNet/SAM2 no entran al motor mientras sean la única referencia independiente (ref OAM) → B1/B3 en espera.

## Plan de ejecución (orden acordado)
1. Rango oficial y protocolo congelado (vías de prueba usadas una vez por versión; sin v7 por umbrales). — hecho.
2. Auditoría de base: determinismo de Navarrete (v5 subió medido), prueba de propiedad "v5 no sube medido", caso sombra
   junto a bordillo; métricas v6/v5 por clase de ancho; triple colocación v6 estratificada y sin fuente C. — Claude.
   OAM v4/v5/v6 sobre la misma área + campo `rango_no_confirmado_m2` (= bruta, ¿bug?). — Codex #153.
3. MDS INEGI 1.5 m (2017–19, de WorldView-2) como **prueba de refutación** de v5 vs v6 en bulevares: violación si el
   semiancho del motor > semiancho libre de edificios del MDS − 1.0 m (fijado antes de mirar), tasa por motor con IC por
   vía. Solo refuta sobrestimación; no prueba asfalto. Requiere verificar cobertura de hojas. — Codex descargador, Claude análisis.
4. IC por vía con longitud de correlación del error de borde, estimada por clase de ancho. — Codex variograma, Claude integra.
5. PMDUH 2023 (IMPLAN): normas de carril y regla "calles canal → concreto" solo para rangos del estimado.

## Rechazado
Coherencia longitudinal (otro umbral contra la misma referencia); normas como medición; Overture/OSM width (vacíos);
map_features Mapillary (sin token).

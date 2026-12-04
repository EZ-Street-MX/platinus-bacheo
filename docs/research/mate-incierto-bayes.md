# Incierto -> intervalo creíble (jerárquico bayesiano) — PoC, NO oficial
**Modelo** (`scripts/poc/incierto_bayes.py`): por vía i y causa c, `logit θ_ic = logit μ_i + e_i + d_c`; asfalto = Σ U_ic·θ_ic.
- μ_i: fracción asfalto de zonas resueltas, A/(A+excluido), contraída hacia la media global (Beta-binomial empírico).
- e_i ~ N(0,τ²), τ=0.51 medido entre las 51 vías (heterogeneidad real, independiente por vía).
- d_c ~ N(0,s_c²) COMÚN a todas las vías (sesgo de selección por causa; no se diversifica al sumar). s_c=1.0 causas de imagen
  (sombra, vegetación, contraste, resolución, algoritmo), 1.5 estructurales (geométrico, MDS, histórico, material).
**Resultado (51 vías, 1.09 M m² incierto, medido+inferido 4.31 M):** incierto→asfalto 90 % = 0.26–0.71 M (mediana 0.48);
total 4.57–5.02 M. Sensibilidad s×0.5: 4.65–4.92; s×2: 4.49–5.15. Cota dura sin modelo: 4.31–5.40.
**Supuestos (todos NO verificados):** (1) intercambiabilidad: el incierto se parece a lo resuelto de su vía, salvo d_c;
(2) E (excluido) comparable con el incierto en vocación de suelo; (3) s_c fijados por juicio: no hay etiquetas para estimarlos;
(4) varianza de medición 0.25 de la contracción es supuesto; (5) autocorrelación a lo largo del eje NO usada: el variograma
(`variograma_borde.csv`) no ajustó (ell vacío, 0 réplicas válidas) y no hay secuencia por estación del incierto en los JSON.
**Qué NO es:** no mide; el intervalo es condicional a (1)-(3). Con s→∞ colapsa a [0, U]. Mapillary/MDS no entran (sin enlace estación↔incierto).
**Prueba que lo refutaría:** (a) oclusión ciega: ocultar bloques de medido (longitud ≈ parches de incierto, mismas causas)
y predecir su fracción desde la vía; si la cobertura del 90 % cae < 80 % o hay sesgo sistemático, (1) cae y se descarta;
(b) resolver un subconjunto del incierto con imagen nueva (p. ej. NAIP/OAM 2025) y ver si el asfalto real cae en el 90 %.
**Prueba débil ya hecha:** fracción que v5 reclasifica como asfalto cae dentro del 90 % por vía en 6/23 (solo 23/51 con nombre
empatado). v5 no es verdad de terreno (añade >100 % de U en la mediana: cambia también lo medido), pero no apoya el modelo:
los intervalos por vía son demasiado estrechos o μ_i está sesgado. **Veredicto:** no sustituir el "incierto aparte"; publicar
como análisis de sensibilidad hasta pasar (a) o (b).

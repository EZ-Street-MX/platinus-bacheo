# Auditoría del panel: determinismo, escalón v6, métricas por clase de ancho y triple colocación

Fecha 2026-12-03. Solo auditoría (sin ajustar umbrales). Cifras: `docs/evaluacion/auditoria_v6.csv` (`scripts/auditoria_v6.py`).

## 1. Determinismo de Calle Navarrete (m², medido / inferido / incierto)
Re-medición con código por commit (`git archive`) y datos reales, DOS corridas por motor, caché de mediciones vacía:
| Motor (código) | Corrida 1 | Corrida 2 |
|---|---|---|
| v4 (`b2caefb`) | 140 009.31 / 2 655.33 / 21 213.38 | idéntica |
| v5 (`970ee9a`) | 140 009.31 / 2 655.33 / 17 531.61 | idéntica |
| HEAD con `PLATINUS_BORDE=""` (v5 actual) | 140 009.31 / 2 655.33 / 17 531.61 | idéntica |
| v6 (HEAD por omisión) | 113 653.39 / 1 464.44 / 30 427.04 | (= archivo `v6/`) |
- El motor es determinista (bit a bit en las 2 corridas) y v4→v5 NO cambia medido ni inferido (la etapa v5 solo saca de incierto lo
  que pasa a «rechazado»: 21 213 -> 17 532 m²).
- El `data/resultados/v5/calle-navarrete.json` archivado (medido 143 086, inferido 2 752, incierto 14 826, +3 077 m² medidos) NO se
  reproduce con ningún commit ni modo. Se escribió 01:40, antes del commit `970ee9a` (01:43): provino de un estado de código
  intermedio no commiteado (tiene «rechazado» 3 858 m² y «excluido» -3 234 m² vs v4). Causa probable: salida de un worktree paralelo,
  no un bug del código versionado. Consecuencia: las cifras v5 de las 51 vías archivadas (5.50 M) pueden incluir ese artefacto; hay
  que regenerar `v5/` desde `970ee9a` antes de citarlas. No se encontró bug que corregir en el código.
- Prueba de propiedad `tests/test_propiedad_firma_terreno.py` (25 semillas): con las mismas entradas, `firma_terreno` conserva el
  área, nunca aumenta incierto, lo rechazado está dentro del incierto y no toca el asfalto medido.
- Aviso: `data/resultados/v6/` evalúa +0.92 / MAE 4.57 (= variante `y_comb`); `borde-saturado.md` da +0.56 / 4.49 (= `x_comb`). El
  código actual reproduce `v6/` exacto; la tabla usa `v6/` y `x_comb` está en el CSV.

## 2. Sombra junto a bordillo (`tests/test_borde_escalon.py`)
Sintética (asfalto real hasta 8.5 m, sombra 0.15 vs 0.30 de 5 a 8 m): v6 SÍ corta carril real. El primer escalón es la
entrada de la sombra (|Δ|=0.15 > 0.08), no el bordillo: recorta a ~5 m y pierde ~3.5 m por lado. Con sombra tenue (|Δ|<0.08) no
corta. Comportamiento fijado como limitación documentada; umbral sin cambios. Es consistente con OAM independiente (recall 0.78->0.69).

## 3. Error motor - Mapillary 2023 por clase de ancho (m; IC95 bootstrap por vía; evaluación, 9 vías, 283 tramos)
Clase por ancho Mapillary B; el ajuste (8 vías, ~68 tramos) está en el CSV.
| Motor | Clase B | n | vías | Sesgo mediano (IC95) | MAE (IC95) | % <2 m |
|---|---|---|---|---|---|---|
| v5 | <12 | 145 | 8 | +6.14 (4.95..7.92) | 6.56 (5.87..11.7) | 20.7 |
| v6 | <12 | 145 | 8 | +1.30 (0.72..6.86) | 3.16 (2.46..8.84) | 45.5 |
| v5 | 12-15 | 38 | 5 | +3.56 (1.89..12.4) | 5.84 (3.75..15.7) | 28.9 |
| v6 | 12-15 | 38 | 5 | -0.76 (-1.34..5.58) | 3.02 (2.14..6.77) | 50.0 |
| v5 | >=15 | 100 | 5 | +7.47 (-2.99..14.2) | 11.05 (6.84..13.3) | 12.0 |
| v6 | >=15 | 100 | 5 | -2.30 (-5.85..3.76) | 7.20 (5.94..8.18) | 9.0 |
| v5 | todas | 283 | 9 | +5.91 (3.25..13.96) | 8.05 (5.88..13.19) | 18.7 |
| v6 | todas | 283 | 9 | +0.92 (-0.63..5.03) | 4.57 (3.40..7.30) | 33.2 |
- Paseo Río Sonora N/S aportan 187 de 283 tramos (66 %): la clase <12 m depende de 2 vías muy largas (las otras 7 vías tienen 2-37 tramos).
- Sesgo por vía v5 -> v6: Colosio +12.4 -> +3.9, Morelos +16.6 -> +5.9, Reforma +11.3 -> +9.3, Quintero +11.5 -> -0.8, Río Sonora N/S +2.2/+3.6 -> -0.8/+1.0 (todas las vías en el CSV).

## 4. Triple colocación (A = v6, B = Mapillary, C = Sentinel-2), sin las 8 vías de ajuste (9 vías, n=266)
σ estándar por fuente, m (IC95 bootstrap por vía); estratificada por clase de ancho B (B ruidosa: el estrato por B sesga σ_B/σ_A).
| Clase B | n (vías) | σ_A | σ_B | σ_C | sd(A-B) sin C | var<0 en σ_A |
|---|---|---|---|---|---|---|
| todas | 266 (9) | 4.13 (2.52..5.27) | 5.14 (3.86..6.93) | 5.84 (4.80..7.74) | 6.59 | 0 % |
| <12 | 132 (8) | 2.55 (1.67..4.76) | 3.32 (1.12..5.20) | 5.24 (3.77..6.21) | 4.19 | 1 % |
| 12-15 | 36 (5) | 1.44 (0.81..5.10) | 3.74 (0.80..5.43) | 5.17 (2.89..9.26) | 4.01 | 24 % |
| >=15 | 98 (5) | 6.52 (3.32..7.36) | 6.36 (4.21..7.54) | 5.99 (3.94..7.03) | 9.11 | 1 % |
- Repetida sin C: con solo A y B no hay σ por fuente (σ_A²+σ_B² = var(A-B)); se da sd(A-B). A y C comparten el eje OSM: su
  error correlacionado puede subestimar σ_A. 12-15 m: IC amplios y 24 % de réplicas con varianza negativa (5 vías): no concluyente.

## Evidencia (no es decisión; sin verdad de campo no se afirma <5 %)
- <12 m: v6 reduce sesgo y MAE vs v5 con IC de v6 que excluyen el sesgo de v5 (límite superior 6.86 en sesgo por 2 vías dominantes); σ_A 2.6 m.
- 12-15 m: mejora puntual (sesgo -0.8, MAE 3.0) con solo 38 tramos / 5 vías e IC95 de sesgo hasta +5.6; σ_A no estimable con firmeza.
- >=15 m: sesgo ~0 pero MAE 7.2 m, 9 % <2 m, σ_A 6.5 m (≈ σ_B, σ_C), IC95 de sesgo (-5.9..3.8) abarca 0; sin respaldo
  de precisión en esta clase; es donde la sombra junto a bordillo (sec. 2) puede restar carril real.

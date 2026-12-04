# Límite de manzana (MGN INEGI 2020) como frontera de propiedad: prueba fijada a priori

Fecha: 2026-12-03 · Claude. Esta sección se escribió **antes** de calcular nada. Resultados más abajo (sección «Resultados»).

## Hipótesis
El borde del polígono de manzana (`hmo_26m.gpkg`, AMBITO=Urbana, `data/recientes/vector/`) es el límite de propiedad. Asfalto
(medido+inferido de v8) a más de X m dentro de una manzana no es vialidad pública (frontal, estacionamiento o lote privado).

## X (fijado a priori)
**X = 5 m.** No pude localizar ni citar el valor documentado de exactitud posicional del MGN: la ficha/metadatos de INEGI
(`inegi.org.mx/contenidos/temas/mapas/mg/metadatos/…pdf` devuelve «liga ya no existe»; el buscador web no está disponible en el
entorno). Por tanto X **no está citado**. Criterio usado (de memoria, sin cita, a verificar): la cartografía urbana de manzanas se
compila a escala del orden 1:5,000 → error gráfico 0.5 mm ≈ 2.5 m; con margen 2× → 5 m. Evidencia propia coherente:
`alt-visores-vectoriales.md` midió DdV − asfalto 2010 de 1.6–6.5 m (banquetas), es decir el borde de manzana queda a pocos m del asfalto
real; 5 m deja fuera esa franja de banqueta/bordillo. Sensibilidad (3, 8 m) se reporta pero **no** se usa para elegir X.

## Criterios de decisión (fijados antes de mirar resultados)
1. Muestra visual (63 casos de `docs/evaluacion/excesos_borde.csv`, `clase_visual`): un caso «dispara» si ≥ 50 % de los puntos
   (cada 1 m, desde el objeto Mapillary hasta el borde v8, normal al eje, en el centro del tramo) caen dentro de manzana a > X m
   de su borde. **Precisión = casos frontal/lote que disparan / casos que disparan.** Falsos positivos = fracción de bocacalle y de
   camellón que disparan. Se adopta si precisión ≥ 70 %.
2. OAM 2020 (ventana, referencia estricta y liberal): m² de v8 (medido+inferido) que la regla excluiría y su pertenencia a
   `calzada_segura` de la referencia. «No empeora» = los m² verdaderos perdidos < 1 % de la referencia de calzada y el IoU no baja > 0.01.
3. Colosio 2018: solo informativo (n=1): m² que se excluirían en el tramo km 4.286–6.218 frente al exceso de 11,961 m².
4. Si falla (1) o (2) → resultado negativo, no hay v9.

## Resultados (2026-12-03; `scripts/limite_manzanas_eval.py`; `docs/evaluacion/limite_manzanas_por_via.csv`)
1. **51 vías v8, X = 5 m**: de 4,309,001 m² medido+inferido, **54,169 m² (1.26 %)** caen dentro de manzana a > 5 m del borde. Por vía,
   máx. Solidaridad 7.6 k, Río Sonora Norte 5.1 k (4.0 %), Quiroga 4.7 k, Piña 3.4 k (3.0 %), Camino del Seri 3.3 k, Serna 2.9 k (3.9 %).
   Sensibilidad (no usada para elegir): X = 3 m → 146,091 m² (3.39 %); X = 8 m → 13,216 m² (0.31 %).
2. **Muestra visual (63)**, X = 5: dispara 2/32 frontal/lote (recall 6 %), 0/12 bocacalle, 0/10 camellón, 0/7 eje desplazado.
   Precisión 2/2 = 100 % (IC95 Wilson [34; 100]: n = 2), falsos positivos 0/22. X = 3 m: 4/32 y 0 FP; X = 8 m: 0/32.
3. **OAM** (Periférico Sur; v8 no incluye esa vía, se usa v7 como proxy, v8 mide igual): la regla excluye **0 m²** en la huella; IoU y
   recall idénticos (estricta 0.3381; liberal 0.1876). No empeora, pero tampoco hay información (no hay manzana > 5 m dentro).
4. **Colosio 2018**: solo 1,206 m² (0.5 %) de los 226,627 m² de la vía caen dentro de manzana; no explica el exceso de 11,961 m²
   (que era ensanche físico de la calzada, `colosio-licitacion.md`).

## Conclusión
Criterio fijado: precisión ≥ 70 % y OAM sin empeorar → **se cumple formalmente** (2/2; 0 m² en OAM) y se implementa como v9
(`platinus/limite_manzana.py`, `PLATINUS_LIMITE_MANZANA`, apagada por omisión; `tests/test_limite_manzana.py`). **Pero la evidencia es débil**:
el IC de la precisión es [34; 100] %, solo 6 % de los casos «frontal/lote» se detectan y la regla no toca OAM ni Colosio. Sirve como
exclusión física conservadora de ~1.3 % del asfalto (estacionamientos/frontales privados reales), **no resuelve la clase dominante de
exceso de borde**: ese frontal está pegado a la calzada, dentro de ≤ 5 m del borde de manzana (o fuera de la tolerancia del MGN),
donde la regla no puede actuar. Limitaciones: X no citado (ver arriba); manzanas 2020 frente a imagen 2010; un solo observador.

## v9 re-medido (51 vías, `PLATINUS_LIMITE_MANZANA=1`, `--congelado`; `docs/evaluacion/rango_m2_v9x.csv`)
Suma por vía v9–v5: 4,253,971–5,502,937 m² (+ 1,089,267 incierto). Unión sin doble conteo: v9 medido+inferido 4,166,299 m²
(v8: 4,220,486; −54,187 m², −1.3 %); incierto 1,082,381 (v8 1,084,174). Rango oficial v9–v5 unión: ver `total_union_51.py v9 v5`.
Resultados en `data/resultados/v9x` (fuera de git). v8 sigue siendo el oficial hasta decisión del usuario.

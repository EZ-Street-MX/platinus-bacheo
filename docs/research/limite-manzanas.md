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

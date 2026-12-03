# MDS INEGI 1.5 m como prueba de refutación de v5 vs v6 (panel, punto 3)

Estado: CRITERIO FIJADO ANTES DE MIRAR RESULTADOS (commit previo a cualquier cifra).

## Criterio (fijo)
- Unidad: tramo de 50 m × lado de la vía (perfil normal al eje OSM en el centro del tramo, rango 30 m, paso 1 m).
- Semiancho LIBRE = distancia del eje al primer obstáculo de EDIFICIO: altura > 2.5 m sobre terreno (MDS−MDT) o, sin MDT,
  sobre la mediana local del MDS en el eje (±25 m), durante ≥ 3 m, y que caiga sobre una huella de edificio
  (OSM `huellas_osm.sqlite` o Microsoft `data/huellas_ms/`, con colchón de 3 m = tolerancia de suavizado del MDS).
  Árboles/postes/vehículos (sin huella) no cuentan. Sin obstáculo en 30 m: libre censurado (≥ 30 m), nunca viola.
- Semiancho del motor = extensión lateral del polígono medido+inferido+estimado (sin incierto) que contiene el eje (≤ 3 m).
- **Violación** = semiancho del motor > semiancho libre − 1.0 m. Solo tramos con MDS válido; v5 y v6 sobre los mismos
  tramos-lado (pareados: ambos con polígono).
- Clases de ancho: <12, 12–15, ≥15 m (ancho total del motor v6 en el tramo; no se usa Mapillary por tramo).
- IC 95 % bootstrap percentil por vía (2000 remuestras de vías con reemplazo) de la tasa por clase y de la diferencia v5−v6.
- Lectura: v5 viola mucho más que v6 en bulevares → v6 justificado ahí; ninguno viola → el MDS no decide.
- El MDS incluye banquetas/edificios: NO prueba asfalto y no promueve nada a «medido».
- Tope físico por vía: m² de corredor libre = unión de rectángulos (50 m × [libre_izq + libre_der]); libre censurado = 30 m.

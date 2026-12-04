# Triple colocación de anchos (INEGI 2010 · Mapillary 2023+ · Sentinel-2 2025)

Código: `scripts/triple_colocacion.py` (C reutiliza `platinus.vias_nuevas.AnchoS2`); pruebas `tests/test_triple_colocacion.py`
(simulación: recupera σ=1/2/4 m y escalas conocidas). Datos reales de `data/resultados/` (motor v4; v3 dio cifras idénticas;
«nuevo» no se completó: un polígono de Blvd. Quiroga bloqueó la intersección >40 min, no se reporta). Sin verdad de campo.

## Método
Tramo de 50 m (id `via_osm:offset` de `data/resultados/sentinel2`). A = área medido+inferido en ventana plana ±30 m / longitud
(`mapa._ancho_motor`); B = `ancho_m` Mapillary de la estación; C = S2 integral menos fondo (transecto ±40 m, mediana por tramo).
Excluidos: clase S2 2017→2025 ≠ `sin_cambio` y tramos a <25 m de un cruce OSM (radio elegido por mí, no calibrado).
σ_i² = C_ii − C_ij·C_ik/C_jk (con escala) y la estándar <(x_i−x_j)(x_i−x_k)>; IC95 por bootstrap de vías (2000).

## Resultados reales (n = 336 tramos, 17 vías; de 1337 tramos con B: 848 por cruce, 103 por cambio S2, resto sin A/C)
Medias A/B/C = 20.65 / 14.65 / 11.16 m; correlaciones AB 0.46, AC 0.41, BC 0.39.

| Fuente | σ estándar (m) | IC95 | σ con escala (m) | IC95 |
|---|---|---|---|---|
| A INEGI 2010 | 7.69 | [5.35, 9.92] | 7.25 | [3.95, 10.14] |
| B Mapillary | 5.24 | [3.16, 6.95] | 5.29 | [3.79, 7.29] |
| C Sentinel-2 | 6.06 | [4.66, 8.11] | 6.01 | [4.64, 6.80] |

Varianza negativa en 0–2 % de réplicas. Sesgo relativo vs A (pendiente TC; media de diferencia): B 0.65 [0.33, 1.43], −6.0 m;
C 0.62 [0.07, 1.42], −9.5 m. Los IC de pendiente/intercepto incluyen 1/0 y son anchos: **no se aplicó corrección** (no robusta).
Los sesgos medios de −6 y −9 m son reales en la muestra pero no se sabe cuál fuente es la sesgada: **el sesgo absoluto queda sin anclar**.

## Fusión (inversa de la varianza + Hampel 5 tramos/3σ a lo largo del eje)
σ usadas (m): A 7.25, B 5.29, C 6.01. Salidas: `docs/evaluacion/anchos_fusionados.csv` (por tramo, con `excluido`, `n_fuentes`),
`anchos_fusionados_por_via.csv` (37 vías, m² e IC95 en 3 modelos de correlación) y `data/resultados/fusion/<slug>.geojson`.
- IC95 fusionado / IC95 solo-A por vía: mediana 0.64 (rango 0.50–0.64) con los tres modelos (independiente, exp ℓ=200 m, correlado).
  Reducción **por construcción** (σ_fus = 1/√Σ1/σ²) y solo válida si los errores son independientes; no es evidencia de exactitud.
- Efecto de nivel: como C (y B) quedan 6–9 m por debajo de A, los m² fusionados suman −27 % frente a A (3.28 → 2.38 millones de m²
  sobre los tramos válidos, con solapamiento de ventanas entre calzadas). Ese cambio de nivel NO es corrección verificada.

## Saturación en el techo de vía (producción, 51 vías, v4; n = 7127 tramos evaluables)
Se mide, en 3 transectos × 2 lados por tramo, la longitud contigua de asfalto medido+inferido desde el eje y se compara con la
cota (ancho OSM nominal/2 + 8 m; `medicion.cotas_calzada`) y con la cota extendida (≤35 m):
lados saturados a la cota 28.3 %; tramos con algún lado saturado 58.3 %; con la mayoría de lados 34.5 %; saturados a la cota extendida
(algún lado) 21.2 %. Ventana A de 60 m saturada: 0 %. Confirma parcialmente la sospecha: el borde medido coincide con el techo de vía en
1/4–1/3 de los lados, pero «saturado» incluye asfalto real más ancho que lo que dice OSM, no solo falso positivo (no se separa sin referencia).

## Límites
- Los σ incluyen error de representatividad (ventanas/transectos distintos, ±30 vs ±40 m, B por calzada, fechas 2010/2023/2025); no son σ puras.
- Errores supuestos independientes: A y C comparten eje/OSM y aceras/techos; B y A pueden compartir la geometría de tramo. Violarlo sesga σ a la baja.
- n efectivo menor (tramos contiguos autocorrelacionados; el bootstrap por vía lo compensa solo en parte, 17 vías); 63 % de tramos con B cae en cruces.
- Cobertura de B: 19 vías (calles pequeñas, 8–12 m), poco representativas de bulevares; σ_C sobre calles estrechas es de la magnitud del ancho.
- Cambio real no detectado por S2 (heurística) contamina σ_A y σ_B.

### Variograma del borde por clase de ancho (#154)

`python -m scripts.variograma_borde --residuos RUTA.csv` ajusta residuos
motor menos Mapillary por clase, emparejados dentro de un mismo way y por
estación métrica, con bootstrap de vías. La meseta descuenta 5.29² m² de
varianza Mapillary, suponiendo error independiente entre tramos. Se
divide la varianza de ancho restante entre dos para obtener la varianza
por borde bajo el supuesto de lados independientes. El IC teórico usa
σ_A = σ_b√(2ℓP) sobre medido + inferido. No cubre cambios, sesgos ni la
incertidumbre por datos faltantes.

Con `anchos_fusionados.csv` se obtuvieron 557, 32 y 321 pares en las tres
clases. Ningún ajuste identificó un alcance interior positivo con los
límites fijados de 20–2400 m. El CSV deja los parámetros vacíos y el
presupuesto evita crear intervalos por variograma para esas clases.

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

## Resultados (corrida única, criterio sin cambios; 2026-12-03)
Datos: 8 hojas MDS + 8 MDT 1.5 m (h12c49c4/f2/f3/f4, h12d41d1/d2/d3/d4; catálogo INEGI por puntos de las 51 vías;
`data/mds/`, fuera de git). Hay MDT, así que altura = MDS − MDT. Huellas: OSM + Microsoft. Script: `scripts/mds_refutacion.py`;
tramos en `docs/evaluacion/mds_tramos.csv`, tasas en `mds_tasas.csv`. v5 = `data/resultados/v5`, v6 = `v6`.
Cobertura: 50 de 51 vías con MDS (media 85.5 %, mediana 99.7 %; 37 vías ≥ 90 %, 5 < 50 %, 1 sin hoja: Avenida Mazatán).
Muestra: 11 198 tramos-lado (tramos de 50 m con polígono en v5 y v6), 50 vías.

Tasa de violación (%) por clase de ancho (ancho de v6), IC 95 % bootstrap por vía:

| clase | n tramo-lado | vías | v5 | v6 | v5 − v6 (pp) |
|---|---|---|---|---|---|
| <12 m | 3965 | 49 | 7.1 [4.9; 9.7] | 3.2 [2.0; 4.7] | 3.9 [2.6; 5.4] |
| 12–15 m | 2612 | 48 | 11.2 [8.1; 14.9] | 7.6 [4.9; 10.9] | 3.6 [2.5; 4.9] |
| ≥15 m | 4621 | 49 | 15.7 [12.6; 18.8] | 8.6 [6.5; 11.2] | 7.1 [5.3; 8.9] |
| todas | 11198 | 50 | 11.6 [9.3; 14.3] | 6.4 [4.9; 8.4] | 5.2 [3.9; 6.5] |

Sensibilidad (tolerancia de suavizado 2 m / 3 m en lugar de 1 m; obstáculo cualquiera sin exigir huella), «todas» v5/v6:
2 m 15.9/9.8; 3 m 19.5/13.2; cualquier obstáculo 20.4/13.2. En ≥15 m: 20.5/11.8; 24.2/15.2; 26.3/17.3. El orden v5 > v6 se
mantiene en todas las variantes y clases (IC de la diferencia no incluye 0). Ver `mds_tasas.csv`.

## Lectura
- Según la regla fijada: v5 viola más que v6 en todas las clases, y la brecha es mayor en bulevares (≥15 m: +7.1 pp, ~1.8×)
  → **la refutación respalda a v6 sobre v5 en bulevares** (v5 sobrestima más). No es una medición de asfalto.
- **v6 tampoco está limpio**: 8.6 % en ≥15 m. Concentrado en pocas vías (≥15 m, violaciones v6 / tramos: Solidaridad 62/611,
  Luis Encinas 34/330, Morelos 21/181, Gral. Piña 20/40, Mendoza 18/78). La regla «si ninguno viola, el MDS no decide» no aplica; la
  tasa de v6 no es cero y no se puede atribuir toda a error del motor (ver límites). No se afirma < 5 %.
- 69 % de los perfiles libre-lado están censurados (sin edificio en 30 m): el MDS refuta poco donde hay lotes baldíos/bordes
  abiertos; la tasa es sobre tramos con edificio cercano.

## Tope físico por vía (`rango_m2.csv`: `tope_mds_m2`, `cobertura_mds_pct`; resto de columnas intactas)
Total 12.45 M m² (vs. superior v5 5.50 M): tope **flojo**, porque el libre censurado vale 30 m por lado y los corredores
con camellón/banquetas/estacionamiento caben ahí. Solo sirve como cota de cordura (ninguna vía con cobertura ≥ 90 % tiene superior v5 > tope;
el tope cubre solo tramos con MDS: comparar con el motor solo donde `cobertura_mds_pct` ≈ 100). No se usa para promover medido.

## Límites
- Fecha: MDS 2017–19 (WorldView-2) vs ortofoto/motor 2010: edificios nuevos posteriores a 2010 aparecen como obstáculo y
  pueden dar violaciones falsas; edificios demolidos, lo contrario. Afecta igual a v5 y v6 (la diferencia es robusta, el nivel no).
- El MDS incluye banquetas, muros, vehículos y arbolado (el «cualquier obstáculo» los cuenta); el filtro por huella no
  usa la ortofoto verde: es más estricto (menos falsas violaciones) pero omite edificios sin huella.
- Desfase eje OSM ↔ MDS (varios m) y suavizado del MDS de 2–3 m: por eso se reporta 1/2/3 m. Un solo perfil por tramo.
- La clase de ancho sale de v6 (no hay Mapillary por tramo): v6 estrecho ⇒ clase baja aunque v5 sea ancho.
- El MDS solo refuta sobreestimación; no dice nada de subestimación (el hallazgo OAM de que v6 subestima queda sin tocar).

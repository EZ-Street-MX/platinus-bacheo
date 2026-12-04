# v7 = v6 + límite físico del MDS INEGI 1.5 m (2017–19)

Código: `platinus/limite_mds.py` (llamado al final de `contexto.reconstruir`), `tests/test_limite_mds.py` (sintético; no mide precisión).
Sin umbrales nuevos ajustados a referencias: el límite es la definición fija de `mds-refutacion.md` (primer edificio = altura > 2.5 m
sobre MDT, ≥ 3 m, sobre huella OSM/Microsoft con colchón 3 m) y el margen de 1.0 m del criterio. No se ajustó nada a Mapillary/OAM.

## Regla
Por estación (cada 5 m del eje) y lado, con MDS: el borde no pasa de `libre − 1.0 m`. Lo medido/inferido más allá (dentro de la zona
de la calzada) pasa a `incierto` con causa `limite_fisico_mds` (puede ser obra posterior a 2019 o error del MDS), salvo la parte que
cubre una huella de edificio, que pasa a `excluido`. Libre censurado (sin edificio en 30 m) o sin MDS: sin cambio (v6 idéntico).
`PLATINUS_MDS_LIMITE=0` desactiva (= v6); **queda activo por defecto**. Sin tifs de MDS en `data/mds/` es un no-op.

## Casos de violación v6 revisados (`docs/evaluacion/casos_mds/*.png`, `scripts/mds_casos.py`)
Solidaridad d=2575 der, Gral. Piña d=1175 der, Luis Encinas d=425 izq (ortofoto 2010, MDS>2.5 m rojo, huellas amarillo, v6 cian):
- Piña y Encinas: el borde de v6 llega hasta la pared/huella del edificio (sin banqueta visible o con banqueta clasificada como
  calzada): sobreextensión real, pequeña. Solidaridad: «dedos» de asfalto hacia accesos/estacionamientos y banqueta junto a la huella.
  Ningún caso parece error del MDS (el rojo coincide con huellas y techos en la ortofoto).
- Magnitud (640 tramos-lado v6 con violación y libre no censurado): exceso sobre `libre − 1 m` p25/50/75/90 = 0.5/1.2/2.1/2.9 m,
  es decir, la mediana del borde queda a ~0.2 m de la pared. Son violaciones leves, por eso el efecto en m² es pequeño.

## Δ v7 − v6, 51 vías (`docs/evaluacion/mds_limite_delta.csv`)
Medido+inferido 4 357 158 → 4 309 101 m² (−48 057, −1.1 %); incierto 1 183 295 → 1 225 824 (+42 530, +3.6 %); causa `limite_fisico_mds`
= 41 662 m². Por vía: mediana −1.2 %, rango −7.5 % … +0.1 %; 6 vías sin cambio; 4 con |Δ| > 5 % (Gastón Madrid −7.5, Arreola −6.2,
Luis Orci −5.1, y una más). Mayores en m²: Mendoza −3 064, Gral. Piña −2 663, López del Castillo −2 604, Luis Orci −2 409, Solidaridad −2 241
(−0.4 %), Luis Encinas −1 792 (−1.0 %). Rango v7–v5 (`rango_m2_v7.csv`): 4.31–5.50 M m² (+ incierto 1.23 M); el actual `rango_m2.csv` (v6–v5) no se tocó.
Estimado reciente (`vias_nuevas_v7.csv`, 48 vías): incierto afectado 777 804 vs 777 466 m² (v6): sin diferencia práctica.

## Violación MDS de v7 (`mds_tasas_v6_v7.csv`) — NO es evidencia independiente
Con el mismo criterio de `mds-refutacion.md` (primario, margen 1 m), v6 → v7: <12 m 6.6 → 2.6 %; 12–15 m 7.9 → 3.6 %; ≥15 m 6.4 → 4.2 %;
todas 6.9 → 3.5 % (IC 95 % por vía v7 [2.6; 4.5]). (Las tasas v6 difieren de las de `mds-refutacion.md` porque aquí el pareado y las
clases usan v7: 10 682 tramos-lado con polígono en ambos y clase por ancho de v7.) **El MDS es ahora una entrada del motor: bajar su tasa
de violación es consecuencia de la construcción, no una validación.** El residuo (3.5 %) viene de que la regla opera por estación de 5 m,
recortada a la zona de calzada del motor, mientras la métrica usa un perfil por tramo de 50 m y un suavizado de 1 m del MDS.
La prueba independiente de v7 son solo Mapillary (evaluación) y OAM, abajo.

## Mapillary 2023, vías de evaluación (`auditoria_v7.csv`, mismas 9 vías, n=283 tramos)
| clase | v6 sesgo / MAE (m) | v7 sesgo / MAE (m) |
|---|---|---|
| todas | +0.92 / 4.57 | +0.92 / 4.57 |
| <12 | +1.30 / 3.16 | +1.30 / 3.16 |
| 12–15 | −0.76 / 3.02 | −0.76 / 3.02 |
| ≥15 | −2.30 / 7.20 | −2.30 / 7.20 |
MAE sin cambio (diferencias ≤ 0.01 m; IC iguales): no empeora ni mejora. Las vías de evaluación son pocas y el límite casi no las toca.

## Referencia OAM independiente (`banco/resultados_ref_oam_v7.csv`, n=1 ventana, Periférico Sur, estricta)
v6 IoU 0.6685, precisión 0.878, recall 0.737 (área pred. 4 324 m²); v7 IoU 0.6663, precisión 0.878, recall 0.734 (4 312 m²).
−12 m² y −0.2 pp de recall: efecto despreciable, sin evidencia de que el límite aumente la subestimación de v6 (el problema OAM de
recall de v6 sigue ahí). Con n=1 no se concluye nada más. (Cifras v6 de hoy ≠ las de `borde-saturado.md` porque cambió el motor base desde entonces.)

## Lectura y decisión
- v7 reduce físicamente imposibles (asfalto sobre/ tras paredes) a costa de −1.1 % medido (+3.6 % incierto), con MAE Mapillary y OAM sin
  cambio medible. No «mejora la exactitud»: mejora la consistencia física y reconoce explícitamente la zona dudosa. Se deja activo por
  defecto por ser restricción física sin umbrales nuevos y de efecto pequeño, reversible con `PLATINUS_MDS_LIMITE=0`.
- Límites: MDS 2017–19 vs imagen 2010 (edificios nuevos entre ambos recortan asfalto legítimo → va a `incierto`, no a rechazado);
  desfase eje OSM/MDS; solo actúa donde hay MDS (8 hojas, 50 de 51 vías, media 85 % de cobertura) y huella; no corrige subestimación.
- Con v7 la refutación por MDS ya no puede usarse para comparar motores (circular); comparar con Mapillary/OAM.

# Sesgo de v8 por clase de ancho: ¿variable latente con censura? (prototipo `scripts/poc/sesgo_latente.py`)

Fecha 2026-12-04. Datos: `docs/evaluacion/{mapillary_features,mds_tramos_v6_v7,anchos_fusionados}.csv`; salida `sesgo_latente.csv`
(30 remuestras de vías por costo; IC95 percentil). Sin verdad de campo: nada de esto es error medido ni < 5 %.

## Modelo
Por tramo-lado, D = semiancho motor − tope = b + v − u: b = sesgo del motor (m por lado), u ≥ 0 retranqueo (poste/edificio no está
en el borde del asfalto), v ruido simétrico (geolocalización). Tope Mapillary/MDS = cota superior: **b ≥ E[D] y b ≥ mediana(D)**
(cota inferior de b, no estimación). Alternativa paramétrica: frontera estocástica Tobit (u semi-normal, v normal, MDS censurado a 30 m).
Triple colocación extendida y errores en variables NO se pudieron ensayar bien: las cotas no son «medidas con ruido» (su error es
unilateral) y B/A/C son anchos 2D no emparejables por tramo con v8 (ids distintos; mapillary_features y mds no comparten id de way).

## Supuestos de independencia (todos violables)
Ruido v de Mapillary independiente del error de v8 y de u; u≥0 con v de mediana 0 (sin sesgo GPS); tramos sin objeto ausentes al azar
(29 % con tope); MDS y Mapillary independientes (comparten la geometría OSM del eje); tramos contiguos independientes (se remuestrea por vía).
El mínimo entre varios objetos sesga D hacia arriba, es decir, la cota inferior de b es optimista.

## Resultado (semiancho, m por lado; n tope Mapillary 1279/905/1427)
| clase | cota inf. b v8 [IC95] | cota inf. b v5 [IC95] | amplitud v5−v8 (ancho total) |
|---|---|---|---|
| <12 m | −2.6 [−4.1; −1.9] | −0.4 [−0.8; 0.1] | 6.1 m |
| 12–15 m | +0.1 [−0.6; 0.6] | +1.2 [0.5; 1.6] | 4.0 m |
| ≥15 m | **+2.3 [1.4; 2.7]** | +4.4 [3.4; 5.0] | 5.7 m |
- Solo en ≥15 m la cota excluye 0: v8 sobrestimaría ≥ 2.3 m por lado (≈ 4.7 m de 22.9 m de ancho, ~20 %) si los supuestos valen. En las otras clases la cota es vacía.
- **No hay cota superior**: las cotas solo acotan b por debajo. El intervalo de b es [LB, +∞); no es más estrecho que la amplitud v8–v5.
- Frontera estocástica: inestable (b = 3.4/5.0/6.5 m con IC que no contienen la estimación; MDS −0.2/0.1/−8.2 en el límite del optimizador). Se descarta: la forma de u no está identificada y b sale de la asimetría.
- MDS: violación 2.7 % (v7): cota demasiado holgada para informar b. Cruce B vs A(v4, n=353, 17 vías): A−B = 5.9 m [3.6; 10.3] (8.4 m [5.8; 13.5] si B tiene +21 %) de ancho total; no es v8 y la TC ya mostró que no ancla el sesgo absoluto.
- Anclas n=1 (Colosio +29 % v7; OAM +2.5 % INEGI) no tienen varianza estimable: no se combinan; coinciden en sentido (v8 no subestima), no en magnitud.

## Qué lo refutaría
Una referencia real con ancho de asfalto (CompraNet #158, otra licitación) con v8 ≤ referencia en bulevares ≥15 m; que la cota baje a ≤ 0 al
excluir postes retranqueados (`tope_min5_m`, banquetas) o con el error GPS real de Mapillary; o ids de way comunes que permitan emparejar B por tramo.
Sin ajuste de umbrales del motor.

# «Medido» demasiado ancho en calles residenciales (frontales/cocheras/tierra) — v11x, 2026-12-04

Motor `v11x` = v10x4 (continuidad) + `PLATINUS_REF_AXIAL=1` (borde por discontinuidad de material). v8/v10x* intactos.
Código: `contexto._bordes_ref_axial/_aplicar_ref_axial`, constantes `REF_AXIAL_*` en `config.py`, `tests/test_ref_axial.py` (sintético).
Resultados: `data/resultados/v11x` (51 vías) y `v11xt`/`v10x4t` (Quijada, Gaxiola); tablas `docs/evaluacion/validacion_licitaciones_v11x.csv`,
`auditoria_v11x.csv`. Perfiles: `docs/research/img_medido_frontales/perf_{mazatan,garm,nav,mont}.png`.

## 1. Diagnóstico (ortofoto INEGI 2010, GSD 1 m)
Etapas que fijan el borde (mediana por estación de 2 m del ancho total izq+der, antes de `reconstruir`; sat = fracción de estaciones en la cota):

| Vía (cota) | máscara asfalto | + escalón v6 | + ref. axial v11x |
|---|---|---|---|
| Av. Mazatán (11.6) | 22.4 m, sat .76/.59 | 16.8 m, sat .42/.32 | 14.5 m, sat .27/.19 |
| Calle Garmendia (11.6) | 14.2 m | 13.1 m | 12.1 m |
| Calle Monteverde (15.2) | 21.2 m, sat .55/.60 | 18.1 m | 13.5 m |
| Calle Navarrete (11.6) | 17.9 m | 13.8 m | 13.5 m |

(Elegidas por mayor ancho medido / ancho OSM entre las 51: Navarrete 3.5, Garmendia 3.2, Monteverde 3.0; Mazatán por indicación.)
Hallazgos:
- **El borde lo fija la máscara de asfalto del segmentador**, no el bordillo: con `concreto_no_separable` (sin dos grupos de Otsu) asfalto =
  «cerca» de la referencia **global de la tesela** (`dv = max(0.10, 3·MAD)`, `segmentacion.py`). En Mazatán la calzada (V≈0.30–0.35, gris) y la tierra/frontal
  (V≈0.40–0.50, beige) difieren < 0.10 en gran parte: la máscara llega a la cota (76 % de estaciones saturadas, ver crop de la ortofoto: la máscara cubre
  casi todo salvo techos). La calzada visible mide ≈ 8 m.
- El **escalón de brillo v6** (ventana 2 m, umbral 0.08, primer escalón fuerte ≥ 3 m) corta 22.4→16.8 m en Mazatán, pero la transición calzada→frontal es
  **gradual** (rampa de 0.1–0.15 en 5–8 m; sin bordillo visible a 1 m/px, ver perfiles), con pendiente por ventana < 0.08: no dispara. Donde sí hay escalón
  (p. ej. est. 259, 652) corta bien.
- **MDS v7** no interviene en frontales abiertos: solo actúa con edificio ≥ 2.5 m; Mazatán v6=v7 exacto (29 887 m²); Garmendia −4 %, Monteverde −1.5 %, Navarrete 0.
- El **puente v10x4** no explica el exceso (Mazatán sin cambio del medido).

## 2. Corrección v11x (una, física, apagable `PLATINUS_REF_AXIAL=0`)
Por estación y lado: referencia = mediana de brillo y de r-b en la banda axial |r| ≤ 2 m, sobre ±25 m del eje; sigma = MAD robusta de esa banda (piso 0.02).
Borde = primer r ≥ 3 m (centro de ventana de 2 m) cuya media supera la referencia en **3 sigmas** (más claro o más rojizo; sombras/vehículos oscuros no cuentan); recorta
`w_vis` y marca terminador. Parámetros fijados a priori: K = 3 (regla del segmentador), piso = ruido JPEG/8 bits, banda/ventana por geometría.
Transparencia: sobre las 3 vías de diagnóstico se exploró K∈{3,4} × piso∈{0.02,0.04} solo para ver sensibilidad (borde mediano Mazatán 5.5–11 m según la
combinación); se eligió K=3/0.02 por coincidir con constantes ya existentes, no por acercarse a una referencia. **No se afinó con Mapillary/licitaciones.**
Detecta borde en ≈ 70 % de estaciones de Mazatán; el resto queda como v8.

## 3. Evaluación sin ajustar (antes = v10x4, misma continuidad; v8 oficial como contexto)
**Licitaciones** (partición congelada; error de medido+inferido vs cantidad licitada, por vía; n pequeño, sin sustento estadístico):
| Grupo | v8 | v10x4 | v11x |
|---|---|---|---|
| AJUSTE (Quijada, Quiroga, G. Madrid) sesgo medio | −26.5 % | −24.0 % | −26.5 % |
| PRUEBA sesgo medio / MAE (IC95 sesgo) | +24.1 / 45.7 (−25.3, 76.3) | +25.6 / 46.6 (−24.2, 78.1) | **+19.3 / 44.3** (−31.3, 69.5) |
| Reforma / Colosio / Gaxiola / G. Morales | +97.1 / +28.5 / +13.9 / −43.2 | +98.8 / +29.3 / +16.1 / −42.0 | +88.1 / +25.5 / +13.7 / −50.2 |
Reforma sigue ≈ +88 %: la corrección no explica el exceso de esa vía. García Morales (subestima) empeora −42→−50 %. Con incierto: PRUEBA MAE 56→47 %.

**Mapillary 2023+ (anchos, motor − Mapillary, m; sesgo = mediana)** — evaluación (9 vías, n=283) / ajuste (8 vías, n=69):
| Clase | v8 sesgo/MAE | v10x4 sesgo/MAE | v11x sesgo/MAE |
|---|---|---|---|
| eval todas | +0.92 / 4.57 | +1.10 / 4.66 | **+0.35 / 4.42** |
| eval <12 | +1.30 / 3.16 | +1.68 / 3.31 | +1.16 / 2.96 |
| eval 12–15 | −0.76 / 3.02 | +0.13 / 2.96 | −0.94 / 3.12 |
| eval ≥15 | −2.30 / 7.20 | −2.27 / 7.26 | −2.79 / 7.03 |
| ajuste todas | +1.29 / 6.64 | +1.49 / 6.75 | +1.35 / 6.87 |
| ajuste <12 | +1.55 / 2.27 | +1.60 / 2.50 | +1.87 / 2.75 |
Mejora pequeña y no consistente: evaluación −0.24 m de MAE, ajuste +0.12 m (peor); ≥15 m empeora el sesgo (−2.3→−2.8; el motor ya subestimaba ahí).
Los cambios están dentro del piso de ruido de la referencia (como en v7). Colosio queda cubierto en ambas tablas (+29.3 → +25.5 %).

**Por vía (m² medido+inferido, v8 → v10x4 → v11x):** Mazatán 30.1k → 33.0k → 30.4k; Garmendia 42.9k → 43.6k → 42.3k; Navarrete 115.1k → 117.3k → 116.8k;
Monteverde 109.8k → 111.1k → 104.0k; Reforma 160.3k → 162.4k → 156.4k. Ancho de Mazatán en el resultado final 12.7 m (v8 12.6): **no llega a los ≈ 8 m visibles**.

## 4. Las 51 vías (unión geométrica, `scripts/total_union_51.py`)
| Motor | medido+inferido | incierto |
|---|---|---|
| v8 | 4 220 486 | 1 084 174 |
| v10x4 | 4 288 687 | 1 015 467 |
| **v11x** | **4 071 850** (−5.1 % vs v10x4; −3.5 % vs v8) | **698 715** (−31 % vs v10x4) |
| v5 (superior) | 5 389 622 | 1 034 088 |
El incierto baja porque al haber borde confirmado las estaciones dejan de contar como «saturadas» (el asfalto más allá del borde va a excluido, no a incierto).
**No se declara precisión**; v8 sigue oficial, v11x queda experimental.

## 5. Negativos / límites
- A 1 m/px la separación radiométrica calzada↔tierra compactada es débil (ΔV ≈ 0.05–0.10, ruido de 0.02–0.03): la regla recorta ~5 % del medido pero deja ≈ 12–13 m
  donde la calzada visible mide ≈ 8 m. Reforma (+88 %) casi no cambia.
- No probado (siguiente paso si se continúa): límite de lote/frontal por geometría (MGN/huellas: v9x/v10x3 ya usan manzana con margen 0.5–5 m), textura (varianza local)
  a 1 m, y MDS < 2.5 m (muros/bardas de 1.5–2 m: la regla MDS de 1.5 m exige datos de altura que no distinguen tierra de asfalto a ras).
- La ortofoto 2010 y las obras posteriores (Mazatán pavimentada en 2019) limitan cualquier verificación; la «calzada visible ≈ 8 m» es lectura visual del recorte, no medición.

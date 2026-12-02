# Métodos sin imagen VHR para información reciente (2023+) de la vía

Fecha: 2026-12-02 · Claude (investigación). Datos y scripts: `data/recientes/` (fuera de git), `scripts/poc/recientes/`.
Alcance recortado por coordinación: sin Mapillary/calle ni vectores INEGI (otros agentes). Tabla de ejemplos en scratchpad.

## Resumen
Ninguno mide m² de carpeta. Con datos gratuitos solo se obtiene **vigencia/cambio grueso** (10 m, anual) y, aun así, con falsos
positivos altos. Resultado neto: **no hay camino abierto 2023+ que dé bordes**; sirven como bandera de "revisar/incierto".
Diferencia: *detección de cambio* = ¿cambió el corredor?; *medición* = ¿cuántos m²? Solo lo primero se aborda, y débilmente.

## 1. Cambio 2010→2025 con Sentinel-2 (10 m) + ortofoto INEGI 2010
- Datos: S2 L2A 12RVT mediana de 3 escenas abr–jun 2017 y 5 de may–jun 2025 (Element84/sentinel-cogs, libres); INEGI 2010 a 10 m.
  Landsat 5/8 en Earth Search = requester-pays (no accesible); además 30 m, peor que S2. Antes de 2017 no hay S2 L2A.
- Hecho visual (recortes 2010/2017/2025): **Quiroga y Francisco Serna ya existían en 2010** (el supuesto "construidas después" no
  se sostiene para los ejes principales; sí hubo urbanización nueva en los flancos). Solidaridad estable.
- S2-S2 (2017 vs 2025), correlación de perfil transversal ±40 m cada 40 m: mediana 0.90 Quiroga (n=84), 0.88 Serna (35),
  0.92 Solidaridad (58); p10 = 0.53 / 0.46 / 0.67. Es decir, el perfil del corredor es estable (sin ensanchamientos de >10 m).
- INEGI 2010(a 10 m) vs S2 2025: corr. mediana 0.54 / 0.73 / 0.82; **baja por radiometría distinta y por nuevas casas en
  flancos, no por la vía**: Solidaridad (estable) también cae a p10=0.15.
- Detector "vía nueva" (contraste de calzada 2010 ≈ 0 y 2025 >0.2) en 3,743 estaciones (cada 20 m) de las vías OSM del sector Quiroga (1.9x3.9 km):
  marca 14 % de estaciones de vías *primary* (todas existentes en 2010 según recorte) y 29 % de *secondary*, pero solo 8 % de
  residenciales: **no discrimina** (falsos positivos 14–29 % en vías conocidas). Aciertos visuales plausibles solo en
  brechas de desierto ya existentes pero sin pavimento. Veredicto: S2 sirve para confirmar que un corredor no cambió su forma
  gruesa entre 2017 y 2025 (r≥0.88 mediana), **no** para decidir si los bordes de 2010 siguen válidos (resolución 10 m ≈ ancho de un carril).
- Sentinel-1 (SAR): 10 m, speckle; no probado, no aporta más que S2 para bordes (descartado en HANDOFF).

## 2. Superresolución con pesos abiertos (SEN2SR, CC0, HF `tacofoundation/SEN2SR`)
- SEN2SR-Lite RGBN x4 (10→2.5 m, CNN SPAN 0.47 M parámetros) corrió en CPU (2 hilos, 128x128 px en segundos).
  Modelo completo (MambaSR, 55 MB) **no corre**: exige `mamba_ssm` (CUDA); S2DR3/Satlas/LDSR-S2: sin pesos accesibles/GPU (github 403).
- Prueba contra OAM 6.5 cm (2020-01-17, Periférico Sur, 600x528 m) con mediana S2 de 4 escenas ene-2020 (misma estación).
  Referencia = máscara de asfalto por color OAM (aproximada; roturas por techos oscuros). Clasificador de gradiente entrenado en
  la mitad oeste y probado en la este (y viceversa), 12 características:
  | Entrada | AUC E | AUC O | F1 E | F1 O |
  |---|---|---|---|---|
  | SEN2SR-Lite 2.5 m | 0.712 | 0.736 | 0.464 | 0.537 |
  | Bicúbico 2.5 m | 0.700 | 0.734 | 0.447 | 0.544 |
  | Nativo 10 m | 0.692 | 0.732 | 0.414 | 0.535 |
- Ganancia de SR sobre bicúbico: +0.002 a +0.012 AUC (dentro del ruido). Ancho por umbral Otsu (sin referencia): MAE 30–32 m en los tres
  casos (el corredor urbano oscuro lo satura). **Confirma descarte previo (MAE ≈6 m del PoC S2); la SR no añade información real.**
  Resolución efectiva: ~10 m (SR alucina textura; el modelo está entrenado en NAIP/EE. UU., no desierto sonorense).

## 3. Productos derivados abiertos
| Producto | Hecho | Sirve |
|---|---|---|
| Overture transportation 2026-11-18 (pyarrow+S3 anónimo) | 56,232 segmentos `road` en el bbox; `width_rules` 43 (0.08 %); `road_surface` 7,103 (12.6 %) | No (igual que el descarte de anchos) |
| Microsoft Global ML Road Detections | Solo líneas (sin ancho), derivadas de Bing, host blob bloqueado | No: sin m² |
| Google Open Buildings Temporal 2.5D | Solo edificios, vía Earth Engine (cuenta/credencial) | No |
| ESA WorldCover / Dynamic World / GHSL | 10 m, clases (built-up); GHSL (jrc.ec.europa.eu) y Dynamic World bloqueados; WorldCover accesible en S3 | No: sin clase "calzada" |
| **AlphaEarth Satellite Embedding** (CC-BY 4.0, 10 m anual 2017–2025, source.coop S3) | Descargable gratis. Distancia coseno 2017→2024 en bbox: mediana 0.081, p90 0.175; ruido año a año 2017→19: mediana 0.027. En ejes estables: Serna 0.048, Solidaridad 0.045 (11–16 % de estaciones > p90 del ruido) | Vigencia temporal solo grosera, ver abajo |
- AlphaEarth: correlación Spearman con el cambio radiométrico S2 (2017 vs 2025) solo 0.11, AUC 0.55–0.58 (el cambio S2 no es verdad de
  terreno; la prueba es débil). Alerta de calidad: al este de Solidaridad la distancia 2021→2023 se duplica (0.059→0.110 oeste/este)
  sin cambio visible en S2 → posible artefacto de fuente. Útil, si acaso, para fechar *cuándo* cambió un parche (2017–2025), no para bordes.

## 4. DSM INEGI 1.5 m (WorldView estéreo, referencia 2019-11-28; `data/p2010/mds/`)
- Cobertura 28.999–29.063 N × −111.000 a −110.944 (solo sur-centro de la ciudad). Contiene la prueba OAM.
- Perfil mediano ±30 m a lo largo de Periférico Sur (216 estaciones): calzada plana ±12 m con IQR 0.4 m; a ±18–30 m edificios
  suben +1 a +2 m (IQR 2–3 m). **Una guarnición/banqueta (~0.15 m) queda 2.7× por debajo del ruido (0.4 m): no visibles.**
- Corredor de clase vial vs máscara OAM en 27,900 px: AUC 0.51–0.63 (pendiente 0.63, desviación 5x5 0.63): cerca del azar.
- Utilidad real: delimita el hueco **entre fachadas** (cota superior del derecho de vía a 2019), equivalente a las huellas ya
  descartadas. Fecha 2019 es útil como vigencia del *corredor*, no de la calzada.

## 5. (omitido por alcance) 6. Otras ideas
- Series S2 2015–2026 anuales: sin aportar bordes. Landsat (30 m): peor. OSM historia: no probado.
- Nada de 2023+ gratuito mide anchos viales; la vía realista sigue siendo imagen VHR abierta (agentes de catálogos) + incertidumbre.

## Hosts a permitir (si se quiere repetir/ampliar)
`planetarycomputer.microsoft.com` (Landsat/S1 RTC/NAIP-like STAC), `roadsdetections.blob.core.windows.net`,
`jeodpp.jrc.ec.europa.eu` (GHSL), `extensions.duckdb.org`, `data.source.coop`, `zenodo.org`, `earthengine.googleapis.com` (+credencial).
Accesibles y usados: earth-search.aws.element84.com, sentinel-cogs S3, huggingface.co, s3.us-west-2.amazonaws.com (source.coop, Overture), esa-worldcover S3.

## Recomendación
No integrar al motor. Como bandera de incertidumbre barata: "corredor sin cambio S2 2017→2025 (corr ≥0.8)" para no degradar la medición de 2010,
con etiqueta "vigencia no verificada a nivel de borde". Sigue faltando una fuente VHR 2023+ y una referencia independiente (#117).

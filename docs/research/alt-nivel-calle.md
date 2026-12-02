# Alternativa: imágenes a nivel calle + geometría/IA (2026-12-02)

## Veredicto
- **Cobertura real en Hermosillo: NO verificada** (hosts de Mapillary/Panoramax bloqueados en el entorno nube; ver «Hosts»).
  No se cuentan imágenes 2023+ por vía. Ningún número de cobertura de esta nota es medido.
- **Método**: técnicamente viable en CPU (medido abajo), pero es **complemento, no reemplazo**: da ancho de calzada por
  *muestras puntuales* (cada imagen ve ~5-25 m de calle), no área continua; depende de que existan fotos recientes por vía.
- **Cifras de ancho de la PoC: NO son mediciones de Hermosillo** (ver «PoC»). Sin referencia → sin error reportable.

## Inventario (re-verificado hoy)
| Fuente | Estado desde este entorno | Licencia / procesamiento |
|---|---|---|
| Mapillary (API v4 `graph.mapillary.com`, tiles `tiles.mapillary.com`) | CONNECT 403 (host no permitido) | Imágenes CC BY-SA 4.0; la API es gratuita con token de app; derivados permitidos con atribución (verificar ToS al integrar) |
| Panoramax (`api.panoramax.xyz`, federación) | CONNECT 403 | CC-BY-SA/ODbL; API abierta **sin token** |
| KartaView (`kartaview.org` carga; API `api.openstreetcam.org` bloqueada) | sitio 200, API no accesible; HANDOFF: 0 fotos | CC BY-SA |
| Wikimedia Commons (geosearch) | 403 | Fotos sueltas, sin cobertura sistemática |
| Google Street View | PROHIBIDO (licencia) | — |
Búsqueda web: sin datos públicos de cobertura Mapillary para Hermosillo (solo Mapillary en otras ciudades de México). Cobertura
típica colaborativa: concentrada en vías principales por pocos contribuyentes; fechas 2023+ por verificar.

## Token Mapillary (única acción única del usuario)
Crear una vez cuenta Mapillary → Developers → Register application → copiar *Client Token* (`MLY|...`) a la variable de
entorno `MAPILLARY_TOKEN`. Es gratis, no manual por vía. Alternativa sin token: Panoramax (si se permite el host).
Consulta prevista: `GET graph.mapillary.com/images?bbox=-111.10,28.95,-110.85,29.20&fields=id,captured_at,computed_geometry,
computed_compass_angle,sequence,camera_type,thumb_2048_url&limit=2000` (por mosaicos de bbox), filtrando `captured_at >= 2023`.

## Método propuesto
1. Imágenes con pose (`computed_geometry`, `computed_compass_angle`) a ≤ 20 m del eje OSM nombrado.
2. SegFormer/Mask2Former (Cityscapes o Mapillary Vistas; pesos abiertos) → máscara `road`; Vistas distingue además
   *curb/sidewalk/bike lane/crosswalk*; distinguir asfalto vs concreto requiere afinado (no existe en Cityscapes).
3. Ancho por fila bajo el horizonte con plano de suelo: `ancho = (x_der − x_izq) · h_cam / (y − y_horizonte)` (independiente
   de la focal; exige cámara nivelada y altura `h` conocida). `h` y cabeceo son la fuente principal de error (±10 % en h → ±10 % en ancho).
   Mejor: profundidad métrica monocular (Depth Anything V2 metric / UniDepth) o SfM (OpenSfM/COLMAP) sobre secuencias.
4. Mediana de anchos por tramo de 20-50 m → buffer de ancho variable sobre el eje OSM → m². Tramos sin foto → intervalo
   explícito (condición 2 del usuario).
5. Coches/sombras: la máscara por fila toma el tramo conexo central; oclusión por vehículos subestima → usar percentil alto de varias imágenes.

## PoC real (scripts/poc/calle_ancho.py; muestras en data/recientes/calle/, fuera de git)
- Datos: 3 imágenes *reales* de Mapillary Vistas (dataset HF `valentinamihalescu/mapillary-vistas-dataset`, split testing),
  **ubicación desconocida, NO Hermosillo**; sirven solo para probar el pipeline.
- Modelo: SegFormer-B2 Cityscapes 1024 (`nvidia/…`), CPU 4 núcleos, 2 hilos torch, imagen reducida a 1024 px.
- **Recursos medidos**: inferencia 6.8-7.6 s/imagen; RAM pico 2.9 GB; carga del modelo ~1-5 s; sin GPU. Extrapolación:
  ~500 imágenes/hora/2 hilos (≈ 1 imagen cada 30 m en 20 km de vía = 700 imágenes ≈ 1.5 h).
- Anchos estimados con h=1.5 m y horizonte al centro (SUPUESTOS): 4.2 m, 5.0 m, 6.7 m (RIC 3.8-4.7, 4.1-6.2, 5.3-8.9).
  Dispersión intra-imagen 20-35 %: la mediana por fila es ruidosa. **Sin referencia, no hay error; no se afirma precisión.**
- Verificación de la fórmula con render **sintético** (no real): calle de 7.0 m → 6.46 m (−7.7 %, sesgo de discretización
  de bordes/pixeles). Confirma la geometría, no el desempeño real.
- **No se pudo hacer la comparación contra INEGI 2010 / OAM 2020 en Hermosillo**: no hay imágenes de calle accesibles.

## Limitaciones
- Cobertura desconocida y probablemente parcial/antigua en calles secundarias; Mapillary de Hermosillo no medido.
- Cámaras de celular/dashcam: altura y cabeceo desconocidos → error de escala sistemático; requiere calibración por
  secuencia (p. ej. usar el ancho OAM 2020 de tramos de referencia solo para validar, no para operar).
- Solo ve el ancho en el punto de la foto; cambios de ancho y cruces entre fotos se interpolan (incertidumbre explícita).
- Asfalto vs concreto: Cityscapes no distingue; hay que afinar con muestras o usar textura/color.

## Proyectos GitHub (búsqueda web; `gh search` devolvió vacío)
Ninguno reutilizable «listo» para ancho de calzada con vista de calle. Cercanos: UrbanVGGT (ancho de banqueta, SegFormer-B5 + 3D;
código no confirmado), SemanticDepth (segmentación + profundidad → ancho de carretera, orientado a conducción),
`robinlovelace/roadwidths` (ancho desde OSM, no imagen). Piezas reutilizables: SegFormer/Mask2Former (HF), OpenSfM, `mapillary-python-sdk`.

## Hosts a permitir (con motivo)
- `graph.mapillary.com`, `tiles.mapillary.com` (API/tiles de cobertura), `images.mapillary.com`, `scontent-*.xx.fbcdn.net`/`*.fbsbx.com` (miniaturas; confirmar host real en la respuesta)
- `api.panoramax.xyz` (+ `panoramax.ign.fr`, `panoramax.openstreetmap.fr`) y `api.openstreetcam.org` (re-verificar cobertura)
- `cas-server.xethub.hf.co` (pesos HF vía Xet; alternativa ya usada: `HF_HUB_DISABLE_XET=1`, funciona sin cambiar red)
- `overpass-api.de` (OSM, ya referenciado en skills)

## Siguiente paso (si se aprueba)
Permitir hosts Mapillary + token → contar imágenes 2023+ por vía (≈1 h) → PoC sobre Solidaridad vs OAM 2020 (comparar_inegi_oam.py)
con calibración de `h`. Prioridad: **solo si la cobertura 2023+ ≥ 1 foto/50 m** en las vías objetivo; si no, descartar.

## Cobertura real Mapillary 2023+ (2026-12-02, API Graph con token del usuario)
Fotos en bbox Hermosillo: ≥19,011 (2023), 1,885 (2025); 11/100 celdas saturadas (límite 2000) → cifras mínimas.
% de estaciones cada 50 m con foto 2023+ a ≤ 25 m del eje: Morelos 100, Navarrete 97, Colosio 96, Periférico Sur 95,
Solidaridad ≥ 37 (consulta saturada), Quiroga 4, Francisco Serna 4.

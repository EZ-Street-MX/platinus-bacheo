# Extracción de vías con proyectos OSS preentrenados a 1 m: resultado negativo (2026-12-02)

Alcance: modelos específicos de carretera (no SAM2/DINOv2/SegFormer, que cubre `vision_fundacional.py`). CPU 4 núcleos, sin GPU.
Banco: 6 recortes 400x400 m de `data/bench_vision/` (INEGI 2010, 1 m), métricas de `platinus/vision_banco.py`. Sin verdad de
campo: son métricas de **coherencia**, no precisión. Scripts de la prueba: no se versionan (scratch); pesos en `models/oss/` (fuera de git).

## Restricción de acceso que condiciona todo
Desde este entorno **no resuelven** Google Drive, Dropbox, Zenodo, download.pytorch.org, dl.fbaipublicfiles.com
ni github.com (páginas/releases por API). Hugging Face SÍ funciona (corrección posterior, ver sección HF; la primera
ronda lo creyó bloqueado por error de sondeo). Sí: GitHub (git/raw), PyPI y `s3.amazonaws.com`. Por eso solo son descargables los pesos
alojados en S3 público (bucket `spacenet-dataset`, `spacenet-model-weights/`) o dentro de git. Candidatos "con pesos" fuera de ahí
quedan **no verificados** (no es juicio de calidad).

## Candidatos
| Proyecto | Código | Pesos / licencia | Entrenado con | Objetivo de salida | CPU | Estado |
|---|---|---|---|---|---|---|
| SpaceNet 3 Albu (RoadDetector, ResNet34-UNet) | Apache-2.0 | S3 `spacenet-3/01-Albu` (98 MB, fold0-3); datos CC-BY-SA, uso personal OK | 0.3 m RGB, 4 ciudades | **centerline buffer 2 m** (no ancho real) | 23 s/km² (esc.2) | PROBADO |
| SpaceNet 5 baseline CRESI (misma arquitectura) | Apache-2.0 | S3 `spacenet-5/baseline` (98 MB) | 0.3 m, 8 clases de velocidad | máscara de eje por velocidad | ~igual | PROBADO (salida ~0; preprocesado propio desconocido) |
| DeepGlobe UNet from-scratch (msameeruddin) | sin licencia explícita | h5 en git (9 MB) | DeepGlobe 256 px | ancho completo (pero toy) | 12 s/km² | PROBADO: salida constante (pmax 0.02) = inservible |
| SpaceNet 3 pfr (DPN92) / cannab / selim_sef | Apache-2.0 | S3 (140-340 MB; cannab 7 GB; selim .h5 Keras) | 0.3 m | distancia a eje / centerline | pesado | No probado: mismo objetivo centerline, CUDA fijo en código |
| SpaceNet 5 cannab/ikibardin (9 canales) | Apache-2.0 | S3 | 0.3 m, 9 ch | centerline+velocidad | pesado | No probado (9 canales, no hay equivalente) |
| D-LinkNet / NL-LinkNet (DeepGlobe, ancho completo, el más afín) | MIT / sin lic. | Dropbox/Baidu | 0.5 m | ancho completo | medio | **Pesos inaccesibles** |
| SAM-Road (htcr) | MIT | Google Drive + SAM ViT-B (bloqueado) | 0.3-1 m CityScale/SpaceNet | grafo (eje), GPU | alto | Pesos inaccesibles; además centerline |
| Sat2Graph / RoadTracer / RNGDet | MIT | Sat2Graph: Drive, NC; RoadTracer: sin pesos | 0.5-1 m | grafo de ejes | alto | Inaccesibles; centerline |
| torchgeo/geoai/smp (HF) | varios | HF (bloqueado) | - | - | - | Inverificable aquí |

Hallazgo de fondo: casi todos los modelos "de carreteras" abiertos predicen **eje/centerline o grafo**, no la huella de
pavimento. Aun con pesos, no dan m² de carpeta; sirven (a lo sumo) para localizar/coregistrar el eje, que es justo el problema
documentado en `vision-1m.md` (Quiroga/Serna). Los de ancho completo (DeepGlobe) están en hosts bloqueados.

## Resultados reales (Albu fold0, umbral p>0.5 dentro del corredor de 18 m; clásico = referencia de comparación, no verdad)
`cubre_prior` = fracción del buffer 4 m del eje OSM marcada por el modelo; `fuera` = fracción de lo marcado fuera de ese buffer.

| Calle | clásico px | Albu esc.1 (px / cubre prior) | Albu esc.2 | Albu esc.3.33 |
|---|---|---|---|---|
| Solidaridad | 20649 | 633 / 3 % | 1481 / 10 % (IoU .06) | 1222 / 0 % |
| Periférico Sur | 12547 | 0 | 2476 / 22 % (IoU .16) | 0 |
| Quiroga | 23658 | 641 / 1.5 % | 441 / 1.4 % | 0 |
| Fco. Serna | 3525 | 0 | 9 | 0 |
| Benito Juárez | 13202 | 0 | 0 | 0 |
| L. P. Gaxiola | 13744 | 0 | 0 | 0 |

Tiempo (4 hilos, por km²): Albu 17 s (esc.1), 23 s (esc.2), 33 s (esc.3.33); clásico 0.8 s. SN5-CRESI: máx. prob. por clase <0.4.
Interpretación: salida errática y dependiente de la escala (cambia de 0 a 22 % con factor 2 vs 3.33). Domain shift fuerte
(ortofoto 2010 de bajo contraste vs 0.3 m 8-bit estirado) más objetivo centerline. Aun el mejor caso cubre ≤22 % del eje.
No se evalúa precisión; ni siquiera la coherencia mínima (cubrir el eje conocido) se cumple.

## Recomendación
1. **Ningún candidato supera al clásico; no se crea `vision_oss.py`** (la condición era "si supera"). Sin cambios en `platinus/`.
2. No invertir más en SpaceNet 3/5 (centerline, 0.3 m, sin ancho). Reentrenarlos queda fuera de condiciones (sin etiquetas manuales).
3. Único camino OSS con objetivo correcto: modelos DeepGlobe/Massachusetts de ancho completo (D-LinkNet, NL-LinkNet). Requieren
   pesos hoy bloqueados: issue `agente:claude-local` para probarlos en la computadora del usuario (descarga Dropbox/Drive
   desde allí) sobre este mismo banco; reutilizar el mismo script (carga restringida de pickle: solo clases torch/pytorch_zoo).
4. Seguridad: los .pth de SpaceNet son pickles de modelo completo; se cargaron con Unpickler que solo admite `torch`,
   `pytorch_zoo` y `collections`. Mantener esa práctica.

## Ronda 2: Hugging Face (ancho completo)
Búsqueda en la API de HF (dlinknet, linknet, road segmentation, deepglobe, massachusetts, openearthmap, loveda, spacenet, potsdam):
**no hay D-LinkNet/NL-LinkNet ni modelos Massachusetts**. Los "deepglobe" de HF son SegFormer de uso de suelo (sin clase vía).
Con clase vía de ancho completo solo: `kishan4444/upernet-swin-openearthmap-road-segmentation` (UperNet+Swin, 239 MB, 8 clases
OpenEarthMap, clase 3 = road; sin licencia declarada en el repo; datos OEM CC-BY-NC-SA, uso personal NC admitido) y
`teohyc/Satellite-Road-Segmentation-UNet` (U-Net binaria, MIT, 124 MB). Otros (odil111 openearthmap UNet/SegFormer, LoveDA
SegFormer, Potsdam) sin clase vía explícita o no verificados. Pesos en `models/oss/hf_*`.

| Calle | clásico px | UperNet-OEM esc.1: px / cubre eje / fuera / no-asf. dentro / IoU clásico | esc.2 |
|---|---|---|---|
| Solidaridad | 20649 | 500 / 1 % / 89 % / 0.2 % / .02 | 1131 / 2 % / .03 |
| Periférico Sur | 12547 | 9087 / 86 % / 37 % / 11 % / .57 | 9913 / 91 % / .66 |
| Quiroga | 23658 | 1 / 0 % | 479 / 1 % / .01 |
| Fco. Serna | 3525 | 370 / 1.5 % / 74 % / 96 % / .04 | 379 / .04 |
| Benito Juárez | 13202 | 3168 / 79 % / 19 % / 1 % / .24 | 3469 / 79 % / .26 |
| L. P. Gaxiola | 13744 | 5595 / 90 % / 48 % / 1 % / .41 | 5607 / 88 % / .41 |

Tiempo (4 hilos): 31 s/km² (esc.1), 45-80 s/km² (esc.2); clásico 0.8 s/km². U-Net teohyc: pmax 0.06-0.31, 0 px en las 6 calles
(inservible a 1 m, entrenado a 256 px reescalado).
Lectura: UperNet-OEM es el primer modelo que sí reconoce vía (cubre 79-91 % del eje en 3 calles, estable entre escalas, casi sin
no-asfalto por color), pero falla en Solidaridad (vía limpia para el clásico: 1 %), Quiroga y Serna; y en las que acierta marca
mucho menos área que el clásico (Benito Juárez 3.2 k vs 13.2 k px) con 19-48 % fuera del eje. No supera al clásico ni es
fiable (comportamiento inconsistente entre calles, sin verdad de campo). Se mantiene la decisión: **sin `vision_oss.py`**.
Posible uso futuro: voto complementario/seed de eje donde coincide; requeriría ajuste fino (prohibido sin etiquetas) o más
calles para saber cuándo falla. Entrenado a 0.25-0.5 m: el submuestreo a 1 m es la causa probable.

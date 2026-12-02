# Segmentador ONNX

PLATINUS mantiene el segmentador clásico como opción predeterminada. Para probar el modelo local en CPU,
instala `pip install -e '.[onnx]'` y ejecuta:

```sh
PLATINUS_SEGMENTADOR=onnx PLATINUS_MODELO_ONNX=models/oem-aachen-mini.onnx uvicorn platinus.api:app
```

La entrada ONNX es RGB NCHW float32 en [0,1], con alto y ancho dinámicos. La salida contiene logits NCHW. Los
metadatos `platinus.clases` y `platinus.version` registran el esquema de etiquetas y la versión de pesos.
El esquema `platinus` usa siete clases nativas. El esquema `openearthmap` conserva sus nueve clases en ONNX y
las convierte al contrato al inferir. Césped, árbol y cultivo pasan a vegetación. Suelo, agua y edificio pasan
a otro. Pavimento conserva su ambigüedad. Para píxeles de vialidad, dentro del corredor probable el segmentador
clásico puede separar asfalto oscuro y concreto claro si identifica dos grupos de brillo. En otros casos la
masa de probabilidad de vialidad se conserva como desconocida. La separación por brillo es heurística.
Pavimento, banqueta e isleta no son etiquetas equivalentes en ambos esquemas.

## Datos y reproducibilidad

El piloto usa solo Aachen del [espejo Small_OpenEarthMap](https://huggingface.co/datasets/Zongrong/Small_OpenEarthMap/tree/df9f376e96f7b2fb637f26ec22b7c839f3257c80).
OpenEarthMap es de Xia et al. ([artículo](https://arxiv.org/abs/2210.10732)). Según las
[atribuciones por región](https://open-earth-map.org/attribution.html), las imágenes de Aachen proceden de
GeoNRW, estado de Renania del Norte-Westfalia, bajo [DL-DE/BY-2.0](https://www.govdata.de/dl-de/by-2-0). Se
aplicó la [paleta oficial](https://github.com/bao18/open_earth_map/blob/main/open_earth_map/utils.py) a las
máscaras PNG del espejo. Imágenes y pesos quedan en `data/` y `models/` fuera de git.

- Entrenamiento: `aachen_{1,2,4,5,10,11,12,13,14,15,16,18}`.
- Evaluación: `aachen_{35,36,37,39}`. La separación se hizo por identificador de imagen, sin comprobar
  independencia espacial dentro de Aachen.

Descarga de ese espejo los pares `images/<id>.jpg` y `labels/<id>.png`. Construye dos manifiestos JSONL con
rutas relativas al manifiesto, por ejemplo `{"rgb":"images/aachen_1.jpg","mascara":"labels/aachen_1.png"}`.
En conjuntos completos se recomienda separar regiones enteras antes de entrenar.
Para etiquetas propias sobre una ortofoto, usa `--esquema platinus` y pares
`{"rgb":"orto.tif","geojson":"etiquetas.geojson"}`. El GeoJSON usa polígonos WGS84 y la propiedad
`clase` entera de 0 a 6. El entrenamiento rasteriza las etiquetas sobre la cuadrícula de la ortofoto.

```sh
pip install -e '.[entrenamiento]'
python -m scripts.entrenar_segmentador data/oem/train.jsonl models/oem-aachen-mini.onnx \
  --version oem-aachen-mini-0.1 --epocas 15 --recortes 8 --tam 128 --semilla 2701
python -m scripts.evaluar_segmentador models/oem-aachen-mini.onnx data/oem/val.jsonl
```

El evaluador mide IoU sobre las categorías de origen y usa `null` cuando la unión está vacía. Añadir el resto
del dataset al manifiesto amplía el entrenamiento. El piloto sirve para comprobar que el flujo es ejecutable.
No hay validación de Hermosillo ni métricas supervisadas de asfalto, concreto, banquetas o isletas.

### IoU observada en cuatro imágenes reservadas

| Clase de OpenEarthMap | IoU |
|---|---:|
| Desconocido | sin unión |
| Suelo | 0,0000 |
| Césped | 0,0000 |
| Pavimento | 0,0000 |
| Vialidad | 0,0000 |
| Árbol | 0,0000 |
| Agua | 0,0000 |
| Cultivo | 0,3488 |
| Edificio | 0,0000 |

El piloto solo acertó píxeles de cultivo y no sirve para medir pavimento. Mantener el método clásico como
predeterminado. El siguiente entrenamiento necesita más regiones y ejemplos etiquetados de las clases viales.

## Modelo con transferencia ImageNet (#34)

El codificador usa las primeras etapas de ResNet-18, con los pesos `IMAGENET1K_V1` oficiales de
[TorchVision](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.resnet18.html).
Se conservan capas congeladas y se entrena un decodificador con conexión de salto y salida de nueve clases.
El entrenamiento usa 512 px, rotaciones de 90°, volteo y variación de brillo/contraste, entropía cruzada
ponderada por frecuencia de clase y Dice auxiliar sobre vialidad. El modelo recibe RGB en [0,1] y normaliza
con estadísticas ImageNet dentro del ONNX.

### Selección y licencias

El espejo y la revisión de OpenEarthMap son los mismos del piloto. En esta ejecución se usaron pares JPG/PNG
de cinco regiones para entrenamiento y se reservaron dos regiones completas para evaluación.

| Partición | Región, fuente y licencia de imagen | Sufijos de los pares |
|---|---|---|
| Entrenamiento | Aachen, GeoNRW / Renania del Norte-Westfalia, DL-DE/BY-2.0 | 1, 6, 11, 16, 24, 30, 36, 46, 53, 63 |
| Entrenamiento | Austin, Inria / USGS, dominio público | 1, 9, 17, 20, 24, 27, 31, 35, 42, 46 |
| Entrenamiento | Buenos Aires, Municipalidad de Pergamino, CC BY 4.0 | 1, 6, 12, 20, 27, 34, 43, 50, 56, 61 |
| Entrenamiento | Christchurch, AIRS / Land Information New Zealand, CC BY 4.0 | 1, 5, 12, 18, 26, 32, 37, 45, 56, 65 |
| Entrenamiento | Al Qurnah (sur de Irak), OpenAerialMap / Bilal Koç, CC BY 4.0 | 2, 11, 18, 25, 36, 43, 52, 58 |
| Evaluación | Chicago, Inria / USGS, dominio público | 2, 13, 25, 38 |
| Evaluación | Bogotá, OpenAerialMap / Maptime Bogota, CC BY 4.0 | 1, 2, 3, 4 |

OpenEarthMap distribuye etiquetas bajo la licencia de la imagen, con CC BY-NC-SA 4.0 cuando la imagen es
de dominio público o la licencia no se especifica. La atribución de todas las regiones y el uso personal
no comercial aplican al experimento. Las imágenes, máscaras y pesos permanecen fuera de git.

Construye `train.jsonl` y `val.jsonl` con el formato anterior usando los sufijos de la tabla.
Los prefijos de archivo son `aachen`, `austin`, `buenos_aires`, `christchurch`, `al_qurnah`, `chicago` y `bogota`.
Para reproducir el experimento:

```sh
pip install -e '.[entrenamiento]'
mkdir -p models
curl -fL https://download.pytorch.org/models/resnet18-f37072fd.pth -o models/resnet18-f37072fd.pth
python -m scripts.entrenar_segmentador data/oem/train.jsonl models/oem-resnet18.onnx \
  --version oem-resnet18-0.1 --pesos-resnet18 models/resnet18-f37072fd.pth --aumentar \
  --epocas 4 --recortes 2 --tam 512 --hilos 3 --semilla 2701
python -m scripts.evaluar_segmentador models/oem-resnet18.onnx data/oem/val.jsonl --comparar-clasico
```

SHA-256 de los pesos iniciales de TorchVision:
`f37072fd47e89c5e827621c5baffa7500819f7896bbacec160b1a16c560e07ec`.

### Resultados medidos

Entrenamiento y exportación: **66 s** de reloj en CPU AMD EPYC 9V74, con cuota de dos CPU. 48 imágenes,
4 épocas, dos recortes de 512 px por imagen y época, semilla 2701 y tres hilos de PyTorch. La validación
usó las ocho imágenes completas reservadas de Chicago y Bogotá, divididas en teselas sin solape.
En ONNX Runtime con un hilo, 20 teselas completas de 512 × 512 dieron mediana de
**121,0 ms** y p95 de **138,6 ms** incluyendo preprocesado y argmáx.

| Clase OEM | IoU |
|---|---:|
| desconocido | 0,0000 |
| suelo | 0,0000 |
| césped | 0,3508 |
| pavimento | 0,3106 |
| vialidad | 0,3158 |
| árbol | 0,4294 |
| agua | 0,0000 |
| cultivo | 0,0000 |
| edificio | 0,2809 |

Matriz de confusión en píxeles. Filas reales y columnas predichas, en el mismo orden de esta tabla.

| Real / predicha | desconocido | suelo | césped | pavimento | vialidad | árbol | agua | cultivo | edificio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| desconocido | 0 | 0 | 2162 | 7444 | 5348 | 2241 | 0 | 129 | 151 |
| suelo | 0 | 0 | 298847 | 26183 | 13757 | 1634 | 0 | 0 | 275 |
| césped | 0 | 0 | 670263 | 328045 | 49615 | 409792 | 0 | 31445 | 4066 |
| pavimento | 0 | 0 | 28728 | 1287807 | 438093 | 97274 | 0 | 2961 | 185095 |
| vialidad | 0 | 0 | 16775 | 308543 | 608368 | 20057 | 0 | 2585 | 44257 |
| árbol | 0 | 0 | 64030 | 161522 | 22124 | 599914 | 0 | 777 | 1163 |
| agua | 0 | 0 | 0 | 1932 | 1 | 31 | 0 | 0 | 399 |
| cultivo | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| edificio | 0 | 0 | 7073 | 1272234 | 396955 | 16690 | 0 | 3095 | 754424 |

| Comparación sobre las mismas imágenes | ONNX | Clásico |
|---|---:|---:|
| Vialidad (clase Road) | 0,3158 | 0,1886 |
| Vialidad o pavimento (Road ∪ Pavement) | 0,4962 | 0,4102 |

El clásico recibe un prior uniforme sin usar las etiquetas de referencia y se evalúa por su máscara
asfalto ∪ concreto. Esto compara cobertura, sin replicar el prior OSM de una vialidad real. Aunque el ONNX
mejora la detección de cobertura vial en este conjunto, la evaluación no distingue materiales ni valida
Hermosillo. El clásico sigue siendo el predeterminado. El ONNX experimental queda fuera de git;
SHA-256 de la exportación medida: `b52e8606e16433fefafab3893807c5082aee0d2b518f8146d3d470790d21d8e6`.

## Robustez y proveedores (sin cifras de modelo aún)

- Aumentos de entrenamiento (`--aumentar`): brillo/contraste, desenfoque gaussiano (p=0.3), ruido (p=0.3) y JPEG
  calidad 30–70 (p=0.3), solo sobre RGB uint8 (`scripts/entrenar_segmentador.fotometria`; probado en
  `tests/test_onnx_robustez.py`).
- `python -m scripts.evaluar_segmentador MODELO MANIFIESTO --robustez` imprime el mIoU bajo ruido (σ=8), desenfoque
  (r=2), JPEG q70/q30 y cambio de GSD ×2. **No hay cifras**: el repositorio no incluye pesos ni imágenes
  etiquetadas, y no se midió ninguna degradación sobre un modelo real. Pendiente ejecutarlo con el modelo OEM y
  una validación de Hermosillo.
- Proveedores de onnxruntime: `PLATINUS_ONNX_PROVIDERS` (por defecto `cpu`; ej. `dml,cuda`). Solo se usan los
  disponibles en la instalación; CPU siempre queda como respaldo. No añade dependencias.

## Piloto de ponderación progresiva del borde de asfalto

El entrenador acepta `--esquema platinus --bordes-px 2`. La pérdida de
clasificación global conserva un peso que baja de 0.8 a 0.1 y la de la banda
alrededor del borde de asfalto aumenta de 0.2 a 0.9. La banda incluye ambos
lados de la transición y conserva las etiquetas multiclase. Si un recorte
carece de transición, se usa su pérdida global. El método traslada al borde
de una máscara la idea de ponderación progresiva de YOLO26, sin introducir
un detector de instancias ni cambiar el modelo que se ejecuta por defecto.

Piloto local con U-Net mini, seis épocas, tres recortes de 192 px por escena
y época, dos hilos y semilla de entrenamiento 2701. Fuente sintética
`platinus.escenas.generar` a 0.20 m/px. Cada manifiesto incluye `rgb`
(imagen) y `mascara` (verdad de calzada, representada como clase asfalto).
Entrenamiento (semilla de escenas 67): sombra_puente, vehiculos, curva_t,
camellon, tonos_concreto, ensanche_estacionamiento, follaje,
interseccion_hueco. Evaluación reservada (semilla 544): paralelas_sombra,
curva_cruce, estacionamiento_sombra, isla_hueco.

```sh
python -m scripts.entrenar_segmentador data/bordes/train.jsonl data/bordes/base.onnx \
  --version base --esquema platinus --epocas 6 --recortes 3 --tam 192 --hilos 2
python -m scripts.entrenar_segmentador data/bordes/train.jsonl data/bordes/borde.onnx \
  --version borde --esquema platinus --epocas 6 --recortes 3 --tam 192 --hilos 2 --bordes-px 2
python -m scripts.evaluar_segmentador data/bordes/base.onnx data/bordes/val.jsonl
python -m scripts.evaluar_segmentador data/bordes/borde.onnx data/bordes/val.jsonl
```

| Métrica en cuatro escenas reservadas | Pérdida global | Borde progresivo |
|---|---:|---:|
| Boundary IoU de asfalto (banda interior de 2 px) | 0.1652 | 0.3160 |
| IoU de máscara de asfalto | 0.7737 | 0.7767 |
| Error absoluto medio del área | 20.02 % | 28.45 % |

El piloto mejora la coincidencia del borde, con mayor error de área.
Las escenas comparan asfalto contra fondo; la separación entre concreto,
banqueta y camellón exige etiquetas reales de esas clases. La opción
queda experimental hasta una comparación con ortofotos autorizadas de
Hermosillo y una referencia independiente, con objetivos tanto de borde
como de superficie.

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

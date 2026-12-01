---
name: segmentacion-ia
description: Segmentación semántica de superficies (asfalto, concreto hidráulico, vegetación, banqueta, camellón) en imágenes aéreas con modelos de visión (U-Net, DeepLabV3, SAM). Usar al diseñar, entrenar, evaluar o ejecutar modelos de segmentación.
---

# Segmentación de superficies con IA

- Usar **modelos de visión locales** (PyTorch / ONNX Runtime). No usar LLMs para clasificar píxeles ni medir.
- Primero probar métodos convencionales (índices espectrales, umbrales, textura, OSM como máscara previa); ML solo si no alcanzan.
- Clases mínimas: asfalto, concreto hidráulico, vegetación, banqueta/peatonal, otro.
- **Evaluación obligatoria** con conjunto etiquetado manualmente de Hermosillo, separado del entrenamiento: IoU por clase, matriz de confusión. Sin evaluación → no reportar precisión.
- Asfalto vs concreto es la confusión crítica: reportarla aparte.
- Fijar semillas, versión de modelo y pesos (hash) en metadatos de cada resultado.
- Pesos y datasets fuera de git (`models/`, `data/`); documentar origen y licencia.
- Inferencia por teselas con solape y fusión por promedio de probabilidades en bordes.

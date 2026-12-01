---
name: imagenes-aereas
description: Obtención y preprocesamiento de imágenes aéreas/satelitales (ortofotos, teselas, GeoTIFF/COG) con rasterio/GDAL. Usar al descargar, recortar, reproyectar, teselar o normalizar imágenes para medir vialidades.
---

# Imágenes aéreas y satelitales

- **Resolución (GSD)**: para anchos de calle se requiere submétrica; Sentinel-2 (10 m) no sirve para anchos, solo contexto. Registrar GSD y fecha de cada imagen.
- **Licencias**: usar fuentes con licencia que permita análisis (INEGI ortofotos, datos abiertos, imágenes propias/dron). Las teselas de Google/Bing/Esri suelen prohibir extracción automatizada: no usarlas sin revisar términos.
- Formato de trabajo: Cloud Optimized GeoTIFF; leer por ventanas (`rasterio.windows`) — nunca cargar el ráster completo en memoria.
- Pipeline: recorte por buffer del eje vial → reproyección a EPSG:32612 → normalización radiométrica → teselas con solape (p. ej. 512 px, 64 px solape) → inferencia → mosaico → vectorización (`rasterio.features.shapes`) → simplificación con tolerancia ≤ GSD.
- Guardar imágenes en `data/raw/imagery/` (ignorado). No subir rásters a git.
- Mostrar al usuario solo miniaturas o métricas, no matrices.

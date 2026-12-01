---
name: context7-docs
description: Documentación actualizada de librerías (GeoPandas, Shapely, rasterio, PyTorch, Leaflet, MapLibre, FastAPI, etc.) vía Context7 con caché local. Usar cuando se necesite API exacta, firmas o ejemplos de una librería y la memoria pueda estar desactualizada.
---

# Context7 (docs con caché)

```bash
scripts/docs.sh search "<libreria>" "<pregunta>"     # obtener ID (/org/proyecto)
scripts/docs.sh docs /shapely/shapely "buffer cap_style"  # docs puntuales
```
- Resultados cacheados en `.cache/context7/` (TTL 7 días); repetir la misma consulta no consume red.
- Preguntas concretas y cortas; leer solo lo necesario (`| head -60`).
- Sin API key funciona con límite de tasa. Para más cuota: guardar `CONTEXT7_API_KEY` como secreto del entorno (nunca en git).
